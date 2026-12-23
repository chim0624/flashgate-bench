# seckill-cache-benchmark

电商大促营销权益分发系统的 JMeter 性能压测与多库分表一致性对账套件，覆盖读链路多级缓存、防击穿/防穿透验证、秒杀写链路三阶段演进及 5:1 洪峰抢空零超卖校验。

## 压测环境与口径

- **硬件与进程**：单机 4C8T / 16GB RAM（Spring Boot 应用、MySQL/Redis/RocketMQ 容器与 JMeter 5.6.3 同机部署）
- **JVM 与容器**：JDK 17 (`-Xms1g -Xmx1g`)，Tomcat `max-threads=400`，HikariCP `maximumPoolSize=32/分片`
- **数据层拓扑**：MySQL 5.7 + ShardingSphere-JDBC（2 库 × 16 张模板分表 / 32 张用户领券分表），Redis 7 + Redisson，RocketMQ 5.2
- **执行规范**：全部使用 JMeter 非 GUI CLI 模式（`jmeter -n -t ... -l ... -e -o ...`），正式压测前执行 100 并发 × 10s JVM 与连接池预热；写链路将“足额库存持续写”与“5:1 抢空争用”拆分测量，避免库存耗尽后快拒拉高写吞吐口径。

## 核心压测结果（200 并发）

### 1. 读链路：热点查询与缓存防线

| 场景 | 方案与规模 | QPS | Avg | P95 | P99 | 错误率 | DB 命中 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| A1 | 直查分库分表 MySQL（200 线程 / 30s，18,956 次） | **631.82** | 301.69 ms | 1011 ms | **1793.86 ms** | 0.0% | 18,956 |
| A2 | 多级缓存：布隆 + 空值 + Redisson 双检锁 + Redis Hash（93,236 次） | **3115.76** | 61.22 ms | 80 ms | **99.00 ms** | 0.0% | **0** |
| A3 | 缓存击穿：200 线程 `SynchronizingTimer` 瞬时并发冷 Key | 103.36 | 1367.71 ms | 1885 ms | 1920.95 ms | 0.0% | **1** |
| A4 | 缓存穿透：5,000 个随机不存在 ID 查询 | 805.15 | 117.03 ms | 280 ms | 440.99 ms | 0.0% | **0** |

### 2. 写链路：秒杀三阶段演进与 5:1 洪峰对账

| 场景 | 方案与规模 | 样本量 | TPS | Avg | P95 | P99 | 32 分表对账结果 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| B1 | Stage 1：纯 DB 乐观条件扣减（200 线程 / 30s，10 万足额库存） | 3,233 | **103.90** | 1809.55 ms | 3992 ms | **5582.98 ms** | 零超卖（受限于 InnoDB 单行热点锁） |
| B2 | Stage 2：Redis Lua 预扣 + 窄粒度编程式事务同步落库（足额库存） | 3,270 | **104.67** | 1790.55 ms | 2025 ms | **2278.00 ms** | P99 降 59.2%，零超卖且 Redis/DB 对齐 |
| B3 | Stage 3：Redis Lua 预扣 + RocketMQ 异步削峰落库（足额库存） | 34,610 | **1162.35** | 164.69 ms | 221 ms | **290.00 ms** | TPS 提升 11.19×，P99 降 94.8% |
| B4 | 5:1 洪峰抢空：50,000 独立用户争抢 10,000 库存（MQ 异步） | **50,000** | **1807.66** | 106.08 ms | 156 ms | **181.00 ms** | DB 扣减 / 32 分表落库 / Redis 扣减 = `10,000 / 10,000 / 10,000`，零超卖零少卖 |
| B5 | 单用户防重：同一用户 200 线程并发重放（限领 1 张） | 200 | 281.29 | 329.59 ms | 461 ms | 470.99 ms | 落库 1 张，199 次拦截 |

## 架构观察

- **同步写瓶颈**：B2 将 Redis 缓存写入与延时消息移出数据库事务后，P99 从 5583ms 降至 2278ms，但足额库存下同步写 TPS 仍停留在 ~105，瓶颈位于 MySQL 单行热库存记录的 InnoDB 行锁串行争用。
- **异步削峰收益**：B3 引入 RocketMQ 将落库异步化后，入口吞吐提升至 1162 TPS（P99 290ms），消费端按数据库安全水位平稳消化并写入 32 张分表；在 5:1 洪峰抢空场景下（B4），40,000 溢出流量在 Redis Lua 原子脚本层毫秒级快拒，整体吞吐达 1808 TPS（P99 181ms）。

## 目录结构

```text
seckill-cache-benchmark/
├── jmeter/                         # 参数化 JMeter 5.6.3 测试计划 (.jmx)
├── lua/                            # Redis Lua 原子预扣与限领校验脚本 (PEXPIREAT)
├── scripts/
│   ├── common.py                   # 造数、清理、JMeter CLI 封装、32 分表自动化对账
│   ├── generate_jmx.py             # .jmx 测试计划生成脚本
│   ├── run_full_suite.py           # 9 组压测全链路编排脚本
│   └── build_report.py             # 汇总 JSON 转 Markdown 报告
├── results/
│   └── production_suite_summary.json
└── BENCHMARK_REPORT.md             # 完整压测报告
```

## 复现方式

```bash
# 1. 生成参数化 JMeter 脚本与测试数据池
python scripts/generate_jmx.py

# 2. 启动目标服务（监听 127.0.0.1:10020）后运行全套 9 组压测与 32 分表对账
python scripts/run_full_suite.py

# 3. 汇总生成 Markdown 压测报告
python scripts/build_report.py
```

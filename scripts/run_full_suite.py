import json
import os
import time
from common import (
    RESULTS_DIR,
    SHOP_NUMBER,
    generate_csv_pools,
    get_metrics,
    reconcile,
    reset_metrics,
    run_jmeter,
    seed_template,
)


def main():
    users_150k, burst_50k, invalid_5000 = generate_csv_pools()
    summary = {
        "suite": "Production_Grade_Architecture_Benchmark_200t",
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "env": {
            "cpu": "Intel Core i5-10200H (4C8T)",
            "ram_gb": 16,
            "jvm": "JDK 17, -Xms1g -Xmx1g",
            "tomcat_max_threads": 400,
            "hikari_max_pool_per_shard": 32,
            "db_topology": "MySQL 5.7 (ShardingSphere 2 DB x 16 template / 32 user_coupon shards)",
            "cache_mq": "Redis 7 + Redisson + RocketMQ 5.2",
        },
        "tests": {},
    }

    # ============================================================
    # 0. WARM-UP (100 threads x 10s)
    # ============================================================
    print("\n[0/9] Warming up JVM, Tomcat, HikariCP & Redisson (100 threads x 10s)...")
    seed_template("3000000000000000001", stock=100000, limit_per_person=1, warm_cache=True)
    run_jmeter(
        "prod_00_warmup",
        "A2_query_multilevel_cache.jmx",
        {"threads": 100, "rampup": 2, "duration": 10, "shopNumber": SHOP_NUMBER, "templateId": "3000000000000000001"},
        generate_html=False,
    )

    # ============================================================
    # A1. Hotspot Read - Direct Sharded MySQL Baseline (200 threads, 30s)
    # ============================================================
    print("\n[1/9] A1: Hotspot Read - Direct Sharded MySQL (200 threads, 30s)...")
    reset_metrics()
    a1 = run_jmeter(
        "prod_A1_query_db_direct_200t",
        "A1_query_db_direct.jmx",
        {"threads": 200, "rampup": 3, "duration": 30, "shopNumber": SHOP_NUMBER, "templateId": "3000000000000000001"},
    )
    a1["db_hits"] = get_metrics()["templateDbHits"]
    summary["tests"]["A1_query_db_direct_200t"] = a1
    print("  A1:", json.dumps(a1, ensure_ascii=False))

    # ============================================================
    # A2. Hotspot Read - Multi-level Cache (200 threads, 30s)
    # ============================================================
    print("\n[2/9] A2: Hotspot Read - Multi-level Cache (200 threads, 30s)...")
    seed_template("3000000000000000001", stock=100000, limit_per_person=1, warm_cache=True)
    reset_metrics()
    a2 = run_jmeter(
        "prod_A2_query_multilevel_cache_200t",
        "A2_query_multilevel_cache.jmx",
        {"threads": 200, "rampup": 3, "duration": 30, "shopNumber": SHOP_NUMBER, "templateId": "3000000000000000001"},
    )
    a2["db_hits"] = get_metrics()["templateDbHits"]
    summary["tests"]["A2_query_multilevel_cache_200t"] = a2
    print("  A2:", json.dumps(a2, ensure_ascii=False))

    # ============================================================
    # A3. Cache Breakdown / Stampede (200 synchronized threads on cold key)
    # ============================================================
    print("\n[3/9] A3: Cache Breakdown Stampede (200 synchronized threads on cold key)...")
    seed_template("3000000000000000002", stock=100000, limit_per_person=1, warm_cache=False)
    reset_metrics()
    a3 = run_jmeter(
        "prod_A3_cache_breakdown_200t",
        "A3_cache_breakdown_stampede.jmx",
        {"threads": 200, "rampup": 1, "loops": 1, "shopNumber": SHOP_NUMBER, "templateId": "3000000000000000002"},
    )
    a3["db_hits"] = get_metrics()["templateDbHits"]
    a3["stampede_protected_pass"] = (a3["db_hits"] == 1 and a3["errors"] == 0)
    summary["tests"]["A3_cache_breakdown_200t"] = a3
    print("  A3:", json.dumps(a3, ensure_ascii=False))

    # ============================================================
    # A4. Cache Penetration (5,000 non-existent IDs via Bloom Filter)
    # ============================================================
    print("\n[4/9] A4: Cache Penetration (5,000 non-existent IDs -> Bloom Filter)...")
    reset_metrics()
    a4 = run_jmeter(
        "prod_A4_cache_penetration_5000req",
        "A4_cache_penetration_bloom.jmx",
        {"threads": 100, "rampup": 1, "loops": 50, "shopNumber": SHOP_NUMBER, "csvFile": invalid_5000},
    )
    a4["db_hits"] = get_metrics()["templateDbHits"]
    a4["penetration_blocked_pass"] = (a4["db_hits"] == 0)
    summary["tests"]["A4_cache_penetration_5000req"] = a4
    print("  A4:", json.dumps(a4, ensure_ascii=False))

    # ============================================================
    # B1. Seckill Stage 1 - Pure DB Conditional Atomic Decrement (200t, 30s)
    # ============================================================
    print("\n[5/9] B1: Seckill Stage 1 - Pure DB Atomic Baseline (200 threads, 30s, stock=100000)...")
    seed_template("3000000000000000011", stock=100000, limit_per_person=1, warm_cache=False)
    b1 = run_jmeter(
        "prod_B1_redeem_db_baseline_200t",
        "B1_redeem_db_baseline.jmx",
        {"threads": 200, "rampup": 3, "duration": 30, "shopNumber": SHOP_NUMBER, "templateId": "3000000000000000011", "csvFile": users_150k},
    )
    b1["reconciliation"] = reconcile("3000000000000000011", initial_stock=100000)
    summary["tests"]["B1_redeem_db_baseline_200t"] = b1
    print("  B1:", json.dumps(b1, ensure_ascii=False))

    # ============================================================
    # B2. Seckill Stage 2 - Redis Lua + Narrowed Sync DB Transaction (200t, 30s)
    # ============================================================
    print("\n[6/9] B2: Seckill Stage 2 - Redis Lua + Narrowed Sync Tx (200 threads, 30s, stock=100000)...")
    seed_template("3000000000000000012", stock=100000, limit_per_person=1, warm_cache=True)
    b2 = run_jmeter(
        "prod_B2_redeem_sync_narrowtx_200t",
        "B2_redeem_sync_sustained.jmx",
        {"threads": 200, "rampup": 3, "duration": 30, "shopNumber": SHOP_NUMBER, "templateId": "3000000000000000012", "csvFile": users_150k},
    )
    b2["reconciliation"] = reconcile("3000000000000000012", initial_stock=100000)
    summary["tests"]["B2_redeem_sync_narrowtx_200t"] = b2
    print("  B2:", json.dumps(b2, ensure_ascii=False))

    # ============================================================
    # B3. Seckill Stage 3 - Redis Lua + RocketMQ Async Peak-Shaving (200t, 30s)
    # ============================================================
    print("\n[7/9] B3: Seckill Stage 3 - Redis Lua + RocketMQ Async (200 threads, 30s, stock=100000)...")
    seed_template("3000000000000000013", stock=100000, limit_per_person=1, warm_cache=True)
    b3 = run_jmeter(
        "prod_B3_redeem_mq_async_200t",
        "B3_redeem_mq_sustained.jmx",
        {"threads": 200, "rampup": 3, "duration": 30, "shopNumber": SHOP_NUMBER, "templateId": "3000000000000000013", "csvFile": users_150k},
    )
    print("  Polling 32 MySQL shards for RocketMQ async consumer drain...")
    b3["reconciliation"] = reconcile("3000000000000000013", initial_stock=100000, wait_mq=True)
    summary["tests"]["B3_redeem_mq_async_200t"] = b3
    print("  B3:", json.dumps(b3, ensure_ascii=False))

    # ============================================================
    # B4. Flash-Sale Burst 5:1 Oversubscription (50,000 users vs 10,000 stock, MQ Async)
    # ============================================================
    print("\n[8/9] B4: Flash-Sale 5:1 Burst (50,000 unique users vs 10,000 stock, 200 threads)...")
    seed_template("3000000000000000014", stock=10000, limit_per_person=1, warm_cache=True)
    b4 = run_jmeter(
        "prod_B4_flashsale_50k_vs_10k_200t",
        "B3_redeem_mq_contention.jmx",
        {"threads": 200, "rampup": 2, "loops": 250, "shopNumber": SHOP_NUMBER, "templateId": "3000000000000000014", "csvFile": burst_50k},
    )
    print("  Polling 32 MySQL shards for 10,000 async orders drain...")
    b4["reconciliation"] = reconcile("3000000000000000014", initial_stock=10000, wait_mq=True)
    summary["tests"]["B4_flashsale_50k_vs_10k_200t"] = b4
    print("  B4:", json.dumps(b4, ensure_ascii=False))

    # ============================================================
    # B5. Single-User 200 Concurrent Replay Idempotency Check
    # ============================================================
    print("\n[9/9] B5: Single-User 200 Concurrent Replay Idempotency (limitPerPerson=1)...")
    seed_template("3000000000000000015", stock=100, limit_per_person=1, warm_cache=True)
    b5 = run_jmeter(
        "prod_B5_single_user_idempotent_200t",
        "B4_single_user_idempotent.jmx",
        {"threads": 200, "rampup": 1, "loops": 1, "shopNumber": SHOP_NUMBER, "templateId": "3000000000000000015"},
    )
    b5["reconciliation"] = reconcile("3000000000000000015", initial_stock=100, limit_per_person=1)
    summary["tests"]["B5_single_user_idempotent_200t"] = b5
    print("  B5:", json.dumps(b5, ensure_ascii=False))

    out_path = os.path.join(RESULTS_DIR, "production_suite_summary.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(f"\nFull Production-Grade Benchmark Suite COMPLETE! Saved to {out_path}")


if __name__ == "__main__":
    main()

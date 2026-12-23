import json
import os
import shutil
import subprocess
import time
import urllib.parse
import urllib.request

BASE_DIR = r"F:\Development_Project\seckill-cache-benchmark"
DATA_DIR = os.path.join(BASE_DIR, "data")
JMX_DIR = os.path.join(BASE_DIR, "jmeter")
RESULTS_DIR = os.path.join(BASE_DIR, "results")
JMETER_BAT = r"F:\Development_Tools\apache-jmeter-5.6.3\bin\jmeter.bat"
JAVA_HOME = r"C:\Users\lenovo\.jdks\azul-17.0.19"
BASE_URL = "http://127.0.0.1:10020"
SHOP_NUMBER = "1810714735922956666"


def ensure_dirs():
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(RESULTS_DIR, exist_ok=True)


def generate_csv_pools():
    ensure_dirs()
    users_150k = os.path.join(DATA_DIR, "users_150k.csv")
    if not os.path.exists(users_150k):
        with open(users_150k, "w", encoding="utf-8", newline="\n") as f:
            for i in range(1, 150001):
                f.write(f"{1900000000000000000 + i}\n")

    burst_50k = os.path.join(DATA_DIR, "users_50k_burst.csv")
    if not os.path.exists(burst_50k):
        with open(burst_50k, "w", encoding="utf-8", newline="\n") as f:
            for i in range(1, 50001):
                f.write(f"{1950000000000000000 + i}\n")

    invalid_5000 = os.path.join(DATA_DIR, "invalid_ids_5000.csv")
    if not os.path.exists(invalid_5000):
        with open(invalid_5000, "w", encoding="utf-8", newline="\n") as f:
            for i in range(1, 5001):
                f.write(f"{9900000000000000000 + i}\n")

    return users_150k, burst_50k, invalid_5000


def http_json(method: str, path: str, body: dict | None = None):
    url = BASE_URL + path
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if body is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def mysql_query(sql: str) -> str:
    r = subprocess.run(
        ["docker", "exec", "mysql", "mysql", "-uroot", "-proot", "-N", "-e", sql],
        capture_output=True, text=True, errors="replace",
    )
    if r.returncode != 0:
        raise RuntimeError(f"MySQL error: {r.stderr}")
    return r.stdout.strip()


def redis_cli(*args) -> str:
    r = subprocess.run(
        ["docker", "exec", "redis", "redis-cli", "-a", "123456", "--no-auth-warning", *args],
        capture_output=True, text=True, errors="replace",
    )
    return r.stdout.strip()


def clean_user_coupons_for_template(template_id: str):
    """Delete test user_coupon rows across all 32 physical shards + clean Redis keys."""
    stmts = []
    for i in range(16):
        stmts.append(f"DELETE FROM one_coupon_0.t_user_coupon_{i} WHERE coupon_template_id = {template_id};")
    for i in range(16, 32):
        stmts.append(f"DELETE FROM one_coupon_1.t_user_coupon_{i} WHERE coupon_template_id = {template_id};")
    mysql_query(" ".join(stmts))

    lua_del = (
        f"local keys = redis.call('KEYS', 'one-coupon_engine:*{template_id}*') "
        f"for i=1,#keys,500 do redis.call('UNLINK', unpack(keys, i, math.min(i+499, #keys))) end "
        f"return #keys"
    )
    return redis_cli("EVAL", lua_del, "0")


def seed_template(template_id: str, stock: int = 10000, limit_per_person: int = 1, warm_cache: bool = False):
    clean_user_coupons_for_template(template_id)
    q = urllib.parse.urlencode({
        "shopNumber": SHOP_NUMBER,
        "couponTemplateId": template_id,
        "stock": stock,
        "limitPerPerson": limit_per_person,
    })
    res = http_json("POST", f"/api/engine/benchmark/template/seed?{q}")
    if warm_cache:
        http_json("GET", f"/api/engine/coupon-template/query?shopNumber={SHOP_NUMBER}&couponTemplateId={template_id}")
    return res


def reset_metrics():
    return http_json("POST", "/api/engine/benchmark/metrics/reset")


def get_metrics():
    return http_json("GET", "/api/engine/benchmark/metrics")["data"]


def _count_db_rows(template_id: str) -> int:
    uc_queries = [f"SELECT COUNT(*) AS c FROM one_coupon_0.t_user_coupon_{i} WHERE coupon_template_id = {template_id}" for i in range(16)]
    uc_queries += [f"SELECT COUNT(*) AS c FROM one_coupon_1.t_user_coupon_{i} WHERE coupon_template_id = {template_id}" for i in range(16, 32)]
    sql = f"SELECT COALESCE(SUM(c), 0) FROM ({' UNION ALL '.join(uc_queries)}) t;"
    return int(mysql_query(sql))


def wait_for_mq_drain(template_id: str, expected_consumed: int | None = None, max_wait_sec: int = 120):
    """Poll DB rows across 32 shards until RocketMQ consumer finishes draining."""
    t0 = time.time()
    prev = -1
    stable_ticks = 0
    while time.time() - t0 < max_wait_sec:
        curr = _count_db_rows(template_id)
        if expected_consumed is not None and curr >= expected_consumed:
            return round(time.time() - t0, 2)
        if curr == prev and curr > 0:
            stable_ticks += 1
            if stable_ticks >= 3:
                return round(time.time() - t0, 2)
        else:
            stable_ticks = 0
            prev = curr
        time.sleep(2)
    return round(time.time() - t0, 2)


def reconcile(template_id: str, initial_stock: int, limit_per_person: int = 1, wait_mq: bool = False):
    """Strict cross-shard MySQL + Redis inventory reconciliation."""
    redis_stock_raw = redis_cli("HGET", f"one-coupon_engine:template:{template_id}", "stock")
    redis_remaining_stock = int(redis_stock_raw) if redis_stock_raw.lstrip("-").isdigit() else None
    redis_consumed = (initial_stock - redis_remaining_stock) if redis_remaining_stock is not None else None

    drain_sec = 0.0
    if wait_mq:
        drain_sec = wait_for_mq_drain(template_id, expected_consumed=redis_consumed, max_wait_sec=240)

    tpl_queries = [f"SELECT stock FROM one_coupon_0.t_coupon_template_{i} WHERE id = {template_id}" for i in range(8)]
    tpl_queries += [f"SELECT stock FROM one_coupon_1.t_coupon_template_{i} WHERE id = {template_id}" for i in range(8, 16)]
    db_stock_str = mysql_query(" UNION ALL ".join(tpl_queries) + ";")
    db_remaining_stock = int(db_stock_str.splitlines()[0]) if db_stock_str else -1

    uc_queries = [f"SELECT user_id, receive_count FROM one_coupon_0.t_user_coupon_{i} WHERE coupon_template_id = {template_id}" for i in range(16)]
    uc_queries += [f"SELECT user_id, receive_count FROM one_coupon_1.t_user_coupon_{i} WHERE coupon_template_id = {template_id}" for i in range(16, 32)]
    agg_sql = (
        f"SELECT COALESCE(SUM(cnt), 0), COUNT(*), COALESCE(MAX(cnt), 0) FROM ("
        f"  SELECT user_id, COUNT(*) AS cnt FROM ({' UNION ALL '.join(uc_queries)}) t GROUP BY user_id"
        f") g;"
    )
    parts = mysql_query(agg_sql).split()
    total_user_rows = int(parts[0])
    distinct_users = int(parts[1])
    max_per_user = int(parts[2])

    sample_key = redis_cli("EVAL", f"local k=redis.call('KEYS','one-coupon_engine:user-template-limit:*_{template_id}'); return k[1] or ''", "0")
    sample_ttl_sec = int(redis_cli("TTL", sample_key)) if sample_key else None

    db_consumed = initial_stock - db_remaining_stock
    no_oversell = (db_remaining_stock >= 0) and (db_consumed == total_user_rows) and (max_per_user <= limit_per_person)
    redis_aligned = True if redis_consumed is None else (redis_consumed == db_consumed)

    return {
        "template_id": template_id,
        "initial_stock": initial_stock,
        "db_remaining_stock": db_remaining_stock,
        "db_consumed": db_consumed,
        "db_user_coupon_rows": total_user_rows,
        "distinct_users": distinct_users,
        "max_per_user": max_per_user,
        "redis_remaining_stock": redis_remaining_stock,
        "redis_consumed": redis_consumed,
        "sample_limit_key_ttl_sec": sample_ttl_sec,
        "mq_drain_sec": drain_sec,
        "zero_oversell_pass": no_oversell,
        "redis_db_consistent": redis_aligned,
    }


def run_jmeter(run_name: str, jmx_file: str, props: dict[str, str | int], generate_html: bool = True):
    run_dir = os.path.join(RESULTS_DIR, run_name)
    if os.path.exists(run_dir):
        shutil.rmtree(run_dir)
    os.makedirs(run_dir, exist_ok=True)

    jtl_path = os.path.join(run_dir, "raw.jtl")
    html_dir = os.path.join(run_dir, "html_report")
    log_path = os.path.join(run_dir, "jmeter.log")

    cmd = [
        JMETER_BAT,
        "-n",
        "-t", os.path.join(JMX_DIR, jmx_file),
        "-l", jtl_path,
        "-j", log_path,
    ]
    if generate_html:
        cmd.extend(["-e", "-o", html_dir])
    for k, v in props.items():
        cmd.append(f"-J{k}={v}")

    env = os.environ.copy()
    env["JAVA_HOME"] = JAVA_HOME
    env["PATH"] = os.path.join(JAVA_HOME, "bin") + ";" + env.get("PATH", "")
    env["HEAP"] = "-Xms512m -Xmx1536m"

    t0 = time.time()
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, errors="replace")
    elapsed = round(time.time() - t0, 2)
    if proc.returncode != 0:
        raise RuntimeError(f"JMeter {run_name} failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}")

    stats_path = os.path.join(html_dir, "statistics.json")
    stats = {}
    if os.path.exists(stats_path):
        with open(stats_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        total = raw.get("Total", {})
        stats = {
            "samples": total.get("sampleCount", 0),
            "errors": total.get("errorCount", 0),
            "error_pct": round(total.get("errorPct", 0.0), 2),
            "throughput_qps": round(total.get("throughput", 0.0), 2),
            "avg_ms": round(total.get("meanResTime", 0.0), 2),
            "p50_ms": round(total.get("medianResTime", 0.0), 2),
            "p90_ms": round(total.get("pct1ResTime", 0.0), 2),
            "p95_ms": round(total.get("pct2ResTime", 0.0), 2),
            "p99_ms": round(total.get("pct3ResTime", 0.0), 2),
            "min_ms": round(total.get("minResTime", 0.0), 2),
            "max_ms": round(total.get("maxResTime", 0.0), 2),
            "wall_sec": elapsed,
            "html_report": os.path.join(html_dir, "index.html"),
        }
    return stats

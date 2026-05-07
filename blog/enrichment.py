#!/usr/bin/env python3
"""MVP enrichment layer for Zach AI Technology Radar.
Computes additive signal metrics from existing collected items and writes no credentials to output.
"""
import urllib.request
import datetime as dt
import json
import math
import os
import subprocess
import sys
from pathlib import Path

DB = os.environ.get("BLOG_INTEL_DB", "blog_intel")
USER = os.environ.get("BLOG_INTEL_USER", "blog_intel")
PASSWORD = os.environ.get("BLOG_INTEL_PASSWORD", "")
DEFAULTS_FILE = os.environ.get("BLOG_INTEL_MYSQL_DEFAULTS", str(Path.home() / ".my.cnf"))
ROOT = Path(__file__).resolve().parent

KEYWORDS = {
    "ai_coding_agent": ["code", "coding", "claude", "dev", "cursor", "agent", "cline", "aider", "swe"],
    "browser_agent": ["browser", "web", "scrape", "crawl", "chrome"],
    "design_agent": ["design", "figma", "ui", "ux"],
    "model_infra": ["inference", "serve", "gpu", "cuda", "vllm", "llm", "model", "rag"],
    "security_agent": ["security", "sandbox", "malware", "guardrail", "eval", "red team"],
    "automation_stack": ["workflow", "automation", "orchestr", "mcp", "tool"],
    "reasoning_model": ["reason", "math", "cot", "rl", "deepseek", "qwen"],
    "agent_dataset": ["dataset", "agent", "trajectory", "benchmark"],
    "product_launch": ["launch", "introduc", "release", "announc", "推出", "发布"],
    "funding": ["funding", "raised", "valuation", "融资"],
    "regulation": ["regulation", "policy", "copyright", "law", "监管"],
    "partnership": ["partner", "collaboration", "合作"],
    "new_benchmark": ["benchmark", "eval", "leaderboard"],
    "multimodal": ["vision", "video", "audio", "multimodal", "image"],
}
HF_NOISE_TERMS = [
    "nsfw", "nude", "porn", "sex", "sexy", "adult", "erotic", "xxx", "hentai",
    "actress", "luxangel", "bikini", "lingerie", "onlyfans", "waifu", "deepfake"
]
LOW_VALUE_TERMS = ["test", "untitled", "tmp", "demo", "sample"]

LABELS = {
    "ai_coding_agent": "AI Coding Agent",
    "browser_agent": "Browser Agent",
    "design_agent": "Design Agent",
    "model_infra": "Model Infra",
    "security_agent": "Security / Eval",
    "automation_stack": "Automation Stack",
    "reasoning_model": "Reasoning Model",
    "agent_dataset": "Agent Dataset",
    "product_launch": "Product Launch",
    "funding": "Funding Signal",
    "regulation": "Regulation Signal",
    "partnership": "Partnership Signal",
    "new_benchmark": "Benchmark / Eval",
    "multimodal": "Multimodal Signal",
    "new_model_release": "New Model Release",
    "model_update_spike": "Model Update Spike",
    "new_dataset_release": "New Dataset Release",
    "fresh_research": "Fresh Research",
    "industry_signal": "Industry Signal",
    "community_signal": "Community Signal",
}


def mysql_cmd(skip_column_names=True):
    cmd = ["mysql"]
    if DEFAULTS_FILE and os.path.exists(DEFAULTS_FILE):
        cmd.append(f"--defaults-extra-file={DEFAULTS_FILE}")
    else:
        cmd.extend(["-u", USER])
        if PASSWORD:
            cmd.append(f"-p{PASSWORD}")
    cmd.append(DB)
    cmd.extend(["--batch", "--raw"])
    if skip_column_names:
        cmd.append("--skip-column-names")
    return cmd


def run_mysql(sql, timeout=30):
    r = subprocess.run(mysql_cmd() + ["-e", sql], text=True, capture_output=True, timeout=timeout)
    if r.returncode != 0:
        print("mysql operation failed", file=sys.stderr)
        raise RuntimeError("mysql_failed")
    return r.stdout


def q(v):
    if v is None:
        return "NULL"
    return "'" + str(v).replace("\\", "\\\\").replace("'", "''").replace("\x00", "") + "'"


def num(v, default=0.0):
    try:
        return float(v if v is not None and v != "" else default)
    except Exception:
        return float(default)


def clamp(x, lo=0, hi=100):
    return max(lo, min(hi, float(x)))

def utcnow():
    return dt.datetime.now(dt.UTC).replace(tzinfo=None)


def parse_dt(v):
    if not v:
        return None
    s = str(v).replace("Z", "+00:00")
    try:
        d = dt.datetime.fromisoformat(s.replace(" ", "T"))
        if d.tzinfo:
            d = d.astimezone(dt.timezone.utc).replace(tzinfo=None)
        return d
    except Exception:
        return None


def load_json(text):
    if not text:
        return {}
    try:
        x = json.loads(text)
        return x if isinstance(x, dict) else {}
    except Exception:
        return {}


def select_recent_items(days=30, limit=2000):
    sql = f"""
    SELECT i.id, i.title, COALESCE(i.summary,''), COALESCE(i.url,''), COALESCE(i.author,''), COALESCE(i.score,0),
           DATE_FORMAT(i.fetched_at, '%Y-%m-%d %H:%i:%s'), s.name, s.category, s.display_name,
           COALESCE(CAST(i.raw_data AS CHAR), '')
    FROM items i JOIN sources s ON s.id=i.source_id
    WHERE i.fetched_at >= DATE_SUB(NOW(), INTERVAL {int(days)} DAY)
    ORDER BY i.fetched_at DESC, i.score DESC
    LIMIT {int(limit)}
    """
    out = []
    for line in run_mysql(sql).splitlines():
        r = line.split("\t")
        if len(r) >= 11:
            out.append({"id": int(r[0]), "title": r[1], "summary": r[2], "url": r[3], "author": r[4], "score": num(r[5]), "fetched_at": r[6], "source_name": r[7], "category": r[8], "source": r[9], "raw": load_json(r[10])})
    return out


def quality_flags(item):
    """Return public-safe quality flags used to demote noisy raw items.

    Freshness is still recorded, but zero-engagement HuggingFace items and adult/noise
    model cards should not dominate the Radar or Watchlist just because the collector
    assigned a large recency placeholder score.
    """
    text = (item.get("title", "") + " " + item.get("summary", "") + " " + json.dumps(item.get("raw", {}), ensure_ascii=False)).lower()
    raw = item.get("raw") or {}
    source = item.get("source_name") or ""
    downloads = num(raw.get("downloads"), 0)
    likes = num(raw.get("likes"), 0)
    flags = []
    if source.startswith("huggingface"):
        if any(term in text for term in HF_NOISE_TERMS):
            flags.append("hf_noise")
        if likes <= 0 and downloads <= 0:
            flags.append("hf_zero_engagement")
        if any(term in text for term in LOW_VALUE_TERMS) and likes <= 1 and downloads <= 5:
            flags.append("low_value")
    if source == "github_trending":
        flags.append("github_alltime_context")
    return flags


def classify(item):
    text = (item.get("title", "") + " " + item.get("summary", "") + " " + json.dumps(item.get("raw", {}), ensure_ascii=False)).lower()
    source = item.get("source_name", "")
    cat = item.get("category", "")
    if source.startswith("huggingface_datasets"):
        base = "new_dataset_release"
    elif source.startswith("huggingface"):
        base = "new_model_release" if "created" in text or "model" in text else "model_update_spike"
    elif cat == "paper":
        base = "fresh_research"
    elif cat == "social":
        base = "community_signal"
    elif cat in ("media", "company", "blog"):
        base = "industry_signal"
    else:
        base = "automation_stack"
    for key, words in KEYWORDS.items():
        if any(w in text for w in words):
            return key
    return base


def score_item(item, now=None):
    now = now or utcnow()
    raw = item.get("raw") or {}
    source = item.get("source_name") or ""
    raw_score = num(item.get("score"), 0)
    published = parse_dt(raw.get("created_at") or raw.get("createdAt") or raw.get("published") or raw.get("published_at") or raw.get("lastModified") or raw.get("updated_at") or item.get("fetched_at"))
    fetched = parse_dt(item.get("fetched_at")) or now
    age_h = max(0.0, (now - (published or fetched)).total_seconds() / 3600.0)
    freshness = clamp(100 * math.exp(-age_h / (24 * 14)))
    if age_h <= 24: freshness_label = "24h 新鲜"
    elif age_h <= 24 * 7: freshness_label = "7d 新鲜"
    elif age_h <= 24 * 30: freshness_label = "30d 观察"
    else: freshness_label = "历史信号"
    stars = num(raw.get("stars"), raw_score)
    forks = num(raw.get("forks"), 0)
    watchers = num(raw.get("watchers"), 0)
    downloads = min(num(raw.get("downloads"), 0), 200000)
    likes = num(raw.get("likes"), 0)
    flags = quality_flags(item)
    if source.startswith("github"):
        vel = num(raw.get("star_velocity_per_day"), stars / max(age_h / 24.0, 1.0))
        velocity = clamp(22 * math.log1p(max(0, vel)))
        impact = clamp(14 * math.log1p(max(0, stars + forks * 3 + watchers)))
        confidence = 78 if item.get("url") else 55
        if "github_alltime_context" in flags:
            velocity = min(velocity, 12)
            impact = min(impact, 45)
            confidence = min(confidence, 58)
        window = raw.get("window") or source.replace("github_", "")
    elif source.startswith("huggingface"):
        # HuggingFace collector scores are freshness placeholders; do not let them
        # act like engagement. Use capped downloads/likes + recency, then demote
        # zero-engagement/noisy model cards so “likes 0” cannot rank as top signal.
        engagement = likes * 3 + downloads / 50.0
        velocity = clamp(14 * math.log1p(engagement))
        impact = clamp(12 * math.log1p(downloads + likes * 20))
        confidence = 72 if item.get("url") else 55
        if "hf_zero_engagement" in flags:
            velocity = min(velocity, 8)
            impact = min(impact, 6)
            confidence = min(confidence, 45)
        if "hf_noise" in flags or "low_value" in flags:
            velocity = min(velocity, 4)
            impact = min(impact, 3)
            confidence = min(confidence, 28)
        window = "hf_recent"
    else:
        velocity = clamp(12 * math.log1p(raw_score + 1))
        impact = clamp(10 * math.log1p(raw_score + 1))
        confidence = 65 if item.get("url") else 48
        window = source
    signal_score = freshness * 0.35 + velocity * 0.35 + impact * 0.20 + confidence * 0.10
    if "hf_zero_engagement" in flags:
        signal_score = min(signal_score, 48)
    if "hf_noise" in flags or "low_value" in flags:
        signal_score = min(signal_score, 32)
    if "github_alltime_context" in flags:
        signal_score = min(signal_score, 62)
    stype = classify(item)
    if "hf_noise" in flags:
        risk = "已降权：疑似成人/低价值模型卡，暂不进入选题优先级"
    elif "hf_zero_engagement" in flags:
        risk = "已降权：新发布但暂无 likes/downloads，需要二次验证"
    elif "github_alltime_context" in flags:
        risk = "背景信号：历史热门仓库仅作语境，不作为新星排行依据"
    else:
        risk = "需观察真实采用与持续维护" if signal_score >= 70 else "早期信号，注意噪声"
    reason_bits = [freshness_label, f"signal {signal_score:.1f}"]
    if source.startswith("github"):
        reason_bits.append(f"stars/day {num(raw.get('star_velocity_per_day'), 0):.1f}")
        reason_bits.append(f"stars {int(stars)}")
    elif source.startswith("huggingface"):
        reason_bits.append(f"likes {int(likes)}")
        if downloads: reason_bits.append(f"downloads {int(downloads)}")
    else:
        reason_bits.append(f"source score {int(raw_score)}")
    return {
        "item_id": item["id"], "source_name": source, "published_at": published, "source_window": window,
        "raw_score": int(raw_score), "freshness_score": freshness, "velocity_score": velocity,
        "impact_score": impact, "confidence_score": confidence, "signal_score": signal_score,
        "signal_type": stype, "signal_label": LABELS.get(stype, stype.replace("_", " ").title()),
        "rank_reason": " · ".join(reason_bits),
        "why_it_matters": why_it_matters(stype, item),
        "risk_label": risk, "freshness_label": freshness_label,
        "confidence_label": "高" if confidence >= 75 else "中" if confidence >= 60 else "低",
        "quality_flags": flags,
        "evidence": {"url": item.get("url"), "source_name": source, "title": item.get("title"), "quality_flags": flags, "score_breakdown": {"freshness": round(freshness, 1), "velocity": round(velocity, 1), "impact": round(impact, 1), "confidence": round(confidence, 1)}}
    }


def why_it_matters(stype, item):
    source = item.get("source_name", "source")
    mapping = {
        "ai_coding_agent": "Coding Agent 的工具链和成本结构仍在快速变化，值得跟踪真实开发者采用。",
        "browser_agent": "浏览器/网页代理是通用自动化入口，可能影响搜索、采集和办公工作流。",
        "model_infra": "模型基础设施变化会影响推理成本、部署门槛和应用上线速度。",
        "reasoning_model": "推理能力更新会改变 Agent、数学、代码与复杂任务的可行边界。",
        "agent_dataset": "Agent 数据集和轨迹数据决定下一阶段工具使用与评测能力。",
        "industry_signal": "行业/公司信号可帮助判断技术商业化速度和平台竞争方向。",
        "fresh_research": "新论文/评测通常预示未来数周到数月的开源实现和产品功能。",
    }
    return mapping.get(stype, f"来自 {source} 的新信号，适合作为后续观察和选题线索。")


def dt_sql(d):
    return q(d.strftime("%Y-%m-%d %H:%M:%S")) if isinstance(d, dt.datetime) else "NULL"


def upsert_metric(m):
    sql = f"""
    INSERT INTO item_metrics (item_id, source_name, published_at, first_seen_at, last_seen_at, source_window, raw_score, freshness_score, velocity_score, impact_score, confidence_score, signal_score)
    VALUES ({m['item_id']}, {q(m['source_name'])}, {dt_sql(m['published_at'])}, NOW(), NOW(), {q(m['source_window'])}, {m['raw_score']}, {m['freshness_score']:.4f}, {m['velocity_score']:.4f}, {m['impact_score']:.4f}, {m['confidence_score']:.4f}, {m['signal_score']:.4f})
    ON DUPLICATE KEY UPDATE source_name=VALUES(source_name), published_at=VALUES(published_at), last_seen_at=NOW(), source_window=VALUES(source_window), raw_score=VALUES(raw_score), freshness_score=VALUES(freshness_score), velocity_score=VALUES(velocity_score), impact_score=VALUES(impact_score), confidence_score=VALUES(confidence_score), signal_score=VALUES(signal_score)
    """
    run_mysql(sql)


def upsert_signal(m):
    evidence = json.dumps(m["evidence"], ensure_ascii=False)
    sql = f"""
    INSERT INTO signals (item_id, signal_type, signal_label, rank_reason, why_it_matters, risk_label, freshness_label, confidence_label, signal_score, evidence_json)
    VALUES ({m['item_id']}, {q(m['signal_type'])}, {q(m['signal_label'])}, {q(m['rank_reason'])}, {q(m['why_it_matters'])}, {q(m['risk_label'])}, {q(m['freshness_label'])}, {q(m['confidence_label'])}, {m['signal_score']:.4f}, CAST({q(evidence)} AS JSON))
    ON DUPLICATE KEY UPDATE signal_label=VALUES(signal_label), rank_reason=VALUES(rank_reason), why_it_matters=VALUES(why_it_matters), risk_label=VALUES(risk_label), freshness_label=VALUES(freshness_label), confidence_label=VALUES(confidence_label), signal_score=VALUES(signal_score), evidence_json=VALUES(evidence_json)
    """
    run_mysql(sql)


def generate_watchlist(top_metrics):
    count = 0
    eligible = [m for m in top_metrics if m["signal_score"] >= 58 and not any(f in (m.get("quality_flags") or []) for f in ("hf_noise", "low_value", "hf_zero_engagement", "github_alltime_context"))]
    for m in eligible[:30]:
        status = "write" if m["signal_score"] >= 82 else "try" if m["signal_score"] >= 72 else "watch"
        if "hype" in (m.get("risk_label") or "").lower():
            status = "hype-risk"
        next_check = (utcnow() + dt.timedelta(days=3 if status in ("write", "try") else 7)).strftime("%Y-%m-%d %H:%M:%S")
        reason = f"{m['signal_label']} · {m['rank_reason']}"
        run_mysql(f"""
        INSERT INTO watchlist (item_id, status, reason, next_check_at)
        VALUES ({m['item_id']}, {q(status)}, {q(reason)}, {q(next_check)})
        ON DUPLICATE KEY UPDATE status=VALUES(status), reason=VALUES(reason), next_check_at=VALUES(next_check_at)
        """)
        count += 1
    run_mysql("""
        UPDATE watchlist w
        JOIN signals sg ON sg.item_id=w.item_id
        SET w.status='cooling',
            w.reason=CONCAT('自动降权：信号分或质量不足 · ', COALESCE(sg.rank_reason,'')),
            w.updated_at=NOW()
        WHERE sg.signal_score < 58 AND w.status IN ('write','try','watch')
    """)
    return count


def generate_source_health():
    sql = """
    SELECT s.id, s.name, s.enabled,
           COUNT(CASE WHEN DATE(i.fetched_at)=CURDATE() THEN 1 END) today_count,
           COUNT(CASE WHEN i.fetched_at >= DATE_SUB(NOW(), INTERVAL 7 DAY) THEN 1 END) week_count,
           COALESCE(AVG(CASE WHEN DATE(i.fetched_at)=CURDATE() THEN TIMESTAMPDIFF(MINUTE, i.fetched_at, NOW())/60 END), -1) avg_age,
           COALESCE(MAX(DATE_FORMAT(i.fetched_at, '%Y-%m-%d %H:%i:%s')), '') last_seen
    FROM sources s LEFT JOIN items i ON i.source_id=s.id
    GROUP BY s.id, s.name, s.enabled
    """
    rows = run_mysql(sql).splitlines()
    count = 0
    for line in rows:
        r = line.split("\t")
        if len(r) < 7: continue
        sid, name, enabled, today_count, week_count, avg_age, last_seen = r
        today_n, week_n = int(today_count or 0), int(week_count or 0)
        if str(enabled) in ("0", "False", "false"):
            status = "stale"
        elif today_n > 0:
            status = "ok"
        elif week_n > 0:
            status = "partial"
        else:
            status = "stale"
        avg_sql = "NULL" if float(avg_age or -1) < 0 else f"{float(avg_age):.2f}"
        last_sql = q(last_seen) if last_seen else "NULL"
        run_mysql(f"""
        INSERT INTO source_health (source_id, run_date, status, collected_count, fresh_count, avg_age_hours, error_message, last_success_at)
        VALUES ({int(sid)}, CURDATE(), {q(status)}, {today_n}, {today_n}, {avg_sql}, NULL, {last_sql})
        ON DUPLICATE KEY UPDATE status=VALUES(status), collected_count=VALUES(collected_count), fresh_count=VALUES(fresh_count), avg_age_hours=VALUES(avg_age_hours), error_message=NULL, last_success_at=VALUES(last_success_at)
        """)
        count += 1
    return count


def generate_clusters(metrics):
    groups = {}
    for m in metrics:
        groups.setdefault(m["signal_type"], []).append(m)
    count = 0
    for stype, rows in groups.items():
        rows = sorted(rows, key=lambda x: x["signal_score"], reverse=True)[:8]
        if not rows: continue
        avg = sum(x["signal_score"] for x in rows) / len(rows)
        key = stype
        title = f"{LABELS.get(stype, stype)}：{len(rows)} 个相关信号"
        summary = f"今日/近期数据中，{LABELS.get(stype, stype)} 方向出现 {len(rows)} 个可验证信号，平均信号分 {avg:.1f}。"
        angle = f"围绕 {LABELS.get(stype, stype)} 写一篇解释其为何在本周加速的文章。"
        ids = json.dumps([x["item_id"] for x in rows], ensure_ascii=False)
        run_mysql(f"""
        INSERT INTO signal_clusters (cluster_key, title, summary, signal_type, score, evidence_item_ids, article_angle, created_date)
        VALUES ({q(key)}, {q(title)}, {q(summary)}, {q(stype)}, {avg:.4f}, CAST({q(ids)} AS JSON), {q(angle)}, CURDATE())
        ON DUPLICATE KEY UPDATE title=VALUES(title), summary=VALUES(summary), signal_type=VALUES(signal_type), score=VALUES(score), evidence_item_ids=VALUES(evidence_item_ids), article_angle=VALUES(article_angle)
        """)
        count += 1
    return count



def write_api_caches():
    """Write lightweight public JSON caches for fallback-only API serving."""
    cache_dir = Path('/var/www/blog/cache')
    cache_dir.mkdir(parents=True, exist_ok=True)
    endpoints = {
        'radar.json': '/radar',
        'signals.json': '/signals?limit=100',
        'watchlist.json': '/watchlist?limit=100',
        'source_health.json': '/source-health',
        'clusters.json': '/clusters?limit=50',
    }
    written = []
    for name, path in endpoints.items():
        try:
            with urllib.request.urlopen('http://127.0.0.1:8091' + path, timeout=20) as r:
                data = json.loads(r.read().decode('utf-8'))
            if isinstance(data, dict):
                data['cache_generated_at'] = dt.datetime.now(dt.UTC).isoformat()
                (cache_dir / name).write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
                written.append(str(cache_dir / name))
        except Exception as e:
            print('cache write skipped for %s: %s' % (name, e), file=sys.stderr)
    return written

def main(argv):
    dry = "--dry-run" in argv
    items = select_recent_items(days=30, limit=2000)
    metrics = [score_item(it) for it in items]
    metrics.sort(key=lambda x: x["signal_score"], reverse=True)
    if dry:
        print(json.dumps({"items_seen": len(items), "top": metrics[:5]}, ensure_ascii=False, default=str))
        return 0
    for m in metrics:
        upsert_metric(m)
        upsert_signal(m)
    watch_n = generate_watchlist(metrics)
    health_n = generate_source_health()
    cluster_n = generate_clusters(metrics)
    cache_files = write_api_caches()
    print(json.dumps({"items_seen": len(items), "signals_upserted": len(metrics), "watchlist_upserted": watch_n, "source_health_upserted": health_n, "clusters_upserted": cluster_n, "cache_files": cache_files}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

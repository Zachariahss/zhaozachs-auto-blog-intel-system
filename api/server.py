#!/usr/bin/env python3
"""Small stdlib API for zhaozachs.com tech intelligence dashboard.
Runs on 127.0.0.1 and reads MySQL via mysql CLI. No credentials are hardcoded.
"""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
import subprocess, json, datetime, os, sys
from pathlib import Path

DB = os.environ.get("BLOG_INTEL_DB", "blog_intel")
USER = os.environ.get("BLOG_INTEL_USER", "blog_intel")
PASSWORD = os.environ.get("BLOG_INTEL_PASSWORD", "")
DEFAULTS_FILE = os.environ.get("BLOG_INTEL_MYSQL_DEFAULTS", str(Path.home() / ".my.cnf"))
POSTS_PATH = os.environ.get("BLOG_POSTS_PATH", "/var/www/blog/posts.json")
CACHE_DIR = Path(os.environ.get("BLOG_INTEL_CACHE_DIR", "/var/www/blog/cache"))
ALLOWED_CORS = os.environ.get("BLOG_INTEL_CORS_ORIGIN", "https://zhaozachs.com")


def mysql_cmd():
    cmd = ["mysql"]
    if DEFAULTS_FILE and os.path.exists(DEFAULTS_FILE):
        cmd.append(f"--defaults-extra-file={DEFAULTS_FILE}")
    else:
        cmd.extend(["-u", USER])
        if PASSWORD:
            cmd.append(f"-p{PASSWORD}")
    cmd.extend([DB, "--batch", "--raw", "--skip-column-names"])
    return cmd



def load_cache(name):
    """Return the last enrichment cache for public fallback. Never exposes internals."""
    path = CACHE_DIR / name
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            data = dict(data)
            data["cache_fallback"] = True
            return data
    except Exception:
        pass
    return {"generated_at": datetime.datetime.now().isoformat(), "cache_fallback": True, "error": "temporary_unavailable"}

def db_or_cache(fn, cache_name):
    try:
        return fn()
    except Exception:
        print("serving cache fallback for %s" % cache_name, file=sys.stderr)
        return load_cache(cache_name)

def sql_str(v, max_len=128):
    return str(v or "")[:max_len].replace("\\", "\\\\").replace("'", "''").replace("\x00", "")


def bounded_int(v, default, low, high):
    try:
        n = int(v)
    except Exception:
        n = default
    return max(low, min(high, n))


def mysql_rows(sql):
    r = subprocess.run(mysql_cmd() + ["-e", sql], text=True, capture_output=True, timeout=10)
    if r.returncode != 0:
        # Log internally only. Public API returns a generic error.
        print("mysql query failed", file=sys.stderr)
        raise RuntimeError("database_query_failed")
    return [line.split("\t") for line in r.stdout.splitlines()]


def as_int(v, default=0):
    try: return int(v or default)
    except Exception: return default


def parse_raw_meta(text):
    if not text:
        return {}
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def ranking_reason(source_name, category, meta, score):
    velocity = meta.get("star_velocity_per_day")
    if source_name in ("github_24h", "github_7d", "github_30d"):
        label = {"github_24h": "24h new repo", "github_7d": "7d new repo", "github_30d": "30d new repo"}.get(source_name, "fresh GitHub repo")
        bits = [label]
        if velocity is not None:
            bits.append("stars/day %s" % velocity)
        if meta.get("stars") is not None:
            bits.append("stars %s" % meta.get("stars"))
        return " · ".join(bits)
    if source_name.startswith("huggingface"):
        return "recent HuggingFace activity · score %s" % as_int(score)
    if category == "social":
        return "community signal · score %s" % as_int(score)
    if category == "company":
        return "official/company update · score %s" % as_int(score)
    if category == "paper":
        return "research/paper signal · score %s" % as_int(score)
    return "recently collected source item · score %s" % as_int(score)


def public_item_meta(meta):
    allow = ("created_at", "updated_at", "pushed_at", "stars", "forks", "watchers", "language", "license", "window", "window_days", "star_velocity_per_day", "matched_tag", "likes", "downloads", "last_modified", "createdAt")
    return {k: meta.get(k) for k in allow if k in meta}


def load_posts_count():
    try:
        with open(POSTS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return len(data) if isinstance(data, list) else 0
    except Exception:
        return 0


def sources():
    rows = mysql_rows("""
        SELECT s.id, s.name, s.category, s.display_name, COALESCE(s.display_name_cn,''), s.icon, s.priority,
               (SELECT COUNT(*) FROM items WHERE source_id=s.id AND DATE(fetched_at)=CURDATE()) AS today_count,
               (SELECT COUNT(*) FROM items WHERE source_id=s.id) AS total_count
        FROM sources s ORDER BY s.priority
    """)
    return {"generated_at": datetime.datetime.now().isoformat(), "sources": [
        {"id": as_int(r[0]), "name": r[1], "category": r[2], "display_name": r[3], "display_name_cn": r[4],
         "icon": r[5], "priority": as_int(r[6]), "today_count": as_int(r[7]), "total_count": as_int(r[8])}
        for r in rows if len(r) >= 9
    ]}


def items(category=None, source=None, limit=30, days=30):
    limit = bounded_int(limit, 30, 1, 100)
    days = bounded_int(days, 30, 1, 365)
    where = [f"i.fetched_at >= DATE_SUB(NOW(), INTERVAL {days} DAY)"]
    if category:
        where.append("s.category = '%s'" % sql_str(category, 32))
    if source:
        where.append("s.name = '%s'" % sql_str(source, 80))
    sql = """
        SELECT i.id, i.title, COALESCE(i.summary,''), COALESCE(i.url,''), COALESCE(i.author,''), i.score,
               DATE_FORMAT(i.fetched_at, '%%Y-%%m-%%d %%H:%%i:%%s'), s.name, s.display_name, s.category, s.icon,
               COALESCE(CAST(i.raw_data AS CHAR), '')
        FROM items i JOIN sources s ON i.source_id=s.id
        WHERE %s
        ORDER BY (DATE(i.fetched_at)=CURDATE()) DESC, i.score DESC, i.fetched_at DESC
        LIMIT %d
    """ % (" AND ".join(where), limit)
    rows = mysql_rows(sql)
    out = []
    for r in rows:
        if len(r) < 12:
            continue
        meta = parse_raw_meta(r[11])
        out.append({"id": as_int(r[0]), "title": r[1], "summary": r[2], "url": r[3], "author": r[4], "score": as_int(r[5]),
         "fetched_at": r[6], "source_name": r[7], "source": r[8], "category": r[9], "icon": r[10],
         "meta": public_item_meta(meta), "why_ranked": ranking_reason(r[7], r[9], meta, r[5])})
    return {"generated_at": datetime.datetime.now().isoformat(), "items": out}


def summary():
    total_sources = as_int(mysql_rows("SELECT COUNT(*) FROM sources")[0][0])
    total_items = as_int(mysql_rows("SELECT COUNT(*) FROM items")[0][0])
    today_items = as_int(mysql_rows("SELECT COUNT(*) FROM items WHERE DATE(fetched_at)=CURDATE()")[0][0])
    total_score = as_int(mysql_rows("SELECT COALESCE(SUM(score),0) FROM items")[0][0])
    by_cat_rows = mysql_rows("""
        SELECT s.category, COUNT(i.id), COALESCE(SUM(i.score),0)
        FROM sources s LEFT JOIN items i ON i.source_id=s.id
        GROUP BY s.category ORDER BY s.category
    """)
    return {"generated_at": datetime.datetime.now().isoformat(), "total_sources": total_sources, "total_items": total_items,
            "today_items": today_items, "total_score": total_score, "total_posts": load_posts_count(),
            "categories": {r[0]: {"items": as_int(r[1]), "score": as_int(r[2])} for r in by_cat_rows if len(r) >= 3}}


def source_freshness(limit=12):
    rows = mysql_rows("""
        SELECT s.name, s.category, s.display_name, COALESCE(s.display_name_cn,''),
               COUNT(i.id) AS recent_items,
               COALESCE(MAX(DATE_FORMAT(i.fetched_at, '%%Y-%%m-%%d %%H:%%i:%%s')), '') AS latest_fetched_at
        FROM sources s LEFT JOIN items i ON i.source_id=s.id AND i.fetched_at >= DATE_SUB(NOW(), INTERVAL 7 DAY)
        GROUP BY s.id, s.name, s.category, s.display_name, s.display_name_cn
        ORDER BY recent_items DESC, latest_fetched_at DESC, s.priority ASC
        LIMIT %d
    """ % bounded_int(limit, 12, 1, 50))
    return [{"name": r[0], "category": r[1], "display_name": r[2], "display_name_cn": r[3],
             "recent_items": as_int(r[4]), "latest_fetched_at": r[5]} for r in rows if len(r) >= 6]


def stats(days=30):
    days = bounded_int(days, 30, 1, 365)
    trend_rows = mysql_rows("""
        SELECT DATE(i.fetched_at), s.category, COUNT(*), COALESCE(SUM(i.score),0)
        FROM items i JOIN sources s ON i.source_id=s.id
        WHERE i.fetched_at >= DATE_SUB(NOW(), INTERVAL %d DAY)
        GROUP BY DATE(i.fetched_at), s.category ORDER BY DATE(i.fetched_at)
    """ % days)
    gh24 = items(source="github_24h", limit=10, days=1)["items"]
    gh7 = items(source="github_7d", limit=10, days=7)["items"]
    gh30 = items(source="github_30d", limit=10, days=30)["items"]
    hf_recent = items(source="huggingface_models", limit=10, days=7)["items"]
    latest = items(limit=20, days=1)["items"]
    top_recent = sorted((gh24[:4] + gh7[:4] + gh30[:4] + hf_recent[:6] + latest[:6]), key=lambda x: (x.get("fetched_at", ""), x.get("score", 0)), reverse=True)[:12]
    return {"generated_at": datetime.datetime.now().isoformat(), "summary": summary(),
            "weekly_trend": [{"date": r[0], "category": r[1], "items": as_int(r[2]), "score": as_int(r[3])} for r in trend_rows if len(r) >= 4],
            "top_github_24h": gh24,
            "top_github_7d": gh7,
            "top_github_30d": gh30,
            "top_github": (gh24[:6] + gh7[:6] + gh30[:6]),
            "top_hf": hf_recent,
            "top_hf_recent": hf_recent,
            "top_recent": top_recent,
            "source_freshness": source_freshness(12),
            "top_papers": items(source="huggingface_papers", limit=10, days=7)["items"],
            "latest": latest}


def signals(limit=50, signal_type=None, source=None, days=30):
    limit = bounded_int(limit, 50, 1, 100)
    days = bounded_int(days, 30, 1, 365)
    where = [f"i.fetched_at >= DATE_SUB(NOW(), INTERVAL {days} DAY)"]
    if signal_type:
        where.append("sg.signal_type = '%s'" % sql_str(signal_type, 80))
    if source:
        where.append("s.name = '%s'" % sql_str(source, 100))
    sql = """
        SELECT sg.id, sg.item_id, i.title, COALESCE(i.url,''), COALESCE(i.summary,''), COALESCE(i.author,''),
               s.name, s.display_name, s.category, COALESCE(i.score,0), DATE_FORMAT(i.fetched_at, '%%Y-%%m-%%d %%H:%%i:%%s'),
               sg.signal_type, sg.signal_label, COALESCE(sg.rank_reason,''), COALESCE(sg.why_it_matters,''),
               COALESCE(sg.risk_label,''), COALESCE(sg.freshness_label,''), COALESCE(sg.confidence_label,''),
               sg.signal_score, COALESCE(im.freshness_score,0), COALESCE(im.velocity_score,0), COALESCE(im.impact_score,0), COALESCE(im.confidence_score,0), COALESCE(im.source_window,''), COALESCE(CAST(sg.evidence_json AS CHAR),'{}')
        FROM signals sg
        JOIN items i ON i.id=sg.item_id
        JOIN sources s ON s.id=i.source_id
        LEFT JOIN item_metrics im ON im.item_id=i.id
        WHERE %s
        ORDER BY sg.signal_score DESC, i.fetched_at DESC
        LIMIT %d
    """ % (" AND ".join(where), limit)
    rows = mysql_rows(sql)
    out = []
    for r in rows:
        if len(r) < 25: continue
        out.append({
            "id": as_int(r[0]), "item_id": as_int(r[1]), "title": r[2], "url": r[3], "summary": r[4], "author": r[5],
            "source_name": r[6], "source": r[7], "category": r[8], "score": as_int(r[9]), "fetched_at": r[10],
            "signal_type": r[11], "signal_label": r[12], "rank_reason": r[13], "why_it_matters": r[14], "risk_label": r[15],
            "freshness_label": r[16], "confidence_label": r[17], "signal_score": float(r[18] or 0), "source_window": r[23],
            "score_breakdown": {"freshness": float(r[19] or 0), "velocity": float(r[20] or 0), "impact": float(r[21] or 0), "confidence": float(r[22] or 0)},
            "readable_url": "/data.html?view=item&id=%s" % as_int(r[1]),
            "source_items_url": "/data.html?view=items&source=%s&limit=20" % r[6],
        })
    return {"generated_at": datetime.datetime.now().isoformat(), "signals": out}


def watchlist(limit=30, status=None):
    limit = bounded_int(limit, 30, 1, 100)
    where = []
    if status:
        where.append("w.status = '%s'" % sql_str(status, 20))
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    sql = """
        SELECT w.id, w.item_id, w.status, COALESCE(w.reason,''), COALESCE(DATE_FORMAT(w.next_check_at, '%%Y-%%m-%%d %%H:%%i:%%s'),''), DATE_FORMAT(w.added_at, '%%Y-%%m-%%d %%H:%%i:%%s'),
               i.title, COALESCE(i.url,''), COALESCE(i.summary,''), s.name, s.display_name, s.category, COALESCE(sg.signal_score,0), COALESCE(sg.signal_label,''), COALESCE(sg.rank_reason,'')
        FROM watchlist w JOIN items i ON i.id=w.item_id JOIN sources s ON s.id=i.source_id
        LEFT JOIN signals sg ON sg.item_id=i.id
        %s
        ORDER BY FIELD(w.status,'write','try','watch','hype-risk','cooling','archive'), sg.signal_score DESC, w.updated_at DESC
        LIMIT %d
    """ % (where_sql, limit)
    rows = mysql_rows(sql)
    return {"generated_at": datetime.datetime.now().isoformat(), "watchlist": [
        {"id": as_int(r[0]), "item_id": as_int(r[1]), "status": r[2], "reason": r[3], "next_check_at": r[4], "added_at": r[5], "title": r[6], "url": r[7], "summary": r[8], "source_name": r[9], "source": r[10], "category": r[11], "signal_score": float(r[12] or 0), "signal_label": r[13], "rank_reason": r[14], "readable_url": "/data.html?view=item&id=%s" % as_int(r[1])}
        for r in rows if len(r) >= 15
    ]}


def source_health():
    sql = """
        SELECT sh.source_id, s.name, s.display_name, s.category, sh.run_date, sh.status, sh.collected_count, sh.fresh_count, COALESCE(sh.avg_age_hours,''), COALESCE(DATE_FORMAT(sh.last_success_at, '%Y-%m-%d %H:%i:%s'),''), s.priority
        FROM source_health sh JOIN sources s ON s.id=sh.source_id
        WHERE sh.run_date = (SELECT MAX(run_date) FROM source_health)
        ORDER BY FIELD(sh.status,'failed','stale','partial','ok'), sh.collected_count DESC, s.priority ASC
    """
    rows = mysql_rows(sql)
    out = [{"source_id": as_int(r[0]), "source_name": r[1], "source": r[2], "category": r[3], "run_date": r[4], "status": r[5], "collected_count": as_int(r[6]), "fresh_count": as_int(r[7]), "avg_age_hours": (None if r[8] == '' else float(r[8])), "last_success_at": r[9], "priority": as_int(r[10]), "readable_url": "/data.html?view=items&source=%s&limit=50" % r[1]} for r in rows if len(r) >= 11]
    counts = {}
    for x in out: counts[x["status"]] = counts.get(x["status"], 0) + 1
    return {"generated_at": datetime.datetime.now().isoformat(), "summary": counts, "sources": out}


def clusters(limit=20):
    limit = bounded_int(limit, 20, 1, 100)
    rows = mysql_rows("""
        SELECT id, cluster_key, title, COALESCE(summary,''), COALESCE(signal_type,''), score, COALESCE(CAST(evidence_item_ids AS CHAR),'[]'), COALESCE(article_angle,''), created_date
        FROM signal_clusters
        WHERE created_date >= DATE_SUB(CURDATE(), INTERVAL 7 DAY)
        ORDER BY created_date DESC, score DESC
        LIMIT %d
    """ % limit)
    out=[]
    for r in rows:
        if len(r) < 9: continue
        try: ids=json.loads(r[6])
        except Exception: ids=[]
        out.append({"id": as_int(r[0]), "cluster_key": r[1], "title": r[2], "summary": r[3], "signal_type": r[4], "score": float(r[5] or 0), "evidence_item_ids": ids, "article_angle": r[7], "created_date": r[8], "readable_url": "/data.html?view=signals&type=%s" % r[4]})
    return {"generated_at": datetime.datetime.now().isoformat(), "clusters": out}


def radar():
    sigs = signals(limit=60, days=30)["signals"]
    def pick(window):
        if window == "24h":
            return [x for x in sigs if x.get("source_name") == "github_24h" or "24h" in (x.get("freshness_label") or "")][:8]
        if window == "7d":
            return [x for x in sigs if x.get("source_name") in ("github_7d","huggingface_models","huggingface_datasets") or "7d" in (x.get("freshness_label") or "")][:8]
        return sigs[:8]
    cl = clusters(limit=8).get("clusters", [])
    wl = watchlist(limit=8).get("watchlist", [])
    if sigs:
        top = sigs[0]
        judgement = "今日雷达最强信号：%s（%s，%.1f 分）。" % (top.get("signal_label"), top.get("title"), top.get("signal_score", 0))
    else:
        judgement = "今日暂无可用信号；请检查采集与 enrichment 任务。"
    return {"generated_at": datetime.datetime.now().isoformat(), "today_judgement": judgement, "windows": {"24h": pick("24h"), "7d": pick("7d"), "30d": pick("30d")}, "themes": cl, "watchlist": wl}


def item_detail(item_id=None):
    iid = bounded_int(item_id, 0, 1, 10**12)
    rows = mysql_rows("""
        SELECT i.id, i.title, COALESCE(i.url,''), COALESCE(i.summary,''), COALESCE(i.author,''), i.score, DATE_FORMAT(i.fetched_at, '%%Y-%%m-%%d %%H:%%i:%%s'), s.name, s.display_name, s.category,
               COALESCE(sg.signal_type,''), COALESCE(sg.signal_label,''), COALESCE(sg.rank_reason,''), COALESCE(sg.why_it_matters,''), COALESCE(sg.risk_label,''), COALESCE(sg.freshness_label,''), COALESCE(sg.signal_score,0),
               COALESCE(im.freshness_score,0), COALESCE(im.velocity_score,0), COALESCE(im.impact_score,0), COALESCE(im.confidence_score,0), COALESCE(CAST(i.raw_data AS CHAR),'{}')
        FROM items i JOIN sources s ON s.id=i.source_id
        LEFT JOIN signals sg ON sg.item_id=i.id
        LEFT JOIN item_metrics im ON im.item_id=i.id
        WHERE i.id=%d
        LIMIT 1
    """ % iid)
    if not rows:
        return {"error": "not_found"}
    r=rows[0]
    meta=parse_raw_meta(r[21]) if len(r) > 21 else {}
    return {"generated_at": datetime.datetime.now().isoformat(), "item": {"id": as_int(r[0]), "title": r[1], "url": r[2], "summary": r[3], "author": r[4], "score": as_int(r[5]), "fetched_at": r[6], "source_name": r[7], "source": r[8], "category": r[9], "signal_type": r[10], "signal_label": r[11], "rank_reason": r[12], "why_it_matters": r[13], "risk_label": r[14], "freshness_label": r[15], "signal_score": float(r[16] or 0), "score_breakdown": {"freshness": float(r[17] or 0), "velocity": float(r[18] or 0), "impact": float(r[19] or 0), "confidence": float(r[20] or 0)}, "meta": public_item_meta(meta)}}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args): return

    def send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", ALLOWED_CORS)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        try:
            parsed = urlparse(self.path); path = parsed.path.rstrip("/"); q = parse_qs(parsed.query)
            if path.startswith("/api/intel"):
                path = path[len("/api/intel")] or "/"
            if path in ("", "/", "/health"):
                self.send_json({"ok": True, "service": "blog-intel-api", "time": datetime.datetime.now().isoformat()})
            elif path == "/summary": self.send_json(summary())
            elif path == "/sources": self.send_json(sources())
            elif path == "/items": self.send_json(items(category=q.get("category", [None])[0], source=q.get("source", [None])[0], limit=q.get("limit", [30])[0], days=q.get("days", [30])[0]))
            elif path == "/stats": self.send_json(stats(days=q.get("days", [30])[0]))
            elif path == "/signals": self.send_json(db_or_cache(lambda: signals(limit=q.get("limit", [50])[0], signal_type=q.get("type", [None])[0], source=q.get("source", [None])[0], days=q.get("days", [30])[0]), "signals.json"))
            elif path == "/radar": self.send_json(db_or_cache(radar, "radar.json"))
            elif path == "/watchlist": self.send_json(db_or_cache(lambda: watchlist(limit=q.get("limit", [30])[0], status=q.get("status", [None])[0]), "watchlist.json"))
            elif path == "/source-health": self.send_json(db_or_cache(source_health, "source_health.json"))
            elif path == "/clusters": self.send_json(clusters(limit=q.get("limit", [20])[0]))
            elif path == "/item":
                obj = item_detail(item_id=q.get("id", [0])[0])
                self.send_json(obj, 404 if obj.get("error") else 200)
            else: self.send_json({"error": "not_found"}, 404)
        except Exception:
            self.send_json({"error": "internal_error"}, 500)


if __name__ == "__main__":
    host = os.environ.get("BLOG_INTEL_HOST", "127.0.0.1")
    port = int(os.environ.get("BLOG_INTEL_PORT", "8091"))
    print(f"blog-intel-api listening on {host}:{port}", flush=True)
    ThreadingHTTPServer((host, port), Handler).serve_forever()


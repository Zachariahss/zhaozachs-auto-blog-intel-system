#!/usr/bin/env python3
"""Blog Intel Pipeline — secure MySQL CLI wrapper.
Credentials are loaded from environment or ~/.my.cnf, not hardcoded in this web-root script.
"""
import json, sys, os, hashlib, subprocess
from datetime import datetime, date
from pathlib import Path

DB = os.environ.get("BLOG_INTEL_DB", "blog_intel")
USER = os.environ.get("BLOG_INTEL_USER", "blog_intel")
DEFAULTS_FILE = os.environ.get("BLOG_INTEL_MYSQL_DEFAULTS", str(Path.home() / ".my.cnf"))
PASS = os.environ.get("BLOG_INTEL_PASSWORD", "")

def q(v):
    return str(v or "").replace("\\", "\\\\").replace("'", "''").replace("\x00", "")

def mysql_cmd(skip_column_names=False):
    cmd = ["mysql"]
    if DEFAULTS_FILE and os.path.exists(DEFAULTS_FILE):
        cmd.append(f"--defaults-extra-file={DEFAULTS_FILE}")
    else:
        cmd.extend(["-u", USER])
        if PASS:
            cmd.append(f"-p{PASS}")
    cmd.extend([DB, "--batch", "--raw"])
    if skip_column_names:
        cmd.append("--skip-column-names")
    return cmd

def run_mysql(sql):
    cmd = mysql_cmd() + ["-e", sql]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        # Do not print command or credentials. MySQL stderr is enough for operator logs.
        print("MySQL Error: %s" % result.stderr.strip(), file=sys.stderr)
        return None
    return result.stdout

def batch_import(json_path):
    with open(json_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    count = 0
    for item in data.get('items', []):
        source_name = q(item.get('source_name', ''))
        title = q((item.get('title') or '')[:500])
        url = q((item.get('url') or '')[:1000])
        summary = q((item.get('summary') or '')[:2000])
        author = q((item.get('author') or '')[:255])
        try:
            score = int(item.get('score', 0) or 0)
        except Exception:
            score = 0
        tags_json = q(json.dumps(item.get('tags', []), ensure_ascii=False))
        raw_json = q(json.dumps(item.get('raw', {}), ensure_ascii=False))
        ext_id = q(item.get('external_id') or '')
        if not ext_id:
            ext_id = hashlib.md5((url or title).encode()).hexdigest()[:16]

        sql = 'INSERT INTO items (source_id, external_id, title, url, summary, author, score, tags, raw_data) '
        sql += "SELECT id, '%s', '%s', '%s', '%s', '%s', %d, '%s', '%s' " % (ext_id, title, url, summary, author, score, tags_json, raw_json)
        sql += "FROM sources WHERE name='%s' " % source_name
        sql += "AND NOT EXISTS (SELECT 1 FROM items WHERE source_id=(SELECT id FROM sources WHERE name='%s') AND external_id='%s')" % (source_name, ext_id)
        run_mysql(sql)
        count += 1
    print("Imported %d items" % count)
    return count

def update_daily_stats():
    today = date.today().isoformat()
    rows_out = run_mysql("SELECT s.category, COUNT(*) as cnt, COALESCE(SUM(i.score),0) as total_score "
        "FROM items i JOIN sources s ON i.source_id = s.id "
        "WHERE DATE(i.fetched_at) = '%s' GROUP BY s.category" % q(today))
    if not rows_out:
        return
    for line in rows_out.strip().split('\n')[1:]:
        parts = line.split('\t')
        if len(parts) < 3:
            continue
        cat, cnt, score = q(parts[0]), parts[1], parts[2]
        top = run_mysql("SELECT i.title, i.score FROM items i JOIN sources s ON i.source_id = s.id "
            "WHERE s.category='%s' AND DATE(i.fetched_at)='%s' ORDER BY i.score DESC LIMIT 5" % (cat, q(today)))
        top_items = []
        if top:
            for tl in top.strip().split('\n')[1:]:
                tp = tl.split('\t')
                if len(tp) >= 2:
                    try:
                        top_items.append({"title": tp[0], "score": int(tp[1])})
                    except Exception:
                        pass
        top_json = q(json.dumps(top_items, ensure_ascii=False))
        run_mysql("INSERT INTO daily_stats (stat_date, source_category, total_items, total_score, top_items) "
            "VALUES ('%s', '%s', %s, %s, '%s') ON DUPLICATE KEY UPDATE total_items=%s, total_score=%s, top_items='%s'" % (
                q(today), cat, cnt, score, top_json, cnt, score, top_json))

def generate_stats_json():
    today = date.today().isoformat()
    stats = {"generated_at": datetime.now().isoformat(), "today": {}, "weekly_trend": [], "top_github": [], "top_hf": [], "top_papers": []}
    rows_out = run_mysql("SELECT s.category, COUNT(*) as cnt FROM items i JOIN sources s ON i.source_id = s.id WHERE DATE(i.fetched_at) = '%s' GROUP BY s.category" % q(today))
    if rows_out:
        for line in rows_out.strip().split('\n')[1:]:
            parts = line.split('\t')
            if len(parts) >= 2: stats["today"][parts[0]] = int(parts[1])
    rows_out = run_mysql("SELECT stat_date, source_category, total_items, total_score FROM daily_stats WHERE stat_date >= DATE_SUB('%s', INTERVAL 30 DAY) ORDER BY stat_date ASC" % q(today))
    if rows_out:
        for line in rows_out.strip().split('\n')[1:]:
            parts = line.split('\t')
            if len(parts) >= 4:
                stats["weekly_trend"].append({"date": parts[0], "category": parts[1], "items": int(parts[2]), "score": int(parts[3])})
    for source_name, key in [('github_trending','top_github'),('huggingface_models','top_hf'),('huggingface_papers','top_papers')]:
        rows_out = run_mysql("SELECT i.title, i.score, COALESCE(i.url,'') FROM items i JOIN sources s ON i.source_id = s.id WHERE s.name='%s' AND DATE(i.fetched_at)='%s' ORDER BY i.score DESC LIMIT 10" % (q(source_name), q(today)))
        if rows_out:
            for line in rows_out.strip().split('\n')[1:]:
                parts = line.split('\t')
                if len(parts) >= 2:
                    entry = {"title": parts[0], "score": int(parts[1])}
                    if len(parts) > 2 and parts[2]: entry["url"] = parts[2]
                    stats[key].append(entry)
    return stats

def generate_sources_json():
    today = date.today().isoformat()
    rows_out = run_mysql("SELECT s.id, s.name, s.category, s.display_name, COALESCE(s.display_name_cn,''), s.icon, s.priority, (SELECT COUNT(*) FROM items WHERE source_id=s.id AND DATE(fetched_at)='%s') as today_count, (SELECT COUNT(*) FROM items WHERE source_id=s.id) as total_count FROM sources s ORDER BY s.priority" % q(today))
    sources = []
    if rows_out:
        for line in rows_out.strip().split('\n')[1:]:
            parts = line.split('\t')
            if len(parts) >= 9:
                sources.append({"id": int(parts[0]), "name": parts[1], "category": parts[2], "display_name": parts[3], "display_name_cn": parts[4], "icon": parts[5], "priority": int(parts[6]), "today_count": int(parts[7] or 0), "total_count": int(parts[8] or 0)})
    return {"sources": sources, "generated_at": datetime.now().isoformat()}

def get_category_items(category, days=7, limit=20):
    today = date.today().isoformat()
    rows_out = run_mysql("SELECT i.title, i.summary, i.url, i.score, i.author, i.fetched_at, s.display_name, s.icon FROM items i JOIN sources s ON i.source_id=s.id WHERE s.category='%s' AND i.fetched_at >= DATE_SUB('%s', INTERVAL %d DAY) ORDER BY i.score DESC, i.fetched_at DESC LIMIT %d" % (q(category), q(today), int(days), int(limit)))
    items = []
    if rows_out:
        for line in rows_out.strip().split('\n')[1:]:
            parts = line.split('\t')
            if len(parts) >= 8:
                items.append({"title": parts[0], "summary": parts[1], "url": parts[2], "score": int(parts[3] or 0), "author": parts[4], "fetched_at": parts[5], "source": parts[6], "icon": parts[7]})
    return items

if __name__ == '__main__':
    action = sys.argv[1] if len(sys.argv) > 1 else 'help'
    if action == 'batch_import' and len(sys.argv) > 2:
        batch_import(sys.argv[2])
    elif action == 'update_stats':
        update_daily_stats(); print("Stats updated OK")
    elif action == 'generate_stats':
        print(json.dumps(generate_stats_json(), ensure_ascii=False, indent=2))
    elif action == 'generate_sources':
        print(json.dumps(generate_sources_json(), ensure_ascii=False, indent=2))
    elif action == 'test':
        out = run_mysql("SELECT COUNT(*) as n FROM sources")
        print("Pipeline ready", datetime.now().isoformat())
        print("sources_count", (out.strip().split('\n')[-1] if out else 'ERR'))
    else:
        print("Actions: batch_import, update_stats, generate_stats, generate_sources, test")

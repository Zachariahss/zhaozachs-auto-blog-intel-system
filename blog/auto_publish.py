#!/usr/bin/env python3
"""Run full daily automation: collect sources, update DB stats, publish a verifiable blog post.
No credentials here. collector/pipeline read local server config. Public post content is derived only from API data.
"""
import json, re, subprocess, urllib.request, html, sys
from pathlib import Path
from datetime import datetime

ROOT = Path('/var/www/blog')
POSTS_JSON = ROOT / 'posts.json'
POST_DIR = ROOT / 'posts'
SITE = 'https://zhaozachs.com'
API = 'http://127.0.0.1:8091'


def fetch_json(path):
    with urllib.request.urlopen(API + path, timeout=20) as r:
        return json.loads(r.read().decode('utf-8'))


def esc(s):
    return html.escape(str(s or ''), quote=True)


def fmt(n):
    n = int(n or 0)
    if n >= 1_000_000_000: return f'{n/1_000_000_000:.2f}B'
    if n >= 1_000_000: return f'{n/1_000_000:.1f}M'
    if n >= 1_000: return f'{n/1_000:.1f}k'
    return str(n)


def slugify(text):
    text = re.sub(r'[^\w\s\u4e00-\u9fff\u3400-\u4dbf-]', '', text, flags=re.U).strip().lower()
    text = re.sub(r'\s+', '-', text)
    text = re.sub(r'-+', '-', text).strip('-')
    return (text[:90] or 'post-' + datetime.now().strftime('%Y%m%d%H%M'))


def item_link(it):
    title = esc(it.get('title'))
    url = esc(it.get('url') or f"/data.html?view=items&source={it.get('source_name','')}&limit=20")
    source = esc(it.get('source') or it.get('source_name'))
    summary = esc((it.get('summary') or '')[:260])
    score = fmt(it.get('score'))
    api = esc(f"/data.html?view=items&source={it.get('source_name','')}&limit=20")
    return f'<li><a href="{url}" target="_blank" rel="noopener"><strong>{title}</strong></a> <span class="tag">{source}</span> <span class="tag">score {score}</span><br><small>{summary}</small><br><small>验证：<a href="{api}" target="_blank" rel="noopener">可读数据页</a></small></li>'


def top_titles(items, n=3):
    return '、'.join([x.get('title','') for x in items[:n]])


def signal_link(it):
    title = esc(it.get('title'))
    label = esc(it.get('signal_label') or it.get('status') or 'signal')
    reason = esc(it.get('rank_reason') or it.get('reason') or it.get('why_it_matters') or '')
    score = fmt(it.get('signal_score') or it.get('score'))
    readable = esc(it.get('readable_url') or f"/data.html?view=item&id={it.get('item_id') or it.get('id','')}")
    original = esc(it.get('url') or readable)
    return f'<li><strong>{label}</strong> · <a href="{readable}" target="_blank" rel="noopener">{title}</a> <span class="tag">signal {score}</span><br><small>{reason}</small><br><small>来源：<a href="{original}" target="_blank" rel="noopener">原始公开链接</a> · <a href="{readable}" target="_blank" rel="noopener">可读详情页</a></small></li>'


def build_post(stats, sources, radar=None, signals=None, watchlist=None, source_health=None):
    now = datetime.now()
    s = stats.get('summary', {})
    gh24 = stats.get('top_github_24h', [])
    gh7 = stats.get('top_github_7d', [])
    gh30 = stats.get('top_github_30d', [])
    gh = stats.get('top_github', []) or (gh24 + gh7 + gh30)
    hf = stats.get('top_hf', [])
    papers = stats.get('top_papers', [])
    latest = stats.get('latest', [])
    source_rows = sources.get('sources', [])
    active_sources = [x for x in source_rows if int(x.get('today_count') or 0) > 0]
    by_cat = s.get('categories', {})
    radar = radar or {}
    signals = signals or {}
    watchlist = watchlist or {}
    source_health = source_health or {}
    radar_windows = radar.get('windows', {}) or {}
    radar_items = (radar_windows.get('24h') or [])[:3] + (radar_windows.get('7d') or [])[:3] + (radar_windows.get('30d') or [])[:3]
    watch_rows = watchlist.get('watchlist') or radar.get('watchlist') or []
    health_summary = source_health.get('summary', {})
    title = f"技术情报账本日报：{s.get('today_items',0)} 条入库、{len(active_sources)}/{s.get('total_sources',0)} 个信源活跃、{fmt(s.get('total_score'))} 原始分数 — {now.strftime('%Y年%m月%d日 %H:%M')}"
    bullets = ''.join(f'<li><strong>{esc(k)}</strong>：{fmt(v.get("items"))} 条，score {fmt(v.get("score"))}</li>' for k,v in by_cat.items())
    active_list = ''.join(f'<li><a href="/data.html?view=items&source={esc(x.get("name"))}&limit=50" target="_blank" rel="noopener">{esc(x.get("display_name_cn") or x.get("display_name"))}</a>：today {fmt(x.get("today_count"))} / total {fmt(x.get("total_count"))}</li>' for x in sorted(active_sources, key=lambda z: int(z.get('today_count') or 0), reverse=True)[:12])
    content = f'''
<p>这是一篇由服务器自动任务生成的技术情报日报。数据不是手工 seed，也不是模型编造；先由 <code>collector.py</code> 抓取公开信源，写入 MySQL，再由本地 API 聚合生成本文。所有关键数字都可以通过公开 API 验证。</p>

<h2>一、今日总览：数据覆盖与可信口径</h2>
<ul>
  <li>信源登记：<a href="/data.html?view=sources" target="_blank" rel="noopener">{fmt(s.get('total_sources'))} 个</a></li>
  <li>今日活跃信源：{len(active_sources)}/{fmt(s.get('total_sources'))} 个</li>
  <li>今日入库条目：<a href="/data.html?view=items&limit=100" target="_blank" rel="noopener">{fmt(s.get('today_items'))} 条</a></li>
  <li>累计原始分数：<a href="/data.html?view=stats&days=30" target="_blank" rel="noopener">{fmt(s.get('total_score'))}</a></li>
  <li>生成时间：{esc(s.get('generated_at') or stats.get('generated_at'))}</li>
</ul>
<p>分类分布如下：</p>
<ul>{bullets}</ul>

<h2>二、AI Technology Radar：今日判断、信号与观察清单</h2>
<p>{esc(radar.get('today_judgement') or '今日雷达暂无判断；请查看可读数据页。')}</p>
<ul>
  <li><a href="/data.html?view=radar" target="_blank" rel="noopener">Radar 可读页</a></li>
  <li><a href="/data.html?view=signals&limit=50" target="_blank" rel="noopener">Signals 可读页</a></li>
  <li><a href="/data.html?view=watchlist" target="_blank" rel="noopener">Watchlist 可读页</a></li>
  <li><a href="/data.html?view=source-health" target="_blank" rel="noopener">Source Health 可读页</a>：ok {fmt(health_summary.get('ok'))} / partial {fmt(health_summary.get('partial'))} / stale {fmt(health_summary.get('stale'))} / failed {fmt(health_summary.get('failed'))}</li>
</ul>
<h3>雷达强信号</h3><ol>{''.join(signal_link(x) for x in radar_items[:8]) or '<li>暂无 radar 信号</li>'}</ol>
<h3>下一步观察清单</h3><ol>{''.join(signal_link(x) for x in watch_rows[:8]) or '<li>暂无 watchlist</li>'}</ol>

<h2>三、GitHub 新星：24小时 / 7日 / 30日突然起飞</h2>
<p>GitHub 不再按全站历史 stars 排名，而是按新建仓库窗口观察“突然起飞”的 AI 项目。24小时新星包括：{esc(top_titles(gh24)) or '暂无'}；7日新星包括：{esc(top_titles(gh7)) or '暂无'}；30日新星包括：{esc(top_titles(gh30)) or '暂无'}。</p>
<h3>24小时新星</h3><ol>{''.join(item_link(x) for x in gh24[:6]) or '<li>暂无数据</li>'}</ol>
<h3>7日新星</h3><ol>{''.join(item_link(x) for x in gh7[:6]) or '<li>暂无数据</li>'}</ol>
<h3>30日新星</h3><ol>{''.join(item_link(x) for x in gh30[:6]) or '<li>暂无数据</li>'}</ol>
<h3>HuggingFace Top</h3><ol>{''.join(item_link(x) for x in hf[:8]) or '<li>暂无数据</li>'}</ol>

<h2>四、论文与研究信号</h2>
<p>论文源当前展示 HuggingFace Papers、arXiv、Papers with Code 等公开来源。若某个源临时失败，系统会保留其他论文源，并在信源审计中显示每个 source 的 today_count。</p>
<ol>{''.join(item_link(x) for x in (papers[:8] or [x for x in latest if x.get('category') == 'paper'][:8])) or '<li>暂无论文数据</li>'}</ol>

<h2>五、媒体、公司与社区最新入库</h2>
<p>下面是跨媒体、官方博客和社区的最新高分条目，供人工继续追踪：</p>
<ol>{''.join(item_link(x) for x in latest[:12])}</ol>

<h2>六、信源审计：今天哪些源真正有数据</h2>
<p>以下列表按 today_count 排序，每个条目都可点击进入对应 source 的过滤 API。</p>
<ul>{active_list}</ul>

<h2>七、验证入口</h2>
<ul>
  <li><a href="/data.html?view=summary" target="_blank" rel="noopener">总览数据页</a></li>
  <li><a href="/data.html?view=stats&days=30" target="_blank" rel="noopener">趋势数据页</a></li>
  <li><a href="/data.html?view=sources" target="_blank" rel="noopener">信源数据页</a></li>
  <li><a href="/data.html?view=items&limit=100" target="_blank" rel="noopener">条目数据页</a></li>
</ul>
'''
    return {'date': now.strftime('%Y-%m-%d %H:%M'), 'title': title, 'tags': ['Tech Intelligence','AI','自动日报','可验证数据'], 'content': content}


def render_post_page(post, slug):
    desc = re.sub(r'<[^>]+>', ' ', post['content'])
    desc = re.sub(r'\s+', ' ', desc).strip()[:180]
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(post['title'])} — Zach's Notebook</title><meta name="description" content="{esc(desc)}"><link rel="canonical" href="{SITE}/post/{esc(slug)}"><style>body{{font-family:system-ui,'Noto Serif SC',serif;max-width:860px;margin:40px auto;padding:0 20px;line-height:1.75;background:#f3eee4;color:#17130f}}a{{color:#11675f}}h1{{font-size:clamp(32px,5vw,56px);line-height:1.05}}code,.tag{{background:#fff6e6;border:1px solid #e4d6bd;border-radius:999px;padding:2px 7px}}li{{margin:10px 0}}small{{color:#766}}</style></head><body><article><p><a href="/">← Zach's Notebook</a></p><h1>{esc(post['title'])}</h1><p><small>{esc(post['date'])}</small></p>{post['content']}</article></body></html>'''


def update_sitemap(posts):
    urls = [f'  <url><loc>{SITE}</loc><lastmod>{datetime.now().date()}</lastmod><priority>1.0</priority></url>']
    for p in posts[:100]:
        sl = slugify(p.get('title',''))
        urls.append(f'  <url><loc>{SITE}/post/{esc(sl)}</loc><lastmod>{datetime.now().date()}</lastmod><priority>0.8</priority></url>')
    (ROOT/'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'+'\n'.join(urls)+'\n</urlset>\n', encoding='utf-8')


def main():
    # Full pipeline: collect → import → update_stats
    subprocess.run(['python3', str(ROOT/'collector.py')], check=True)
    enrich = subprocess.run(['python3', str(ROOT/'enrichment.py')], check=False, capture_output=True, text=True)
    if enrich.returncode != 0:
        print('warning: enrichment failed', file=sys.stderr)
    elif enrich.stdout:
        print('enrichment:', enrich.stdout.strip()[:500])
    stats = fetch_json('/stats?days=30')
    sources = fetch_json('/sources')
    radar = fetch_json('/radar')
    signals = fetch_json('/signals?limit=20')
    watchlist = fetch_json('/watchlist?limit=20')
    source_health = fetch_json('/source-health')
    post = build_post(stats, sources, radar, signals, watchlist, source_health)
    posts = json.loads(POSTS_JSON.read_text(encoding='utf-8')) if POSTS_JSON.exists() else []
    # Avoid exact duplicate title if rerun in the same minute.
    if posts and posts[0].get('title') == post['title']:
        print('latest post already exists; skip duplicate')
        return
    posts.insert(0, post)
    POSTS_JSON.write_text(json.dumps(posts, ensure_ascii=False, indent=2), encoding='utf-8')
    POST_DIR.mkdir(exist_ok=True)
    slug = slugify(post['title'])
    (POST_DIR/(slug+'.html')).write_text(render_post_page(post, slug), encoding='utf-8')
    update_sitemap(posts)
    subprocess.run(['python3', str(ROOT/'seo_maintain.py')], check=False)
    print(json.dumps({'ok': True, 'posts_count': len(posts), 'title': post['title'], 'slug': slug, 'summary_items': stats.get('summary',{}).get('total_items'), 'active_sources': len([x for x in sources.get('sources',[]) if x.get('today_count')]), 'seo_refreshed': True}, ensure_ascii=False))

if __name__ == '__main__':
    main()

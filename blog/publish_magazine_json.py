#!/usr/bin/env python3
"""Publish a magazine/story-mode post from JSON.
Reads a JSON post from argv[1] or stdin ('-'), prepends posts.json, writes static HTML, refreshes SEO.
Expected post keys: title, date(optional), tags(list), content(HTML), images(list), videos(list), slug(optional), mode(optional).
"""
import json, re, html, sys, subprocess, urllib.parse
from pathlib import Path
from datetime import datetime

ROOT = Path('/var/www/blog')
POSTS_JSON = ROOT / 'posts.json'
POST_DIR = ROOT / 'posts'
SITE = 'https://zhaozachs.com'

def esc(s):
    return html.escape(str(s or ''), quote=True)

def slugify(text):
    text = re.sub(r'[^\w\s\u4e00-\u9fff\u3400-\u4dbf-]', '', str(text or ''), flags=re.U).strip().lower()
    text = re.sub(r'\s+', '-', text)
    text = re.sub(r'-+', '-', text).strip('-')
    return (text[:96] or 'magazine-' + datetime.now().strftime('%Y%m%d%H%M'))

def strip_html(s):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', str(s or ''))).strip()

MAGAZINE_STYLE_CONTRACT = (
    'Magazine posts must be narrative longform: one clear thesis/story arc, context, impact analysis, '
    'human-readable source links, and optional images/videos. They must not be ledger/source-report posts.'
)
LEDGER_TITLE_RE = re.compile(r'技术情报账本日报|账本日报|source report|ledger report', re.I)

def validate_magazine_post(post):
    title = str(post.get('title') or '')
    content = str(post.get('content') or '')
    plain = strip_html(content)
    if LEDGER_TITLE_RE.search(title):
        raise SystemExit('magazine post rejected: ledger-style title; use auto_publish.py for ledger daily reports')
    if len(plain) < 1200:
        raise SystemExit('magazine post rejected: content is too short for story mode (need >=1200 readable chars)')
    if content.count('<h2') < 2:
        raise SystemExit('magazine post rejected: story mode should include at least two <h2> sections')
    if '/api/intel' in content or '/posts.json' in content:
        raise SystemExit('magazine post rejected: link to /data.html?... or original sources, not raw API/JSON')

def media_blocks(post):
    blocks=[]
    imgs=post.get('images') or []
    vids=post.get('videos') or []
    if imgs:
        blocks.append('<section class="media-pack"><h2>图像线索</h2>')
        for im in imgs[:6]:
            url=esc(im.get('url') if isinstance(im,dict) else im)
            cap=esc(im.get('caption') if isinstance(im,dict) else '')
            if url:
                blocks.append(f'<figure><img src="{url}" alt="{cap or esc(post.get("title"))}" loading="lazy"><figcaption>{cap}</figcaption></figure>')
        blocks.append('</section>')
    if vids:
        blocks.append('<section class="media-pack"><h2>延伸视频</h2><div class="video-grid">')
        for v in vids[:6]:
            url=esc(v.get('url') if isinstance(v,dict) else v)
            cap=esc(v.get('caption') if isinstance(v,dict) else url)
            if url:
                blocks.append(f'<a class="video-card" href="{url}" target="_blank" rel="noopener"><span class="play">▶</span><strong>{cap}</strong><small>{url}</small></a>')
        blocks.append('</div></section>')
    return '\n'.join(blocks)

def render_post_page(post, slug):
    title=post.get('title') or 'Untitled'
    content=post.get('content') or ''
    desc=strip_html(content)[:180]
    tags=post.get('tags') or ['AI','Tech Intelligence']
    media=media_blocks(post)
    css="""
:root{--bg:#efe7d8;--ink:#18130d;--muted:#756958;--paper:#fffaf0;--line:rgba(45,32,18,.16);--accent:#a14e21;--teal:#0d665d;--gold:#c79238}*{box-sizing:border-box}body{margin:0;background:radial-gradient(circle at 15% 0%,#fff4d6 0,#efe7d8 34%,#e6dbc8 100%);color:var(--ink);font-family:system-ui,-apple-system,'PingFang SC','Noto Serif SC',serif;line-height:1.82}.wrap{width:min(980px,calc(100% - 34px));margin:0 auto;padding:34px 0 70px}.crumb,a{color:var(--teal)}.article{background:linear-gradient(180deg,rgba(255,250,240,.96),rgba(250,239,218,.97));border:1px solid var(--line);border-radius:28px;padding:clamp(20px,4vw,44px);box-shadow:0 24px 70px rgba(77,51,18,.14)}h1{font-family:Georgia,'Noto Serif SC',serif;font-size:clamp(34px,6vw,68px);line-height:1.02;letter-spacing:-.055em;margin:18px 0 14px}h2{font-family:Georgia,'Noto Serif SC',serif;font-size:clamp(26px,4vw,42px);line-height:1.16;margin-top:42px}h3{font-size:23px;margin-top:28px}.dek{font-size:clamp(18px,2.5vw,24px);color:#4e4031;border-left:4px solid var(--gold);padding-left:16px}.meta{font-size:14px;color:var(--muted)}.tag,code{display:inline-block;border:1px solid var(--line);border-radius:999px;padding:2px 9px;background:#fff7e8;font-size:.86em}.pull{font-family:Georgia,'Noto Serif SC',serif;font-size:clamp(24px,4vw,40px);line-height:1.2;margin:34px 0;padding:26px;border:1px solid rgba(161,78,33,.24);border-radius:22px;background:#fff4dc;color:#623414}.source-note{border:1px solid var(--line);border-radius:18px;background:#fff8e8;padding:16px;margin:24px 0}li{margin:10px 0}img{max-width:100%;border-radius:18px;border:1px solid var(--line)}figure{margin:24px 0}figcaption,small{color:var(--muted)}.media-pack{margin-top:44px}.video-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px}.video-card{display:block;text-decoration:none;border:1px solid var(--line);border-radius:18px;background:#fff8e8;padding:16px;color:var(--ink)}.play{display:inline-grid;place-items:center;width:34px;height:34px;border-radius:50%;background:var(--accent);color:white;margin-right:8px}.footer{margin-top:34px;color:var(--muted);font-size:13px}
"""
    jsonld={'@context':'https://schema.org','@type':'BlogPosting','headline':title,'description':desc,'datePublished':post.get('date') or datetime.now().isoformat(),'inLanguage':'zh-CN','author':{'@type':'Person','name':'Zach Zhao'},'publisher':{'@type':'Organization','name':"Zach's Notebook"},'mainEntityOfPage':{'@type':'WebPage','@id':SITE+'/post/'+urllib.parse.quote(slug)}}
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)} — Zach's Notebook</title><meta name="description" content="{esc(desc)}"><meta name="robots" content="index,follow,max-image-preview:large,max-video-preview:-1"><link rel="canonical" href="{SITE}/post/{urllib.parse.quote(slug)}"><meta property="og:type" content="article"><meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(desc)}"><meta property="og:url" content="{SITE}/post/{urllib.parse.quote(slug)}"><meta name="twitter:card" content="summary_large_image"><script type="application/ld+json">{json.dumps(jsonld,ensure_ascii=False,separators=(',',':'))}</script><style>{css}</style></head><body><main class="wrap"><a class="crumb" href="/">← Zach's Notebook</a><article class="article"><p class="meta">{esc(post.get('date',''))} · {esc(' / '.join(map(str,tags)))}</p><h1>{esc(title)}</h1>{content}{media}</article><p class="footer">© {datetime.now().year} Zach Zhao · <a href="/data.html?view=summary">数据验证台</a> · <a href="/rss.xml">RSS</a></p></main></body></html>'''

def read_input():
    if len(sys.argv) < 2 or sys.argv[1] == '-':
        return sys.stdin.read()
    return Path(sys.argv[1]).read_text(encoding='utf-8')

def main():
    post=json.loads(read_input())
    if not isinstance(post, dict):
        raise SystemExit('post JSON must be object')
    if not post.get('title') or not post.get('content'):
        raise SystemExit('post requires title and content')
    validate_magazine_post(post)
    post.setdefault('date', datetime.now().strftime('%Y-%m-%d %H:%M'))
    post.setdefault('tags', ['AI','Magazine','Tech Intelligence'])
    post['mode']=post.get('mode') or 'magazine'
    slug=slugify(post.get('slug') or post['title'])
    posts=json.loads(POSTS_JSON.read_text(encoding='utf-8')) if POSTS_JSON.exists() else []
    if posts and posts[0].get('title') == post['title']:
        print(json.dumps({'ok':True,'skipped':'duplicate','title':post['title'],'slug':slug}, ensure_ascii=False))
        return
    posts.insert(0, post)
    POSTS_JSON.write_text(json.dumps(posts, ensure_ascii=False, indent=2), encoding='utf-8')
    POST_DIR.mkdir(exist_ok=True)
    (POST_DIR/(slug+'.html')).write_text(render_post_page(post, slug), encoding='utf-8')
    subprocess.run(['python3', str(ROOT/'seo_maintain.py')], check=False)
    print(json.dumps({'ok':True,'posts_count':len(posts),'title':post['title'],'slug':slug,'images':len(post.get('images') or []),'videos':len(post.get('videos') or [])}, ensure_ascii=False))

if __name__ == '__main__':
    main()


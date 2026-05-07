#!/usr/bin/env python3
"""SEO maintenance for zhaozachs.com.
Generates crawlable post pages, static intelligence summary, sitemap, RSS/Atom feeds, robots.txt, llms.txt.
No credentials. Uses local public API only for read-only stats.
"""
import json, re, html, urllib.parse, urllib.request
from pathlib import Path
from datetime import datetime, timezone
from email.utils import format_datetime

ROOT = Path('/var/www/blog')
POSTS = ROOT / 'posts.json'
POST_DIR = ROOT / 'posts'
SITE = 'https://zhaozachs.com'
SITE_NAME = "Zach's Notebook"
AUTHOR = 'Zach Zhao'
LOGO = SITE + '/favicon.svg'
API = 'http://127.0.0.1:8091'


def esc(s): return html.escape(str(s or ''), quote=True)
def strip_html(s): return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', str(s or ''))).strip()
def iso_date(s):
    if not s: return datetime.now(timezone.utc).isoformat()
    raw = str(s).replace(' ', 'T')
    try:
        return datetime.fromisoformat(raw).isoformat()
    except Exception:
        return datetime.now(timezone.utc).isoformat()

def clean_slug(text, idx=0):
    text = re.sub(r'[^\w\s\u4e00-\u9fff\u3400-\u4dbf-]', '', str(text or ''), flags=re.U)
    text = re.sub(r'\s+', '-', text.strip().lower())
    text = re.sub(r'-+', '-', text).strip('-')
    return text[:96] or f'post-{idx}'

def url(path):
    # Keep CJK URLs valid in XML/feeds.
    return SITE + urllib.parse.quote(path, safe='/:?=&%#-._~')

def read_posts():
    return json.loads(POSTS.read_text(encoding='utf-8')) if POSTS.exists() else []

def fetch_json(path):
    try:
        with urllib.request.urlopen(API + path, timeout=15) as r:
            return json.loads(r.read().decode('utf-8'))
    except Exception:
        return None

def page_css():
    return """
:root{--bg:#f3eee4;--ink:#17130f;--muted:#746b60;--paper:#fffaf0;--line:rgba(49,36,20,.14);--accent:#9b6129;--teal:#11675f}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:system-ui,-apple-system,'Noto Serif SC','PingFang SC',serif;line-height:1.78}.wrap{width:min(900px,calc(100% - 34px));margin:0 auto;padding:34px 0 60px}.crumb,.meta,a{color:var(--teal)}h1{font-size:clamp(32px,6vw,62px);line-height:1.06;letter-spacing:-.05em;margin:18px 0;font-family:Georgia,'Noto Serif SC',serif}h2{font-size:clamp(25px,4vw,38px);margin-top:36px}h3{font-size:22px;margin-top:26px}.article{background:linear-gradient(180deg,var(--paper),#fbf3e4);border:1px solid var(--line);border-radius:24px;padding:clamp(18px,4vw,38px)}.tag,code{display:inline-block;border:1px solid var(--line);border-radius:999px;padding:2px 8px;background:#fff7e8;font-size:.86em}.meta{font-size:14px}.toc{border:1px solid var(--line);background:#fff7e8;border-radius:18px;padding:14px;margin:20px 0}.toc a{display:block;margin:5px 0;text-decoration:none}li{margin:9px 0}small{color:var(--muted)}img{max-width:100%;border-radius:16px}.footer{margin-top:36px;color:var(--muted);font-size:13px}.notice{border-left:3px solid var(--accent);padding:10px 14px;background:#fff7e8;border-radius:12px;margin:18px 0}
"""

def build_toc(content):
    heads = re.findall(r'<h([23])[^>]*>(.*?)</h\1>', content or '', re.I|re.S)
    if not heads: return '', content
    toc=[]; new=content
    for i,(level,title_html) in enumerate(heads):
        text=strip_html(title_html); hid='section-'+str(i+1)
        new = new.replace(f'<h{level}>{title_html}</h{level}>', f'<h{level} id="{hid}">{title_html}</h{level}>', 1)
        toc.append(f'<a href="#{hid}">{"　" if level=="3" else ""}{esc(text)}</a>')
    return '<nav class="toc"><strong>目录</strong>' + ''.join(toc) + '</nav>', new

def render_post(post, idx):
    title = post.get('title') or 'Untitled'
    slug = clean_slug(title, idx)
    canonical = url('/post/' + slug)
    plain = strip_html(post.get('content',''))
    desc = plain[:180] or 'AI and technology intelligence briefing from Zach Zhao.'
    tags = post.get('tags') or ['AI','Tech Intelligence']
    date = iso_date(post.get('date'))
    toc, content = build_toc(post.get('content',''))
    keywords = ', '.join(tags + ['AI 情报','技术博客','GitHub Trending','HuggingFace','人工智能'])
    jsonld = {
        '@context':'https://schema.org','@type':'BlogPosting','headline':title,'description':desc,
        'datePublished':date,'dateModified':date,'inLanguage':'zh-CN','isAccessibleForFree':True,
        'author':{'@type':'Person','name':AUTHOR,'url':SITE},
        'publisher':{'@type':'Organization','name':SITE_NAME,'url':SITE},
        'mainEntityOfPage':{'@type':'WebPage','@id':canonical},
        'keywords':keywords,'articleSection':tags,
        'about':[{'@type':'Thing','name':'Artificial Intelligence'},{'@type':'Thing','name':'Technology Intelligence'}],
        'breadcrumb':{'@type':'BreadcrumbList','itemListElement':[{'@type':'ListItem','position':1,'name':'Home','item':SITE},{'@type':'ListItem','position':2,'name':title,'item':canonical}]}
    }
    return slug, f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} — {esc(SITE_NAME)}</title><meta name="description" content="{esc(desc)}"><meta name="keywords" content="{esc(keywords)}"><meta name="author" content="{esc(AUTHOR)}"><meta name="robots" content="index,follow,max-snippet:-1,max-image-preview:large,max-video-preview:-1"><link rel="canonical" href="{canonical}"><link rel="alternate" type="application/rss+xml" title="{esc(SITE_NAME)} RSS" href="{SITE}/rss.xml"><link rel="alternate" type="application/atom+xml" title="{esc(SITE_NAME)} Atom" href="{SITE}/atom.xml">
<meta property="og:type" content="article"><meta property="og:site_name" content="{esc(SITE_NAME)}"><meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(desc)}"><meta property="og:url" content="{canonical}"><meta property="article:author" content="{esc(AUTHOR)}"><meta property="article:published_time" content="{esc(date)}">{''.join(f'<meta property="article:tag" content="{esc(t)}">' for t in tags)}
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{esc(title)}"><meta name="twitter:description" content="{esc(desc)}"><script type="application/ld+json">{json.dumps(jsonld,ensure_ascii=False,separators=(',',':'))}</script><style>{page_css()}</style></head><body><main class="wrap"><a class="crumb" href="/">← 返回 Zach's Notebook</a><article class="article"><p class="meta">{esc(post.get('date',''))} · {esc(' / '.join(tags))}</p><h1>{esc(title)}</h1><p class="notice">本文由自动情报管线基于可验证数据生成；数据入口已转换为可读页面，避免裸 JSON。</p>{toc}{content}</article><p class="footer">© {datetime.now().year} {esc(AUTHOR)} · <a href="/data.html?view=summary">数据验证台</a> · <a href="/rss.xml">RSS</a></p></main></body></html>'''

def render_intel(summary, sources, stats):
    s = summary or {}; srcs = (sources or {}).get('sources', [])
    active = [x for x in srcs if int(x.get('today_count') or 0) > 0]
    desc = f"每日 AI 技术情报账本：{s.get('today_items',0)} 条今日入库，{len(active)}/{s.get('total_sources',0)} 个信源活跃。"
    rows = ''.join(f'<tr><td>{esc(x.get("display_name_cn") or x.get("display_name"))}</td><td>{esc(x.get("category"))}</td><td>{x.get("today_count")}</td><td><a href="/data.html?view=items&source={urllib.parse.quote(str(x.get("name")))}">查看</a></td></tr>' for x in sorted(srcs,key=lambda z:int(z.get('today_count') or 0), reverse=True))
    cats = ''.join(f'<li>{esc(k)}：{v.get("items")} 条，score {v.get("score")}</li>' for k,v in (s.get('categories') or {}).items())
    jsonld={'@context':'https://schema.org','@type':'Dataset','name':'Zach Tech Intelligence Ledger','description':desc,'url':SITE+'/intel.html','creator':{'@type':'Person','name':AUTHOR},'license':SITE,'isAccessibleForFree':True,'keywords':['AI','technology intelligence','GitHub','HuggingFace','tech news']}
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AI 技术情报账本 — {esc(SITE_NAME)}</title><meta name="description" content="{esc(desc)}"><meta name="robots" content="index,follow"><link rel="canonical" href="{SITE}/intel.html"><meta property="og:title" content="AI 技术情报账本"><meta property="og:description" content="{esc(desc)}"><meta property="og:url" content="{SITE}/intel.html"><script type="application/ld+json">{json.dumps(jsonld,ensure_ascii=False,separators=(',',':'))}</script><style>{page_css()}table{{width:100%;border-collapse:collapse}}td,th{{border-bottom:1px solid var(--line);padding:8px;text-align:left}}</style></head><body><main class="wrap"><a class="crumb" href="/">← 首页</a><article class="article"><h1>AI 技术情报账本</h1><p>{esc(desc)}</p><ul><li>总信源：{s.get('total_sources')}</li><li>总条目：{s.get('total_items')}</li><li>今日入库：{s.get('today_items')}</li><li>总分数：{s.get('total_score')}</li></ul><h2>分类分布</h2><ul>{cats}</ul><h2>信源审计</h2><table><thead><tr><th>信源</th><th>分类</th><th>今日</th><th>可读条目</th></tr></thead><tbody>{rows}</tbody></table><p><a href="/data.html?view=summary">打开交互式数据验证台</a></p></article></main></body></html>'''

def write_feeds(posts):
    now = datetime.now(timezone.utc)
    rss_items=[]; atom_entries=[]
    for i,p in enumerate(posts[:30]):
        slug=clean_slug(p.get('title'), i); link=url('/post/'+slug); desc=strip_html(p.get('content',''))[:500]
        dt=now
        try: dt=datetime.fromisoformat(str(p.get('date')).replace(' ','T')).replace(tzinfo=timezone.utc)
        except Exception: pass
        rss_items.append(f'<item><title>{esc(p.get("title"))}</title><link>{link}</link><guid>{link}</guid><pubDate>{format_datetime(dt)}</pubDate><description>{esc(desc)}</description></item>')
        atom_entries.append(f'<entry><title>{esc(p.get("title"))}</title><link href="{link}"/><id>{link}</id><updated>{dt.isoformat()}</updated><summary>{esc(desc)}</summary></entry>')
    (ROOT/'rss.xml').write_text(f'''<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>{esc(SITE_NAME)}</title><link>{SITE}</link><description>AI and technology intelligence briefings by Zach Zhao.</description><language>zh-CN</language><lastBuildDate>{format_datetime(now)}</lastBuildDate>{''.join(rss_items)}</channel></rss>''', encoding='utf-8')
    (ROOT/'atom.xml').write_text(f'''<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom"><title>{esc(SITE_NAME)}</title><link href="{SITE}"/><link rel="self" href="{SITE}/atom.xml"/><id>{SITE}/</id><updated>{now.isoformat()}</updated>{''.join(atom_entries)}</feed>''', encoding='utf-8')

def write_sitemap(posts):
    today=datetime.now().date().isoformat()
    urls=[('/', 'hourly', '1.0'),('/intel.html','hourly','0.9'),('/data.html','daily','0.7'),('/rss.xml','daily','0.4'),('/atom.xml','daily','0.4'),('/llms.txt','weekly','0.3')]
    for i,p in enumerate(posts): urls.append(('/post/'+clean_slug(p.get('title'),i),'weekly','0.85'))
    body='\n'.join(f'  <url><loc>{url(path)}</loc><lastmod>{today}</lastmod><changefreq>{freq}</changefreq><priority>{pri}</priority></url>' for path,freq,pri in urls)
    (ROOT/'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'+body+'\n</urlset>\n',encoding='utf-8')

def write_misc(posts):
    (ROOT/'robots.txt').write_text(f'''User-agent: *\nAllow: /\nDisallow: /api/intel/\nSitemap: {SITE}/sitemap.xml\nHost: zhaozachs.com\n''', encoding='utf-8')
    lines=['# Zach\'s Notebook','', 'AI and technology intelligence blog with verifiable source ledger.', '', '## Key pages', f'- Home: {SITE}/', f'- Intelligence ledger: {SITE}/intel.html', f'- Human-readable data explorer: {SITE}/data.html', f'- RSS: {SITE}/rss.xml', '', '## Recent posts']
    for i,p in enumerate(posts[:12]): lines.append(f'- {p.get("title")}: {url("/post/"+clean_slug(p.get("title"),i))}')
    (ROOT/'llms.txt').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    (ROOT/'humans.txt').write_text(f'''/* TEAM */\nOwner: Zach Zhao\nSite: {SITE}\n\n/* SITE */\nPurpose: AI and technology intelligence platform\nStack: Caddy, Python, MySQL-backed API, static SEO pages\nUpdated: {datetime.now().isoformat()}\n''', encoding='utf-8')
    (ROOT/'manifest.webmanifest').write_text(json.dumps({'name':SITE_NAME,'short_name':'Zach Intel','start_url':'/','display':'standalone','background_color':'#f3eee4','theme_color':'#9b6129','description':'AI and technology intelligence ledger'},ensure_ascii=False,indent=2), encoding='utf-8')

def main():
    posts=read_posts(); POST_DIR.mkdir(exist_ok=True)
    for i,p in enumerate(posts):
        slug, html_doc = render_post(p,i)
        (POST_DIR/(slug+'.html')).write_text(html_doc, encoding='utf-8')
    summary=fetch_json('/summary'); sources=fetch_json('/sources'); stats=fetch_json('/stats?days=30')
    if summary and sources: (ROOT/'intel.html').write_text(render_intel(summary,sources,stats), encoding='utf-8')
    write_feeds(posts); write_sitemap(posts); write_misc(posts)
    print(json.dumps({'ok':True,'posts':len(posts),'generated_posts':len(list(POST_DIR.glob('*.html'))),'sitemap':str(ROOT/'sitemap.xml'),'rss':str(ROOT/'rss.xml'),'intel':bool(summary and sources)}, ensure_ascii=False))

if __name__=='__main__': main()

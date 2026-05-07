#!/usr/bin/env python3
"""Production collector for zhaozachs.com intelligence platform.
Covers the full source registry with public APIs/RSS/HTML fallbacks, then imports via pipeline.py.
No credentials are embedded here; pipeline reads MySQL auth from ~/.my.cnf or env.
"""
import json, re, time, hashlib, html, urllib.request, urllib.parse, xml.etree.ElementTree as ET, subprocess, email.utils
from datetime import datetime, timedelta, timezone

UA = "Mozilla/5.0 (compatible; ZachIntelBot/1.1; +https://zhaozachs.com)"
OUT = "/tmp/blog_collected_items.json"
PIPELINE = "/var/www/blog/pipeline.py"


def fetch(url, timeout=22):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json,text/html,application/xml,application/rss+xml,*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def try_fetch(urls):
    last = None
    for url in urls if isinstance(urls, (list, tuple)) else [urls]:
        try:
            return fetch(url), url
        except Exception as e:
            last = e
    raise last or RuntimeError("fetch failed")


def get_json(url): return json.loads(fetch(url))

def eid(url, title=""):
    return hashlib.md5((url or title).encode()).hexdigest()[:16]


def clean_text(s, limit=2000):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    s = re.sub(r"\s+", " ", s).strip()
    return s[:limit]


def add(items, source_name, title, url, summary="", author="", score=0, tags=None, external_id=None, raw=None):
    title = clean_text(title, 500)
    summary = clean_text(summary, 2000)
    if not title or len(title) < 4: return
    if url and url.startswith("/"):
        return
    items.append({"source_name": source_name, "title": title, "url": url or "", "summary": summary,
                  "author": author or "", "score": int(score or 0), "tags": tags or [],
                  "external_id": external_id or eid(url, title), "raw": raw or {}})


def parse_github_dt(s):
    try:
        return datetime.strptime((s or "")[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except Exception:
        return None


def collect_github(items):
    """Collect recent GitHub AI repos by creation window, not all-time stars.

    The goal is to catch sudden takeoff projects in the AI era: new repos created
    in the last 24h / 7d / 30d, ranked by stars and star velocity. GitHub's
    search API cannot return exact recent-star deltas without authentication, so
    for new repos total stars is a good proxy for velocity. We store window and
    velocity metadata in raw_data for downstream analysis.
    """
    now = datetime.now(timezone.utc)
    windows = [
        ("github_24h", "GitHub 24h 新星", 1, 12),
        ("github_7d", "GitHub 7日新星", 7, 14),
        ("github_30d", "GitHub 30日新星", 30, 16),
    ]
    # Keep this to 3 keywords × 3 windows = 9 GitHub Search API calls.
    # Unauthenticated GitHub Search is 10 requests/minute, so more queries trigger 403 rate limits.
    keywords = [("ai", "AI"), ("llm", "LLM"), ("agent", "Agent")]
    global_seen = set()
    for source_name, label, days, per_window_limit in windows:
        since = (now - timedelta(days=days)).date().isoformat()
        candidates = {}
        for kw, tag in keywords:
            # created: catches new projects. pushed: alone would surface old repos, so avoid it here.
            q = f"created:>={since} {kw}"
            url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode({
                "q": q, "sort": "stars", "order": "desc", "per_page": 15
            })
            try:
                time.sleep(6.5)  # stay under unauthenticated GitHub Search API rate limit
                for repo in get_json(url).get("items", [])[:15]:
                    full = repo.get("full_name")
                    if not full: continue
                    prev = candidates.get(full)
                    if not prev or int(repo.get("stargazers_count") or 0) > int(prev.get("stargazers_count") or 0):
                        repo["_matched_tag"] = tag
                        candidates[full] = repo
            except Exception as e:
                print("github recent error", source_name, q, e)
        ranked = []
        for repo in candidates.values():
            created = parse_github_dt(repo.get("created_at")) or now
            age_hours = max((now - created).total_seconds() / 3600, 1.0)
            age_days = max(age_hours / 24, 1/24)
            stars = int(repo.get("stargazers_count") or 0)
            forks = int(repo.get("forks_count") or 0)
            watchers = int(repo.get("watchers_count") or 0)
            velocity = stars / max(age_days, 0.25)
            # Window-local velocity score. Small recency bonus prevents all-time giants from dominating.
            score = int(stars * 100 + velocity * 1000 + forks * 20 + watchers)
            ranked.append((score, velocity, stars, repo))
        ranked.sort(key=lambda x: (x[0], x[2]), reverse=True)
        added = 0
        for score, velocity, stars, repo in ranked:
            full = repo.get("full_name")
            # Allow the same repo to appear once per time window, but avoid exact duplicate inside a window.
            key = (source_name, full)
            if key in global_seen: continue
            global_seen.add(key)
            lang = repo.get("language") or "Open Source"
            summary = (repo.get("description") or "")
            summary = f"{label}：created={repo.get('created_at','')[:10]}, stars={stars}, forks={repo.get('forks_count') or 0}, velocity≈{velocity:.1f} stars/day. {summary}"
            raw = {
                "window": source_name, "window_days": days, "created_at": repo.get("created_at"),
                "pushed_at": repo.get("pushed_at"), "updated_at": repo.get("updated_at"),
                "stars": stars, "forks": repo.get("forks_count") or 0,
                "watchers": repo.get("watchers_count") or 0, "open_issues": repo.get("open_issues_count") or 0,
                "language": lang, "license": (repo.get("license") or {}).get("spdx_id"),
                "star_velocity_per_day": round(velocity, 2), "matched_tag": repo.get("_matched_tag"),
            }
            add(items, source_name, full, repo.get("html_url"), summary,
                repo.get("owner", {}).get("login", "GitHub"), score,
                ["GitHub", label, repo.get("_matched_tag") or "AI", lang],
                external_id=eid(repo.get("html_url"), full), raw=raw)
            added += 1
            if added >= per_window_limit:
                break


def parse_iso_dt(s):
    if not s: return None
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except Exception:
        return None


def collect_huggingface(items):
    """Collect recent HuggingFace activity, not all-time downloads.

    Uses createdAt / lastModified searches around AI/LLM/agent keywords and ranks by
    recentness + capped downloads/likes, so old foundation models do not permanently
    dominate the blog.
    """
    now = datetime.now(timezone.utc)
    specs = [
        ("huggingface_models", "models", "Model", ["ai", "llm", "agent", "text-generation", "image", "speech"]),
        ("huggingface_datasets", "datasets", "Dataset", ["ai", "llm", "agent", "reasoning", "benchmark"]),
    ]
    for source, kind, typ, searches in specs:
        candidates = {}
        for term in searches:
            for sort in ("createdAt", "lastModified"):
                url = f"https://huggingface.co/api/{kind}?" + urllib.parse.urlencode({"sort": sort, "direction": -1, "limit": 12, "search": term})
                try:
                    for m in get_json(url)[:12]:
                        mid = m.get("modelId") or m.get("id") or m.get("key") or m.get("_id")
                        if not mid: continue
                        # Prefer highest recentness/score version when same item appears in multiple searches.
                        candidates.setdefault(mid, m)
                except Exception as e:
                    print("hf recent error", source, term, sort, e)
        ranked = []
        for m in candidates.values():
            mid = m.get("modelId") or m.get("id") or m.get("key") or m.get("_id")
            created = parse_iso_dt(m.get("createdAt")) or now
            modified = parse_iso_dt(m.get("lastModified")) or created
            age_days = max((now - created).total_seconds()/86400, 0.25)
            active_age_days = max((now - modified).total_seconds()/86400, 0.25)
            likes = int(m.get("likes") or 0); downloads = int(m.get("downloads") or 0)
            # Cap lifetime downloads so fresh but small projects can surface.
            score = int(min(downloads, 50000)/10 + likes*120 + 20000/max(age_days,1) + 5000/max(active_age_days,1))
            ranked.append((score, m, created, modified, likes, downloads))
        ranked.sort(key=lambda x: x[0], reverse=True)
        for score, m, created, modified, likes, downloads in ranked[:18 if typ == "Model" else 14]:
            mid = m.get("modelId") or m.get("id") or m.get("key") or m.get("_id")
            tags = ["HuggingFace", typ] + ([m.get("pipeline_tag")] if m.get("pipeline_tag") else [])
            summary = f"HuggingFace 近期新动态：created={created.date()}, updated={modified.date()}, downloads={downloads}, likes={likes}."
            raw = {"createdAt": m.get("createdAt"), "lastModified": m.get("lastModified"), "downloads": downloads, "likes": likes, "recent_score": score, "tags": m.get("tags", [])[:20]}
            add(items, source, mid, "https://huggingface.co/" + mid, summary,
                mid.split('/')[0] if '/' in mid else "HuggingFace", score, tags, raw=raw)
    try:
        text=fetch("https://huggingface.co/papers/trending")
        n=0
        for m in re.finditer(r'href="(/papers/[^"]+)"[^>]*>(.*?)</a>', text, re.S):
            title=clean_text(m.group(2),300)
            if len(title)>12:
                add(items,"huggingface_papers",title,"https://huggingface.co"+m.group(1),"Trending paper on HuggingFace Papers.","HuggingFace Papers",100,["Paper","HuggingFace"]); n+=1
            if n>=10: break
    except Exception as e: print("hf papers error", e)


def collect_hn(items):
    try:
        ids=get_json("https://hacker-news.firebaseio.com/v0/topstories.json")[:100]
        kw=re.compile(r"AI|LLM|OpenAI|Anthropic|Nvidia|GitHub|Python|model|agent|Claude|GPT|robot|GPU",re.I)
        n=0
        for sid in ids:
            story=get_json(f"https://hacker-news.firebaseio.com/v0/item/{sid}.json"); title=story.get("title","")
            if not kw.search(title): continue
            add(items,"hacker_news",title,story.get("url") or f"https://news.ycombinator.com/item?id={sid}","Hacker News top story/discussion.",story.get("by","HN"),story.get("score",0),["Hacker News","Community"]); n+=1
            if n>=15: break
    except Exception as e: print("hn error", e)


def collect_arxiv(items):
    try:
        query=urllib.parse.quote('cat:cs.AI OR cat:cs.CL OR cat:cs.LG')
        xml=fetch(f"https://export.arxiv.org/api/query?search_query={query}&sortBy=submittedDate&sortOrder=descending&max_results=18", timeout=12)
        root=ET.fromstring(xml); ns={'a':'http://www.w3.org/2005/Atom'}
        for ent in root.findall('a:entry',ns)[:15]:
            add(items,"arxiv",ent.findtext('a:title','',ns),ent.findtext('a:id','',ns),ent.findtext('a:summary','',ns),', '.join([a.findtext('a:name','',ns) for a in ent.findall('a:author',ns)[:3]]),120,["arXiv","Paper","AI"])
    except Exception as e:
        print("arxiv api error", e)
        # Stable RSS fallback; less metadata but avoids empty paper category on API timeouts.
        collect_feed(items,"arxiv",["https://rss.arxiv.org/rss/cs.AI","https://rss.arxiv.org/rss/cs.CL","https://rss.arxiv.org/rss/cs.LG"],["arXiv","Paper","AI"],score=110,limit=12)


def parse_feed_dt(s):
    if not s: return None
    try:
        dt = email.utils.parsedate_to_datetime(str(s).strip())
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return parse_iso_dt(s)


def freshness_score(base_score, published):
    """Small recency multiplier for RSS/Atom sources so old feed items do not dominate."""
    if not published: return int(base_score)
    now = datetime.now(timezone.utc)
    age_days = max((now - published.astimezone(timezone.utc)).total_seconds()/86400, 0)
    if age_days <= 1: mult = 1.45
    elif age_days <= 7: mult = 1.20
    elif age_days <= 30: mult = 1.0
    else: mult = 0.55
    return int(base_score * mult)


def rss_entries(xml):
    root=ET.fromstring(xml)
    entries=root.findall('.//item') or root.findall('{http://www.w3.org/2005/Atom}entry')
    out=[]
    for ent in entries:
        if ent.tag.endswith('entry'):
            title=ent.findtext('{http://www.w3.org/2005/Atom}title','')
            link_el=ent.find('{http://www.w3.org/2005/Atom}link'); link=link_el.get('href') if link_el is not None else ent.findtext('{http://www.w3.org/2005/Atom}id','')
            summary=ent.findtext('{http://www.w3.org/2005/Atom}summary','') or ent.findtext('{http://www.w3.org/2005/Atom}content','')
            published=parse_feed_dt(ent.findtext('{http://www.w3.org/2005/Atom}published','') or ent.findtext('{http://www.w3.org/2005/Atom}updated',''))
        else:
            title=ent.findtext('title',''); link=ent.findtext('link',''); summary=ent.findtext('description','')
            published=parse_feed_dt(ent.findtext('pubDate','') or ent.findtext('dc:date','') or ent.findtext('date',''))
        out.append((title,link,summary,published))
    return out


def collect_feed(items, source, urls, tags, score=80, limit=8):
    try:
        xml, used = try_fetch(urls)
        for title,link,summary,published in rss_entries(xml)[:limit]:
            stamp = f"Published {published.date().isoformat()}. " if published else ""
            add(items,source,title,link,stamp+summary,source,freshness_score(score,published),tags,raw={"published_at": published.isoformat() if published else None, "feed_url": used})
    except Exception as e: print("feed error", source, e)


def abs_url(base, href):
    return urllib.parse.urljoin(base, html.unescape(href or ""))


def collect_html_links(items, source, urls, tags, include=None, score=45, limit=6):
    try:
        text, used = try_fetch(urls); seen=set(); n=0
        pat=re.compile(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',re.I|re.S)
        inc=re.compile(include,re.I) if include else None
        for href,label in pat.findall(text):
            title=clean_text(label,220); url=abs_url(used,href)
            if not title or len(title)<8 or url in seen or url.startswith('javascript:') or url.startswith('mailto:'): continue
            if inc and not (inc.search(title) or inc.search(url)): continue
            seen.add(url); add(items,source,title,url,f"Collected from {source} public page.",source,score,tags); n+=1
            if n>=limit: break
    except Exception as e: print("html error", source, e)


def collect_all_feeds(items):
    feeds=[
        ("techcrunch",["https://techcrunch.com/category/artificial-intelligence/feed/"],["TechCrunch","AI News"],80,10),
        ("the_verge",["https://www.theverge.com/rss/ai-artificial-intelligence/index.xml","https://www.theverge.com/rss/index.xml"],["The Verge","AI News"],80,10),
        ("venturebeat",["https://venturebeat.com/category/ai/feed/"],["VentureBeat","AI News"],80,10),
        ("openai",["https://openai.com/news/rss.xml","https://openai.com/blog/rss.xml"],["OpenAI","Official Blog"],80,8),
        ("anthropic",["https://www.anthropic.com/news/rss.xml"],["Anthropic","Official Blog"],80,8),
        ("google_ai",["https://research.google/blog/rss/","https://ai.googleblog.com/feeds/posts/default"],["Google AI","Official Blog"],80,8),
        ("meta_ai",["https://ai.meta.com/blog/rss/","https://research.facebook.com/blog/rss/"],["Meta AI","Official Blog"],80,8),
        ("nvidia",["https://blogs.nvidia.com/feed/"],["NVIDIA","AI Infrastructure"],70,8),
        ("mistral",["https://mistral.ai/news/rss.xml","https://mistral.ai/feed.xml"],["Mistral","Official Blog"],70,8),
        ("deepseek",["https://api-docs.deepseek.com/news/rss.xml","https://www.deepseek.com/rss.xml"],["DeepSeek","Official Blog"],70,6),
        ("apple_ml",["https://machinelearning.apple.com/rss.xml"],["Apple ML","Research"],70,8),
        ("simon_willison",["https://simonwillison.net/atom/everything/"],["Simon Willison","Blog"],80,8),
        ("andrew_ng",["https://www.deeplearning.ai/the-batch/feed/","https://www.deeplearning.ai/the-batch/rss.xml"],["Andrew Ng","The Batch"],70,8),
        ("karpathy",["https://karpathy.ai/feed.xml","https://karpathy.ai/rss.xml"],["Karpathy","Blog"],60,5),
        ("product_hunt",["https://www.producthunt.com/feed"],["Product Hunt","AI Tools"],60,8),
        ("papers_with_code",["https://paperswithcode.com/rss","https://paperswithcode.com/rss?q=artificial%20intelligence"],["Papers with Code","Research"],70,8),
        ("36kr",["https://36kr.com/feed","https://36kr.com/newsflashes/rss"],["36Kr","Tech Media"],55,8),
    ]
    for args in feeds: collect_feed(items,*args)
    # HTML fallbacks for sources without reliable RSS.
    collect_html_links(items,"机器之心",["https://www.jiqizhixin.com/","https://www.jiqizhixin.com/categories/ai"],["机器之心","AI News"],include=r"AI|模型|大模型|机器|智能|OpenAI|Claude|NVIDIA",score=55,limit=8)
    collect_html_links(items,"量子位",["https://www.qbitai.com/","https://www.qbitai.com/category/ai"],["量子位","AI News"],include=r"AI|模型|大模型|机器人|智能|OpenAI|Claude|NVIDIA",score=55,limit=8)
    collect_html_links(items,"anthropic",["https://www.anthropic.com/news","https://www.anthropic.com/research"],["Anthropic","Official Blog"],include=r"Claude|Anthropic|model|research|AI|agent|safety",score=70,limit=8)
    collect_html_links(items,"meta_ai",["https://ai.meta.com/blog/","https://research.facebook.com/blog/"],["Meta AI","Official Blog"],include=r"AI|Llama|Meta|model|research|open source|robot",score=70,limit=8)
    collect_html_links(items,"andrew_ng",["https://www.deeplearning.ai/the-batch/","https://www.deeplearning.ai/blog/"],["Andrew Ng","The Batch"],include=r"AI|agent|model|learning|Andrew|Batch|LLM",score=65,limit=8)
    collect_html_links(items,"papers_with_code",["https://paperswithcode.com/latest","https://paperswithcode.com/"],["Papers with Code","Research"],include=r"paper|code|benchmark|dataset|model|learning|AI",score=65,limit=8)
    collect_html_links(items,"karpathy",["https://karpathy.ai/"],["Karpathy","Blog"],score=50,limit=5)
    collect_html_links(items,"mistral",["https://mistral.ai/news/","https://mistral.ai/"],["Mistral","Official Blog"],include=r"model|AI|release|news|Le Chat|Mistral",score=60,limit=6)
    collect_html_links(items,"deepseek",["https://www.deepseek.com/","https://api-docs.deepseek.com/news"],["DeepSeek","Official Blog"],include=r"DeepSeek|model|API|release|AI",score=60,limit=6)


def main():
    items=[]
    collect_github(items); collect_huggingface(items); collect_hn(items); collect_arxiv(items); collect_all_feeds(items)
    seen=set(); uniq=[]
    for it in items:
        k=it['source_name']+':'+it['external_id']
        if k not in seen:
            seen.add(k); uniq.append(it)
    payload={"generated_at":datetime.now().isoformat(),"items":uniq,"source_coverage":sorted({i['source_name'] for i in uniq})}
    with open(OUT,'w',encoding='utf-8') as f: json.dump(payload,f,ensure_ascii=False,indent=2)
    print(f"collected {len(uniq)} items across {len(payload['source_coverage'])} sources -> {OUT}")
    print("sources:", ", ".join(payload['source_coverage']))
    subprocess.run(["python3",PIPELINE,"batch_import",OUT],check=False)
    subprocess.run(["python3",PIPELINE,"update_stats"],check=False)

if __name__=="__main__": main()


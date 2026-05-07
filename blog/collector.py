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
    ua = "Mozilla/5.0" if "xcancel.com" in url else UA
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "application/rss+xml,application/xml,text/xml,application/json,text/html,*/*"})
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
    low_title = title.lower()
    if "rss reader not yet whitelisted" in low_title or "enable javascript" in low_title or "just a moment" in low_title:
        return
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
    # Some public RSS mirrors prepend whitespace before the XML declaration; a few
    # Nitter mirrors also emit invalid control chars, so fall back to regex parsing.
    xml = (xml or '').lstrip()
    try:
        root=ET.fromstring(xml)
    except Exception:
        out=[]
        for block in re.findall(r'<item\b.*?</item>', xml, re.I|re.S):
            def tag(name):
                m=re.search(rf'<{name}[^>]*>(.*?)</{name}>', block, re.I|re.S)
                return clean_text(m.group(1), 2000) if m else ''
            out.append((tag('title'), tag('link'), tag('description'), parse_feed_dt(tag('pubDate'))))
        if out:
            return out
        raise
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



def rsshub_urls(route):
    bases = [
        "https://rsshub.app",
        "https://rsshub.rssforever.com",
        "https://rsshub.feeded.xyz",
    ]
    route = route if route.startswith("/") else "/" + route
    return [b + route for b in bases]


def collect_rsshub_route(items, source, routes, tags, score=55, limit=8):
    """Collect a source via several public RSSHub mirrors.

    This is the pragmatic bridge for X/Instagram/TikTok/YouTube when official APIs
    are paid, require OAuth, or are unsuitable for unattended public aggregation.
    Every route is best-effort and has HTML/search fallback elsewhere when useful.
    """
    urls = []
    for route in routes if isinstance(routes, (list, tuple)) else [routes]:
        urls.extend(rsshub_urls(route))
    collect_feed(items, source, urls, tags, score=score, limit=limit)


def collect_reddit(items):
    subs = [
        ("reddit_machinelearning", "MachineLearning", ["AI", "research", "paper", "LLM"], 62),
        ("reddit_localllama", "LocalLLaMA", ["LLM", "open weights", "inference"], 68),
        ("reddit_singularity", "singularity", ["AI", "frontier", "community"], 50),
        ("reddit_artificial", "artificial", ["AI", "community"], 48),
    ]
    for source, sub, tags, score in subs:
        collect_feed(items, source, [f"https://www.reddit.com/r/{sub}/.rss"], ["Reddit", sub] + tags, score=score, limit=10)


def collect_google_news(items):
    specs = [
        ("google_news_ai", "AI OR artificial intelligence OR LLM when:2d", ["Google News", "AI News"], 58),
        ("google_news_startups", "AI startup funding OR launch when:3d", ["Google News", "Startups"], 54),
        ("google_news_ai_policy", "AI regulation safety copyright policy when:7d", ["Google News", "Policy"], 48),
    ]
    for source, query, tags, score in specs:
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"})
        collect_feed(items, source, [url], tags, score=score, limit=10)


def collect_youtube_search(items):
    """Best-effort YouTube discovery without API keys.

    It first tries RSSHub search/channel routes, then falls back to parsing public
    search HTML for /watch links. Scores are recency-biased only where feed dates exist.
    """
    specs = [
        ("youtube_ai", "AI news LLM agent model launch", ["YouTube", "AI video"], 52),
        ("youtube_research", "AI research paper LLM robotics diffusion", ["YouTube", "Research video"], 50),
    ]
    for source, query, tags, score in specs:
        q = urllib.parse.quote(query)
        collect_rsshub_route(items, source, [f"/youtube/search/{q}", f"/youtube/keyword/{q}"], tags, score=score, limit=8)
        try:
            url = "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": query, "sp": "CAISAhAB"})
            text = fetch(url, timeout=18)
            seen = {i["url"] for i in items if i.get("source_name") == source}
            # YouTube embeds titles near videoId in initial JSON; keep regex conservative.
            pat = re.compile(r'"videoId":"([A-Za-z0-9_-]{11})".*?"title":\{"runs":\[\{"text":"(.*?)"\}\]', re.S)
            n = 0
            for vid, raw_title in pat.findall(text):
                title = clean_text(raw_title.encode('utf-8').decode('unicode_escape', 'ignore'), 220)
                vurl = f"https://www.youtube.com/watch?v={vid}"
                if vurl in seen or len(title) < 8: continue
                add(items, source, title, vurl, "YouTube AI/technology video discovered from public search.", "YouTube", score, tags, raw={"platform": "youtube", "query": query})
                seen.add(vurl); n += 1
                if n >= 8: break
        except Exception as e:
            print("youtube search error", source, e)


def collect_x_platform(items):
    # Split X into account-based official/lab feed and keyword discovery feed.
    # Official X timeline search is paid/OAuth-gated; use public account metadata
    # snapshots plus best-effort RSS/search fallbacks so the platform stays covered.
    handles = ["OpenAI", "AnthropicAI", "GoogleDeepMind", "AIatMeta", "nvidiaai", "MistralAI", "perplexity_ai", "cohere", "huggingface", "sama", "karpathy", "ylecun", "hardmaru"]
    today = datetime.now(timezone.utc).date().isoformat()
    for handle in handles:
        try:
            data = get_json(f"https://api.fxtwitter.com/{handle}").get("user", {})
            if not data: continue
            followers = int(data.get("followers") or 0)
            tweets = int(data.get("tweets") or 0)
            desc = data.get("description") or data.get("raw_description", {}).get("text") or ""
            title = f"{data.get('name') or handle} (@{handle}) — X account signal snapshot"
            summary = f"X account snapshot: followers={followers}, tweets={tweets}. {desc}"
            add(items, "x_ai_accounts", title, data.get("url") or f"https://x.com/{handle}", summary, handle, min(followers, 10_000_000)//100000 + tweets//1000, ["X", "AI accounts", "account snapshot"], external_id=f"{handle.lower()}-{today}", raw={"platform":"x", "handle":handle, "followers":followers, "tweets":tweets, "snapshot_date":today})
        except Exception as e:
            print("x fxtwitter profile error", handle, e)
    # xcancel/Nitter RSS is the primary unauthenticated timeline route when it works; RSSHub remains a fallback.
    account_urls = []
    for handle in handles:
        account_urls.append(f"https://xcancel.com/{handle}/rss")
    collect_feed(items, "x_ai_accounts", account_urls, ["X", "AI accounts"], score=58, limit=18)
    account_routes = []
    for handle in ["OpenAI", "AnthropicAI", "GoogleDeepMind", "AIatMeta", "nvidiaai", "MistralAI", "perplexity_ai", "cohere", "huggingface", "sama", "karpathy", "ylecun", "hardmaru"]:
        account_routes.extend([f"/twitter/user/{handle}", f"/x/user/{handle}"])
    collect_rsshub_route(items, "x_ai_accounts", account_routes, ["X", "AI accounts"], score=55, limit=18)

    # Keyword-level X search is intentionally not registered as a separate source
    # because public RSS mirrors are unstable/whitelist-gated. Account snapshots above
    # keep X covered without adding a permanently empty source card.

def collect_bing_search_feed(items, source, queries, tags, score=34, limit=10):
    urls = []
    for q in queries:
        urls.append("https://www.bing.com/search?" + urllib.parse.urlencode({"q": q, "format": "rss"}))
    collect_feed(items, source, urls, tags + ["Bing Search"], score=score, limit=limit)


def collect_bing_platform_search(items, source, queries, domains, tags, score=34, limit=10):
    domains = tuple(domains)
    seen = {i.get("url") for i in items if i.get("source_name") == source}
    added = 0
    for q in queries:
        url = "https://www.bing.com/search?" + urllib.parse.urlencode({"q": q, "format": "rss"})
        try:
            xml = fetch(url, timeout=16)
            for title, link, summary, published in rss_entries(xml):
                if not any(d in (link or "") for d in domains):
                    continue
                if link in seen:
                    continue
                add(items, source, title, link, summary or f"Public search result from {source}.", source, freshness_score(score, published), tags + ["public search fallback"], raw={"query": q, "published_at": published.isoformat() if published else None})
                seen.add(link); added += 1
                if added >= limit:
                    return
        except Exception as e:
            print("bing platform search error", source, e)


def collect_instagram_tiktok(items):
    ig_routes = []
    for user in ["openai", "anthropicai", "googledeepmind", "metaai", "nvidiaai", "mistralai", "huggingface", "perplexityai"]:
        ig_routes.append(f"/instagram/user/{user}")
    collect_rsshub_route(items, "instagram_ai", ig_routes, ["Instagram", "AI labs"], score=38, limit=14)
    collect_bing_platform_search(items, "instagram_ai", [
        "site:instagram.com/p OpenAI AI",
        "site:instagram.com/reel AI tools ChatGPT LLM",
        "site:instagram.com/p NVIDIA AI HuggingFace Mistral",
    ], ["instagram.com/"], ["Instagram", "AI labs"], score=36, limit=14)

    tt_routes = []
    for user in ["openai", "nvidia", "google", "microsoft", "mit", "tedtalks"]:
        tt_routes.append(f"/tiktok/user/{user}")
    for kw in ["ai tools", "chatgpt", "artificial intelligence", "ai startup", "robotics"]:
        tt_routes.append(f"/tiktok/keyword/{urllib.parse.quote(kw)}")
    collect_rsshub_route(items, "tiktok_ai", tt_routes, ["TikTok", "AI short video"], score=35, limit=16)
    collect_bing_platform_search(items, "tiktok_ai", [
        "site:tiktok.com/@ AI tools ChatGPT artificial intelligence",
        "site:tiktok.com/@ AI startup LLM robotics",
        "site:tiktok.com/@ OpenAI NVIDIA Microsoft AI",
    ], ["tiktok.com/"], ["TikTok", "AI short video"], score=34, limit=16)


def collect_extended_feeds(items):
    feeds = [
        ("substack_ai", ["https://thezvi.substack.com/feed", "https://www.oneusefulthing.org/feed", "https://www.interconnects.ai/feed"], ["Substack", "AI analysis"], 65, 10),
        ("latent_space", ["https://www.latent.space/feed"], ["Latent Space", "AI engineering"], 70, 8),
        ("import_ai", ["https://importai.substack.com/feed"], ["Import AI", "AI newsletter"], 65, 8),
        ("mit_tech_review_ai", ["https://www.technologyreview.com/feed/"], ["MIT Technology Review", "AI"], 62, 10),
        ("wired_ai", ["https://www.wired.com/feed/tag/ai/latest/rss", "https://www.wired.com/feed/rss"], ["Wired", "AI"], 58, 10),
        ("nature_ai", ["https://www.nature.com/subjects/machine-learning.rss", "https://www.nature.com/subjects/artificial-intelligence.rss"], ["Nature", "AI research"], 72, 10),
        ("google_deepmind", ["https://deepmind.google/discover/blog/rss.xml", "https://deepmind.google/blog/rss.xml"], ["Google DeepMind", "Research"], 72, 8),
        ("microsoft_ai", ["https://blogs.microsoft.com/ai/feed/", "https://www.microsoft.com/en-us/research/feed/"], ["Microsoft AI", "Official Blog"], 62, 8),
        ("amazon_science", ["https://www.amazon.science/index.rss"], ["Amazon Science", "AI research"], 58, 8),
        ("cohere", ["https://cohere.com/blog/rss.xml", "https://txt.cohere.com/rss/"], ["Cohere", "Official Blog"], 58, 8),
        ("perplexity", ["https://www.perplexity.ai/hub/blog/rss.xml"], ["Perplexity", "AI search"], 58, 8),
        ("a16z_ai", ["https://a16z.com/category/ai/feed/", "https://a16z.com/feed/"], ["a16z", "AI market"], 55, 8),
        ("sequoia_ai", ["https://www.sequoiacap.com/feed/"], ["Sequoia", "AI market"], 52, 8),
        ("semiconductor_engineering", ["https://semiengineering.com/feed/"], ["Semiconductor Engineering", "AI chips"], 50, 8),
    ]
    for args in feeds:
        collect_feed(items, *args)
    collect_html_links(items, "cohere", ["https://cohere.com/blog"], ["Cohere", "Official Blog"], include=r"AI|model|embed|rerank|command|agent|LLM", score=50, limit=8)
    collect_html_links(items, "perplexity", ["https://www.perplexity.ai/hub/blog", "https://www.perplexity.ai/hub"], ["Perplexity", "AI search"], include=r"AI|search|Perplexity|Comet|agent|model", score=50, limit=8)
    collect_html_links(items, "google_deepmind", ["https://deepmind.google/discover/blog/"], ["Google DeepMind", "Research"], include=r"AI|model|Alpha|Gemini|robot|science|research", score=60, limit=8)


def collect_social_and_extended(items):
    collect_x_platform(items)
    collect_youtube_search(items)
    collect_instagram_tiktok(items)
    collect_reddit(items)
    collect_google_news(items)
    collect_extended_feeds(items)

def main():
    items=[]
    collect_github(items); collect_huggingface(items); collect_hn(items); collect_arxiv(items); collect_all_feeds(items); collect_social_and_extended(items)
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


#!/usr/bin/env python3
"""Production verification for AI Technology Radar MVP.
Checks public APIs, readable UX, leakage gates, and Playwright browser errors.
"""
import json, re, subprocess, sys, tempfile, urllib.request
from pathlib import Path

BASE = "https://zhaozachs.com"
API_PATHS = ["/api/intel/summary", "/api/intel/stats?days=30", "/api/intel/signals?limit=5", "/api/intel/radar", "/api/intel/watchlist", "/api/intel/source-health"]
HTML_PATHS = ["/", "/data.html?view=radar", "/data.html?view=signals", "/data.html?view=watchlist", "/data.html?view=source-health"]
LEAK_RE = re.compile(r"BLOG_INTEL_PASSWORD|IntelBlog|blog_intel|credential|password\s*[:=]|secret\s*[:=]|token\s*[:=]", re.I)
RAW_LINK_RE = re.compile(r"href=[\"'](?:/api/intel|/posts\.json)", re.I)

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0 radar-verify"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, r.read().decode("utf-8", "replace")

def main():
    failures=[]; payloads={}
    for path in API_PATHS:
        try:
            status, body = fetch(BASE + path)
            if status != 200: failures.append(f"{path} HTTP {status}")
            if LEAK_RE.search(body): failures.append(f"leak pattern in {path}")
            payloads[path]=json.loads(body)
        except Exception as e:
            failures.append(f"{path} failed: {e}")
    summary=payloads.get('/api/intel/summary',{})
    if summary.get('total_sources',0) < 25: failures.append('total_sources gate <25')
    if summary.get('total_items',0) < 50: failures.append('total_items gate <50')
    if not payloads.get('/api/intel/signals?limit=5',{}).get('signals'): failures.append('signals empty')
    radar=payloads.get('/api/intel/radar',{})
    if not radar.get('windows'): failures.append('radar windows missing')
    item_id=None
    sigs=payloads.get('/api/intel/signals?limit=5',{}).get('signals') or []
    for sig in sigs:
        text = (sig.get('title','') + ' ' + sig.get('summary','') + ' ' + sig.get('risk_label','')).lower()
        if any(term in text for term in ['nsfw','porn','adult','actress','luxangel','onlyfans']):
            failures.append('adult/noise HuggingFace item in signals top5')
        if 'likes 0' in (sig.get('rank_reason') or '') and float(sig.get('signal_score') or 0) >= 58:
            failures.append('zero-engagement HF item ranked above watch threshold')
    if sigs: item_id=sigs[0].get('item_id')
    html_paths=list(HTML_PATHS)
    if item_id: html_paths.append(f"/data.html?view=item&id={item_id}")
    for path in html_paths:
        try:
            status, body = fetch(BASE + path)
            if status != 200: failures.append(f"{path} HTTP {status}")
            if RAW_LINK_RE.search(body): failures.append(f"raw API/posts href in {path}")
            if LEAK_RE.search(body): failures.append(f"leak pattern in {path}")
        except Exception as e:
            failures.append(f"{path} failed: {e}")
    node = Path(tempfile.gettempdir()) / 'radar_complete_verify.js'
    item_url = f"{BASE}/data.html?view=item&id={item_id or ''}"
    node.write_text(f"""
const {{ chromium }} = require('/tmp/radar_pw/node_modules/playwright');
const pages = [
 ['{BASE}/','/tmp/radar_polish_home.png'],
 ['{BASE}/data.html?view=radar','/tmp/radar_polish_radar.png'],
 ['{BASE}/data.html?view=signals','/tmp/radar_polish_signals.png'],
 ['{BASE}/data.html?view=watchlist','/tmp/radar_polish_watchlist.png'],
 ['{BASE}/data.html?view=source-health','/tmp/radar_polish_source_health.png'],
 ['{item_url}','/tmp/radar_polish_item.png']
];
(async()=>{{
 const browser=await chromium.launch({{headless:true,args:['--no-sandbox']}});
 const errors=[];
 for (const [url,shot] of pages) {{
   const page=await browser.newPage({{viewport:{{width:1440,height:1200}}}});
   page.on('console', msg=>{{ if(msg.type()==='error') errors.push('console '+url+' '+msg.text()); }});
   page.on('pageerror', err=>errors.push('pageerror '+url+' '+err.message));
   page.on('requestfailed', req=>{{ const u=req.url(); if(!/fonts[.]gstatic|fonts[.]googleapis/.test(u)) errors.push('requestfailed '+url+' '+u+' '+(req.failure()&&req.failure().errorText)); }});
   await page.goto(url, {{waitUntil:'networkidle', timeout:45000}});
   await page.screenshot({{path:shot, fullPage:true}});
   const text=await page.locator('body').innerText({{timeout:10000}});
   if(!text || text.length < 200) errors.push('thin body '+url);
   await page.close();
 }}
 await browser.close();
 if(errors.length) {{ console.error(JSON.stringify(errors,null,2)); process.exit(2); }}
 console.log('playwright ok');
}})();
""", encoding='utf-8')
    subprocess.run(['bash','-lc','mkdir -p /tmp/radar_pw && cd /tmp/radar_pw && npm list playwright >/dev/null 2>&1 || npm install playwright@1.44.1'], check=True, timeout=180)
    r=subprocess.run(['node', str(node)], text=True, capture_output=True, timeout=180)
    print(r.stdout.strip())
    if r.returncode != 0:
        print(r.stderr, file=sys.stderr); failures.append('playwright failed')
    result={'ok': not failures, 'failures': failures, 'summary': summary, 'signals_top5': sigs, 'radar_windows': {k: len(v or []) for k,v in (radar.get('windows') or {}).items()}, 'watchlist_count': len(payloads.get('/api/intel/watchlist',{}).get('watchlist') or []), 'source_health': payloads.get('/api/intel/source-health',{}).get('summary',{})}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if failures else 0
if __name__ == '__main__':
    raise SystemExit(main())

# Zach AI Technology Radar Implementation Plan

> **For Hermes:** Use subagent-driven-development skill to implement this plan task-by-task. For production operations, use small additive changes, back up every touched file, and verify with Playwright + API checks before declaring success.

**Goal:** Evolve zhaozachs.com from a tech intelligence blog/dashboard into a full AI Technology Radar product: freshness-first signal collection, signal scoring, radar/cluster/watchlist UX, source health, and magazine-grade editorial generation.

**Architecture:** Keep the current MySQL-backed collector/API/SPA/static-post architecture, but add a new semantic layer above raw `items`: `signals`, `clusters`, `watchlist`, and `source_health`. Raw source data remains audit-friendly; public UX remains human-readable. Build in phases: additive DB schema → scoring/enrichment → API endpoints → frontend views → editorial automation → cache/ops hardening.

**Tech Stack:** Ubuntu + Caddy + Python stdlib API (`/opt/blog-intel-api/server.py`) + MySQL (`blog_intel`) + static SPA (`/var/www/blog/index.html`, `/var/www/blog/data.html`) + collector/publisher scripts (`collector.py`, `auto_publish.py`, `publish_magazine_json.py`, `seo_maintain.py`) + Hermes cron.

---

## Product North Star

The site should answer, every day:

1. **What suddenly appeared?** 24h / 7d / 30d rising projects, models, papers, companies, discussions.
2. **Why does it matter?** signal type, rank reason, novelty, velocity, risk, confidence.
3. **What pattern is forming?** clusters and editorial candidates.
4. **What should I watch next?** watchlist, source health, follow-up checks.
5. **Can I verify it?** human-readable data pages and original source links.

---

## System Architecture

### Current System

```text
collector.py
  -> /tmp/blog_collected_items.json
  -> pipeline.py batch_import
  -> MySQL tables: sources, items, daily_stats
  -> blog-intel-api: /summary /sources /items /stats
  -> index.html, data.html
  -> auto_publish.py + publish_magazine_json.py
```

### Target System

```text
collector.py
  -> raw items with source-specific metadata
  -> pipeline.py batch_import
  -> enrichment.py
       - computes freshness_score / velocity_score / impact_score / confidence_score
       - assigns signal_type / rank_reason / risk_label / freshness_label
       - creates/updates signals
       - clusters related signals
       - generates watchlist candidates
       - records source health
  -> MySQL tables:
       sources, items, daily_stats
       item_metrics, signals, signal_clusters, watchlist, source_health, item_snapshots
  -> blog-intel-api:
       /summary /sources /items /stats
       /signals /clusters /watchlist /source-health /radar /item
  -> Frontend:
       Home radar
       data.html readable verification views
       item detail pages
       source health page
       watchlist page
  -> Editorial automation:
       candidate topics -> magazine article -> media/provenance blocks
```

---

## Database Design

All schema changes must be additive and backward-compatible.

### Table: `item_metrics`

Purpose: normalized scoring and freshness metadata for every item.

```sql
CREATE TABLE IF NOT EXISTS item_metrics (
  item_id INT PRIMARY KEY,
  source_name VARCHAR(100) NOT NULL,
  published_at DATETIME NULL,
  first_seen_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_seen_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  source_window VARCHAR(50) NULL,
  raw_score BIGINT DEFAULT 0,
  freshness_score DECIMAL(10,4) DEFAULT 0,
  velocity_score DECIMAL(10,4) DEFAULT 0,
  impact_score DECIMAL(10,4) DEFAULT 0,
  confidence_score DECIMAL(10,4) DEFAULT 0,
  signal_score DECIMAL(10,4) DEFAULT 0,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  INDEX idx_signal_score (signal_score),
  INDEX idx_source_window (source_window),
  INDEX idx_published_at (published_at),
  CONSTRAINT fk_item_metrics_item FOREIGN KEY (item_id) REFERENCES items(id) ON DELETE CASCADE
) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

### Table: `signals`

Purpose: interpret raw items into explainable intelligence signals.

```sql
CREATE TABLE IF NOT EXISTS signals (
  id INT AUTO_INCREMENT PRIMARY KEY,
  item_id INT NOT NULL,
  signal_type VARCHAR(80) NOT NULL,
  signal_label VARCHAR(160) NOT NULL,
  rank_reason TEXT,
  why_it_matters TEXT,
  risk_label VARCHAR(120) NULL,
  freshness_label VARCHAR(120) NULL,
  confidence_label VARCHAR(60) NULL,
  signal_score DECIMAL(10,4) DEFAULT 0,
  evidence_json JSON NULL,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uniq_signal_item_type (item_id, signal_type),
  INDEX idx_signal_type (signal_type),
  INDEX idx_signal_score (signal_score),
  CONSTRAINT fk_signals_item FOREIGN KEY (item_id) REFERENCES items(id) ON DELETE CASCADE
) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

### Table: `signal_clusters`

Purpose: group signals into editorial themes.

```sql
CREATE TABLE IF NOT EXISTS signal_clusters (
  id INT AUTO_INCREMENT PRIMARY KEY,
  cluster_key VARCHAR(120) NOT NULL,
  title VARCHAR(300) NOT NULL,
  summary TEXT,
  signal_type VARCHAR(80) NULL,
  score DECIMAL(10,4) DEFAULT 0,
  evidence_item_ids JSON NULL,
  article_angle TEXT NULL,
  created_date DATE NOT NULL,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uniq_cluster_day_key (created_date, cluster_key),
  INDEX idx_cluster_score (score),
  INDEX idx_created_date (created_date)
) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

### Table: `watchlist`

Purpose: track items worth following.

```sql
CREATE TABLE IF NOT EXISTS watchlist (
  id INT AUTO_INCREMENT PRIMARY KEY,
  item_id INT NOT NULL,
  status ENUM('watch','try','write','hype-risk','cooling','archive') DEFAULT 'watch',
  reason TEXT,
  next_check_at DATETIME NULL,
  added_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uniq_watch_item (item_id),
  INDEX idx_watch_status (status),
  INDEX idx_next_check (next_check_at),
  CONSTRAINT fk_watchlist_item FOREIGN KEY (item_id) REFERENCES items(id) ON DELETE CASCADE
) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

### Table: `source_health`

Purpose: observable source reliability.

```sql
CREATE TABLE IF NOT EXISTS source_health (
  id INT AUTO_INCREMENT PRIMARY KEY,
  source_id INT NOT NULL,
  run_date DATE NOT NULL,
  status ENUM('ok','partial','failed','stale') DEFAULT 'ok',
  collected_count INT DEFAULT 0,
  fresh_count INT DEFAULT 0,
  avg_age_hours DECIMAL(10,2) NULL,
  error_message VARCHAR(500) NULL,
  last_success_at DATETIME NULL,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uniq_source_run (source_id, run_date),
  INDEX idx_run_date (run_date),
  CONSTRAINT fk_source_health_source FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE
) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

### Table: `item_snapshots` — later phase

Purpose: true velocity deltas over time.

```sql
CREATE TABLE IF NOT EXISTS item_snapshots (
  id INT AUTO_INCREMENT PRIMARY KEY,
  item_id INT NOT NULL,
  captured_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  stars BIGINT NULL,
  forks BIGINT NULL,
  downloads BIGINT NULL,
  likes BIGINT NULL,
  comments BIGINT NULL,
  raw_json JSON NULL,
  INDEX idx_item_captured (item_id, captured_at),
  CONSTRAINT fk_item_snapshots_item FOREIGN KEY (item_id) REFERENCES items(id) ON DELETE CASCADE
) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

---

## Backend/API Design

### New Python Module: `/var/www/blog/enrichment.py`

Responsibilities:

- Load recent items from MySQL.
- Parse `items.raw_data` for source-specific metadata.
- Compute normalized scores:
  - `freshness_score`
  - `velocity_score`
  - `impact_score`
  - `confidence_score`
  - `signal_score`
- Assign:
  - `signal_type`
  - `signal_label`
  - `rank_reason`
  - `why_it_matters`
  - `risk_label`
  - `freshness_label`
- Upsert into `item_metrics`, `signals`, `watchlist`, `source_health`.
- Generate daily `signal_clusters` by keyword/theme rules.

### Scoring Formula MVP

```python
signal_score = (
    freshness_score * 0.35 +
    velocity_score * 0.35 +
    impact_score * 0.20 +
    confidence_score * 0.10
)
```

### Source-Specific Rules

#### GitHub

- `source_window`: github_24h / github_7d / github_30d
- `velocity_score`: stars/day from raw metadata
- `freshness_score`: created_at age decay
- `impact_score`: log(stars + forks * 3 + watchers)
- `signal_type`: inferred from keywords:
  - `ai_coding_agent`
  - `browser_agent`
  - `design_agent`
  - `model_infra`
  - `security_agent`
  - `automation_stack`

#### HuggingFace

- use createdAt / lastModified
- cap lifetime downloads so old foundation models do not dominate
- detect:
  - `new_model_release`
  - `model_update_spike`
  - `new_dataset_release`
  - `agent_dataset`
  - `reasoning_model`

#### News/RSS

- parse published date where available
- detect:
  - `product_launch`
  - `funding`
  - `regulation`
  - `partnership`
  - `business_model`
  - `infra_shift`

#### Papers

- submitted date / source recency
- detect:
  - `new_benchmark`
  - `agent_research`
  - `reasoning`
  - `multimodal`
  - `evaluation`

### API Endpoints

All endpoints keep generic errors and no credential leakage.

#### `/api/intel/signals`

Query:

- `limit=50`
- `type=ai_coding_agent`
- `source=github_7d`
- `days=7`

Return:

```json
{
  "generated_at": "...",
  "signals": [
    {
      "id": 1,
      "item_id": 366,
      "title": "aattaran/deepclaude",
      "url": "https://github.com/aattaran/deepclaude",
      "source_name": "github_7d",
      "source": "GitHub 7d Rising",
      "signal_type": "ai_coding_agent",
      "signal_label": "AI Coding Agent 成本替代",
      "rank_reason": "7日新仓，stars/day 537，命中 Claude Code + DeepSeek backend",
      "why_it_matters": "说明 Coding Agent 后端替代和成本下降成为新的工具链竞争点。",
      "risk_label": "需观察真实 adoption 和维护持续性",
      "freshness_label": "7日新星",
      "signal_score": 92.4,
      "score_breakdown": {
        "freshness": 90,
        "velocity": 96,
        "impact": 85,
        "confidence": 80
      }
    }
  ]
}
```

#### `/api/intel/radar`

Return grouped radar windows:

```json
{
  "generated_at": "...",
  "today_judgement": "...",
  "windows": {
    "24h": [...],
    "7d": [...],
    "30d": [...]
  },
  "themes": [...],
  "watchlist": [...]
}
```

#### `/api/intel/clusters`

Return daily theme clusters.

#### `/api/intel/watchlist`

Return watchlist items.

#### `/api/intel/source-health`

Return source health rows.

#### `/api/intel/item?id=...`

Return single item + signal + metrics + related items.

---

## Cache Design

Keep it simple: file cache under `/var/www/blog/cache/`.

### Cache Files

```text
/var/www/blog/cache/radar.json
/var/www/blog/cache/signals.json
/var/www/blog/cache/clusters.json
/var/www/blog/cache/watchlist.json
/var/www/blog/cache/source_health.json
```

### Generation

`enrichment.py` writes cache files after DB upserts.

### API Behavior

- API reads DB live for correctness.
- For heavier endpoints (`/radar`, `/clusters`, `/watchlist`) API may serve cache if fresh (< 10 min), else regenerate or fall back to DB.
- Public frontend can fetch API with no-store; no raw cache links in UX.

### Why file cache first

- No Redis operational burden.
- Easy to inspect and back up.
- Static snapshot can be included in SEO generation later.

### Future Redis

Only add Redis if:

- API latency exceeds target.
- More than one service needs shared state.
- Watchlist/editorial job becomes concurrent.

---

## Frontend Design

### Home Page: `/var/www/blog/index.html`

New sections:

1. **Today Judgement**
   - One-sentence editorial thesis.
   - Source: `/api/intel/radar.today_judgement`.

2. **Radar Windows**
   - 24h / 7d / 30d cards.
   - Each item shows signal badge, rank reason, velocity, and readable data link.

3. **Theme Clusters**
   - Daily clusters with evidence count and article angle.

4. **Watchlist Preview**
   - 5 items: watch / try / write / hype-risk.

5. **Source Health Microbar**
   - ok / partial / failed / stale counts.

### Data Explorer: `/var/www/blog/data.html`

New readable views:

- `view=radar`
- `view=signals`
- `view=clusters`
- `view=watchlist`
- `view=source-health`
- `view=item&id=...`

### Item Card Detail Additions

Every item card should show:

- signal badge
- freshness label
- why ranked
- source window
- velocity/score breakdown where available
- original URL
- readable data URL

### Visual Direction

- Keep current textured notebook aesthetic.
- Avoid generic AI purple gradients.
- Use signal badges like hand-labeled editorial notes:
  - `24h 新星`
  - `7d 加速`
  - `高 velocity`
  - `AI Coding`
  - `需观察`
- Use compact editorial cards, not giant empty panels.

---

## Editorial Automation Design

### `auto_publish.py`

After collection/enrichment:

1. Pull `/radar`, `/signals`, `/clusters`, `/watchlist`.
2. Build ledger report from `/summary` + `/source-health`.
3. Build magazine post around strongest cluster.
4. Magazine post must include:
   - protagonist projects
   - story arc
   - conflict
   - why now
   - evidence/provenance
   - images/videos
   - watchlist follow-up

### Candidate Topic Selection

Score clusters by:

```text
cluster_score = signal_count * 0.25 + avg_signal_score * 0.45 + source_diversity * 0.20 + freshness * 0.10
```

### Article Template

- dek
- scene setting
- main protagonist project(s)
- supporting signals
- market/industry implication
- risks/noise
- next watchlist
- source/provenance

---

## Verification Gates

Every deployment must pass:

### API

```bash
curl -sS https://zhaozachs.com/api/intel/summary
curl -sS https://zhaozachs.com/api/intel/stats?days=30
curl -sS https://zhaozachs.com/api/intel/signals?limit=5
curl -sS https://zhaozachs.com/api/intel/radar
curl -sS https://zhaozachs.com/api/intel/watchlist
curl -sS https://zhaozachs.com/api/intel/source-health
```

### Playwright

Use Hermes venv Playwright:

```bash
~/.hermes/hermes-agent/venv/bin/python - <<'PY'
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
    for url in ['https://zhaozachs.com/','https://zhaozachs.com/data.html?view=radar','https://zhaozachs.com/data.html?view=signals','https://zhaozachs.com/data.html?view=source-health']:
        page=browser.new_page(viewport={'width':1440,'height':1200})
        logs=[]; fails=[]
        page.on('console', lambda msg: logs.append((msg.type,msg.text)))
        page.on('pageerror', lambda exc: logs.append(('pageerror',str(exc))))
        page.on('requestfailed', lambda req: fails.append((req.url,str(req.failure))))
        page.goto(url, wait_until='networkidle', timeout=60000)
        print(url, logs, fails, page.locator('body').inner_text()[:1000])
        page.screenshot(path='/tmp/verify-radar.png', full_page=True)
        page.close()
    browser.close()
PY
```

### Security Scan

```bash
python3 - <<'PY'
import subprocess, re
urls=['https://zhaozachs.com/','https://zhaozachs.com/data.html','https://zhaozachs.com/api/intel/radar','https://zhaozachs.com/api/intel/signals?limit=5']
pat=re.compile(r'''(?ix)\b(password|secret|token)\b\s*[:=]\s*[^\s<>{}\[\],;"']{6,}''')
find=[]
for u in urls:
    t=subprocess.check_output(['curl','-sS','-L',u],timeout=60).decode('utf-8','replace')
    for term in ['BLOG_INTEL_PASSWORD','IntelBlog','blog_intel']:
        if term in t: find.append((u,term))
    for m in pat.finditer(t): find.append((u,m.group(0)[:80]))
print(find)
assert not find
PY
```

---

# Development Phases

## Phase 0: Safety Harness

**Goal:** Add repeatable verification tooling before feature work.

Tasks:

1. Create `/var/www/blog/tools/verify_site.py`.
2. It checks summary/stats/items/signals/radar pages when available.
3. It runs Playwright screenshots for home/data.
4. It runs leak scan.
5. It prints a JSON report.

Acceptance:

- Running `python3 /var/www/blog/tools/verify_site.py` exits 0.
- Creates screenshots under `/tmp`.
- No console errors.

## Phase 1: Additive DB Schema + Enrichment MVP

**Goal:** Add metrics/signals/watchlist/source-health tables and first enrichment job.

Tasks:

1. Create `/var/www/blog/schema_signals.sql`.
2. Create `/var/www/blog/enrichment.py`.
3. Add MySQL helper functions using existing secure CLI pattern.
4. Implement score parsing for GitHub and HuggingFace only.
5. Implement fallback generic signal for RSS/news items.
6. Upsert `item_metrics` and `signals`.
7. Generate top watchlist.
8. Generate source health from today counts.
9. Run enrichment after collector in `auto_publish.py`.

Acceptance:

- New tables exist.
- `/var/www/blog/enrichment.py` py_compile passes.
- Running enrichment creates signals for current GitHub/HF items.
- No existing API fields break.

## Phase 2: Backend API Endpoints

**Goal:** Expose signals/radar/watchlist/source-health/item endpoints.

Tasks:

1. Back up `/opt/blog-intel-api/server.py`.
2. Add `signals()` function.
3. Add `watchlist()` function.
4. Add `source_health()` function.
5. Add `clusters()` placeholder from DB if table exists.
6. Add `radar()` function combining 24h/7d/30d + signals.
7. Add `/item?id=` endpoint.
8. Restart API and verify.

Acceptance:

- `/api/intel/signals?limit=5` returns signal cards.
- `/api/intel/radar` returns windows and today_judgement.
- Existing `/summary`, `/stats`, `/items`, `/sources` unchanged.

## Phase 3: Frontend Radar/Data Views

**Goal:** Make features visible in human-readable UX.

Tasks:

1. Add `view=radar` to `data.html`.
2. Add `view=signals` to `data.html`.
3. Add `view=watchlist` to `data.html`.
4. Add `view=source-health` to `data.html`.
5. Add item detail link to item cards.
6. Add home page radar preview.
7. Add empty/error states for missing enrichment.
8. Run `seo_maintain.py`.

Acceptance:

- Users can access readable pages, not raw API.
- No JS errors in Playwright.
- New views include source/provenance links.

## Phase 4: Editorial/Article Integration

**Goal:** Use signals/clusters to improve daily magazine posts.

Tasks:

1. Update cron prompt to require `/radar` and `/signals`.
2. Update `auto_publish.py` ledger report to include source-health summary.
3. Update magazine prompt to use cluster/watchlist as article spine.
4. Update `publish_magazine_json.py` static page to support media/provenance/watchlist sections.
5. Update `seo_maintain.py` to use `images[0]` as og:image when present.

Acceptance:

- New magazine post references signal clusters and watchlist.
- Static post pages have og:image if post has image.
- RSS/Atom still valid.

## Phase 5: Cache + Ops Hardening

**Goal:** Make radar product stable and observable.

Tasks:

1. Create `/var/www/blog/cache/`.
2. `enrichment.py` writes cache JSON files.
3. API reads cache for `/radar` if DB query fails.
4. Add source failure details without exposing internals.
5. Add `tools/verify_site.py` to daily cron verification checklist.
6. Document rollback.

Acceptance:

- Radar endpoint still works if noncritical signal DB query fails.
- Verification report includes source health.
- Rollback path documented.

---

# Bite-Sized Implementation Tasks

## Task 1: Create verification harness

**Objective:** Create `/var/www/blog/tools/verify_site.py` so future work can be checked consistently.

**Files:**
- Create: `/var/www/blog/tools/verify_site.py`

**Steps:**
1. Back up none (new file).
2. Implement curl checks for summary/stats/items/home/data.
3. Implement Playwright checks for home + data stats.
4. Implement leak scan.
5. Run `python3 /var/www/blog/tools/verify_site.py`.

## Task 2: Create additive schema file

**Objective:** Add SQL schema without applying destructive changes.

**Files:**
- Create: `/var/www/blog/schema_signals.sql`

**Steps:**
1. Write schema from this plan.
2. Run `mysql --defaults-extra-file=$HOME/.my.cnf blog_intel < schema_signals.sql`.
3. Verify tables with `SHOW TABLES LIKE 'signals'`.

## Task 3: Create enrichment skeleton

**Objective:** Add `enrichment.py` with secure MySQL CLI wrapper and no public output leaks.

**Files:**
- Create: `/var/www/blog/enrichment.py`

**Steps:**
1. Copy MySQL helper pattern from `pipeline.py`.
2. Implement `run_mysql`, `q`, `select_recent_items`.
3. Add `main()` that prints counts only.
4. Run `python3 -m py_compile enrichment.py`.

## Task 4: Implement GitHub/HF scoring

**Objective:** Convert raw metadata into scores and signal reasons.

**Files:**
- Modify: `/var/www/blog/enrichment.py`

**Steps:**
1. Add `score_item(item)`.
2. Add `classify_signal(item)`.
3. Add unit-like smoke test function `--dry-run` printing top 5 without DB writes.
4. Run dry run.

## Task 5: Upsert metrics/signals/watchlist

**Objective:** Persist enrichment output.

**Files:**
- Modify: `/var/www/blog/enrichment.py`

**Steps:**
1. Implement `upsert_item_metrics`.
2. Implement `upsert_signal`.
3. Implement `upsert_watchlist_candidate`.
4. Run enrichment.
5. Verify signal count > 0.

## Task 6: Add source health generation

**Objective:** Record source health per day.

**Files:**
- Modify: `/var/www/blog/enrichment.py`

**Steps:**
1. Query all sources with today_count.
2. Upsert `source_health`.
3. Mark zero-today enabled sources as `stale`, not failed.
4. Verify source_health rows equal source count.

## Task 7: Wire enrichment after collection

**Objective:** Ensure daily automation creates signals.

**Files:**
- Modify: `/var/www/blog/auto_publish.py`

**Steps:**
1. Back up file.
2. After collector subprocess, call `python3 enrichment.py` with `check=False`.
3. Ensure auto_publish still succeeds if enrichment fails, but reports warning.
4. Run `python3 -m py_compile auto_publish.py`.

## Task 8: Add API `/signals`

**Objective:** Expose signal cards.

**Files:**
- Modify: `/opt/blog-intel-api/server.py`

**Steps:**
1. Back up file.
2. Add query function with limit/type/source filters.
3. Add route.
4. Restart service.
5. Verify endpoint.

## Task 9: Add API `/radar`, `/watchlist`, `/source-health`

**Objective:** Expose product views.

**Files:**
- Modify: `/opt/blog-intel-api/server.py`

**Steps:**
1. Add functions.
2. Add routes.
3. Restart service.
4. Verify all endpoints.

## Task 10: Add `data.html` views

**Objective:** Create readable verification pages for new endpoints.

**Files:**
- Modify: `/var/www/blog/data.html`

**Steps:**
1. Back up file.
2. Add nav buttons.
3. Add renderRadar/renderSignals/renderWatchlist/renderSourceHealth.
4. Verify no raw JSON links.
5. Playwright test.

## Task 11: Add homepage radar preview

**Objective:** Surface product features on the main page.

**Files:**
- Modify: `/var/www/blog/index.html`

**Steps:**
1. Back up file.
2. Add compact radar cards under metrics or replace part of GitHub/HF panel.
3. Use existing card style.
4. Playwright test.

## Task 12: Editorial integration

**Objective:** Make daily article use radar/signals.

**Files:**
- Modify: Hermes cron prompt `tech-blog-auto-writer`
- Modify: `/var/www/blog/auto_publish.py` if needed

**Steps:**
1. Update prompt to fetch `/radar`, `/signals`, `/watchlist`.
2. Require article structure based on clusters/signals.
3. Verify cron job prompt.

---

# Rollback Strategy

For any touched file:

```bash
cp file.bak.TIMESTAMP file
python3 -m py_compile file.py   # if Python
sudo systemctl restart blog-intel-api.service  # if API
python3 seo_maintain.py         # if frontend/static
```

For DB additive tables:

- Do not drop tables in normal rollback.
- If a new feature fails, leave unused tables in place and stop calling enrichment/API fields.
- Only drop after manual confirmation.

---

# Definition of Done

The major feature is complete when:

- DB has metrics/signals/watchlist/source_health tables.
- `enrichment.py` runs after collection.
- API exposes `/signals`, `/radar`, `/watchlist`, `/source-health`, `/item`.
- `data.html` has readable views for all new endpoints.
- Homepage has radar preview and daily judgement.
- Daily magazine posts reference signals/clusters/watchlist.
- Verification harness passes.
- No public credential leaks.
- Playwright screenshots show no layout breakage.
- Existing daily cron still works.

---

# Execution Recommendation

Implement in this order:

1. Phase 0 + Phase 1 MVP only.
2. Verify for 24 hours with daily cron.
3. Phase 2 API.
4. Phase 3 frontend.
5. Phase 4 editorial.
6. Phase 5 cache/ops.

Do not attempt all phases in one unreviewed edit. The system is public-facing, and the user strongly prefers precise, surgical changes.

# zhaozachs-auto-blog-intel-system

自动博客信源系统：从公开 AI/科技信源采集数据，写入 MySQL，生成信号/雷达缓存，通过本地 JSON API 供博客前端读取，并自动发布带 SEO 静态页的技术情报文章。

这个仓库只包含“信源采集 + 数据管道 + API + 自动发布 + SEO 维护”相关代码，不包含生成后的博客文章、生产数据、缓存文件、数据库密码或服务器私钥。

## 架构

```text
collector.py
  ├─ GitHub 24h / 7d / 30d 新星
  ├─ HuggingFace models / papers / datasets
  ├─ arXiv / Hacker News / Product Hunt
  ├─ OpenAI / Anthropic / Google AI / Meta AI / NVIDIA / Mistral / DeepSeek / Apple ML
  └─ TechCrunch / The Verge / VentureBeat / 机器之心 / 量子位 / 36Kr / Karpathy / Simon Willison / Andrew Ng
      ↓
pipeline.py batch_import / update_stats
      ↓
MySQL blog_intel: sources / items / daily_stats / signals / clusters / watchlist / source_health
      ↓
api/server.py on 127.0.0.1:8091
      ↓ Caddy /api/intel/*
blog SPA / data.html / intel.html
      ↓
auto_publish.py + publish_magazine_json.py + seo_maintain.py
      ↓
posts.json / posts/*.html / sitemap.xml / rss.xml / atom.xml / llms.txt
```

## 目录

- `blog/collector.py`：主采集器，覆盖完整信源注册表，优先 freshness / novelty。
- `blog/pipeline.py`：MySQL CLI 管道，批量导入、日统计、导出 dashboard JSON。
- `blog/enrichment.py`：信号层，生成 radar / signals / clusters / watchlist / source health 缓存。
- `blog/auto_publish.py`：采集 + 聚合 + 自动发布账本/日报类文章。
- `blog/publish_magazine_json.py`：把结构化 JSON 发布成 magazine/story 风格静态文章。
- `blog/seo_maintain.py`：重建静态 post、sitemap、RSS、Atom、robots、llms、intel 页面。
- `api/server.py`：无第三方依赖的 stdlib JSON API 服务。
- `tools/verify_site.py`：线上 API/HTML/泄漏检查。
- `sql/schema_core.sql`：核心表结构。
- `sql/schema_signals.sql`：信号/雷达扩展表结构。
- `sql/seed_sources.sql`：28 个公开信源注册表 seed。
- `deploy/systemd/blog-intel-api.service.example`：API systemd 示例。
- `deploy/caddy/Caddyfile.snippet`：Caddy 反代片段。
- `docs/configuration.md`：配置说明。
- `docs/database.md`：数据库初始化说明。
- `docs/deployment.md`：部署说明。

## 快速开始

### 1. 安装依赖

运行环境只要求系统自带工具：

- Python 3.10+
- MySQL client (`mysql`, `mysqldump`)
- MySQL 8.0+
- Redis（可选但生产建议）
- Caddy（生产反代）

Python 代码尽量使用标准库，无需 `pip install`。

### 2. 初始化数据库

```bash
mysql -uroot -p -e "CREATE DATABASE IF NOT EXISTS blog_intel CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
mysql -uroot -p blog_intel < sql/schema_core.sql
mysql -uroot -p blog_intel < sql/schema_signals.sql
mysql -uroot -p blog_intel < sql/seed_sources.sql
```

推荐使用 `~/.my.cnf` 保存本机 MySQL 凭据，避免脚本硬编码密码：

```ini
[client]
user=blog_intel
password=REPLACE_WITH_STRONG_PASSWORD
database=blog_intel
host=127.0.0.1
```

```bash
chmod 600 ~/.my.cnf
```

### 3. 部署脚本

生产默认路径是 `/var/www/blog` 与 `/opt/blog-intel-api`：

```bash
sudo mkdir -p /var/www/blog /opt/blog-intel-api
sudo cp blog/*.py /var/www/blog/
sudo cp tools/verify_site.py /var/www/blog/tools/verify_site.py
sudo cp api/server.py /opt/blog-intel-api/server.py
```

如需改路径，可用环境变量覆盖：

- `BLOG_INTEL_DB`
- `BLOG_INTEL_USER`
- `BLOG_INTEL_PASSWORD`
- `BLOG_INTEL_MYSQL_DEFAULTS`
- `BLOG_POSTS_PATH`
- `BLOG_INTEL_CACHE_DIR`
- `BLOG_INTEL_HOST`
- `BLOG_INTEL_PORT`

### 4. 运行采集与聚合

```bash
cd /var/www/blog
python3 collector.py
python3 enrichment.py
python3 pipeline.py update_stats
```

### 5. 启动 API

```bash
cd /opt/blog-intel-api
BLOG_INTEL_MYSQL_DEFAULTS=$HOME/.my.cnf \
BLOG_POSTS_PATH=/var/www/blog/posts.json \
python3 server.py
```

生产使用 systemd 示例：

```bash
sudo cp deploy/systemd/blog-intel-api.service.example /etc/systemd/system/blog-intel-api.service
sudo systemctl daemon-reload
sudo systemctl enable --now blog-intel-api
```

### 6. Caddy 反代

把 `deploy/caddy/Caddyfile.snippet` 的内容合并到站点 route 中，确保 `/api/intel/*` 在 SPA fallback 前面。

### 7. 自动发布

```bash
cd /var/www/blog
python3 auto_publish.py
python3 seo_maintain.py
```

Hermes cron 可以只调用服务器上的 `auto_publish.py`，再单独生成 magazine/story JSON 交给 `publish_magazine_json.py`。

## API 端点

- `GET /health`
- `GET /summary`
- `GET /sources`
- `GET /items?limit=30&category=opensource&source=github_24h`
- `GET /stats?days=30`
- `GET /radar`
- `GET /signals`
- `GET /watchlist`
- `GET /source-health`

线上 Caddy 挂载后对应：`/api/intel/*`。

## 安全约束

- 不在 web-root 脚本中硬编码 DB 密码。
- 不提交 `.my.cnf`、`.env`、API Key、SSH Key、生产缓存、生成文章。
- 公共 API 错误只返回 generic error，不暴露 SQL、内部路径、端口、用户名或密码。
- 用户可点击的数据验证入口应指向 `data.html?view=...` 等可读页面，不直接把 raw JSON/API 暴露为主 UX。

## 验证

```bash
python3 -m py_compile blog/*.py api/server.py tools/verify_site.py
python3 tools/verify_site.py https://zhaozachs.com
curl -sS https://zhaozachs.com/api/intel/summary
curl -sS https://zhaozachs.com/api/intel/sources
```

关键门槛：

- `total_sources >= 25`
- `today_items >= 50`
- 多个 category 有数据
- `posts.json` 数量在发布后增加
- `sitemap.xml` / `rss.xml` / `atom.xml` 更新
- 公共 HTML/API 不泄漏 password / secret / token / DB 凭据

## License

MIT

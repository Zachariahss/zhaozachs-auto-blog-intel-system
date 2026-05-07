# 配置说明

## MySQL 凭据

推荐使用 `~/.my.cnf`，脚本会优先读取 `BLOG_INTEL_MYSQL_DEFAULTS` 指定文件，其次读取 `$HOME/.my.cnf`。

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

也可以使用环境变量：

```bash
export BLOG_INTEL_DB=blog_intel
export BLOG_INTEL_USER=blog_intel
export BLOG_INTEL_PASSWORD=REPLACE_WITH_STRONG_PASSWORD
export BLOG_INTEL_MYSQL_DEFAULTS=$HOME/.my.cnf
```

## API 服务变量

- `BLOG_INTEL_HOST`：默认 `127.0.0.1`
- `BLOG_INTEL_PORT`：默认 `8091`
- `BLOG_POSTS_PATH`：默认 `/var/www/blog/posts.json`
- `BLOG_INTEL_CACHE_DIR`：默认 `/var/www/blog/cache`
- `BLOG_INTEL_CORS_ORIGIN`：默认 `https://zhaozachs.com`

## 采集 / 发布路径

当前脚本按生产路径设计：

- Blog root：`/var/www/blog`
- API root：`/opt/blog-intel-api`
- Collector output：`/tmp/blog_collected_items.json`

如果要改造成可迁移包，优先把这些路径做成环境变量，避免修改业务逻辑。

## 不要提交的文件

- `.env` / `.env.*`
- `.my.cnf`
- `cache/*.json`
- `posts.json`
- `posts/*.html`
- `*.bak*`
- `__pycache__/`
- 任何 API Key、数据库密码、SSH Key

# 部署说明

## 生产布局

```text
/var/www/blog/
  auto_publish.py
  collector.py
  pipeline.py
  enrichment.py
  publish_magazine_json.py
  seo_maintain.py
  tools/verify_site.py

/opt/blog-intel-api/
  server.py

/etc/systemd/system/blog-intel-api.service
/etc/caddy/Caddyfile
```

## 复制文件

```bash
sudo mkdir -p /var/www/blog/tools /opt/blog-intel-api
sudo cp blog/*.py /var/www/blog/
sudo cp tools/verify_site.py /var/www/blog/tools/
sudo cp api/server.py /opt/blog-intel-api/server.py
```

## systemd

```bash
sudo cp deploy/systemd/blog-intel-api.service.example /etc/systemd/system/blog-intel-api.service
sudo systemctl daemon-reload
sudo systemctl enable --now blog-intel-api
sudo systemctl status blog-intel-api --no-pager
```

## Caddy

把 `deploy/caddy/Caddyfile.snippet` 合并进站点 route，顺序必须是：

1. `/api/intel/*` API 反代
2. `/post/*` 静态文章
3. SPA fallback

验证：

```bash
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
curl -sS https://zhaozachs.com/api/intel/summary
```

## Cron

典型每日自动发布：

```cron
0 8 * * * cd /var/www/blog && timeout 420 python3 auto_publish.py >> /var/log/blog-auto-publish.log 2>&1
```

如果使用 Hermes 双阶段发布：

1. 服务器执行 `auto_publish.py` 完成采集 + 账本帖。
2. Hermes 读取 API 数据，生成 magazine/story JSON。
3. 服务器执行 `python3 publish_magazine_json.py - < magazine_post.json`。

## 发布后验证

```bash
python3 /var/www/blog/tools/verify_site.py https://zhaozachs.com
curl -sS https://zhaozachs.com/api/intel/summary
curl -sS https://zhaozachs.com/api/intel/sources
curl -sS https://zhaozachs.com/posts.json
curl -sS https://zhaozachs.com/sitemap.xml
curl -sS https://zhaozachs.com/rss.xml
```

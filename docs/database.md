# 数据库初始化

## 创建库

```sql
CREATE DATABASE IF NOT EXISTS blog_intel
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;
```

## 导入结构

```bash
mysql -uroot -p blog_intel < sql/schema_core.sql
mysql -uroot -p blog_intel < sql/schema_signals.sql
mysql -uroot -p blog_intel < sql/seed_sources.sql
```

## 核心表

- `sources`：信源注册表，当前包含 28 个公开信源。
- `items`：采集到的原始条目，通过 `(source_id, external_id)` 去重。
- `daily_stats`：按日期和分类的聚合统计。
- `item_metrics`：条目的 freshness、velocity、novelty、quality 等计算指标。
- `signals`：从原始条目提炼出来的可解释信号。
- `signal_clusters`：信号聚类。
- `watchlist`：值得持续观察的项目/公司/模型。
- `source_health`：信源健康度、错误、覆盖率。

## 执行顺序

1. `schema_core.sql`
2. `schema_signals.sql`
3. `seed_sources.sql`
4. `python3 blog/collector.py`
5. `python3 blog/enrichment.py`
6. `python3 blog/pipeline.py update_stats`

## 注意

- `collector.py` 不直接写数据库，而是输出 JSON 后调用 `pipeline.py batch_import`。
- `pipeline.py` 使用 MySQL CLI，优先通过 `~/.my.cnf` 读取凭据。
- `schema_core.sql` 是结构导出，不包含生产数据。
- `seed_sources.sql` 只包含公开信源注册信息，不包含采集条目。

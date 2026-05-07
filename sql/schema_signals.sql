CREATE TABLE IF NOT EXISTS item_metrics (
  item_id BIGINT PRIMARY KEY,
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

CREATE TABLE IF NOT EXISTS signals (
  id INT AUTO_INCREMENT PRIMARY KEY,
  item_id BIGINT NOT NULL,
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

CREATE TABLE IF NOT EXISTS watchlist (
  id INT AUTO_INCREMENT PRIMARY KEY,
  item_id BIGINT NOT NULL,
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

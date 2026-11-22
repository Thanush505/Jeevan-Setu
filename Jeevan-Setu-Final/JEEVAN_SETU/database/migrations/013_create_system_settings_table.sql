-- Persistent system configuration storage for clinical EWS thresholds
CREATE TABLE IF NOT EXISTS system_settings (
    setting_key VARCHAR(100) PRIMARY KEY,
    setting_value VARCHAR(255) NOT NULL,
    updated_by INT NULL,
    updated_by_name VARCHAR(150) NULL,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT IGNORE INTO system_settings (setting_key, setting_value, updated_by_name) VALUES
    ('ews_critical_threshold', '7', 'System Default'),
    ('ews_high_threshold', '5', 'System Default'),
    ('ews_medium_threshold', '3', 'System Default');

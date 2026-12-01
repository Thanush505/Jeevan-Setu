-- Migration: 015_create_admins_table.sql
-- Description: Create dedicated admins table linked to users and backfill existing admin accounts

CREATE TABLE IF NOT EXISTS admins (
    admin_id        INT AUTO_INCREMENT PRIMARY KEY,
    user_id         INT UNIQUE NULL,
    username        VARCHAR(50) UNIQUE NOT NULL,
    password_hash   VARCHAR(255) NOT NULL,
    full_name       VARCHAR(100) NOT NULL,
    email           VARCHAR(100) UNIQUE NOT NULL,
    admin_level     ENUM('super_admin', 'system_admin', 'admin') NOT NULL DEFAULT 'admin',
    department      VARCHAR(50) DEFAULT 'Administration',
    is_active       TINYINT(1) DEFAULT 1,
    last_login_at   TIMESTAMP NULL DEFAULT NULL,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_admins_user_id (user_id),
    KEY idx_admins_is_active (is_active),
    CONSTRAINT fk_admins_user_id FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Idempotently backfill existing administrator accounts from users without creating duplicates
INSERT IGNORE INTO admins (user_id, username, password_hash, full_name, email, admin_level, department, is_active, created_at)
SELECT
    u.user_id,
    u.username,
    u.password_hash,
    u.full_name,
    u.email,
    CASE
        WHEN LOWER(TRIM(COALESCE(u.username, ''))) = 'admin_js' THEN 'super_admin'
        ELSE 'admin'
    END AS admin_level,
    COALESCE(NULLIF(TRIM(u.department), ''), 'Administration') AS department,
    COALESCE(u.is_active, 1) AS is_active,
    COALESCE(u.created_at, CURRENT_TIMESTAMP) AS created_at
FROM users u
WHERE LOWER(TRIM(COALESCE(u.role, ''))) IN ('admin', 'administrator', 'system_admin', 'superadmin')
   OR u.role_id = 1;

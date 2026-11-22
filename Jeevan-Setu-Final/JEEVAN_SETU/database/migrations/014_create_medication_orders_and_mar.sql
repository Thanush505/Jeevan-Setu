-- 014_create_medication_orders_and_mar.sql
-- Persistent Medication Order + Medication Administration Record (MAR) schema.
-- Reuses existing patients, users, notifications, and audit_logs tables.

CREATE TABLE IF NOT EXISTS medication_orders (
    order_id INT NOT NULL AUTO_INCREMENT,
    patient_id INT NOT NULL,
    prescribed_by INT NOT NULL,
    assigned_nurse_id INT NULL,
    medication_name VARCHAR(200) NOT NULL,
    dose VARCHAR(100) NOT NULL,
    route VARCHAR(50) NOT NULL,
    frequency VARCHAR(100) NOT NULL,
    start_datetime DATETIME NOT NULL,
    end_datetime DATETIME NULL,
    instructions TEXT NULL,
    status ENUM('pending', 'active', 'paused', 'completed', 'discontinued') NOT NULL DEFAULT 'active',
    discontinued_by INT NULL,
    discontinued_at DATETIME NULL,
    discontinue_reason TEXT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (order_id),
    KEY idx_med_orders_patient (patient_id),
    KEY idx_med_orders_prescriber (prescribed_by),
    KEY idx_med_orders_nurse (assigned_nurse_id),
    KEY idx_med_orders_status (status),
    KEY idx_med_orders_patient_status (patient_id, status),
    CONSTRAINT fk_med_orders_patient FOREIGN KEY (patient_id) REFERENCES patients (patient_id) ON DELETE RESTRICT,
    CONSTRAINT fk_med_orders_prescriber FOREIGN KEY (prescribed_by) REFERENCES users (user_id) ON DELETE RESTRICT,
    CONSTRAINT fk_med_orders_nurse FOREIGN KEY (assigned_nurse_id) REFERENCES users (user_id) ON DELETE SET NULL,
    CONSTRAINT fk_med_orders_discontinued_by FOREIGN KEY (discontinued_by) REFERENCES users (user_id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS medication_administrations (
    mar_id INT NOT NULL AUTO_INCREMENT,
    order_id INT NOT NULL,
    patient_id INT NOT NULL,
    administered_by INT NOT NULL,
    scheduled_time DATETIME NULL,
    actual_time DATETIME NOT NULL,
    actual_dose VARCHAR(100) NULL,
    status ENUM('administered', 'held', 'refused', 'omitted', 'delayed') NOT NULL,
    reason_or_notes TEXT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (mar_id),
    KEY idx_mar_order (order_id),
    KEY idx_mar_patient (patient_id),
    KEY idx_mar_nurse (administered_by),
    KEY idx_mar_status (status),
    KEY idx_mar_actual_time (actual_time),
    UNIQUE KEY uq_mar_order_scheduled_slot (order_id, scheduled_time),
    CONSTRAINT fk_mar_order FOREIGN KEY (order_id) REFERENCES medication_orders (order_id) ON DELETE RESTRICT,
    CONSTRAINT fk_mar_patient FOREIGN KEY (patient_id) REFERENCES patients (patient_id) ON DELETE RESTRICT,
    CONSTRAINT fk_mar_nurse FOREIGN KEY (administered_by) REFERENCES users (user_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

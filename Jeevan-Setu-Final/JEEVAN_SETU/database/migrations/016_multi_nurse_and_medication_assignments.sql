-- 016_multi_nurse_and_medication_assignments.sql
-- Migration: Multiple Nurse Assignment per Patient + Medication-Specific Nurse Allocation

-- 1. Many-to-many patient-to-nurse assignments
CREATE TABLE IF NOT EXISTS patient_nurse_assignments (
    assignment_id INT AUTO_INCREMENT PRIMARY KEY,
    patient_id INT NOT NULL,
    nurse_id INT NOT NULL,
    assigned_by_admin_id INT NULL,
    assigned_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    assignment_status ENUM('active', 'inactive') NOT NULL DEFAULT 'active',
    active_unique_guard TINYINT(1) GENERATED ALWAYS AS (IF(assignment_status = 'active', 1, NULL)) STORED,
    shift_coverage VARCHAR(50) NULL,
    unassigned_at DATETIME NULL,
    unassigned_by INT NULL,
    assignment_notes TEXT NULL,
    CONSTRAINT fk_pna_patient FOREIGN KEY (patient_id) REFERENCES patients(patient_id) ON DELETE CASCADE,
    CONSTRAINT fk_pna_nurse FOREIGN KEY (nurse_id) REFERENCES users(user_id) ON DELETE CASCADE,
    CONSTRAINT fk_pna_admin FOREIGN KEY (assigned_by_admin_id) REFERENCES users(user_id) ON DELETE SET NULL,
    CONSTRAINT fk_pna_unassigned_by FOREIGN KEY (unassigned_by) REFERENCES users(user_id) ON DELETE SET NULL,
    UNIQUE KEY uq_active_patient_nurse (patient_id, nurse_id, active_unique_guard),
    INDEX idx_pna_patient_status (patient_id, assignment_status),
    INDEX idx_pna_nurse_status (nurse_id, assignment_status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Preserve and migrate existing single-nurse assignments idempotently
INSERT IGNORE INTO patient_nurse_assignments (patient_id, nurse_id, assignment_status, assignment_notes)
SELECT p.patient_id, p.assigned_nurse, 'active', 'Migrated from legacy patients.assigned_nurse'
FROM patients p
JOIN users u ON p.assigned_nurse = u.user_id
WHERE p.assigned_nurse IS NOT NULL;

-- 2. Extend medication_orders with optional clinical order fields
ALTER TABLE medication_orders ADD COLUMN generic_name VARCHAR(200) NULL AFTER medication_name;
ALTER TABLE medication_orders ADD COLUMN dosage_unit VARCHAR(50) NULL AFTER dose;
ALTER TABLE medication_orders ADD COLUMN administration_schedule VARCHAR(120) NULL AFTER frequency;
ALTER TABLE medication_orders ADD COLUMN is_prn TINYINT(1) NOT NULL DEFAULT 0 AFTER end_datetime;
ALTER TABLE medication_orders ADD COLUMN prn_indication VARCHAR(255) NULL AFTER is_prn;

-- 3. Many-to-many medication-order-to-nurse assignments
CREATE TABLE IF NOT EXISTS medication_nurse_assignments (
    assignment_id INT AUTO_INCREMENT PRIMARY KEY,
    order_id INT NOT NULL,
    nurse_id INT NOT NULL,
    assigned_by_doctor_id INT NULL,
    assigned_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    assignment_status ENUM('active', 'inactive') NOT NULL DEFAULT 'active',
    active_unique_guard TINYINT(1) GENERATED ALWAYS AS (IF(assignment_status = 'active', 1, NULL)) STORED,
    unassigned_at DATETIME NULL,
    unassigned_by INT NULL,
    notes TEXT NULL,
    CONSTRAINT fk_mna_order FOREIGN KEY (order_id) REFERENCES medication_orders(order_id) ON DELETE CASCADE,
    CONSTRAINT fk_mna_nurse FOREIGN KEY (nurse_id) REFERENCES users(user_id) ON DELETE CASCADE,
    CONSTRAINT fk_mna_doctor FOREIGN KEY (assigned_by_doctor_id) REFERENCES users(user_id) ON DELETE SET NULL,
    CONSTRAINT fk_mna_unassigned_by FOREIGN KEY (unassigned_by) REFERENCES users(user_id) ON DELETE SET NULL,
    UNIQUE KEY uq_active_order_nurse (order_id, nurse_id, active_unique_guard),
    INDEX idx_mna_order_status (order_id, assignment_status),
    INDEX idx_mna_nurse_status (nurse_id, assignment_status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Preserve and migrate existing single-nurse medication assignments idempotently
INSERT IGNORE INTO medication_nurse_assignments (order_id, nurse_id, assigned_by_doctor_id, assignment_status, notes)
SELECT mo.order_id, mo.assigned_nurse_id, mo.prescribed_by, 'active', 'Migrated from legacy medication_orders.assigned_nurse_id'
FROM medication_orders mo
JOIN users u ON mo.assigned_nurse_id = u.user_id
WHERE mo.assigned_nurse_id IS NOT NULL;

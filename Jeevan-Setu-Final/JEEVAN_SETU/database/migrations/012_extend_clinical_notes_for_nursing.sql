-- Extend clinical_notes for structured Nurse & Clinician documentation, drafts, and handover support
ALTER TABLE clinical_notes
  ADD COLUMN author_user_id INT NULL AFTER doctor_id,
  ADD COLUMN author_name VARCHAR(150) NULL AFTER author_user_id,
  ADD COLUMN author_role VARCHAR(30) NOT NULL DEFAULT 'nurse' AFTER author_name,
  ADD COLUMN note_type VARCHAR(80) NOT NULL DEFAULT 'General Nursing Note' AFTER author_role,
  ADD COLUMN status VARCHAR(20) NOT NULL DEFAULT 'final' AFTER note_type,
  ADD COLUMN is_important TINYINT(1) NOT NULL DEFAULT 0 AFTER status,
  ADD COLUMN structured_data TEXT NULL AFTER note_text,
  ADD COLUMN updated_at DATETIME NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP AFTER created_at;

CREATE INDEX idx_clinical_notes_patient_created ON clinical_notes (patient_id, created_at);
CREATE INDEX idx_clinical_notes_author_status ON clinical_notes (author_user_id, status);

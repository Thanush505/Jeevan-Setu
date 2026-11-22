"""
tests/test_medication_mar_backend.py — Isolated unit & integration tests for
Medication Orders + MAR Workflow (Checkpoint 2).

Uses in-memory fakes/mocks so zero dummy medication records are written to MySQL.
"""

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch
import pytest

from app import create_app
from services.medication_service import MedicationService


def _make_user(uid, role, name="Clinician"):
    return SimpleNamespace(
        id=uid,
        user_id=uid,
        role=role,
        full_name=name,
        is_active=True,
        permissions=['all'] if role == 'admin' else ['view_patients', 'record_vitals'],
    )


def _make_patient(pid=1, assigned_doctor=2, assigned_nurse=5, status='admitted'):
    return {
        'patient_id': pid,
        'name': f'Patient {pid}',
        'patient_code': f'UHID-2026-{pid:05d}',
        'ward_type': 'ICU',
        'bed_number': 'ICU-01',
        'status': status,
        'assigned_doctor': assigned_doctor,
        'assigned_nurse': assigned_nurse,
    }


def _make_order(order_id=10, patient_id=1, prescribed_by=2, assigned_nurse_id=5, status='active'):
    return {
        'order_id': order_id,
        'patient_id': patient_id,
        'prescribed_by': prescribed_by,
        'assigned_nurse_id': assigned_nurse_id,
        'medication_name': 'Amoxicillin',
        'dose': '500mg',
        'route': 'Oral',
        'frequency': 'Q8H',
        'start_datetime': datetime(2026, 11, 22, 8, 0, 0),
        'end_datetime': None,
        'instructions': 'Take after food',
        'status': status,
        'patient_name': f'Patient {patient_id}',
        'patient_code': f'UHID-2026-{patient_id:05d}',
        'ward_type': 'ICU',
        'bed_number': 'ICU-01',
        'patient_status': 'admitted',
        'patient_assigned_doctor': prescribed_by,
        'patient_assigned_nurse': assigned_nurse_id,
    }


@pytest.fixture
def app_client():
    app = create_app()
    app.config['TESTING'] = True
    return app.test_client()


class TestMedicationOrderLifecycleAndRBAC:
    def test_authorized_doctor_creates_order_ignoring_spoofed_prescriber(self):
        doc = _make_user(2, 'doctor', 'Dr. Mehta')
        patient = _make_patient(1, assigned_doctor=2, assigned_nurse=5)

        with patch('services.medication_service.Patient.get_by_id', return_value=patient), \
             patch('services.medication_service.db.execute_query', side_effect=[
                 [{'user_id': 5, 'full_name': 'Nurse Arun', 'role': 'nurse', 'is_active': True}],
                 [],  # _notify_dedup check
             ]), \
             patch('services.medication_service.MedicationOrderModel.create', side_effect=lambda **kw: {**kw, 'order_id': 101}) as mock_create, \
             patch('services.medication_service.AuditLog.log') as mock_audit, \
             patch('services.medication_service.Notification.create') as mock_notif:

            order, err = MedicationService.create_order({
                'patient_id': 1,
                'prescribed_by': 999,  # attempted spoofing
                'medication_name': 'Ceftriaxone',
                'dose': '1g',
                'route': 'IV',
                'frequency': 'Q12H',
            }, doc)

        assert err is None
        assert order['order_id'] == 101
        assert mock_create.call_args.kwargs['prescribed_by'] == 2
        mock_audit.assert_called_once()
        mock_notif.assert_called_once()

    def test_unauthorized_doctor_blocked_and_audited(self):
        other_doc = _make_user(3, 'doctor', 'Dr. Patel')
        patient = _make_patient(1, assigned_doctor=2, assigned_nurse=5)

        with patch('services.medication_service.Patient.get_by_id', return_value=patient), \
             patch('services.medication_service.AuditLog.log') as mock_audit:
            order, err = MedicationService.create_order({
                'patient_id': 1,
                'medication_name': 'Ceftriaxone',
                'dose': '1g',
                'route': 'IV',
                'frequency': 'Q12H',
            }, other_doc)

        assert order is None
        assert err[1] == 403
        assert mock_audit.call_args.args[0] == 'UNAUTHORIZED_MEDICATION_ACCESS'

    def test_invalid_order_dates_and_discharged_patient_rejected(self):
        doc = _make_user(2, 'doctor')
        admitted = _make_patient(1, assigned_doctor=2, status='admitted')
        discharged = _make_patient(1, assigned_doctor=2, status='discharged')

        with patch('services.medication_service.Patient.get_by_id', return_value=discharged):
            order, err = MedicationService.create_order({
                'patient_id': 1, 'medication_name': 'Med', 'dose': '10mg', 'route': 'PO', 'frequency': 'QD'
            }, doc)
        assert err[1] == 400

        with patch('services.medication_service.Patient.get_by_id', return_value=admitted):
            order, err = MedicationService.create_order({
                'patient_id': 1, 'medication_name': 'Med', 'dose': '10mg', 'route': 'PO', 'frequency': 'QD',
                'start_datetime': '2026-11-22 10:00:00',
                'end_datetime': '2026-11-22 09:00:00',
            }, doc)
        assert err[1] == 400

    def test_discontinued_order_cannot_be_modified_or_resumed(self):
        doc = _make_user(2, 'doctor')
        patient = _make_patient(1, assigned_doctor=2, assigned_nurse=5)
        disc_order = _make_order(10, status='discontinued')

        with patch('services.medication_service.MedicationOrderModel.get_by_id', return_value=disc_order), \
             patch('services.medication_service.Patient.get_by_id', return_value=patient):
            res, err = MedicationService.modify_order(10, {'dose': '1000mg'}, doc)
            assert res is None and err[1] == 400
            res2, err2 = MedicationService.transition_order_status(10, 'active', doc)
            assert res2 is None and err2[1] == 400


class TestNurseMARValidationAndAuthorization:
    def test_unauthorized_nurse_cannot_administer(self):
        other_nurse = _make_user(6, 'nurse', 'Nurse Priya')
        patient = _make_patient(1, assigned_doctor=2, assigned_nurse=5)
        order = _make_order(10, patient_id=1, assigned_nurse_id=5, status='active')

        with patch('services.medication_service.MedicationOrderModel.get_by_id', return_value=order), \
             patch('services.medication_service.Patient.get_by_id', return_value=patient), \
             patch('services.medication_service.AuditLog.log') as mock_audit:
            mar, err = MedicationService.record_mar({'order_id': 10}, other_nurse)

        assert mar is None
        assert err[1] == 403
        assert mock_audit.call_args.args[0] == 'UNAUTHORIZED_MEDICATION_ACCESS'

    @pytest.mark.parametrize('bad_status', ['pending', 'paused', 'completed', 'discontinued'])
    def test_non_active_orders_blocked_from_mar(self, bad_status):
        nurse = _make_user(5, 'nurse', 'Nurse Arun')
        patient = _make_patient(1, assigned_doctor=2, assigned_nurse=5)
        order = _make_order(10, patient_id=1, assigned_nurse_id=5, status=bad_status)

        with patch('services.medication_service.MedicationOrderModel.get_by_id', return_value=order), \
             patch('services.medication_service.Patient.get_by_id', return_value=patient):
            mar, err = MedicationService.record_mar({'order_id': 10}, nurse)

        assert mar is None
        assert err[1] == 400

    @pytest.mark.parametrize('exc_status', ['held', 'refused', 'omitted', 'delayed'])
    def test_exception_statuses_require_reason_and_notify_doctor(self, exc_status):
        nurse = _make_user(5, 'nurse', 'Nurse Arun')
        patient = _make_patient(1, assigned_doctor=2, assigned_nurse=5)
        order = _make_order(10, patient_id=1, assigned_nurse_id=5, status='active')

        with patch('services.medication_service.MedicationOrderModel.get_by_id', return_value=order), \
             patch('services.medication_service.Patient.get_by_id', return_value=patient):
            mar, err = MedicationService.record_mar({'order_id': 10, 'status': exc_status}, nurse)
            assert mar is None and err[1] == 400

        with patch('services.medication_service.MedicationOrderModel.get_by_id', return_value=order), \
             patch('services.medication_service.Patient.get_by_id', return_value=patient), \
             patch('services.medication_service.MedicationAdministrationModel.find_recent_duplicate', return_value=None), \
             patch('services.medication_service.MedicationAdministrationModel.create', side_effect=lambda **kw: {**kw, 'mar_id': 55, 'administered_by_name': 'Nurse Arun'}), \
             patch('services.medication_service.db.execute_query', return_value=[]), \
             patch('services.medication_service.AuditLog.log') as mock_audit, \
             patch('services.medication_service.Notification.create') as mock_notif:
            mar, err = MedicationService.record_mar({
                'order_id': 10,
                'status': exc_status,
                'reason_or_notes': 'Patient NPO / clinical reason',
            }, nurse)

        assert err is None
        assert mar['status'] == exc_status
        mock_audit.assert_called_once()
        assert mock_notif.call_args.kwargs['notif_type'] == 'alert'

    def test_duplicate_scheduled_slot_blocked(self):
        nurse = _make_user(5, 'nurse', 'Nurse Arun')
        patient = _make_patient(1, assigned_doctor=2, assigned_nurse=5)
        order = _make_order(10, patient_id=1, assigned_nurse_id=5, status='active')

        with patch('services.medication_service.MedicationOrderModel.get_by_id', return_value=order), \
             patch('services.medication_service.Patient.get_by_id', return_value=patient), \
             patch('services.medication_service.MedicationAdministrationModel.find_duplicate_slot', return_value={'mar_id': 1}), \
             patch('services.medication_service.AuditLog.log') as mock_audit:
            mar, err = MedicationService.record_mar({
                'order_id': 10,
                'scheduled_time': '2026-11-22 08:00:00',
                'actual_time': '2026-11-22 08:05:00',
            }, nurse)

        assert mar is None
        assert err[1] == 409
        assert mock_audit.call_args.args[0] == 'MEDICATION_DUPLICATE_MAR_ATTEMPT'

    def test_future_actual_time_rejected(self):
        nurse = _make_user(5, 'nurse', 'Nurse Arun')
        patient = _make_patient(1, assigned_doctor=2, assigned_nurse=5)
        order = _make_order(10, patient_id=1, assigned_nurse_id=5, status='active')
        future_time = (datetime.now() + timedelta(hours=2)).strftime('%Y-%m-%d %H:%M:%S')

        with patch('services.medication_service.MedicationOrderModel.get_by_id', return_value=order), \
             patch('services.medication_service.Patient.get_by_id', return_value=patient):
            mar, err = MedicationService.record_mar({'order_id': 10, 'actual_time': future_time}, nurse)

        assert mar is None and err[1] == 400

    def test_order_patient_mismatch_rejected_and_audited(self):
        nurse = _make_user(5, 'nurse', 'Nurse Arun')
        order = _make_order(10, patient_id=1, assigned_nurse_id=5, status='active')

        with patch('services.medication_service.MedicationOrderModel.get_by_id', return_value=order), \
             patch('services.medication_service.AuditLog.log') as mock_audit:
            mar, err = MedicationService.record_mar({'order_id': 10, 'patient_id': 999}, nurse)

        assert mar is None and err[1] == 400
        assert mock_audit.call_args.args[0] == 'UNAUTHORIZED_MEDICATION_ACCESS'


class TestRoutesAndLegacyTaskHardening:
    def test_nurse_cannot_create_prescription_via_api(self, app_client):
        nurse = _make_user(5, 'nurse', 'Nurse Arun')
        with patch('utils.decorators.get_current_authenticated_user', return_value=nurse):
            resp = app_client.post('/api/v1/medications/orders', json={
                'patient_id': 1, 'medication_name': 'Med', 'dose': '500mg', 'route': 'PO', 'frequency': 'QD'
            })
        assert resp.status_code == 403

    def test_legacy_administer_endpoint_requires_order_id_and_nurse(self, app_client):
        doc = _make_user(2, 'doctor', 'Dr. Mehta')
        with patch('utils.decorators.get_current_authenticated_user', return_value=doc):
            resp_doc = app_client.post('/alerts/api/medication/administer', json={'patient_id': 1, 'medication_name': 'Fake'})
        assert resp_doc.status_code == 403

        nurse = _make_user(5, 'nurse', 'Nurse Arun')
        with patch('utils.decorators.get_current_authenticated_user', return_value=nurse):
            resp_no_order = app_client.post('/alerts/api/medication/administer', json={'patient_id': 1, 'medication_name': 'Fake'})
        assert resp_no_order.status_code == 400

    def test_nurse_tasks_endpoint_does_not_fabricate_medications(self, app_client):
        nurse = _make_user(5, 'nurse', 'Nurse Arun')
        patient = _make_patient(1, assigned_doctor=2, assigned_nurse=5)

        with patch('utils.decorators.get_current_authenticated_user', return_value=nurse), \
             patch('routes.alert_routes.Patient.get_all', return_value=[patient]), \
             patch('services.medication_service.MedicationService.get_nurse_schedule', return_value=([], None)):
            resp = app_client.get('/alerts/api/today-tasks')

        assert resp.status_code == 200
        data = resp.get_json()
        assert data['success'] is True
        med_tasks = [t for t in data['data'] if t.get('action_type') == 'medication']
        assert med_tasks == []

import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from modules.analytics_engine import AnalyticsEngine


class TestDoctorDashboardSummary(unittest.TestCase):
    def test_icu_only_latest_records_and_bed_occupancy(self):
        # Mix of ICU and HDU patients; HDU must be excluded
        mock_admitted_rows = [
            {
                'patient_id': 1, 'name': 'ICU Stable', 'patient_code': 'U1',
                'bed_id': 400, 'bed_number': 'ICU-01',
                'patient_ward_type': 'ICU', 'ward_table_type': 'ICU',
                'latest_ews_id': 10, 'latest_ews_score': 1, 'latest_risk_level': 'LOW',
                'latest_rec_id': 20, 'rec_ews_id': 10,
                'recommendation_text': 'Fit for HDU Transfer', 'to_ward': 'HDU', 'rec_status': 'auto',
            },
            {
                'patient_id': 2, 'name': 'HDU Patient Excluded', 'patient_code': 'U2',
                'bed_id': 401, 'bed_number': 'HDU-01',
                'patient_ward_type': 'HDU', 'ward_table_type': 'HDU',
                'latest_ews_id': 11, 'latest_ews_score': 9, 'latest_risk_level': 'CRITICAL',
                'latest_rec_id': 21, 'rec_ews_id': 11,
                'recommendation_text': 'Keep in ICU', 'to_ward': 'ICU', 'rec_status': 'auto',
            },
            {
                'patient_id': 3, 'name': 'ICU Borderline Fallback', 'patient_code': 'U3',
                'bed_id': 402, 'bed_number': 'ICU-02',
                'patient_ward_type': 'ICU', 'ward_table_type': 'ICU',
                'latest_ews_id': 15, 'latest_ews_score': 4, 'latest_risk_level': 'MEDIUM',
                'latest_rec_id': 18, 'rec_ews_id': 12,  # Superseded by newer EWS 15 -> uses evaluate_decision(4) => RE_EVALUATE
                'recommendation_text': 'Fit for HDU Transfer', 'to_ward': 'HDU', 'rec_status': 'auto',
            },
            {
                'patient_id': 4, 'name': 'ICU Critical', 'patient_code': 'U4',
                'bed_id': 403, 'bed_number': 'ICU-03',
                'patient_ward_type': 'ICU', 'ward_table_type': 'ICU',
                'latest_ews_id': 16, 'latest_ews_score': 8, 'latest_risk_level': 'CRITICAL',
                'latest_rec_id': 25, 'rec_ews_id': 16,
                'recommendation_text': 'Keep in ICU', 'to_ward': 'ICU', 'rec_status': 'auto',
            },
            {
                'patient_id': 5, 'name': 'ICU Missing EWS', 'patient_code': 'U5',
                'bed_id': 404, 'bed_number': 'ICU-04',
                'patient_ward_type': 'ICU', 'ward_table_type': 'ICU',
                'latest_ews_id': None, 'latest_ews_score': None, 'latest_risk_level': None,
                'latest_rec_id': None, 'rec_ews_id': None,
                'recommendation_text': None, 'to_ward': None, 'rec_status': None,
            },
        ]

        mock_active_icu_beds = [
            {'bed_id': 1, 'status': 'occupied'},
            {'bed_id': 2, 'status': 'occupied'},
            {'bed_id': 3, 'status': 'occupied'},
            {'bed_id': 4, 'status': 'occupied'},
            {'bed_id': 5, 'status': 'available'},
            {'bed_id': 6, 'status': 'available'},
            {'bed_id': 7, 'status': 'reserved'},
            {'bed_id': 8, 'status': 'available'},
            {'bed_id': 9, 'status': 'maintenance'},  # Non-operational -> excluded from denominator
        ]

        with patch('modules.analytics_engine.db.execute_query', return_value=mock_admitted_rows), \
             patch('modules.analytics_engine.Bed.get_all', return_value=mock_active_icu_beds):
            summary = AnalyticsEngine.get_doctor_dashboard_summary()

        self.assertEqual(summary['total_icu_patients'], 4)
        self.assertEqual(summary['transfer_ready']['count'], 1)
        self.assertEqual(summary['transfer_ready']['pct'], 25.0)
        self.assertEqual(summary['re_evaluate']['count'], 2)  # Patient 3 (EWS=4) + Patient 5 (missing EWS)
        self.assertEqual(summary['re_evaluate']['pct'], 50.0)
        self.assertEqual(summary['not_transferable']['count'], 1)
        self.assertEqual(summary['not_transferable']['pct'], 25.0)
        # Average EWS of eligible ICU patients (1, 4, 8) = 13 / 3 = 4.3 (excludes HDU=9 and missing=None)
        self.assertEqual(summary['average_ews']['score'], 4.3)
        self.assertEqual(summary['average_ews']['evaluated_icu_patients'], 3)
        # Operational ICU beds = 8 (9 active - 1 maintenance); 4 occupied => 50.0%
        self.assertEqual(summary['icu_occupancy']['occupied_beds'], 4)
        self.assertEqual(summary['icu_occupancy']['available_beds'], 3)
        self.assertEqual(summary['icu_occupancy']['reserved_beds'], 1)
        self.assertEqual(summary['icu_occupancy']['total_operational_beds'], 8)
        self.assertEqual(summary['icu_occupancy']['occupancy_pct'], 50.0)


if __name__ == '__main__':
    unittest.main()

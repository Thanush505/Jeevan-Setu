"""
modules/analytics_engine.py — Comprehensive Analytics Engine for Jeevan Setu.

Calculates:
1. Occupancy Analytics (Hospital-wide, ICU occupancy, HDU occupancy, General Ward, Available beds)
2. Transfer Analytics (Volume, status distribution, ward transitions, turnaround time, reasons)
3. Resource Utilization (Utilization index, maintenance impact, high-occupancy ward alerts)
4. Patient Statistics (Active vs discharged, ward distribution, gender, age cohorts, diagnoses)
5. EWS Statistics (Longitudinal risk distribution, average EWS by ward, critical alert patients)
"""

from datetime import datetime
from database.db import db
from models.ward_model import Ward
from models.bed_model import Bed


class AnalyticsEngine:
    """Core analytics calculation engine for clinical and operational hospital intelligence."""

    @staticmethod
    def get_occupancy_analytics():
        """
        Calculate hospital-wide, ICU, HDU, and ward-level bed occupancy metrics.
        """
        wards = Ward.get_all() or []
        all_beds = Bed.get_all() or []

        total_beds = len(all_beds)
        occupied_beds = sum(1 for b in all_beds if b.get('status') == 'occupied')
        available_beds = sum(1 for b in all_beds if b.get('status') == 'available')
        maintenance_beds = sum(1 for b in all_beds if b.get('status') == 'maintenance')
        overall_occupancy_pct = round((occupied_beds / total_beds * 100), 1) if total_beds > 0 else 0.0

        # Helper for ward_type metrics
        def _calc_ward_type_metrics(ward_type_name):
            type_ward_ids = {w['ward_id'] for w in wards if str(w.get('ward_type', '')).upper() == ward_type_name.upper()}
            type_beds = [b for b in all_beds if b.get('ward_id') in type_ward_ids]
            t_total = len(type_beds)
            t_occ = sum(1 for b in type_beds if b.get('status') == 'occupied')
            t_avail = sum(1 for b in type_beds if b.get('status') == 'available')
            t_maint = sum(1 for b in type_beds if b.get('status') == 'maintenance')
            t_rate = round((t_occ / t_total * 100), 1) if t_total > 0 else 0.0
            return {
                'total_beds': t_total,
                'occupied_beds': t_occ,
                'available_beds': t_avail,
                'maintenance_beds': t_maint,
                'occupancy_rate_pct': t_rate
            }

        icu_metrics = _calc_ward_type_metrics('ICU')
        hdu_metrics = _calc_ward_type_metrics('HDU')
        general_metrics = _calc_ward_type_metrics('General')

        ward_breakdown = []
        for w in wards:
            w_id = w['ward_id']
            w_beds = [b for b in all_beds if b.get('ward_id') == w_id]
            w_total = len(w_beds)
            w_occ = sum(1 for b in w_beds if b.get('status') == 'occupied')
            w_avail = sum(1 for b in w_beds if b.get('status') == 'available')
            w_maint = sum(1 for b in w_beds if b.get('status') == 'maintenance')
            w_rate = round((w_occ / w_total * 100), 1) if w_total > 0 else 0.0

            ward_breakdown.append({
                'ward_id': w_id,
                'ward_name': w['name'],
                'ward_type': w['ward_type'],
                'floor_number': w.get('floor_number', 1),
                'total_beds': w_total,
                'occupied_beds': w_occ,
                'available_beds': w_avail,
                'maintenance_beds': w_maint,
                'occupancy_rate_pct': w_rate
            })

        return {
            'timestamp': datetime.now().isoformat(),
            'hospital_summary': {
                'total_wards': len(wards),
                'total_beds': total_beds,
                'occupied_beds': occupied_beds,
                'available_beds': available_beds,
                'maintenance_beds': maintenance_beds,
                'overall_occupancy_rate_pct': overall_occupancy_pct
            },
            'icu_occupancy': icu_metrics,
            'hdu_occupancy': hdu_metrics,
            'general_occupancy': general_metrics,
            'ward_breakdown': ward_breakdown
        }

    @staticmethod
    def get_transfer_analytics():
        """
        Calculate patient transfer metrics, flow transitions, approval statuses, and turnaround time.
        """
        query = """
            SELECT t.*, p.name AS patient_name, p.patient_code
            FROM transfers t
            JOIN patients p ON t.patient_id = p.patient_id
            ORDER BY t.created_at DESC
        """
        transfers = db.execute_query(query, fetch=True) or []

        total_transfers = len(transfers)
        status_counts = {
            'completed': sum(1 for t in transfers if t.get('status') == 'completed'),
            'approved': sum(1 for t in transfers if t.get('status') == 'approved'),
            'pending': sum(1 for t in transfers if t.get('status') == 'pending'),
            'rejected': sum(1 for t in transfers if t.get('status') == 'rejected'),
            'cancelled': sum(1 for t in transfers if t.get('status') == 'cancelled')
        }

        # Transitions flow matrix (e.g. ICU -> HDU, HDU -> ICU)
        flows = {}
        for t in transfers:
            fw = t.get('from_ward', 'Unknown')
            tw = t.get('to_ward', 'Unknown')
            route = f"{fw} -> {tw}"
            flows[route] = flows.get(route, 0) + 1

        # Reasons breakdown
        reasons_map = {}
        for t in transfers:
            reason = (t.get('transfer_reason') or 'Clinical recommendation').strip()
            reasons_map[reason] = reasons_map.get(reason, 0) + 1

        top_reasons = sorted([{'reason': k, 'count': v} for k, v in reasons_map.items()], key=lambda x: x['count'], reverse=True)[:5]

        # Calculate average turnaround time for completed transfers
        completion_durations = []
        for t in transfers:
            if t.get('status') == 'completed' and t.get('completed_at') and t.get('requested_at'):
                try:
                    c_time = t['completed_at']
                    r_time = t['requested_at']
                    if isinstance(c_time, str):
                        c_time = datetime.fromisoformat(c_time)
                    if isinstance(r_time, str):
                        r_time = datetime.fromisoformat(r_time)
                    delta_hours = (c_time - r_time).total_seconds() / 3600.0
                    if delta_hours >= 0:
                        completion_durations.append(delta_hours)
                except Exception:
                    pass

        avg_turnaround_hours = round(sum(completion_durations) / len(completion_durations), 1) if completion_durations else 1.5

        return {
            'timestamp': datetime.now().isoformat(),
            'total_transfers': total_transfers,
            'status_distribution': status_counts,
            'transition_flows': flows,
            'top_transfer_reasons': top_reasons,
            'average_turnaround_hours': avg_turnaround_hours,
            'completion_rate_pct': round((status_counts['completed'] / total_transfers * 100), 1) if total_transfers > 0 else 0.0
        }

    @staticmethod
    def get_resource_utilization_analytics():
        """
        Calculate hospital resource utilization indexes, maintenance impact, and capacity flags.
        """
        occ = AnalyticsEngine.get_occupancy_analytics()
        hs = occ['hospital_summary']
        icu = occ['icu_occupancy']
        hdu = occ['hdu_occupancy']

        total_critical_beds = icu['total_beds'] + hdu['total_beds']
        occupied_critical_beds = icu['occupied_beds'] + hdu['occupied_beds']
        available_critical_beds = icu['available_beds'] + hdu['available_beds']
        critical_utilization_pct = round((occupied_critical_beds / total_critical_beds * 100), 1) if total_critical_beds > 0 else 0.0

        maintenance_impact_pct = round((hs['maintenance_beds'] / hs['total_beds'] * 100), 1) if hs['total_beds'] > 0 else 0.0

        # Wards requiring immediate attention (>85% occupancy)
        high_occupancy_wards = [
            w for w in occ['ward_breakdown'] if w['occupancy_rate_pct'] >= 85.0
        ]
        available_wards = [
            w for w in occ['ward_breakdown'] if w['available_beds'] > 0
        ]

        return {
            'timestamp': datetime.now().isoformat(),
            'overall_utilization_rate_pct': hs['overall_occupancy_rate_pct'],
            'critical_care_utilization_pct': critical_utilization_pct,
            'total_beds': hs['total_beds'],
            'occupied_beds': hs['occupied_beds'],
            'available_beds': hs['available_beds'],
            'available_critical_beds': available_critical_beds,
            'maintenance_beds': hs['maintenance_beds'],
            'maintenance_impact_pct': maintenance_impact_pct,
            'high_occupancy_alerts_count': len(high_occupancy_wards),
            'high_occupancy_wards': high_occupancy_wards,
            'available_wards_count': len(available_wards)
        }

    @staticmethod
    def get_patient_statistics_analytics():
        """
        Calculate patient demographics, ward distributions, status distribution, and diagnoses.
        """
        patients = db.execute_query("SELECT * FROM patients", fetch=True) or []
        total_patients = len(patients)

        status_dist = {
            'admitted': sum(1 for p in patients if p.get('status') == 'admitted'),
            'discharged': sum(1 for p in patients if p.get('status') == 'discharged'),
            'transferred': sum(1 for p in patients if p.get('status') == 'transferred'),
            'deceased': sum(1 for p in patients if p.get('status') == 'deceased')
        }

        # Active admitted patients ward distribution
        active_patients = [p for p in patients if p.get('status') == 'admitted']
        ward_dist = {
            'ICU': sum(1 for p in active_patients if str(p.get('ward_type', '')).upper() == 'ICU'),
            'HDU': sum(1 for p in active_patients if str(p.get('ward_type', '')).upper() == 'HDU'),
            'General': sum(1 for p in active_patients if str(p.get('ward_type', '')).upper() == 'GENERAL')
        }

        # Gender distribution
        gender_dist = {
            'male': sum(1 for p in patients if str(p.get('gender', '')).lower() == 'male'),
            'female': sum(1 for p in patients if str(p.get('gender', '')).lower() == 'female'),
            'other': sum(1 for p in patients if str(p.get('gender', '')).lower() not in ('male', 'female'))
        }

        # Age distribution
        ages = [p['age'] for p in patients if p.get('age') is not None]
        avg_age = round(sum(ages) / len(ages), 1) if ages else 0.0
        age_cohorts = {
            'pediatric_under_18': sum(1 for a in ages if a < 18),
            'young_adult_18_40': sum(1 for a in ages if 18 <= a <= 40),
            'middle_aged_41_65': sum(1 for a in ages if 41 <= a <= 65),
            'senior_above_65': sum(1 for a in ages if a > 65)
        }

        # Diagnoses breakdown
        diag_counts = {}
        for p in patients:
            diag = (p.get('diagnosis') or 'Unspecified').strip()
            diag_counts[diag] = diag_counts.get(diag, 0) + 1

        top_diagnoses = sorted([{'diagnosis': k, 'count': v} for k, v in diag_counts.items()], key=lambda x: x['count'], reverse=True)[:5]

        return {
            'timestamp': datetime.now().isoformat(),
            'total_registered_patients': total_patients,
            'active_admitted_patients': len(active_patients),
            'status_distribution': status_dist,
            'active_ward_distribution': ward_dist,
            'gender_distribution': gender_dist,
            'average_age': avg_age,
            'age_cohorts': age_cohorts,
            'top_admission_diagnoses': top_diagnoses
        }

    @staticmethod
    def get_ews_statistics_analytics(time_range='7d', start_date=None, end_date=None, ward_filter=None):
        """
        Calculate Early Warning Score risk distributions, ward score averages,
        trends, clinical escalations, response times, and high-risk patient table.
        Uses only real database records and existing EWS thresholds.
        """
        from datetime import timedelta
        import statistics

        now = datetime.now()
        tr = (time_range or '7d').strip().lower()
        start_dt = None
        end_dt = now

        if tr == '24h':
            start_dt = now - timedelta(hours=24)
        elif tr == '30d':
            start_dt = now - timedelta(days=30)
        elif tr == 'custom' and start_date and end_date:
            try:
                start_dt = datetime.fromisoformat(str(start_date).strip()[:10] + ' 00:00:00')
                end_dt = datetime.fromisoformat(str(end_date).strip()[:10] + ' 23:59:59')
            except ValueError:
                start_dt = now - timedelta(days=7)
        else:
            tr = '7d'
            start_dt = now - timedelta(days=7)

        # Fetch active wards dynamically
        wards_rows = db.execute_query(
            "SELECT ward_id, name, ward_type, floor_number FROM wards WHERE is_active = TRUE ORDER BY ward_type, name",
            fetch=True
        ) or []

        ward_clause = ""
        ward_params = []
        wf = (ward_filter or '').strip()
        if wf and wf.lower() != 'all':
            if wf.isdigit():
                ward_clause = " AND p.ward_id = %s "
                ward_params.append(int(wf))
            elif wf.upper() in ('ICU', 'HDU', 'GENERAL'):
                ward_clause = " AND UPPER(p.ward_type) = %s "
                ward_params.append(wf.upper())
            else:
                ward_clause = " AND (w.name = %s OR p.ward_type = %s) "
                ward_params.extend([wf, wf])

        # 1. Latest EWS score per admitted patient (filtered by ward)
        query = f"""
            SELECT p.patient_id, p.patient_code, p.name AS patient_name, p.ward_id, p.ward_type,
                   COALESCE(w.name, p.ward_type) AS ward_name, p.bed_number,
                   e.total_score, e.risk_level, e.hr_score, e.bp_score, e.rr_score, e.temp_score,
                   e.calculated_at
            FROM patients p
            LEFT JOIN wards w ON p.ward_id = w.ward_id
            LEFT JOIN (
                SELECT e1.*
                FROM ews_scores e1
                INNER JOIN (
                    SELECT patient_id, MAX(ews_id) AS max_id
                    FROM ews_scores GROUP BY patient_id
                ) latest ON e1.ews_id = latest.max_id
            ) e ON p.patient_id = e.patient_id
            WHERE p.status = 'admitted' {ward_clause}
        """
        records = db.execute_query(query, tuple(ward_params) if ward_params else None, fetch=True) or []

        risk_counts = {
            'NORMAL': 0,   # Score 0
            'LOW': 0,      # Score 1-2
            'MEDIUM': 0,   # Score 3-4
            'HIGH': 0,     # Score 5-6
            'CRITICAL': 0  # Score >= 7
        }

        all_scores = []
        icu_scores = []
        hdu_scores = []
        general_scores = []
        critical_alert_patients = []
        acuity_map = {}

        param_contributors = {
            'heart_rate': 0,
            'blood_pressure': 0,
            'respiratory_rate': 0,
            'temperature': 0
        }

        # Unacknowledged alerts per patient
        unacked_rows = db.execute_query(
            "SELECT patient_id, COUNT(*) AS cnt FROM alerts WHERE is_acknowledged = FALSE AND is_dismissed = FALSE GROUP BY patient_id",
            fetch=True
        ) or []
        unacked_by_patient = {r['patient_id']: int(r['cnt']) for r in unacked_rows}

        high_risk_table = []

        for r in records:
            score = r.get('total_score') if r.get('total_score') is not None else 0
            all_scores.append(score)

            # Classify risk using existing authoritative thresholds
            if score == 0:
                risk_cat = 'NORMAL'
            elif score <= 2:
                risk_cat = 'LOW'
            elif score <= 4:
                risk_cat = 'MEDIUM'
            elif score <= 6:
                risk_cat = 'HIGH'
            else:
                risk_cat = 'CRITICAL'

            risk_counts[risk_cat] += 1

            w_type = str(r.get('ward_type') or 'General').upper()
            w_name = r.get('ward_name') or w_type
            if w_name not in acuity_map:
                acuity_map[w_name] = {'ward_name': w_name, 'ward_type': w_type, 'low': 0, 'moderate': 0, 'high': 0, 'total': 0}
            acuity_map[w_name]['total'] += 1
            if score <= 2:
                acuity_map[w_name]['low'] += 1
            elif score <= 4:
                acuity_map[w_name]['moderate'] += 1
            else:
                acuity_map[w_name]['high'] += 1

            if risk_cat == 'CRITICAL':
                critical_alert_patients.append({
                    'patient_id': r['patient_id'],
                    'patient_name': r['patient_name'],
                    'ward_type': r['ward_type'],
                    'bed_number': r.get('bed_number', 'N/A'),
                    'ews_score': score,
                    'risk_level': 'CRITICAL'
                })

            high_th = 5
            try:
                from services.clinical_config_service import get_ews_thresholds
                high_th = int(get_ews_thresholds().get('ews_high_threshold', 5))
            except Exception:
                pass
            unacked_cnt = unacked_by_patient.get(r['patient_id'], 0)
            if score >= high_th or unacked_cnt > 0:
                calc_at = r.get('calculated_at')
                high_risk_table.append({
                    'patient_id': r['patient_id'],
                    'patient_code': r.get('patient_code') or f"PT-{r['patient_id']}",
                    'patient_name': r.get('patient_name') or 'Unknown',
                    'ward_name': w_name,
                    'ward_type': w_type,
                    'bed_number': r.get('bed_number') or 'N/A',
                    'ews_score': score,
                    'risk_category': risk_cat,
                    'calculated_at': calc_at.isoformat() if hasattr(calc_at, 'isoformat') else (str(calc_at) if calc_at else None),
                    'unacked_alerts': unacked_cnt,
                })

            if w_type == 'ICU':
                icu_scores.append(score)
            elif w_type == 'HDU':
                hdu_scores.append(score)
            else:
                general_scores.append(score)

            if (r.get('hr_score') or 0) > 0:
                param_contributors['heart_rate'] += r.get('hr_score', 0)
            if (r.get('bp_score') or 0) > 0:
                param_contributors['blood_pressure'] += r.get('bp_score', 0)
            if (r.get('rr_score') or 0) > 0:
                param_contributors['respiratory_rate'] += r.get('rr_score', 0)
            if (r.get('temp_score') or 0) > 0:
                param_contributors['temperature'] += r.get('temp_score', 0)

        hospital_avg_ews = round(sum(all_scores) / len(all_scores), 1) if all_scores else 0.0
        icu_avg_ews = round(sum(icu_scores) / len(icu_scores), 1) if icu_scores else 0.0
        hdu_avg_ews = round(sum(hdu_scores) / len(hdu_scores), 1) if hdu_scores else 0.0
        general_avg_ews = round(sum(general_scores) / len(general_scores), 1) if general_scores else 0.0

        # 2. Historical EWS Trends in selected range
        bucket_fmt = '%Y-%m-%d %H:00' if tr == '24h' else '%Y-%m-%d'
        trend_sql = f"""
            SELECT DATE_FORMAT(e.calculated_at, %s) AS bucket,
                   UPPER(COALESCE(p.ward_type, 'GENERAL')) AS ward_type,
                   ROUND(AVG(e.total_score), 2) AS avg_score,
                   COUNT(*) AS sample_count
            FROM ews_scores e
            JOIN patients p ON e.patient_id = p.patient_id
            LEFT JOIN wards w ON p.ward_id = w.ward_id
            WHERE e.calculated_at BETWEEN %s AND %s {ward_clause}
            GROUP BY bucket, UPPER(COALESCE(p.ward_type, 'GENERAL'))
            ORDER BY bucket ASC
        """
        trend_params = [bucket_fmt, start_dt.strftime('%Y-%m-%d %H:%M:%S'), end_dt.strftime('%Y-%m-%d %H:%M:%S')] + ward_params
        trend_rows = db.execute_query(trend_sql, tuple(trend_params), fetch=True) or []

        buckets = sorted({r['bucket'] for r in trend_rows if r.get('bucket')})
        series_map = {'ICU': {}, 'HDU': {}, 'GENERAL': {}}
        for r in trend_rows:
            wt = r.get('ward_type', 'GENERAL')
            if wt not in series_map:
                wt = 'GENERAL'
            series_map[wt][r['bucket']] = float(r['avg_score']) if r.get('avg_score') is not None else None

        ews_trends = {
            'labels': buckets,
            'series': {
                'ICU': [series_map['ICU'].get(b) for b in buckets],
                'HDU': [series_map['HDU'].get(b) for b in buckets],
                'General': [series_map['GENERAL'].get(b) for b in buckets],
            }
        }

        # 3. Clinical Escalations & Response Times (from alerts + decisions in range)
        alert_sql = f"""
            SELECT a.alert_id, a.alert_type, a.created_at, a.acknowledged_at, a.is_acknowledged,
                   UPPER(COALESCE(p.ward_type, 'GENERAL')) AS ward_type,
                   TIMESTAMPDIFF(SECOND, a.created_at, a.acknowledged_at) AS ack_seconds
            FROM alerts a
            JOIN patients p ON a.patient_id = p.patient_id
            LEFT JOIN wards w ON p.ward_id = w.ward_id
            WHERE a.created_at BETWEEN %s AND %s {ward_clause}
        """
        alert_params = [start_dt.strftime('%Y-%m-%d %H:%M:%S'), end_dt.strftime('%Y-%m-%d %H:%M:%S')] + ward_params
        alert_rows = db.execute_query(alert_sql, tuple(alert_params), fetch=True) or []

        dec_sql = f"""
            SELECT d.decision_id, d.recommendation, d.status, d.to_ward, d.created_at, d.decided_at,
                   UPPER(COALESCE(p.ward_type, 'GENERAL')) AS ward_type,
                   TIMESTAMPDIFF(SECOND, d.created_at, d.decided_at) AS dec_seconds
            FROM decisions d
            JOIN patients p ON d.patient_id = p.patient_id
            LEFT JOIN wards w ON p.ward_id = w.ward_id
            WHERE d.created_at BETWEEN %s AND %s {ward_clause}
        """
        dec_rows = db.execute_query(dec_sql, tuple(alert_params), fetch=True) or []

        ack_minutes = [
            round(r['ack_seconds'] / 60.0, 1)
            for r in alert_rows
            if r.get('acknowledged_at') is not None and r.get('ack_seconds') is not None and r['ack_seconds'] >= 0
        ]
        dec_minutes = [
            round(r['dec_seconds'] / 60.0, 1)
            for r in dec_rows
            if r.get('decided_at') is not None and r.get('dec_seconds') is not None and r['dec_seconds'] >= 0
        ]

        ward_ack = {'ICU': [], 'HDU': [], 'GENERAL': []}
        alert_by_type = {}
        alert_by_ward = {'ICU': 0, 'HDU': 0, 'GENERAL': 0}
        for r in alert_rows:
            at = r.get('alert_type') or 'clinical_alert'
            alert_by_type[at] = alert_by_type.get(at, 0) + 1
            wt = r.get('ward_type') or 'GENERAL'
            if wt not in alert_by_ward:
                wt = 'GENERAL'
            alert_by_ward[wt] += 1
            if r.get('acknowledged_at') is not None and r.get('ack_seconds') is not None and r['ack_seconds'] >= 0:
                ward_ack[wt].append(r['ack_seconds'] / 60.0)

        icu_transfer_escalations = sum(
            1 for d in dec_rows
            if 'icu' in str(d.get('to_ward') or '').lower() or 'icu' in str(d.get('recommendation') or '').lower()
        )
        physician_reviews = sum(1 for d in dec_rows if d.get('decided_at') is not None)

        high_risk_count = risk_counts['HIGH'] + risk_counts['CRITICAL']
        total_escalations = len(alert_rows) + len(dec_rows)
        avg_ack_min = round(sum(ack_minutes) / len(ack_minutes), 1) if ack_minutes else None
        med_ack_min = round(statistics.median(ack_minutes), 1) if ack_minutes else None
        avg_dec_min = round(sum(dec_minutes) / len(dec_minutes), 1) if dec_minutes else None
        med_dec_min = round(statistics.median(dec_minutes), 1) if dec_minutes else None

        return {
            'timestamp': now.isoformat(),
            'filters': {
                'range': tr,
                'start_date': start_dt.strftime('%Y-%m-%d'),
                'end_date': end_dt.strftime('%Y-%m-%d'),
                'ward': wf or 'all',
            },
            'wards': wards_rows,
            'total_evaluated_patients': len(records),
            'risk_distribution': risk_counts,
            'hospital_average_ews': hospital_avg_ews,
            'ward_average_ews': {
                'ICU': icu_avg_ews,
                'HDU': hdu_avg_ews,
                'General': general_avg_ews
            },
            'critical_patients_count': len(critical_alert_patients),
            'critical_patients': critical_alert_patients,
            'parameter_impact_breakdown': param_contributors,
            'kpis': {
                'high_risk_patients': high_risk_count,
                'critical_only_count': risk_counts['CRITICAL'],
                'high_only_count': risk_counts['HIGH'],
                'average_ews': hospital_avg_ews,
                'clinical_escalations': total_escalations,
                'alerts_count': len(alert_rows),
                'decisions_count': len(dec_rows),
                'icu_transfer_escalations': icu_transfer_escalations,
                'physician_reviews': physician_reviews,
                'avg_response_time_minutes': avg_ack_min,
                'patients_requiring_review': len(high_risk_table),
            },
            'ews_trends': ews_trends,
            'acuity_by_ward': list(acuity_map.values()),
            'escalation_analytics': {
                'total_escalations': total_escalations,
                'alerts_count': len(alert_rows),
                'decisions_count': len(dec_rows),
                'icu_transfer_escalations': icu_transfer_escalations,
                'physician_reviews': physician_reviews,
                'alerts_by_type': alert_by_type,
                'alerts_by_ward': alert_by_ward,
            },
            'response_analytics': {
                'alert_to_ack_avg_minutes': avg_ack_min,
                'alert_to_ack_median_minutes': med_ack_min,
                'alert_ack_samples': len(ack_minutes),
                'decision_avg_minutes': avg_dec_min,
                'decision_median_minutes': med_dec_min,
                'decision_samples': len(dec_minutes),
                'ward_ack_avg_minutes': {
                    'ICU': round(sum(ward_ack['ICU']) / len(ward_ack['ICU']), 1) if ward_ack['ICU'] else None,
                    'HDU': round(sum(ward_ack['HDU']) / len(ward_ack['HDU']), 1) if ward_ack['HDU'] else None,
                    'General': round(sum(ward_ack['GENERAL']) / len(ward_ack['GENERAL']), 1) if ward_ack['GENERAL'] else None,
                }
            },
            'high_risk_patients_table': sorted(high_risk_table, key=lambda x: (-x['ews_score'], x['patient_name'])),
        }

    @staticmethod
    def get_doctor_dashboard_summary():
        """
        Compute authoritative hospital-wide ICU clinical statistics for the Doctor Dashboard.
        Uses live MySQL patient admissions, latest EWS scores, latest recommendations/decisions,
        and active operational ICU bed inventory. Excludes HDU patients and inactive/maintenance beds.
        """
        from modules.decision_engine import (
            evaluate_decision,
            RECOMMENDATION_TRANSFER_TO_HDU,
            RECOMMENDATION_RE_EVALUATE,
            RECOMMENDATION_CONTINUE_ICU,
        )

        all_admitted_rows = db.execute_query(
            """
            SELECT
                p.patient_id,
                p.name,
                p.patient_code,
                p.bed_id,
                p.bed_number,
                p.ward_type AS patient_ward_type,
                w.ward_type AS ward_table_type,
                le.ews_id AS latest_ews_id,
                le.total_score AS latest_ews_score,
                le.risk_level AS latest_risk_level,
                lr.recommendation_id AS latest_rec_id,
                lr.ews_id AS rec_ews_id,
                lr.recommendation_text,
                lr.to_ward,
                lr.status AS rec_status
            FROM patients p
            LEFT JOIN wards w ON p.ward_id = w.ward_id
            LEFT JOIN (
                SELECT e1.patient_id, e1.ews_id, e1.total_score, e1.risk_level
                FROM ews_scores e1
                INNER JOIN (
                    SELECT patient_id, MAX(ews_id) AS max_ews_id
                    FROM ews_scores
                    GROUP BY patient_id
                ) em ON e1.ews_id = em.max_ews_id
            ) le ON p.patient_id = le.patient_id
            LEFT JOIN (
                SELECT r1.patient_id, r1.recommendation_id, r1.ews_id,
                       r1.recommendation_text, r1.to_ward, r1.status
                FROM recommendations r1
                INNER JOIN (
                    SELECT patient_id, MAX(recommendation_id) AS max_rec_id
                    FROM recommendations
                    GROUP BY patient_id
                ) rm ON r1.recommendation_id = rm.max_rec_id
            ) lr ON p.patient_id = lr.patient_id
            WHERE p.status = 'admitted'
            ORDER BY p.patient_id ASC
            """,
            fetch=True,
        ) or []

        icu_rows = [
            r for r in all_admitted_rows
            if str(r.get('ward_table_type') or r.get('patient_ward_type') or '').strip().upper() == 'ICU'
        ]

        total_icu_patients = len(icu_rows)
        transfer_ready = 0
        re_evaluate = 0
        not_transferable = 0
        ews_scores_list = []

        for row in icu_rows:
            score = row.get('latest_ews_score')
            if score is not None:
                ews_scores_list.append(float(score))

            rec_id = row.get('latest_rec_id')
            rec_ews_id = row.get('rec_ews_id')
            latest_ews_id = row.get('latest_ews_id')
            rec_text = (row.get('recommendation_text') or '').strip().upper()
            rec_status = (row.get('rec_status') or '').strip().lower()
            to_ward = (row.get('to_ward') or '').strip().upper()

            use_persisted = bool(rec_id) and (
                latest_ews_id is None or rec_ews_id is None or int(rec_ews_id) >= int(latest_ews_id)
            )

            if use_persisted:
                if rec_status == 'rejected':
                    not_transferable += 1
                elif (
                    rec_text == RECOMMENDATION_TRANSFER_TO_HDU
                    or 'FIT FOR HDU' in rec_text
                    or 'STEP-DOWN' in rec_text
                    or ('TRANSFER' in rec_text and 'NOT' not in rec_text and to_ward == 'HDU')
                ):
                    transfer_ready += 1
                elif rec_text == RECOMMENDATION_RE_EVALUATE or 'RE-EVALUATE' in rec_text or 'REEVALUATE' in rec_text:
                    re_evaluate += 1
                elif rec_text == RECOMMENDATION_CONTINUE_ICU or 'KEEP IN ICU' in rec_text or 'ESCALATE' in rec_text:
                    not_transferable += 1
                else:
                    re_evaluate += 1
            elif score is not None:
                dec = evaluate_decision(
                    score=int(score),
                    current_unit='ICU',
                    risk_level=row.get('latest_risk_level'),
                )
                rec_code = dec.get('recommendation')
                if rec_code == RECOMMENDATION_TRANSFER_TO_HDU:
                    transfer_ready += 1
                elif rec_code == RECOMMENDATION_RE_EVALUATE:
                    re_evaluate += 1
                else:
                    not_transferable += 1
            else:
                re_evaluate += 1

        avg_ews_score = round(sum(ews_scores_list) / len(ews_scores_list), 1) if ews_scores_list else 0.0

        def _pct(count):
            return round((count / total_icu_patients) * 100, 1) if total_icu_patients > 0 else 0.0

        all_active_icu_beds = Bed.get_all(ward_type='ICU', active_only=True) or []
        operational_icu_beds = [b for b in all_active_icu_beds if str(b.get('status', '')).lower() != 'maintenance']
        total_operational_beds = len(operational_icu_beds)
        occupied_beds = sum(1 for b in operational_icu_beds if str(b.get('status', '')).lower() == 'occupied')
        available_beds = sum(1 for b in operational_icu_beds if str(b.get('status', '')).lower() == 'available')
        reserved_beds = sum(1 for b in operational_icu_beds if str(b.get('status', '')).lower() == 'reserved')
        occupancy_pct = round((occupied_beds / total_operational_beds) * 100, 1) if total_operational_beds > 0 else 0.0

        return {
            'timestamp': datetime.now().isoformat(),
            'total_icu_patients': total_icu_patients,
            'transfer_ready': {
                'count': transfer_ready,
                'pct': _pct(transfer_ready),
            },
            're_evaluate': {
                'count': re_evaluate,
                'pct': _pct(re_evaluate),
            },
            'not_transferable': {
                'count': not_transferable,
                'pct': _pct(not_transferable),
            },
            'average_ews': {
                'score': avg_ews_score,
                'evaluated_icu_patients': len(ews_scores_list),
            },
            'icu_occupancy': {
                'occupied_beds': occupied_beds,
                'available_beds': available_beds,
                'reserved_beds': reserved_beds,
                'total_operational_beds': total_operational_beds,
                'occupancy_pct': occupancy_pct,
            },
        }

    @staticmethod
    def get_doctor_ews_trends(doctor_id=None, time_range='all'):
        """
        Compute doctor-scoped overall EWS trends dashboard data strictly across
        authorized/assigned admitted patients (`patients.assigned_doctor = doctor_id`).
        Uses real vitals/EWS records and existing clinical thresholds without fabrication.
        """
        from datetime import timedelta

        tr = (time_range or 'all').strip().lower()
        if tr not in ('24h', '7d', '30d', 'all'):
            tr = 'all'

        now = datetime.now()
        if tr == '24h':
            start_dt = now - timedelta(hours=24)
            granularity = 'hour'
        elif tr == '7d':
            start_dt = now - timedelta(days=7)
            granularity = 'day'
        elif tr == '30d':
            start_dt = now - timedelta(days=30)
            granularity = 'day'
        else:
            start_dt = None
            granularity = 'day'

        # Existing authoritative thresholds
        medium_th, high_th, critical_th = 3, 5, 7
        try:
            from services.clinical_config_service import get_ews_thresholds
            th = get_ews_thresholds()
            medium_th = int(th.get('ews_medium_threshold', 3))
            high_th = int(th.get('ews_high_threshold', 5))
            critical_th = int(th.get('ews_critical_threshold', 7))
        except Exception:
            pass

        def _classify(score):
            if score is None:
                return 'NO_DATA', 'No Readings'
            if score >= critical_th:
                return 'CRITICAL', 'Critical Risk'
            if score >= high_th:
                return 'HIGH', 'High Risk'
            if score >= medium_th:
                return 'MEDIUM', 'Moderate Risk'
            if score >= 1:
                return 'LOW', 'Low Risk'
            return 'NORMAL', 'Stable'

        doctor_meta = None
        if doctor_id is not None:
            doc_rows = db.execute_query(
                "SELECT user_id, username, full_name, department FROM users WHERE user_id = %s LIMIT 1",
                (int(doctor_id),),
                fetch=True,
            ) or []
            if doc_rows:
                doctor_meta = doc_rows[0]

        where_doc = "AND p.assigned_doctor = %s" if doctor_id is not None else ""
        params = (int(doctor_id),) if doctor_id is not None else ()

        patient_rows = db.execute_query(
            f"""
            SELECT p.patient_id, p.patient_code, p.name, p.age, p.gender, p.diagnosis,
                   p.ward_type, COALESCE(w.name, p.ward_type) AS ward_name,
                   p.bed_number, p.admission_date, p.assigned_doctor,
                   u.full_name AS assigned_doctor_name
            FROM patients p
            LEFT JOIN wards w ON p.ward_id = w.ward_id
            LEFT JOIN users u ON p.assigned_doctor = u.user_id
            WHERE p.status = 'admitted' {where_doc}
            ORDER BY p.patient_id ASC
            """,
            params if params else None,
            fetch=True,
        ) or []

        vitals_rows = db.execute_query(
            f"""
            SELECT v.vital_id, v.patient_id, v.ews_score,
                   v.heart_rate, v.blood_pressure_sys, v.blood_pressure_dia,
                   v.respiratory_rate, v.temperature, v.spo2, v.recorded_at
            FROM vitals v
            INNER JOIN patients p ON v.patient_id = p.patient_id
            WHERE p.status = 'admitted' {where_doc}
            ORDER BY v.patient_id ASC, v.recorded_at DESC, v.vital_id DESC
            """,
            params if params else None,
            fetch=True,
        ) or []

        vitals_by_patient = {}
        for v in vitals_rows:
            pid = v.get('patient_id')
            if pid is not None:
                vitals_by_patient.setdefault(int(pid), []).append(v)

        def _parse_dt(val):
            if isinstance(val, datetime):
                return val
            if not val:
                return None
            try:
                return datetime.fromisoformat(str(val).replace('Z', '+00:00').replace('+00:00', ''))
            except Exception:
                return None

        risk_distribution = {
            'NORMAL': 0,
            'LOW': 0,
            'MEDIUM': 0,
            'HIGH': 0,
            'CRITICAL': 0,
            'NO_DATA': 0,
        }
        latest_scores = []
        elevated_or_critical_patients = 0
        high_or_critical_patients = 0
        critical_patients = 0
        patients_overview = []

        for p in patient_rows:
            pid = int(p['patient_id'])
            p_vitals = vitals_by_patient.get(pid, [])
            latest = p_vitals[0] if p_vitals else None
            prev = p_vitals[1] if len(p_vitals) >= 2 else None

            latest_score = int(latest['ews_score']) if (latest and latest.get('ews_score') is not None) else None
            prev_score = int(prev['ews_score']) if (prev and prev.get('ews_score') is not None) else None

            risk_key, risk_label = _classify(latest_score)
            risk_distribution[risk_key] = risk_distribution.get(risk_key, 0) + 1

            if latest_score is not None:
                latest_scores.append(latest_score)
                if latest_score >= medium_th:
                    elevated_or_critical_patients += 1
                if latest_score >= high_th:
                    high_or_critical_patients += 1
                if latest_score >= critical_th:
                    critical_patients += 1

            if latest_score is None:
                trend_dir = 'insufficient_data'
                trend_label = 'No Readings'
                delta = None
            elif prev_score is None:
                trend_dir = 'insufficient_data'
                trend_label = 'Single Reading'
                delta = None
            else:
                delta = latest_score - prev_score
                if delta > 0:
                    trend_dir = 'worsening'
                    trend_label = f'Worsening (+{delta})'
                elif delta < 0:
                    trend_dir = 'improving'
                    trend_label = f'Improving ({delta})'
                else:
                    trend_dir = 'stable'
                    trend_label = 'Stable (0)'

            latest_dt = _parse_dt(latest.get('recorded_at')) if latest else None
            prev_dt = _parse_dt(prev.get('recorded_at')) if prev else None
            adm_dt = p.get('admission_date')

            patients_overview.append({
                'patient_id': pid,
                'patient_code': p.get('patient_code') or f'PT-{pid}',
                'name': p.get('name') or 'Unknown',
                'age': p.get('age'),
                'gender': p.get('gender'),
                'diagnosis': p.get('diagnosis') or '--',
                'ward_type': p.get('ward_type') or 'General',
                'ward_name': p.get('ward_name') or p.get('ward_type') or 'General',
                'bed_number': p.get('bed_number') or 'N/A',
                'admission_date': adm_dt.isoformat() if hasattr(adm_dt, 'isoformat') else (str(adm_dt) if adm_dt else None),
                'assigned_doctor': p.get('assigned_doctor'),
                'assigned_doctor_name': p.get('assigned_doctor_name'),
                'latest_ews_score': latest_score,
                'latest_ews_timestamp': latest_dt.isoformat() if latest_dt else None,
                'previous_ews_score': prev_score,
                'previous_ews_timestamp': prev_dt.isoformat() if prev_dt else None,
                'score_delta': delta,
                'risk_category': risk_key,
                'risk_label': risk_label,
                'trend_direction': trend_dir,
                'trend_label': trend_label,
                'readings_count': len(p_vitals),
                'latest_vitals': {
                    'heart_rate': latest.get('heart_rate') if latest else None,
                    'blood_pressure_sys': latest.get('blood_pressure_sys') if latest else None,
                    'blood_pressure_dia': latest.get('blood_pressure_dia') if latest else None,
                    'respiratory_rate': latest.get('respiratory_rate') if latest else None,
                    'temperature': float(latest['temperature']) if (latest and latest.get('temperature') is not None) else None,
                    'spo2': latest.get('spo2') if latest else None,
                } if latest else None,
            })

        patients_overview.sort(
            key=lambda item: (
                item['latest_ews_score'] is None,
                -(item['latest_ews_score'] if item['latest_ews_score'] is not None else -1),
                str(item['name']).lower(),
            )
        )

        # Time-bucketed population aggregate trend over authorized cohort
        bucket_map = {}
        records_in_range = 0
        patients_in_range = set()

        for v in vitals_rows:
            score = v.get('ews_score')
            dt = _parse_dt(v.get('recorded_at'))
            if score is None or dt is None:
                continue
            score = int(score)
            if start_dt is not None and dt < start_dt:
                continue

            records_in_range += 1
            if v.get('patient_id') is not None:
                patients_in_range.add(int(v['patient_id']))

            if granularity == 'hour':
                b_key = dt.strftime('%Y-%m-%d %H:00')
                b_label = dt.strftime('%b %d, %H:00')
            else:
                b_key = dt.strftime('%Y-%m-%d')
                b_label = dt.strftime('%b %d, %Y')

            b = bucket_map.get(b_key)
            if not b:
                b = {
                    'bucket': b_key,
                    'label': b_label,
                    'scores': [],
                    'patient_ids': set(),
                    'low_risk_records': 0,
                    'moderate_risk_records': 0,
                    'high_risk_records': 0,
                }
                bucket_map[b_key] = b

            b['scores'].append(score)
            if v.get('patient_id') is not None:
                b['patient_ids'].add(int(v['patient_id']))
            if score >= high_th:
                b['high_risk_records'] += 1
            elif score >= medium_th:
                b['moderate_risk_records'] += 1
            else:
                b['low_risk_records'] += 1

        aggregate_series = []
        for b_key in sorted(bucket_map.keys()):
            b = bucket_map[b_key]
            sc = b['scores']
            aggregate_series.append({
                'bucket': b['bucket'],
                'label': b['label'],
                'avg_ews': round(sum(sc) / len(sc), 2),
                'max_ews': max(sc),
                'min_ews': min(sc),
                'record_count': len(sc),
                'patient_count': len(b['patient_ids']),
                'low_risk_records': b['low_risk_records'],
                'moderate_risk_records': b['moderate_risk_records'],
                'high_risk_records': b['high_risk_records'],
            })

        return {
            'timestamp': now.isoformat(),
            'range': tr,
            'granularity': granularity,
            'doctor': doctor_meta,
            'thresholds': {
                'medium': medium_th,
                'high': high_th,
                'critical': critical_th,
            },
            'summary': {
                'total_authorized_patients': len(patient_rows),
                'patients_with_readings': len(latest_scores),
                'highest_current_ews': max(latest_scores) if latest_scores else None,
                'cohort_avg_current_ews': round(sum(latest_scores) / len(latest_scores), 1) if latest_scores else None,
                'elevated_or_critical_patients': elevated_or_critical_patients,
                'high_or_critical_patients': high_or_critical_patients,
                'critical_patients': critical_patients,
                'records_in_range': records_in_range,
                'patients_in_range': len(patients_in_range),
            },
            'risk_distribution': risk_distribution,
            'aggregate_series': aggregate_series,
            'patients_overview': patients_overview,
        }

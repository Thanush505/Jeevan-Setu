"""
routes/explanation_routes.py — Phase 11 Explainable Decision Module REST APIs & Views.
Endpoints:
    GET  /explanation/panel/<patient_id>
    GET  /explanation/decision/<decision_id>        & /api/v1/explanation/decision/<decision_id>
    GET  /explanation/patient/<patient_id>          & /api/v1/explanation/patient/<patient_id>
    GET  /explanation/recommendation/<rec_id>       & /api/v1/explanation/recommendation/<rec_id>
    POST /explanation/generate                     & /api/v1/explanation/generate
"""

from flask import Blueprint, request, jsonify, render_template
from models.explanation_model import Explanation
from models.patient_model import Patient
from models.vitals_model import Vitals
from models.decision_model import Decision
from models.recommendation_model import Recommendation
from modules.explanation_engine import generate_explanation, format_text_explanation
from modules.decision_engine import evaluate_decision
from utils.decorators import (
    permission_required,
    role_required,
    get_current_authenticated_user,
    authorize_patient_access,
)

explanation_bp = Blueprint('explanation', __name__)


# ─────────────────────────────────────────────────────────────
# 1. GET /explanation/panel/<patient_id>
# ─────────────────────────────────────────────────────────────
@explanation_bp.route('/panel/<int:patient_id>', methods=['GET'])
@permission_required('view_decisions')
def explanation_panel(patient_id):
    """View explanation panel for a patient's latest clinical decisions."""
    patient = Patient.get_by_id(patient_id)
    if not patient:
        if request.accept_mimetypes.best == 'application/json' or request.is_json:
            return jsonify({'success': False, 'error': f'Patient #{patient_id} not found'}), 404
        return render_template('Doctor/Doctor_ews_trends/Doctor_ews_trends.html', patient_id=patient_id, explanations=[])

    user = get_current_authenticated_user()
    is_auth, err_msg = authorize_patient_access(patient, user, allow_command_center=True)
    if not is_auth:
        return jsonify({'success': False, 'error': err_msg}), 403

    explanations = Explanation.get_by_patient(patient_id)

    # Check if client expects JSON
    if (request.accept_mimetypes.best == 'application/json' or
            request.path.startswith('/api/') or request.is_json):
        return jsonify({
            'success': True,
            'patient_id': patient_id,
            'patient_name': patient.get('name'),
            'count': len(explanations),
            'data': explanations
        }), 200

    return render_template(
        'Doctor/Doctor_ews_trends/Doctor_ews_trends.html',
        patient_id=patient_id,
        patient=patient,
        explanations=explanations
    )


# ─────────────────────────────────────────────────────────────
# 2. GET /explanation/decision/<decision_id>
# ─────────────────────────────────────────────────────────────
@explanation_bp.route('/decision/<int:decision_id>', methods=['GET'])
@explanation_bp.route('/api/decision/<int:decision_id>', methods=['GET'])
@permission_required('view_decisions')
def get_decision_explanation(decision_id):
    """API: Get transparent explanations for a specific decision record."""
    decision = Decision.get_by_id(decision_id)
    if not decision:
        return jsonify({'success': False, 'error': f'Decision #{decision_id} not found'}), 404

    user = get_current_authenticated_user()
    dec_pid = decision.get('patient_id')
    dec_patient = Patient.get_by_id(dec_pid) if dec_pid else None
    is_auth, err_msg = authorize_patient_access(dec_patient, user, allow_command_center=True)
    if not is_auth:
        return jsonify({'success': False, 'error': err_msg}), 403

    explanations = Explanation.get_by_decision(decision_id)
    
    # Format structured response
    rec_title = decision.get('recommendation', 'RE_EVALUATE')
    contributing_names = [e['feature_name'].replace('_', ' ').title() for e in explanations]

    text_block = (
        f"Recommendation:\n{rec_title}\n\n"
        f"Reason:\n{decision.get('recommendation', '')}\n\n"
        f"Contributing Parameters:\n" + "\n".join(contributing_names)
    )

    return jsonify({
        'success': True,
        'decision_id': decision_id,
        'patient_id': decision.get('patient_id'),
        'recommendation': rec_title,
        'ews_score': decision.get('ews_score'),
        'confidence': decision.get('confidence'),
        'status': decision.get('status'),
        'contributing_parameters': explanations,
        'contributing_parameter_names': contributing_names,
        'text_block': text_block,
        'count': len(explanations)
    }), 200


# ─────────────────────────────────────────────────────────────
# 3. GET /explanation/patient/<patient_id>
# ─────────────────────────────────────────────────────────────
@explanation_bp.route('/patient/<int:patient_id>', methods=['GET'])
@explanation_bp.route('/api/patient/<int:patient_id>', methods=['GET'])
@permission_required('view_decisions')
def get_patient_explanations(patient_id):
    """API: Get recent decision explanations for a patient."""
    patient = Patient.get_by_id(patient_id)
    if not patient:
        return jsonify({'success': False, 'error': f'Patient #{patient_id} not found'}), 404

    user = get_current_authenticated_user()
    is_auth, err_msg = authorize_patient_access(patient, user, allow_command_center=True)
    if not is_auth:
        return jsonify({'success': False, 'error': err_msg}), 403

    limit = request.args.get('limit', 50, type=int)
    explanations = Explanation.get_by_patient(patient_id, limit=limit)

    return jsonify({
        'success': True,
        'patient_id': patient_id,
        'patient_name': patient.get('name'),
        'count': len(explanations),
        'data': explanations
    }), 200


# ─────────────────────────────────────────────────────────────
# 4. GET /explanation/recommendation/<recommendation_id>
# ─────────────────────────────────────────────────────────────
@explanation_bp.route('/recommendation/<int:recommendation_id>', methods=['GET'])
@permission_required('view_decisions')
def get_recommendation_explanation(recommendation_id):
    """API: Get explanation corresponding to a recommendation record."""
    rec = Recommendation.get_by_id(recommendation_id)
    if not rec:
        return jsonify({'success': False, 'error': f'Recommendation #{recommendation_id} not found'}), 404

    patient_id = rec.get('patient_id')
    user = get_current_authenticated_user()
    patient = Patient.get_by_id(patient_id) if patient_id else None
    is_auth, err_msg = authorize_patient_access(patient, user, allow_command_center=True)
    if not is_auth:
        return jsonify({'success': False, 'error': err_msg}), 403
    vitals = Vitals.get_by_id(rec.get('vital_id')) if rec.get('vital_id') else Vitals.get_latest(patient_id)

    exp_info = generate_explanation(
        patient_id=patient_id,
        vitals_data=vitals,
        recommendation=rec.get('recommendation_text'),
        reason=rec.get('reason'),
        save_to_db=False
    )

    return jsonify({
        'success': True,
        'recommendation_id': recommendation_id,
        'patient_id': patient_id,
        'data': exp_info
    }), 200


# ─────────────────────────────────────────────────────────────
# 5. POST /explanation/generate — On-demand Explanation Generation
# ─────────────────────────────────────────────────────────────
@explanation_bp.route('/generate', methods=['POST'])
@permission_required('view_decisions')
def generate_custom_explanation():
    """
    Generate an explainable decision breakdown without inventing patient information.
    Payload:
        {
            "patient_id": 12, (optional)
            "recommendation": "TRANSFER_TO_HDU", (optional, will evaluate if omitted)
            "vitals": {
                "heart_rate": 78,
                "respiratory_rate": 16,
                "blood_pressure_sys": 120,
                "temperature": 36.8
            }
        }
    """
    data = request.get_json(silent=True) or {}
    vitals_data = data.get('vitals')
    patient_id = data.get('patient_id')
    recommendation = data.get('recommendation')
    reason = data.get('reason')

    if patient_id:
        patient = Patient.get_by_id(patient_id)
        if not patient:
            return jsonify({'success': False, 'error': f'Patient #{patient_id} not found'}), 404
        user = get_current_authenticated_user()
        is_auth, err_msg = authorize_patient_access(patient, user, allow_command_center=True)
        if not is_auth:
            return jsonify({'success': False, 'error': err_msg}), 403
        if not vitals_data:
            vitals_data = Vitals.get_latest(patient_id)
            if not vitals_data:
                return jsonify({'success': False, 'error': f'No vitals recorded for patient #{patient_id}'}), 404

    if not recommendation and vitals_data:
        # Evaluate decision rules
        current_unit = data.get('current_unit', 'ICU')
        decision = evaluate_decision(current_unit=current_unit, vitals_data=vitals_data)
        recommendation = decision['recommendation']
        reason = decision['reason']

    explanation = generate_explanation(
        patient_id=patient_id,
        vitals_data=vitals_data,
        recommendation=recommendation,
        reason=reason,
        save_to_db=False
    )

    return jsonify({
        'success': True,
        'data': explanation
    }), 200


@explanation_bp.route('/recent', methods=['GET'])
@permission_required('view_decisions')
def get_recent_explanations():
    """
    Get recent clinical explanations/rationales scoped strictly to the authenticated user's
    authorized admitted patients (Doctor -> assigned_doctor, Nurse -> assigned_nurse, Admin -> all).
    """
    from utils.decorators import get_current_authenticated_user
    from services.decision_service import evaluate
    from modules.explanation_engine import get_summary_explanation

    user = get_current_authenticated_user()
    if not user:
        return jsonify({'success': False, 'error': 'Authentication required.'}), 401

    limit = request.args.get('limit', 5, type=int) or 5
    rows = Explanation.get_recent_for_user(user=user, limit=limit)

    items = []
    for r in rows:
        pid = r['patient_id']
        ews_score = r.get('latest_vital_ews') if r.get('latest_vital_ews') is not None else (r.get('rec_score') or 0)
        decision = evaluate(int(ews_score))
        condition = decision.get('condition', 'Stable')
        recommendation = r.get('recommendation_text') or decision.get('recommendation')

        persisted = Explanation.get_by_patient(pid, limit=4)
        summary_text = ''
        contributing = []

        if r.get('vital_id'):
            vitals_dict = {
                'heart_rate': r.get('heart_rate'),
                'respiratory_rate': r.get('respiratory_rate'),
                'blood_pressure_sys': r.get('blood_pressure_sys'),
                'temperature': r.get('temperature'),
            }
            exp_info = generate_explanation(
                patient_id=pid,
                vitals_data=vitals_dict,
                recommendation=recommendation,
                reason=r.get('rec_reason'),
                save_to_db=False,
            )
            param_exps = exp_info.get('explanations') or []
            abnormal = [e for e in param_exps if (e.get('score') or 0) > 0]
            contributing = [e.get('feature_name') for e in abnormal]
            if abnormal:
                summary_text = get_summary_explanation(abnormal)
            elif persisted:
                summary_text = persisted[0].get('explanation_text') or r.get('rec_reason') or ''
            else:
                summary_text = exp_info.get('summary') or r.get('rec_reason') or f"All recorded vitals within normal range. {recommendation}."
        elif persisted:
            summary_text = persisted[0].get('explanation_text') or r.get('rec_reason') or ''
        else:
            summary_text = r.get('rec_reason') or recommendation

        ts = r.get('recorded_at') or r.get('rec_created_at')
        items.append({
            'patient_id': pid,
            'patient_code': r.get('patient_code') or f'P{pid:03d}',
            'patient_name': r.get('patient_name') or 'Unknown',
            'ward_type': r.get('ward_type') or 'ICU',
            'bed_number': r.get('bed_number') or '--',
            'ews_score': int(ews_score),
            'condition': condition,
            'recommendation': recommendation,
            'summary_text': summary_text,
            'contributing_parameters': contributing,
            'timestamp': ts.isoformat() if hasattr(ts, 'isoformat') else (str(ts) if ts else None),
        })

    return jsonify({
        'success': True,
        'count': len(items),
        'data': items,
    }), 200

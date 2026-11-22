"""
routes/backup_routes.py — Admin-only Backup & Restore REST APIs.
"""

from flask import Blueprint, jsonify, request, send_file
from services import backup_service
from utils.decorators import role_required, get_current_authenticated_user

backup_bp = Blueprint('backup', __name__)


@backup_bp.route('', methods=['GET'])
@backup_bp.route('/', methods=['GET'])
@role_required('admin')
def list_backups():
    """Return backup dashboard overview metrics and filtered backup history."""
    search = request.args.get('search', '')
    backup_type = request.args.get('type', 'all')
    try:
        data = backup_service.get_overview_and_history(search=search, backup_type=backup_type)
        return jsonify({'success': True, 'data': data}), 200
    except Exception as e:
        return jsonify({'success': False, 'error': f'Failed to load backup status: {str(e)}'}), 500


@backup_bp.route('', methods=['POST'])
@backup_bp.route('/', methods=['POST'])
@role_required('admin')
def create_backup():
    """Create a real full MySQL database backup."""
    user = get_current_authenticated_user()
    try:
        rec = backup_service.create_full_backup(
            user_id=user.id if user else None,
            username=getattr(user, 'username', 'admin'),
            ip_address=request.remote_addr,
        )
        return jsonify({
            'success': True,
            'message': f"Backup {rec['backup_id']} created and verified.",
            'data': rec
        }), 201
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@backup_bp.route('/<backup_id>/verify', methods=['POST'])
@role_required('admin')
def verify_backup_route(backup_id):
    """Verify backup file existence, SQL structure, and SHA-256 integrity."""
    user = get_current_authenticated_user()
    rec, verified, msg = backup_service.verify_backup(
        backup_id,
        user_id=user.id if user else None,
        ip_address=request.remote_addr,
    )
    if not rec:
        return jsonify({'success': False, 'error': msg}), 404
    return jsonify({
        'success': verified,
        'verified': verified,
        'message': msg,
        'data': rec
    }), (200 if verified else 422)


@backup_bp.route('/<backup_id>/download', methods=['GET'])
@role_required('admin')
def download_backup_route(backup_id):
    """Stream an authorized backup file from protected server storage."""
    user = get_current_authenticated_user()
    try:
        rec, filepath = backup_service.get_download_info(
            backup_id,
            user_id=user.id if user else None,
            ip_address=request.remote_addr,
        )
        if not rec or not filepath:
            return jsonify({'success': False, 'error': 'Backup file not found.'}), 404
        return send_file(filepath, as_attachment=True, download_name=rec['filename'])
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400


@backup_bp.route('/<backup_id>', methods=['DELETE'])
@role_required('admin')
def delete_backup_route(backup_id):
    """Safely delete a backup file after confirmation."""
    user = get_current_authenticated_user()
    try:
        rec = backup_service.delete_backup(
            backup_id,
            user_id=user.id if user else None,
            ip_address=request.remote_addr,
        )
        return jsonify({
            'success': True,
            'message': f"Backup {rec['backup_id']} deleted.",
            'data': rec
        }), 200
    except FileNotFoundError as e:
        return jsonify({'success': False, 'error': str(e)}), 404
    except (ValueError, RuntimeError) as e:
        return jsonify({'success': False, 'error': str(e)}), 409


@backup_bp.route('/upload', methods=['POST'])
@role_required('admin')
def upload_backup_route():
    """Validate and store an uploaded .sql or .sql.gz backup file."""
    user = get_current_authenticated_user()
    if 'file' not in request.files:
        return jsonify({'success': False, 'error': 'No backup file provided.'}), 400
    file_obj = request.files['file']
    if not file_obj or not file_obj.filename:
        return jsonify({'success': False, 'error': 'Empty filename.'}), 400
    try:
        rec = backup_service.upload_backup(
            file_obj,
            user_id=user.id if user else None,
            username=getattr(user, 'username', 'admin'),
            ip_address=request.remote_addr,
        )
        return jsonify({
            'success': True,
            'message': f"Uploaded and verified backup {rec['backup_id']}.",
            'data': rec
        }), 201
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'error': f'Upload failed: {str(e)}'}), 500


@backup_bp.route('/<backup_id>/restore', methods=['POST'])
@role_required('admin')
def restore_backup_route(backup_id):
    """Controlled database restore requiring explicit confirmation token 'RESTORE'."""
    user = get_current_authenticated_user()
    body = request.get_json(silent=True) or {}
    if str(body.get('confirm_text', '')).strip().upper() != 'RESTORE':
        return jsonify({
            'success': False,
            'error': "Explicit confirmation required: confirm_text must equal 'RESTORE'."
        }), 400
    try:
        result = backup_service.restore_backup(
            backup_id,
            user_id=user.id if user else None,
            username=getattr(user, 'username', 'admin'),
            ip_address=request.remote_addr,
        )
        return jsonify({
            'success': True,
            'message': f"Database restored from {backup_id} ({result['restored_patients']} patients verified).",
            'data': result
        }), 200
    except FileNotFoundError as e:
        return jsonify({'success': False, 'error': str(e)}), 404
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 422
    except RuntimeError as e:
        return jsonify({'success': False, 'error': str(e)}), 409
    except Exception as e:
        return jsonify({'success': False, 'error': f'Restore failed: {str(e)}'}), 500

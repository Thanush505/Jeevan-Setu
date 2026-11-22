"""
utils/validators.py — Input validation utilities.
"""

import re


def validate_patient_data(data):
    """Validate patient registration data."""
    errors = []

    if not data.get('name') or len(data['name'].strip()) < 2:
        errors.append('Patient name is required (min 2 characters).')

    age = data.get('age')
    if age is None:
        errors.append('Age is required.')
    elif not isinstance(age, int) or age < 0 or age > 150:
        errors.append('Age must be between 0 and 150.')

    if data.get('gender') not in ('Male', 'Female', 'Other'):
        errors.append('Gender must be Male, Female, or Other.')

    if data.get('ward_type') not in ('ICU', 'HDU', 'General'):
        errors.append('Ward type must be ICU, HDU, or General.')

    return errors


def validate_vitals_data(data):
    """Validate vital sign data and clinically acceptable ranges (4 core parameters)."""
    errors = []
    ranges = {
        'heart_rate': (20, 300, 'Heart Rate'),
        'blood_pressure_sys': (40, 300, 'Systolic BP'),
        'respiratory_rate': (4, 80, 'Respiratory Rate'),
        'temperature': (25.0, 45.0, 'Temperature'),
    }

    provided_count = 0
    for field, (low, high, name) in ranges.items():
        value = data.get(field)
        if value is None and field == 'blood_pressure_sys':
            value = data.get('systolic_bp')
        if value is not None and value != '':
            provided_count += 1
            try:
                val = float(value)
                if val < low or val > high:
                    errors.append(f'{name} must be between {low} and {high}.')
            except (ValueError, TypeError):
                errors.append(f'{name} must be a valid number.')

    if provided_count == 0:
        errors.append('At least one vital sign measurement must be provided.')

    return errors


def validate_email(email):
    """Validate email format safely."""
    if not isinstance(email, str):
        return False
    cleaned = email.strip()
    if not cleaned or len(cleaned) > 254:
        return False
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return bool(re.match(pattern, cleaned))


def validate_password_strength(password):
    """
    Validate password strength requirements.
    Returns (is_valid: bool, errors: list[str]).
    """
    errors = []
    if not isinstance(password, str) or not password:
        return False, ['Password is required.']
    if len(password) < 8:
        errors.append('Password must be at least 8 characters long.')
    if len(password) > 128:
        errors.append('Password must not exceed 128 characters.')
    if not re.search(r'[A-Z]', password):
        errors.append('Password must include at least one uppercase letter (A-Z).')
    if not re.search(r'[a-z]', password):
        errors.append('Password must include at least one lowercase letter (a-z).')
    if not re.search(r'\d', password):
        errors.append('Password must include at least one number (0-9).')
    if not re.search(r'[^A-Za-z0-9\s]', password):
        errors.append('Password must include at least one special character (e.g., !@#$%^&*).')
    return len(errors) == 0, errors


def validate_username(username):
    """Validate username format (alphanumeric, 3-50 chars)."""
    pattern = r'^[a-zA-Z0-9_]{3,50}$'
    return bool(re.match(pattern, username))


def sanitize_string(value):
    """Sanitize a string input (strip and limit length)."""
    if not isinstance(value, str):
        return ''
    return value.strip()[:500]

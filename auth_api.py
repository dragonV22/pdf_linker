import functools
from flask import jsonify, current_app
from flask_login import current_user

def api_admin_required(f):
    """
    Admin privilege check decorator for API
    Returns JSON error response for unauthenticated requests (does not redirect)
    """
    @functools.wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            return jsonify({
                'success': False,
                'message': 'Admin privileges required. Please log in.',
                'auth_required': True
            }), 401
        return f(*args, **kwargs)
    return decorated_function

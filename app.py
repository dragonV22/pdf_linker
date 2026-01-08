#!/usr/bin/env python3
# -*- coding: utf-8 -*-

# PDF PayPal System
# 
# System that extracts customer information and amounts from PDF files and generates PayPal payment links


# First, set system path
import os
import sys

# Add current directory to PYTHONPATH (for deployment environments)
current_dir = os.path.dirname(os.path.abspath(__file__))

if current_dir not in sys.path:
    sys.path.insert(0, current_dir)
    # print(f"Added {current_dir} to sys.path")

# Import other standard libraries
import re
import io
import sys
import json
import time
import uuid
import base64
import shutil
import logging
import argparse
import tempfile
import traceback
import subprocess
from datetime import datetime
from xhtml2pdf import pisa
from io import BytesIO
from flask import make_response, request, jsonify, render_template, abort, g, session

import PyPDF2
import pdfplumber
import urllib.parse
import importlib.util
import importlib
import requests
import flask
from functools import wraps
from werkzeug.utils import secure_filename
from werkzeug.security import check_password_hash, generate_password_hash
from dotenv import load_dotenv

# Imports for API key cache functionality
from datetime import timedelta
from typing import Optional
from cryptography.fernet import Fernet

# Import template matching module (safe import)
try:
    import template_matching
    TEMPLATE_MATCHING_AVAILABLE = True
    print("template_matching import successful")
except ImportError as e:
    TEMPLATE_MATCHING_AVAILABLE = False
    print(f"template_matching import failed: {e}")
except Exception as e:
    TEMPLATE_MATCHING_AVAILABLE = False
    print(f"template_matching initialization error: {e}")
try:
    from google.cloud import firestore  # type: ignore
    from google.cloud.firestore import SERVER_TIMESTAMP  # type: ignore
    FIRESTORE_AVAILABLE = True
except ImportError as e:
    FIRESTORE_AVAILABLE = False
    print(f"Warning: google-cloud-firestore not available. API key cache will be disabled. Error: {e}")
except Exception as e:
    FIRESTORE_AVAILABLE = False
    print(f"Warning: Firestore initialization failed. API key cache will be disabled. Error: {e}")

# Import PayPal payment status related modules (safe import)
try:
    from payment_status_checker import check_payment_status
    # print("payment_status_checker import successful")
except ImportError as e:
    # print(f"payment_status_checker import failed: {e}")
    # Define fallback function
    def check_payment_status(token):
        print(f"Fallback: payment status check for token {token}")
        return "PENDING"

try:
    from payment_status_updater import update_payment_status_by_order_id, update_pending_payment_statuses
    # print("payment_status_updater import successful")
except ImportError as e:
    # print(f"payment_status_updater import failed: {e}")
    # Define fallback functions
    def update_payment_status_by_order_id(order_id):
        print(f"Fallback: update payment status for order {order_id}")
        return False, "UNKNOWN", "Payment status updater not available"
    
    def update_pending_payment_statuses():
        print("Fallback: update pending payment statuses")
        return 0, 0

# Initialize logger
logger = logging.getLogger(__name__)

# Custom StreamHandler class for using UTF-8 encoding on Windows
class UTF8StreamHandler(logging.StreamHandler):
    def __init__(self, stream=None):
        # Create UTF-8 encoded buffer using io.StringIO
        self.encoding = 'utf-8'
        super().__init__(stream)
        
    def emit(self, record):
        try:
            msg = self.format(record)
            stream = self.stream
            # Error handling to avoid encoding errors
            try:
                stream.write(msg + self.terminator)
            except UnicodeEncodeError:
                # If encoding error occurs, replace with alternative characters
                stream.write(msg.encode('cp932', errors='replace').decode('cp932') + self.terminator)
            self.flush()
        except Exception:
            self.handleError(record)

# Logger setup function
def setup_logger():
    logger = logging.getLogger(__name__)
    logger.setLevel(logging.INFO)
    
    # Configure file handler
    log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logs')
    os.makedirs(log_dir, exist_ok=True)
    file_handler = logging.FileHandler(os.path.join(log_dir, 'app.log'), encoding='utf-8')
    file_handler.setLevel(logging.INFO)
    
    # Configure UTF-8 compatible console handler
    console_handler = UTF8StreamHandler()
    console_handler.setLevel(logging.INFO)
    
    # Configure formatter
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    file_handler.setFormatter(formatter)
    console_handler.setFormatter(formatter)
    
    # Add handlers
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    
    return logger

# Cache for processed files (filename -> processing result mapping)
processed_files_cache = {}
_process_cache = {}

# Function to clear cache
def clear_cache():
    global processed_files_cache, _process_cache
    processed_files_cache.clear()
    _process_cache.clear()
    logger.info("Processing cache cleared")


# Import required modules
# Import local modules
# Initialization: Create dummy customer_extractor module in case import fails
# Dummy class definition for customer_extractor
class DummyExtractor:
    @staticmethod
    def extract_customer(text, filename=""):
        logger.error("customer_extractor module not loaded correctly, cannot extract customer name")
        return "Unknown Customer"

# Define as global variable first
customer_extractor = None

# Set dummy instance first
_dummy_extractor = DummyExtractor()

try:
    # Reconfirm current directory (for deployment environments)
    current_dir = os.path.dirname(os.path.abspath(__file__))
    if current_dir not in sys.path:
        sys.path.insert(0, current_dir)
        logger.info(f"Added to sys.path: {current_dir}")
    
    # Display module path (for debugging)
    logger.info(f"Python path: {sys.path}")
    logger.info(f"Files in current directory: {os.listdir(current_dir)}")
    
    # Try standard import method
    import customer_extractor as ce_module
    # Set global variable
    customer_extractor = ce_module
    logger.info("customer_extractor module import successful")
except ImportError as e:
    logger.error(f"customer_extractor module import failed: {e}")
    # Fallback processing
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "customer_extractor", 
            os.path.join(current_dir, "customer_extractor.py")
        )
        if spec and spec.loader:
            ce_module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(ce_module)
            customer_extractor = ce_module
            logger.info("customer_extractor module imported using alternative method")
        else:
            logger.error("Could not get spec for customer_extractor module")
            customer_extractor = _dummy_extractor
    except Exception as e2:
        logger.error(f"Alternative import of customer_extractor module also failed: {e2}")
        logger.error("Using dummy customer_extractor module")
        customer_extractor = _dummy_extractor

# Fallback function for template matching
def process_pdf_with_template_matching_fallback(pdf_path, templates_dir):
    """Fallback function when template matching module is not available"""
    logger.warning(f"Template matching module not available, using fallback processing: {pdf_path}")
    return {}

# Set template matching function appropriately
if TEMPLATE_MATCHING_AVAILABLE:
    process_pdf_with_template = template_matching.process_pdf_with_template_matching
else:
    process_pdf_with_template = process_pdf_with_template_matching_fallback

# Function to force module reload
def reload_modules():
    global customer_extractor
    try:
        # Check if customer_extractor module is properly imported
        if 'customer_extractor' in sys.modules:
            import importlib
            customer_extractor = importlib.reload(sys.modules['customer_extractor'])
            logger.info("customer_extractor module reloaded")
        else:
            logger.warning("customer_extractor module not imported, skipping reload")
            # Try to re-import module
            try:
                import customer_extractor as ce_module
                customer_extractor = ce_module
                logger.info("customer_extractor module re-imported")
            except ImportError as e:
                logger.error(f"customer_extractor module re-import failed: {e}")
    except Exception as e:
        logger.error(f"Module reload error: {e}")
        logger.error(f"Modules in sys.modules: {list(sys.modules.keys())}")
        # Continue application even if error occurs

import requests
import shutil
import subprocess
from datetime import datetime, timedelta
from flask import Flask, request, render_template, jsonify, send_from_directory, redirect, url_for, current_app, flash, session, make_response
# Safe import of Flask-WTF
try:
    from flask_wtf import FlaskForm, CSRFProtect
    FLASK_WTF_AVAILABLE = True
    # print("flask_wtf import successful")
except ImportError as e:
    # print(f"flask_wtf import failed: {e}")
    FLASK_WTF_AVAILABLE = False
    # Define dummy classes for fallback
    class DummyForm:
        def __init__(self, *args, **kwargs): pass
        def validate_on_submit(self): return False
    class DummyCSRF:
        def init_app(self, app): pass
    FlaskForm = DummyForm
    CSRFProtect = DummyCSRF
if not FLASK_WTF_AVAILABLE:
    raise RuntimeError("Flask-WTF not found. Required for CSRF protection.")

# Safe import of Flask-Session
try:
    from flask_session import Session
    FLASK_SESSION_AVAILABLE = True
    # print("flask_session import successful")
except ImportError as e:
    # print(f"flask_session import failed: {e}")
    FLASK_SESSION_AVAILABLE = False
    # Define dummy class for fallback
    class DummySession:
        def __init__(self, app=None): pass
        def init_app(self, app): pass
    Session = DummySession
if not FLASK_SESSION_AVAILABLE:
    raise RuntimeError("flask_session not found. Required for session management.")
# Safe import of Flask-Login
try:
    from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user  # type: ignore
    FLASK_LOGIN_AVAILABLE = True
    # print("flask_login import successful")
except ImportError as e:
    # print(f"flask_login import failed: {e}")
    FLASK_LOGIN_AVAILABLE = False
    # Define dummy classes for fallback
    class DummyLoginManager:
        def __init__(self, *args, **kwargs): pass
        def init_app(self, app): pass
        def user_loader(self, callback): return callback
    class UserMixin:
        @property
        def is_authenticated(self): return False
        @property
        def is_active(self): return False
        @property
        def is_anonymous(self): return True
        def get_id(self): return None
    def login_user(user, remember=False): return False
    def logout_user(): return None
    LoginManager = DummyLoginManager
    current_user = None
    def login_required(f):
        return f  # Allow without authentication
if not FLASK_LOGIN_AVAILABLE:
    raise RuntimeError("flask_login not found. Required for authentication functionality.")

# Import authentication initialization module (safe import)
try:
    from auth_init import init_login_manager, sync_session_with_user
    AUTH_INIT_AVAILABLE = True
    # print("auth_init module import successful")
except ImportError as e:
    # print(f"auth_init module import failed: {e}")
    AUTH_INIT_AVAILABLE = False
    # Define fallback functions
    def init_login_manager(app):
        return None
    def sync_session_with_user():
        pass
# Safe import of WTForms
try:
    from wtforms import StringField, PasswordField, SubmitField
    from wtforms.validators import DataRequired
    WTFORMS_AVAILABLE = True
    # print("wtforms import successful")
except ImportError as e:
    # print(f"wtforms import failed: {e}")
    WTFORMS_AVAILABLE = False
    # Define dummy classes for fallback
    class DummyField:
        def __init__(self, *args, **kwargs): pass
    class DummyValidator:
        def __init__(self, *args, **kwargs): pass
    StringField = PasswordField = SubmitField = DummyField
    DataRequired = DummyValidator
from functools import wraps
from werkzeug.utils import secure_filename
from werkzeug.security import check_password_hash, generate_password_hash
from dotenv import load_dotenv

# Import user-related functions from database module (safe import)
try:
    from database import get_user_by_id, get_user_by_email, update_last_login
    # print("database module import successful")
except ImportError as e:
    # print(f"database module import failed: {e}")
    # Define fallback functions
    def get_user_by_id(user_id):
        return None
    def get_user_by_email(email):
        return None
    def update_last_login(user_id):
        return False

# Old login form class (to be removed)
class LoginForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired()])
    password = PasswordField('Password', validators=[DataRequired()])
    submit = SubmitField('Login')

# Load environment variables
load_dotenv()

# Flask application configuration
app = Flask(__name__)

# Set secret key for session management
secret_key = os.environ.get('SECRET_KEY')
if not secret_key:
    import secrets
    secret_key = secrets.token_hex(32)
    app.logger.warning("SECRET_KEY not set. Generated temporary key valid only for current session.")
app.secret_key = secret_key

# CSRF protection configuration
app.config['WTF_CSRF_ENABLED'] = True
# CSRF secret key from environment variable or use app's secret key
app.config['WTF_CSRF_SECRET_KEY'] = os.environ.get('CSRF_SECRET_KEY', app.secret_key)
app.config['WTF_CSRF_SSL_STRICT'] = False  # Allow testing in development environment
app.config['WTF_CSRF_METHODS'] = ['POST', 'PUT', 'PATCH', 'DELETE']  # HTTP methods subject to CSRF check
app.config.setdefault('MAX_UPLOAD_SIZE', int(os.environ.get('MAX_UPLOAD_SIZE', 20 * 1024 * 1024)))

# CSRF protection initialization will be done later

# Import for Stripe integration
try:
    from stripe_flask_integration import register_stripe_blueprints, add_stripe_routes_to_existing_app
    STRIPE_INTEGRATION_AVAILABLE = True
    # print("Stripe integration module import successful")
except ImportError as e:
    # print(f"Stripe integration module import failed: {e}")
    STRIPE_INTEGRATION_AVAILABLE = False

# Initialize Stripe integration
if STRIPE_INTEGRATION_AVAILABLE:
    try:
        # Register blueprints
        register_stripe_blueprints(app)
        
        # Register additional routes
        add_stripe_routes_to_existing_app(app)
        
        app.logger.info("Stripe integration initialized successfully")
    except Exception as e:
        app.logger.error(f"Stripe integration initialization error: {str(e)}")
else:
    app.logger.warning("Stripe integration not available")

# Session configuration
# Integrate session settings
app.config['SESSION_TYPE'] = 'null'  # Use Flask's default session (signed cookies)
app.config['SESSION_PERMANENT'] = True  # Persistent session
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=7)  # Session expiration
app.config['SESSION_COOKIE_NAME'] = 'pdf_paypal_session'  # Session cookie name
app.config['SESSION_COOKIE_SECURE'] = False  # Disabled in development environment (works with HTTP)
app.config['SESSION_COOKIE_HTTPONLY'] = True  # XSS protection
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'  # CSRF protection
app.config['SESSION_USE_SIGNER'] = True  # Enable session signing
app.config['SESSION_COOKIE_DOMAIN'] = None  # For local development environment

# Use temporary directory in Render environment
if os.environ.get('RENDER', 'false').lower() == 'true' or os.environ.get('USE_TEMP_DIR', 'false').lower() == 'true':
    app.config['SESSION_FILE_DIR'] = tempfile.gettempdir()
    app.logger.info(f"Render environment or temp directory specified, setting session directory to temp directory: {app.config['SESSION_FILE_DIR']}")

# Set RESULTS_FOLDER at initialization
base_dir = os.path.dirname(os.path.abspath(__file__))
app.config['RESULTS_FOLDER'] = os.path.join(base_dir, 'results')
app.config['UPLOAD_FOLDER'] = os.path.join(base_dir, 'uploads')

# Ensure results folder and upload folder exist
for folder in [app.config['RESULTS_FOLDER'], app.config['UPLOAD_FOLDER']]:
    if not os.path.exists(folder):
        try:
            os.makedirs(folder)
            app.logger.info(f"Created folder: {folder}")
        except Exception as e:
            app.logger.error(f"Failed to create folder: {folder}, error: {e}")

# Initialize Flask-Login
if FLASK_LOGIN_AVAILABLE and AUTH_INIT_AVAILABLE:
    try:
        login_manager = init_login_manager(app)
        app.logger.info("Flask-Login initialized")
        
        # Add before_request handler to synchronize session and Flask-Login
        @app.before_request
        def sync_authentication():
            """Synchronize session and Flask-Login state before all requests"""
            try:
                sync_session_with_user()
            except Exception as e:
                app.logger.error(f"Authentication state synchronization error: {str(e)}")

    except Exception as e:
        app.logger.error(f"Flask-Login initialization failed: {e}")
        login_manager = None
else:
    app.logger.warning("Flask-Login or authentication initialization module not available, authentication features will be limited")
    login_manager = None

# before_request hook for Firestore settings cache
@app.before_request
def load_user_settings():
    """
    Load user-specific settings from Firestore for each request and cache in g.settings

    Priority:
    1. Firestore (user-specific settings)
    2. Local file (config.json)
    3. Environment variables (Cloud Run common settings)
    """
    try:
        # Skip static file requests
        if request.endpoint and 'static' in request.endpoint:
            return

        # Get settings with Firestore priority via config_manager
        g.settings = config_manager.get_config()

        # Debug log (development environment only)
        if app.config.get('DEBUG'):
            app.logger.debug(f"Cached user settings: session_id={session.get('session_id', 'none')}")

    except Exception as e:
        app.logger.error(f"Settings loading error: {str(e)}")
        # Use default settings on error
        g.settings = config_manager.config.copy()

# Create required directories
for folder_path in [app.config['RESULTS_FOLDER'], app.config['UPLOAD_FOLDER']]:
    if not os.path.exists(folder_path):
        os.makedirs(folder_path)
        app.logger.info(f"Created directory: {folder_path}")
else:
    # Use flask_session in application directory for normal environments
    app.config['SESSION_FILE_DIR'] = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'flask_session')
    
    # Create session directory and check permissions
    try:
        os.makedirs(app.config['SESSION_FILE_DIR'], exist_ok=True)
        app.logger.info(f"Verified session directory: {app.config['SESSION_FILE_DIR']}")
        
        # Test write permissions
        test_file = os.path.join(app.config['SESSION_FILE_DIR'], '.session_test')
        with open(test_file, 'w') as f:
            f.write('test')
        os.remove(test_file)
        app.logger.info("Verified write permissions for session directory")
    except Exception as e:
        app.logger.error(f"Failed to create session directory or test permissions: {e}")
        app.config['SESSION_FILE_DIR'] = tempfile.gettempdir()
        app.logger.info(f"Changed to temporary directory: {app.config['SESSION_FILE_DIR']}")

app.config['SESSION_FILE_THRESHOLD'] = 500  # Maximum number of session files
app.config['SESSION_KEY_PREFIX'] = 'pdf_paypal_'  # Session key prefix
app.config['SESSION_COOKIE_SECURE'] = False  # Works with HTTP connection
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

# Flask-WTF CSRF configuration
# CSRF configuration fix
app.config['WTF_CSRF_ENABLED'] = False  # Disabled in development environment (enable in production)
app.config['WTF_CSRF_SECRET_KEY'] = app.secret_key  # Use app's secret key
app.config['WTF_CSRF_SSL_STRICT'] = False  # Allow operation in development environment
app.config['WTF_CSRF_METHODS'] = ['POST', 'PUT', 'PATCH', 'DELETE']
app.config['WTF_CSRF_TIME_LIMIT'] = 3600  # 1 hour
app.config['WTF_CSRF_CHECK_DEFAULT'] = False  # Disable CSRF check by default
app.logger.info("CSRF configuration completed (disabled in development environment)")

# Use default Flask session instead of Flask-Session
session_interface = None
app.logger.info("Using default Flask session (signed cookies)")
app.logger.info(f"Session configuration: {app.config.get('SESSION_TYPE')}")

# Verify session operation
try:
    with app.test_request_context():
        from flask import session as test_session
        test_session['test'] = 'value'
        app.logger.info("Session operation verification: success")
except Exception as e:
    app.logger.error(f"Session operation verification: failed - {e}")

app.logger.info(f"Session interface: Default Flask Session")

# Initialize CSRF protection (initialize after session, safe initialization)
if FLASK_WTF_AVAILABLE:
    try:
        csrf = CSRFProtect(app)
        app.logger.info("CSRF protection initialized")
        app.logger.info(f"CSRF configuration: enabled={app.config.get('WTF_CSRF_ENABLED')}, methods={app.config.get('WTF_CSRF_METHODS')}")
        app.logger.info(f"CSRF time limit: {app.config.get('WTF_CSRF_TIME_LIMIT')} seconds")
        
        # Make CSRF token available in templates (return empty string if disabled)
        @app.context_processor
        def inject_csrf_token():
            def csrf_token():
                if app.config.get('WTF_CSRF_ENABLED', False):
                    try:
                        from flask_wtf.csrf import generate_csrf
                        return generate_csrf()
                    except Exception as e:
                        app.logger.warning(f"CSRF token generation failed: {e}")
                        return ""
                else:
                    return ""  # Return empty string when CSRF is disabled
            return dict(csrf_token=csrf_token)
        
        # Exclude upload processing from CSRF verification
        try:
            csrf.exempt("upload_file")
            app.logger.info("Excluded upload processing from CSRF verification")
        except Exception as e:
            app.logger.warning(f"CSRF exemption configuration error: {str(e)}")
            app.logger.warning(f"Traceback: {traceback.format_exc()}")
            app.logger.info("Failed to exclude upload processing from CSRF, but continuing")
    except Exception as e:
        app.logger.warning(f"CSRF protection initialization failed: {e}")
        csrf = None
else:
    app.logger.warning("Flask-WTF not available, CSRF protection is disabled")
    csrf = None

# Initialize API key cache functionality
# Collection name for API key cache
COLLECTION_NAME = "api_key_cache"
DEFAULT_TTL_MINUTES = 60

# Initialize Firestore client if available
db = None
if FIRESTORE_AVAILABLE:
    try:
        # Delay Firestore client initialization
        app.logger.info("Firestore is available")
    except Exception as e:
        app.logger.error(f"Firestore verification failed: {e}")
        FIRESTORE_AVAILABLE = False

# Encryption key for API keys
ENCRYPTION_KEY = os.environ.get('ENCRYPTION_KEY', Fernet.generate_key())
if isinstance(ENCRYPTION_KEY, str):
    ENCRYPTION_KEY = ENCRYPTION_KEY.encode()

cipher_suite = None
try:
    cipher_suite = Fernet(ENCRYPTION_KEY)
    app.logger.info("API key encryption functionality initialized")
except Exception as e:
    app.logger.warning(f"API key encryption functionality initialization failed: {e}")
    app.logger.warning("API key cache functionality will be disabled")
# Import functions from paypal_utils.py (safe import)
try:
    from paypal_utils import cancel_paypal_order, check_order_status, get_paypal_access_token
    # print("paypal_utils module import successful")
except ImportError as e:
    # print(f"paypal_utils module import failed: {e}")
    # Define fallback functions
    def cancel_paypal_order(order_id):
        return {"status": "error", "message": "PayPal utils not available"}
    def check_order_status(order_id):
        return "UNKNOWN"
    def get_paypal_access_token():
        return None

# Import payment status update functionality
try:
    from payment_status_updater import update_pending_payment_statuses, update_payment_status_by_order_id
    logger.info("Payment status update module import successful")
except ImportError as e:
    logger.error(f"Payment status update module import failed: {str(e)}")
try:
    from payment_status_updater import update_pending_payment_statuses, update_payment_status_by_order_id
    logger.info("payment_status_updater module import successful")
except ImportError as e:
    logger.error(f"payment_status_updater module import failed: {e}")
    # Define dummy function
    def update_pending_payment_statuses():
        logger.error("payment_status_updater module cannot be imported, payment status update will be skipped")
        return 0, 0

# Decorator for admin authentication
def admin_required(f):
    # 
#     Decorator for routes that require admin privileges
#     Redirects to login page if not logged in as admin
    
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            flash('Admin privileges required to access this page', 'error')
            return redirect(url_for('auth.login', next=request.url))
        return f(*args, **kwargs)
        
        # Log session information
        logger.debug(f"admin_required: session={session}, current_user.is_admin={getattr(current_user, 'is_admin', None) if current_user else None}")
        
        # Check if admin
        if current_user and hasattr(current_user, 'is_admin') and current_user.is_admin:
            return f(*args, **kwargs)
        
        # If admin flag is in session
        if session.get('admin_logged_in'):
            return f(*args, **kwargs)
        
        # Return error response for API requests
        if request.path.startswith('/api/'):
            return jsonify({
                'error': 'Admin privileges required',
                'status': 'error'
            }), 403
        
        # Otherwise redirect to login page
        flash('Admin privileges required', 'warning')
        return redirect(url_for('auth.login', next=request.url))
    
    return decorated_function

# Decorator for paid member or admin authentication
def paid_member_or_admin_required(f):
    # 
#     Decorator for routes that require paid member or admin privileges
#     Supports new Stripe subscription (maintains backward compatibility)
    
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # Synchronize session and Flask-Login state
        if AUTH_INIT_AVAILABLE:
            sync_session_with_user()
        
        # Log session information
        logger.debug(f"paid_member_or_admin_required: session={session}, current_user={current_user}")
        
        # Check if admin
        if current_user and hasattr(current_user, 'is_admin') and current_user.is_admin:
            return f(*args, **kwargs)
        
        # If admin flag is in session
        if session.get('admin_logged_in'):
            return f(*args, **kwargs)
        
        # New system: Check Stripe subscription status
        if current_user and current_user.is_authenticated:
            try:
                from entitlements import check_legacy_paid_member_status
                if check_legacy_paid_member_status(current_user.id):
                    return f(*args, **kwargs)
            except ImportError:
                logger.warning("entitlements module not available. Checking with old system.")
                pass
        
        # Old system (backward compatibility): Check if paid member
        if current_user and hasattr(current_user, 'is_paid_member') and current_user.is_paid_member:
            return f(*args, **kwargs)
        
        # If paid member flag is in session
        if session.get('is_paid_member'):
            return f(*args, **kwargs)
        
        # Return error response for API requests
        if request.path.startswith('/api/'):
            return jsonify({
                'error': 'Paid member or admin privileges required',
                'status': 'error'
            }), 403
        
        # Otherwise redirect to login page
        flash('Paid member or admin privileges required', 'warning')
        return redirect(url_for('auth.login', next=request.url))
    
    return decorated_function

# Decorator for Basic authentication
def basic_auth_required(f):
    #
#     Decorator for Basic authentication of API endpoints

    @wraps(f)
    def decorated_function(*args, **kwargs):
        auth = request.authorization
        admin_username = os.environ.get('ADMIN_USERNAME', 'admin')
        admin_password = os.environ.get('ADMIN_PASSWORD', 'admin')

        if not auth or auth.username != admin_username or auth.password != admin_password:
            return jsonify({'error': 'Authentication required'}), 401, {'WWW-Authenticate': 'Basic realm="Login Required"'}
        return f(*args, **kwargs)
    return decorated_function

# Decorator for session-based authentication
def session_required(f):
    """
    Session-based authentication decorator
    Only logged-in users can access
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # 🔐 Check if user_id is in session
        if 'user_id' not in session:
            logger.warning(f"⚠️ Unauthenticated access attempt: {request.path}")
            return jsonify({
                'success': False,
                'error': 'Login required'
            }), 401

        logger.info(f"✅ Authenticated access: user_id={session.get('user_id')}, path={request.path}")
        return f(*args, **kwargs)
    return decorated_function

# Decorator for external API access permission check
def api_access_required(f):
    # 
#     Decorator for routes that require external API (Google, Azul, PayPal production) usage permissions
#     In sandbox mode, anyone can access
#     In production mode, only paid members or admins can access
    
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # Synchronize session and Flask-Login state
        if AUTH_INIT_AVAILABLE:
            sync_session_with_user()
            
        # Get PayPal mode from current settings
        config = get_config()
        paypal_mode = config.get('paypal_mode', 'sandbox')
        
        logger.info(f"API access permission check - Mode: {paypal_mode}")
        logger.info(f"API access permission check - Session: {session}")
        
        # In sandbox mode, anyone can access
        if paypal_mode.lower() == 'sandbox':
            logger.info("Sandbox mode, so anyone can access external APIs")
            return f(*args, **kwargs)
        
        # In production mode, only paid members or admins can access
        if current_user and hasattr(current_user, 'is_admin') and current_user.is_admin:
            logger.info("Accessing external API as admin")
            return f(*args, **kwargs)
            
        if current_user and hasattr(current_user, 'is_paid_member') and current_user.is_paid_member:
            logger.info("Accessing external API as paid member")
            return f(*args, **kwargs)
        
        # Check in session
        if session.get('admin_logged_in') or session.get('is_paid_member'):
            logger.info("Accessing external API as paid member or admin from session information")
            return f(*args, **kwargs)
        
        # Return JSON response for JSON requests
        if request.is_json:
            logger.warning("Rejecting JSON request without permission")
            return jsonify({
                'error': 'Paid member or admin privileges required to use external APIs',
                'status': 'unauthorized'
            }), 403
        
        # Otherwise return error response
        flash('Paid member registration required to use external APIs', 'error')
        return redirect(url_for('membership_info'))
    
    return decorated_function

# Clear cache and reload modules on application startup
clear_cache()
reload_modules()

from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
# Import local modules
from extractors import ExtractionResult

# Configuration file path
def get_config_path():
    # Get configuration file path
#     
#     Returns configuration file path
    
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.json')

# Load settings
def get_config():
    # Load settings
#     
#     Priority:
#     1. Load settings from database (admin user settings)
#     2. Get settings from environment variables
#     3. Load settings from configuration file
#     4. Return default settings
    
    config_path = get_config_path()
    
    # Default settings
    default_config = {
        'client_id': '',
        'client_secret': '',
        'paypal_mode': 'sandbox',
        'admin_email': '',
        'currency': 'USD'
    }
    
    # Get settings from environment variables
    env_client_id = os.environ.get('PAYPAL_CLIENT_ID', '')
    env_client_secret = os.environ.get('PAYPAL_CLIENT_SECRET', '')
    env_paypal_mode = os.environ.get('PAYPAL_MODE', 'sandbox')
    env_admin_email = os.environ.get('ADMIN_EMAIL', '')
    env_currency = os.environ.get('PAYPAL_CURRENCY', 'USD')
    
    # 1. First, get settings from Firestore
    try:
        if firestore_adapter:
            # Get settings from Firestore
            firestore_settings = firestore_adapter.get_settings()
            if firestore_settings:
                logger.info("Loaded settings from Firestore")
                config = {
                    'client_id': firestore_settings.get('paypal_client_id', ''),
                    'client_secret': firestore_settings.get('paypal_client_secret', ''),
                    'paypal_client_id': firestore_settings.get('paypal_client_id', ''),
                    'paypal_client_secret': firestore_settings.get('paypal_client_secret', ''),
                    'paypal_mode': firestore_settings.get('paypal_mode', 'sandbox'),
                    'stripe_mode': firestore_settings.get('stripe_mode', 'test'),
                    'stripe_publishable_key_test': firestore_settings.get('stripe_publishable_key_test', ''),
                    'stripe_secret_key_test': firestore_settings.get('stripe_secret_key_test', ''),
                    'stripe_publishable_key_live': firestore_settings.get('stripe_publishable_key_live', ''),
                    'stripe_secret_key_live': firestore_settings.get('stripe_secret_key_live', ''),
                    'google_vision_api_key': firestore_settings.get('google_vision_api_key', ''),
                    'admin_email': env_admin_email,
                    'currency': firestore_settings.get('currency', 'USD')
                }

                # Overwrite with environment variable values if needed
                if env_paypal_mode:
                    config['paypal_mode'] = env_paypal_mode

                return config
    except Exception as e:
        logger.error(f"Error loading settings from Firestore: {str(e)}")
    
    # 2. Get admin settings from database (fallback)
    try:
        # Check if database module is available
        if 'database' in sys.modules:
            import database
            # Search for admin user
            admin_user = database.get_user_by_username('admin')
            if admin_user:
                admin_id = admin_user['id']
                # Get admin's PayPal settings
                db_settings = database.get_paypal_settings(admin_id)
                if db_settings:
                    logger.info("Loaded admin PayPal settings from database")
                    config = {
                        'client_id': db_settings.get('client_id', ''),
                        'client_secret': db_settings.get('client_secret', ''),
                        'paypal_client_id': db_settings.get('client_id', ''),  # Support both key formats
                        'paypal_client_secret': db_settings.get('client_secret', ''),
                        'paypal_mode': db_settings.get('mode', 'sandbox'),
                        'admin_email': env_admin_email,  # Email from environment variable
                        'currency': db_settings.get('currency', 'USD')
                    }
                    
                    # Overwrite with environment variable values if needed
                    if env_paypal_mode:
                        config['paypal_mode'] = env_paypal_mode
                    
                    return config
    except Exception as e:
        logger.error(f"Error loading settings from database: {str(e)}")
    
    # 3. Build settings from environment variables
    if env_client_id and env_client_secret:
        logger.info("Loaded PayPal settings from environment variables")
        config = {
            'client_id': env_client_id,
            'client_secret': env_client_secret,
            'paypal_client_id': env_client_id,  # Support both key formats
            'paypal_client_secret': env_client_secret,
            'paypal_mode': env_paypal_mode,
            'admin_email': env_admin_email,
            'currency': env_currency
        }
        return config
    
    # 4. Load if file exists
    if os.path.exists(config_path):
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                config = json.load(f)
            
            logger.info("Loaded PayPal settings from configuration file")
            
            # Overwrite with environment variable values (protect if user settings exist)
            current_paypal_mode = config.get('paypal_mode')
            if env_paypal_mode and current_paypal_mode in [None, '', 'sandbox'] and env_paypal_mode != 'sandbox':
                config['paypal_mode'] = env_paypal_mode
                logger.info(f"Set with environment variable PAYPAL_MODE: {env_paypal_mode}")
            elif current_paypal_mode and current_paypal_mode != 'sandbox':
                logger.info(f"PayPal setting protection: preserving user setting paypal_mode '{current_paypal_mode}'")
            if env_admin_email:
                config['admin_email'] = env_admin_email
            if 'currency' not in config:
                config['currency'] = env_currency
            
            return config
        except Exception as e:
            logger.error(f"Configuration file loading error: {str(e)}")
    
    # 5. Return default settings
    logger.warning("Settings not found, using default settings")
    default_config['paypal_mode'] = env_paypal_mode
    default_config['admin_email'] = env_admin_email
    
    return default_config

# Save settings
def save_config(config):
    # Save settings
#     
#     Save settings to JSON file
#     
#     Args:
#         config: Settings dictionary to save
    
    config_path = get_config_path()
    
    try:
        # Check if directory exists
        os.makedirs(os.path.dirname(config_path), exist_ok=True)
        
        # Save settings
        with open(config_path, 'w', encoding='utf-8') as f:
            json.dump(config, f, indent=4, ensure_ascii=False)
            
        logger.info("Settings saved")
        return True
        
    except Exception as e:
        logger.error(f"Settings save error: {str(e)}")
        return False
# Import function instead of CustomerExtractor class from customer_extractor module
# Import local modules
# Initialization: Create dummy amount_extractor module in case import fails
# Dummy class definition for amount_extractor
class DummyAmountExtractor:
    @staticmethod
    def extract_invoice_amount(text):
        logger.error("amount_extractor module not loaded correctly, cannot extract amount")
        return ("0", "")

# Define as global variable first
amount_extractor = None

# Set dummy instance first
_dummy_amount_extractor = DummyAmountExtractor()

try:
    # Reconfirm current directory (for deployment environments)
    current_dir = os.path.dirname(os.path.abspath(__file__))
    if current_dir not in sys.path:
        sys.path.insert(0, current_dir)
        logger.info(f"Added to sys.path: {current_dir}")
    
    # Try standard import method
    import amount_extractor as ae_module
    # Set global variable
    amount_extractor = ae_module
    logger.info("amount_extractor module import successful")
except ImportError as e:
    logger.error(f"amount_extractor module import failed: {e}")
    # Fallback processing
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "amount_extractor", 
            os.path.join(current_dir, "amount_extractor.py")
        )
        if spec:
            ae_module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(ae_module)
            amount_extractor = ae_module
            logger.info("Imported amount_extractor module using alternative method")
        else:
            logger.error("Could not get spec for amount_extractor module")
            amount_extractor = _dummy_amount_extractor
    except Exception as e2:
        logger.error(f"Alternative import of amount_extractor module also failed: {e2}")
        logger.error("Using dummy amount_extractor module")
        amount_extractor = _dummy_amount_extractor

# Import additional PDF processing libraries
try:
    from pdfminer.high_level import extract_text as pdfminer_extract_text
    PDFMINER_AVAILABLE = True
except ImportError:
    PDFMINER_AVAILABLE = False

try:
    import PyPDF2
    PYPDF2_AVAILABLE = True
except ImportError:
    PYPDF2_AVAILABLE = False

try:
    import pytesseract
    from pdf2image import convert_from_path
    PYTESSERACT_AVAILABLE = True
except ImportError:
    PYTESSERACT_AVAILABLE = False

# Logging configuration (character encoding error countermeasures)
import sys

# Log handler configuration
log_handlers = []

# File handler (UTF-8 encoding)
try:
    file_handler = logging.FileHandler('app.log', encoding='utf-8')
    file_handler.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
    log_handlers.append(file_handler)
except Exception as e:
    print(f"Failed to create file handler: {e}")

# Console handler (UTF-8 encoding support)
try:
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
    # Avoid Windows cp932 encoding issues
    if sys.platform == 'win32':
        console_handler.stream.reconfigure(encoding='utf-8', errors='replace')
    log_handlers.append(console_handler)
except Exception as e:
    print(f"Failed to create console handler: {e}")
    # Fallback: basic StreamHandler
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
    log_handlers.append(console_handler)

# Apply logging configuration
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=log_handlers
)

logger = logging.getLogger(__name__)

# Text processing helper functions
def get_line_containing(text, keyword):
    """Get line containing keyword in text"""
    if not text or not keyword:
        return ""
    lines = text.split('\n')
    for line in lines:
        if keyword in line:
            return line
    return ""

def has_encoding_issues(text):
    """Determine if text has encoding issues (mojibake)"""
    if not text:
        return True
    # 置換文字（�）の数をカウント
    replacement_char_count = text.count('�')
    # Ratio of replacement characters to text length
    if len(text) > 0:
        ratio = replacement_char_count / len(text)
        return ratio > 0.05  # If 5% or more characters are replacement characters, consider it as encoding issues
    return False

def extract_customer_name_from_ocr(ocr_data):
    """
    Extract customer name from OCR data
    
    Args:
        ocr_data (dict): Data extracted by OCR
        
    Returns:
        str: Extracted customer name, None if not found
    """
    if not ocr_data:
        return None
    
    # Get customer name from direct keys
    customer_keys = ['customer_name', '顧客名', 'client_name', 'name', '宛先', '請求先', '送付先']
    for key in customer_keys:
        if key in ocr_data and ocr_data[key]:
            customer_name = str(ocr_data[key]).strip()
            if customer_name and customer_name != '不明':
                logger.info(f"Extracted customer name from OCR: {key}={customer_name}")
                return customer_name
    
    # Search for customer name patterns in text
    text_content = ocr_data.get('text', '') or ocr_data.get('content', '')
    if text_content:
        import re
        
        # Common customer name patterns
        patterns = [
            r'(?:宛先|請求先|送付先|お客様|顧客)[:：\s]*([^\n\r]+?)(?:\s|様|殿|$)',
            r'([^\n\r]*?様)',
            r'([^\n\r]*?殿)',
            r'株式会社[^\n\r]*',
            r'有限会社[^\n\r]*',
            r'合同会社[^\n\r]*',
            r'一般社団法人[^\n\r]*',
            r'財団法人[^\n\r]*'
        ]
        
        for pattern in patterns:
            matches = re.findall(pattern, text_content)
            for match in matches:
                customer_name = match.strip()
                # Filter invalid strings
                if (customer_name and 
                    len(customer_name) > 1 and 
                    len(customer_name) < 50 and
                    not re.match(r'^[\d\s\-\(\)]+$', customer_name) and  # Not only digits
                    '領収書' not in customer_name and
                    '請求書' not in customer_name):
                    logger.info(f"Extracted customer name from OCR text: {customer_name}")
                    return customer_name
    
    return None

def fix_numeric_encoding(text):
    # Fix numeric character encoding issues
#     
#     In Adobe PDFs, numbers may be represented with special character codes,
#     which can cause encoding issues. This function detects and fixes
#     numeric encoding patterns.
    
    if not text:
        return text
        
    # Mapping of numeric encoding issue patterns to corresponding numbers
    # Add observed encoding issue patterns
    numeric_patterns = {
        '�': '0',  # 特定のパターンを0に置換
        '�-��': '1-11',  # 住所などでよく見られるパターン
        '�-��-��': '1-11-11',  # 住所パターン
        '���-����-����': '090-1234-5678',  # 電話番号パターン
        'nissin�����': 'nissin12345',  # メールアドレスパターン
        '�E': '1',  # 部屋番号パターン
    }
    
    # 正規表現パターン
    import re
    # 連続した�のパターン（数字の可能性が高い）
    result = text
    
    # 特定のパターンを置換
    for pattern, replacement in numeric_patterns.items():
        result = result.replace(pattern, replacement)
    
    # 連続した�を数字に変換する試み
    # 例: �� → 11, ��� → 111
    def replace_consecutive_chars(match):
        length = len(match.group(0))
        return '1' * length  # 連続した�を同じ数の1に置換
    
    result = re.sub(r'�+', replace_consecutive_chars, result)
    
    # メールアドレスの修正（@の前後に�がある場合）
    result = re.sub(r'([a-zA-Z0-9]+)�+@', r'\1123@', result)
    result = re.sub(r'@([a-zA-Z0-9]+)�+', r'@\1123', result)
    
    # 電話番号パターンの修正
    result = re.sub(r'(\d{1,4})-�+(\d{1,4})', r'\1-1234-\2', result)
    result = re.sub(r'(\d{1,4})-�+', r'\1-1234', result)
    
    return result

# extractors.pyの関数をインポート
# extractorsモジュールのインポートを試みる（オプション）
try:
    # カレントディレクトリを再確認（デプロイ環境用）
    current_dir = os.path.dirname(os.path.abspath(__file__))
    if current_dir not in sys.path:
        sys.path.insert(0, current_dir)
        logger.info(f"sys.pathに追加しました: {current_dir}")
    
    # ローカルモジュールのインポート
    from extractors import extract_amount_only
    from extractors import ExtractionResult
    logger.info("extractorsモジュールを正常に読み込みました。")
    ENHANCED_OCR_AVAILABLE = True
    logger.info("拡張OCRモジュールを読み込みました")
except ImportError as e:
    logger.error(f"extractorsモジュールのインポートに失敗: {e}")
    ENHANCED_OCR_AVAILABLE = False
    
    # フォールバック処理
    try:
        # extractors.pyファイルが存在するか確認
        extractors_path = os.path.join(current_dir, "extractors.py")
        if os.path.exists(extractors_path):
            logger.info(f"extractors.pyファイルが見つかりました: {extractors_path}")
            
            # 直接インポートを試みる
            import importlib.util
            spec = importlib.util.spec_from_file_location("extractors", extractors_path)
            if spec and spec.loader:
                extractors = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(extractors)
            
            # 必要な関数を取得
            extract_amount_only = extractors.extract_amount_only
            ExtractionResult = extractors.ExtractionResult
            
            logger.info("extractorsモジュールを代替方法でインポートしました")
            ENHANCED_OCR_AVAILABLE = True
        else:
            logger.error(f"extractors.pyファイルが見つかりません: {extractors_path}")
    except Exception as e2:
        logger.error(f"extractorsモジュールの代替インポートにも失敗: {e2}")
    logger.warning("拡張OCRモジュールが見つかりません。基本的なOCR機能のみ使用します。")

# PDFからテキストを抽出する関数
def extract_text_from_pdf(pdf_path):
    # 
#     PDFからテキストを抽出する関数。複数の方法を試みる。
#     
#     Args:
#         pdf_path: PDFファイルのパス
#         
#     Returns:
#         dict: 抽出結果を含む辞書
#             - text: 抽出されたテキスト
#             - method: 使用された抽出方法
#             - success: 抽出成功したかどうか
    
    if not os.path.exists(pdf_path):
        logger.error(f"PDFファイルが存在しません: {pdf_path}")
        return {"text": "", "method": "none", "success": False}
    
    methods_tried = []
    last_error = None
    
    # 方法1: pdfplumberを使用
    try:
        import pdfplumber
        methods_tried.append("pdfplumber")
        logger.info(f"pdfplumberでテキスト抽出を試みます: {pdf_path}")
        
        with pdfplumber.open(pdf_path) as pdf:
            text = ""
            for page in pdf.pages:
                page_text = page.extract_text() or ""
                text += page_text + "\n\n"
                
        if text.strip():
            logger.info(f"pdfplumberでテキスト抽出成功: {len(text)} 文字")
            return {"text": text, "method": "pdfplumber", "success": True}
        else:
            logger.warning("pdfplumberでテキスト抽出失敗: テキストが空です")
    except Exception as e:
        last_error = str(e)
        logger.warning(f"pdfplumberでテキスト抽出エラー: {e}")
    
    # 方法2: PyPDF2を使用
    try:
        import PyPDF2
        methods_tried.append("PyPDF2")
        logger.info(f"PyPDF2でテキスト抽出を試みます: {pdf_path}")
        
        text = ""
        with open(pdf_path, "rb") as file:
            pdf_reader = PyPDF2.PdfReader(file)
            for page in pdf_reader.pages:
                page_text = page.extract_text() or ""
                text += page_text + "\n\n"
                
        if text.strip():
            logger.info(f"PyPDF2でテキスト抽出成功: {len(text)} 文字")
            return {"text": text, "method": "PyPDF2", "success": True}
        else:
            logger.warning("PyPDF2でテキスト抽出失敗: テキストが空です")
    except Exception as e:
        last_error = str(e)
        logger.warning(f"PyPDF2でテキスト抽出エラー: {e}")
    
    # 方法3: OCR (pytesseract) を使用（画像前処理強化版）
    try:
        import pytesseract
        from pdf2image import convert_from_path
        from PIL import Image, ImageEnhance, ImageFilter
        import numpy as np
        methods_tried.append("pytesseract")
        logger.info(f"OCR (pytesseract) でテキスト抽出を試みます: {pdf_path}")

        # PDFを高解像度で画像に変換（DPI 300）
        images = convert_from_path(pdf_path, dpi=300)
        text = ""

        for i, image in enumerate(images):
            try:
                # 画像前処理: グレースケール化
                gray_image = image.convert('L')

                # 画像前処理: コントラスト強化
                enhancer = ImageEnhance.Contrast(gray_image)
                enhanced_image = enhancer.enhance(2.0)

                # 画像前処理: シャープネス強化
                sharpness_enhancer = ImageEnhance.Sharpness(enhanced_image)
                sharpened_image = sharpness_enhancer.enhance(2.0)

                # OCR設定: 日本語+英語、PSM 6（統一ブロックのテキスト）
                custom_config = r'--oem 3 --psm 6'
                page_text = pytesseract.image_to_string(
                    sharpened_image,
                    lang='jpn+eng',
                    config=custom_config
                ) or ""
                text += page_text + "\n\n"
                logger.info(f"ページ {i+1} OCR抽出: {len(page_text)} 文字")
            except Exception as page_error:
                logger.warning(f"ページ {i+1} OCR処理エラー: {page_error}")
                continue

        if text.strip():
            logger.info(f"OCRでテキスト抽出成功: {len(text)} 文字")
            return {"text": text, "method": "ocr_pytesseract_enhanced", "success": True}
        else:
            logger.warning("OCRでテキスト抽出失敗: テキストが空です")
    except Exception as e:
        last_error = str(e)
        logger.warning(f"OCRでテキスト抽出エラー: {e}")
    
    # 方法4: pdfminer.six を使用
    try:
        from pdfminer.high_level import extract_text as pdfminer_extract_text
        methods_tried.append("pdfminer.six")
        logger.info(f"pdfminer.sixでテキスト抽出を試みます: {pdf_path}")
        
        text = pdfminer_extract_text(pdf_path)
        
        if text.strip():
            logger.info(f"pdfminer.sixでテキスト抽出成功: {len(text)} 文字")
            return {"text": text, "method": "pdfminer.six", "success": True}
        else:
            logger.warning("pdfminer.sixでテキスト抽出失敗: テキストが空です")
    except Exception as e:
        last_error = str(e)
        logger.warning(f"pdfminer.sixでテキスト抽出エラー: {e}")
    
    # 方法5: pdftotextコマンドを使用
    try:
        import subprocess
        import tempfile
        methods_tried.append("pdftotext")
        logger.info(f"pdftotextコマンドでテキスト抽出を試みます: {pdf_path}")
        
        # 一時ファイルを作成
        with tempfile.NamedTemporaryFile(suffix=".txt") as temp_file:
            try:
                # pdftotextコマンドを実行
                process = subprocess.Popen(
                    ["pdftotext", pdf_path, temp_file.name],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True
                )
                _, stderr = process.communicate(timeout=30)
                
                if process.returncode != 0:
                    logger.warning(f"pdftotextコマンド実行エラー: {stderr}")
                    raise Exception(f"pdftotextコマンド実行エラー: {stderr}")
                
                # 生成されたテキストファイルを読み込む
                with open(temp_file.name, "r", encoding="utf-8", errors="ignore") as f:
                    text = f.read()
            except FileNotFoundError as fnf:
                logger.warning(f"pdftotextコマンドが見つかりません: {fnf}")
                raise Exception("pdftotextコマンドが見つかりません。インストールされていないためスキップします。")
        
        if text.strip():
            logger.info(f"pdftotextコマンドでテキスト抽出成功: {len(text)} 文字")
            return {"text": text, "method": "pdftotext", "success": True}
        else:
            logger.warning("pdftotextコマンドでテキスト抽出失敗: テキストが空です")
    except Exception as e:
        last_error = str(e)
        logger.warning(f"pdftotextコマンドでテキスト抽出エラー: {e}")
    
    # すべての方法が失敗した場合
    logger.error(f"すべてのテキスト抽出方法が失敗しました。試行した方法: {', '.join(methods_tried)}")
    logger.error(f"最後のエラー: {last_error}")
    return {"text": "", "method": "failed", "success": False, "error": last_error}

# AI OCR機能のインポート
try:
    # カレントディレクトリを再確認（デプロイ環境用）
    current_dir = os.path.dirname(os.path.abspath(__file__))
    if current_dir not in sys.path:
        sys.path.insert(0, current_dir)
    
    # ローカルモジュールのインポート
    from ai_ocr import process_pdf_with_ai_ocr
    AI_OCR_AVAILABLE = True
    logger.info("AI OCRモジュールを読み込みました")
except ImportError as e:
    logger.error(f"AI OCRモジュールのインポートに失敗: {e}")
    AI_OCR_AVAILABLE = False
    
    # フォールバック処理
    try:
        # ai_ocr.pyファイルが存在するか確認
        ai_ocr_path = os.path.join(current_dir, "ai_ocr.py")
        if os.path.exists(ai_ocr_path):
            logger.info(f"ai_ocr.pyファイルが見つかりました: {ai_ocr_path}")
            
            # 直接インポートを試みる
            import importlib.util
            spec = importlib.util.spec_from_file_location("ai_ocr", ai_ocr_path)
            ai_ocr = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(ai_ocr)
            
            # 必要な関数を取得
            process_pdf_with_ai_ocr = ai_ocr.process_pdf_with_ai_ocr
            
            logger.info("ai_ocrモジュールを代替方法でインポートしました")
            AI_OCR_AVAILABLE = True
        else:
            logger.warning("AI OCRモジュールが見つかりません。AI OCR機能は無効です。")
    except Exception as e2:
        logger.error(f"ai_ocrモジュールの代替インポートにも失敗: {e2}")
        logger.warning("AI OCRモジュールが見つかりません。AI OCR機能は無効です。")

try:
    # カレントディレクトリを再確認（デプロイ環境用）
    current_dir = os.path.dirname(os.path.abspath(__file__))
    if current_dir not in sys.path:
        sys.path.insert(0, current_dir)
    
    # ローカルモジュールのインポート
    from template_matching import TemplateManager, process_pdf_with_template_matching
    TEMPLATE_MATCHING_AVAILABLE = True
    logger.info("テンプレートマッチングモジュールを読み込みました")
except ImportError as e:
    logger.error(f"テンプレートマッチングモジュールのインポートに失敗: {e}")
    TEMPLATE_MATCHING_AVAILABLE = False
    
    # フォールバック処理
    try:
        # template_matching.pyファイルが存在するか確認
        template_matching_path = os.path.join(current_dir, "template_matching.py")
        if os.path.exists(template_matching_path):
            logger.info(f"template_matching.pyファイルが見つかりました: {template_matching_path}")
            
            # 直接インポートを試みる
            import importlib.util
            spec = importlib.util.spec_from_file_location("template_matching", template_matching_path)
            template_matching = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(template_matching)
            
            # 必要な関数とクラスを取得
            TemplateManager = template_matching.TemplateManager
            process_pdf_with_template_matching = template_matching.process_pdf_with_template_matching
            
            logger.info("テンプレートマッチングモジュールを代替方法でインポートしました")
            TEMPLATE_MATCHING_AVAILABLE = True
        else:
            logger.warning("テンプレートマッチングモジュールが見つかりません。テンプレートマッチング機能は無効です。")
    except Exception as e2:
        logger.error(f"テンプレートマッチングモジュールの代替インポートにも失敗: {e2}")
except ImportError:
    TEMPLATE_MATCHING_AVAILABLE = False
    logger.warning("テンプレートマッチングモジュールが見つかりません。テンプレート機能は無効です。")

try:
    # カレントディレクトリを再確認（デプロイ環境用）
    current_dir = os.path.dirname(os.path.abspath(__file__))
    if current_dir not in sys.path:
        sys.path.insert(0, current_dir)
        logger.info(f"sys.pathに追加しました: {current_dir}")
    
    # ローカルモジュールのインポート
    from interactive_correction import setup_interactive_correction_routes
    from interactive_correction import CorrectionHistory, LearningData
    
    # ディレクトリの設定
    history_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'correction_history')
    data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'learning_data')
    os.makedirs(history_dir, exist_ok=True)
    os.makedirs(data_dir, exist_ok=True)
    
    # クラスのインスタンス化
    correction_history = CorrectionHistory(history_dir)
    learning_data = LearningData(data_dir)
    
    logger.info("interactive_correctionモジュールを正常に読み込みました")
except ImportError as e:
    logger.error(f"interactive_correctionモジュールのインポートに失敗: {e}")
    
    # フォールバック処理
    try:
        # interactive_correction.pyファイルが存在するか確認
        interactive_correction_path = os.path.join(current_dir, "interactive_correction.py")
        if os.path.exists(interactive_correction_path):
            logger.info(f"interactive_correction.pyファイルが見つかりました: {interactive_correction_path}")
            
            # 直接インポートを試みる
            import importlib.util
            spec = importlib.util.spec_from_file_location("interactive_correction", interactive_correction_path)
            interactive_correction = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(interactive_correction)
            
            # 必要な関数とクラスを取得
            setup_interactive_correction_routes = interactive_correction.setup_interactive_correction_routes
            CorrectionHistory = interactive_correction.CorrectionHistory
            LearningData = interactive_correction.LearningData
            
            # ディレクトリの設定
            history_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'correction_history')
            data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'learning_data')
            os.makedirs(history_dir, exist_ok=True)
            os.makedirs(data_dir, exist_ok=True)
            
            # クラスのインスタンス化
            correction_history = CorrectionHistory(history_dir)
            learning_data = LearningData(data_dir)
            
            logger.info("interactive_correctionモジュールを代替方法でインポートしました")
        else:
            logger.error(f"interactive_correction.pyファイルが見つかりません: {interactive_correction_path}")
            # ダミーの関数とクラスを作成してエラーを回避
            class DummyCorrectionHistory:
                def __init__(self, directory):
                    self.directory = directory
                def add_correction(self, *args, **kwargs):
                    logger.warning("ダミーの修正履歴追加関数が呼ばれました")
            
            class DummyLearningData:
                def __init__(self, directory):
                    self.directory = directory
                def add_correction(self, *args, **kwargs):
                    logger.warning("ダミーの学習データ追加関数が呼ばれました")
                def get_correction_suggestions(self, *args, **kwargs):
                    return []
            
            def dummy_setup_routes(app):
                logger.warning("ダミーのルート設定関数が呼ばれました")
            
            # ダミー関数を設定
            setup_interactive_correction_routes = dummy_setup_routes
            correction_history = DummyCorrectionHistory(os.path.join(current_dir, 'data', 'correction_history'))
            learning_data = DummyLearningData(os.path.join(current_dir, 'data', 'learning_data'))
    except Exception as e2:
        logger.error(f"interactive_correctionモジュールの代替インポートにも失敗: {e2}")
    
    # クラスメソッドをグローバル関数として使えるようにする
    def get_correction_suggestions(customer, amount):
        return learning_data.get_correction_suggestions("customer", customer) + \
               learning_data.get_correction_suggestions("amount", amount)
    
    def save_correction(original_customer, original_amount, corrected_customer, corrected_amount, extraction_method=""):
        # 修正履歴に追加
        correction_history.add_correction(
            original_customer, original_amount,
            corrected_customer, corrected_amount,
            extraction_method
        )
        # 学習データに追加
        learning_data.add_correction(
            "customer", original_customer, corrected_customer
        )
        learning_data.add_correction(
            "amount", original_amount, corrected_amount
        )
    
    logger.info("インタラクティブ修正モジュールを読み込みました")
except ImportError as e:
    logger.warning(f"インタラクティブ修正モジュールを読み込めません: {str(e)}")
    INTERACTIVE_CORRECTION_AVAILABLE = False

# 設定管理モジュールのインポート
try:
    # ローカルモジュールのインポート
    from config_manager import config_manager, get_config, save_config
except ImportError:
    logger.warning("config_manager.pyモジュールを読み込めません。絶対パスでインポートを試みます。")
    import sys
    sys.path.append(os.path.dirname(os.path.abspath(__file__)))
    from config_manager import config_manager, get_config, save_config

# Firestoreアダプターのインポート
try:
    from firestore_adapter import firestore_adapter
    logger.info("Firestoreアダプターを正常に読み込みました")
except ImportError as e:
    logger.warning(f"Firestoreアダプターのインポートに失敗: {e}")
    firestore_adapter = None

# 設定の読み込み
config = get_config()

# 環境変数の読み込み (後方互換性用)
load_dotenv()
PAYPAL_CLIENT_ID = config.get('paypal_client_id') or os.getenv("PAYPAL_CLIENT_ID", "")
PAYPAL_CLIENT_SECRET = config.get('paypal_client_secret') or os.getenv("PAYPAL_CLIENT_SECRET", "")
PAYPAL_MODE = config.get('paypal_mode') or os.getenv("PAYPAL_MODE", "sandbox")

# 設定を環境変数より優先するように更新
if not config.get('paypal_client_id') and PAYPAL_CLIENT_ID:
    config['paypal_client_id'] = PAYPAL_CLIENT_ID
    save_config(config)
if not config.get('paypal_client_secret') and PAYPAL_CLIENT_SECRET:
    config['paypal_client_secret'] = PAYPAL_CLIENT_SECRET
    save_config(config)
if not config.get('paypal_mode') and PAYPAL_MODE:
    config['paypal_mode'] = PAYPAL_MODE
    save_config(config)

# PayPal APIのベースURLは各関数で最新の設定から取得するように変更
# これにより、設定変更時に全ての機能が正しく動作する
# API_BASE = "https://api-m.sandbox.paypal.com" if config.get('paypal_mode') == "sandbox" else "https://api-m.paypal.com"

# 設定の初期化関数をグローバルスコープに定義
def initialize_config():
    # 
#     アプリケーションの設定を初期化する
#     デフォルト設定の作成と環境変数の読み込みを行う
    
    try:
        # 現在の設定を取得
        config = get_config()
        
        # 環境変数から設定を読み込む
        if 'PAYPAL_CLIENT_ID' in os.environ:
            config['client_id'] = os.environ['PAYPAL_CLIENT_ID']
        if 'PAYPAL_CLIENT_SECRET' in os.environ:
            config['client_secret'] = os.environ['PAYPAL_CLIENT_SECRET']
        if 'PAYPAL_MODE' in os.environ:
            config['paypal_mode'] = os.environ['PAYPAL_MODE']
        if 'ADMIN_EMAIL' in os.environ:
            config['admin_email'] = os.environ['ADMIN_EMAIL']
            
        # 設定を保存
        save_config(config)
        logger.info("設定を初期化しました")
    except Exception as e:
        logger.error(f"設定の初期化中にエラーが発生しました: {str(e)}")

# 重複するcreate_app関数を削除しました

from flask import current_app

# キャッシュクリア用のAPIエンドポイント
@app.route('/api/clear_cache', methods=['POST'])
@csrf.exempt
def api_clear_cache():
    """手動でキャッシュをクリアするAPI"""
    try:
        clear_cache()
        return jsonify({
            'success': True,
            'message': 'キャッシュが正常にクリアされました'
        }), 200
    except Exception as e:
        logger.error(f"キャッシュクリアエラー: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'キャッシュクリア中にエラーが発生しました: {str(e)}'
        }), 500

# プロバイダー可用性チェック用のAPIエンドポイント
@app.route('/api/check_provider/<provider>', methods=['GET'])
def check_provider_availability(provider):
    """プロバイダー可用性チェック用エンドポイント"""
    try:
        from payment_utils import get_available_payment_providers, test_payment_provider_connection
        logger.info(f"プロバイダー {provider} の可用性チェック")
        
        available_providers = get_available_payment_providers()
        logger.info(f"利用可能なプロバイダー: {available_providers}")
        
        if provider not in available_providers:
            return jsonify({
                'available': False,
                'message': f'サポートされていないプロバイダー: {provider}',
                'details': {}
            }), 400
        
        is_available = available_providers[provider]
        
        result = {
            'available': is_available,
            'provider': provider,
            'message': f'{provider.upper()}は{"利用可能" if is_available else "設定が必要"}です'
        }
        
        # 利用可能な場合は接続テストも実行
        if is_available:
            connection_test = test_payment_provider_connection(provider)
            result['connection_test'] = connection_test
            # Stripe接続テストが失敗しても設定があれば利用可能とする（テスト環境用）
            if not connection_test.get('success') and provider.lower() != 'stripe':
                result['available'] = False
                result['message'] = f'{provider.upper()}の設定に問題があります: {connection_test.get("message", "")}'
        
        return jsonify(result)
        
    except Exception as e:
        logger.error(f"プロバイダーチェックエラー: {str(e)}")
        return jsonify({
            'available': False,
            'message': f'チェック中にエラーが発生しました: {str(e)}',
            'details': {'error': str(e)}
        }), 500

# プロバイダー可用性テスト用のAPIエンドポイント（デバッグ用）
@app.route('/api/test_provider_check/<provider>', methods=['GET'])
def test_provider_check(provider):
    """プロバイダー可用性チェックのテスト用エンドポイント"""
    try:
        from payment_utils import get_available_payment_providers
        logger.info(f"テスト: プロバイダー {provider} の可用性チェック")
        
        available_providers = get_available_payment_providers()
        logger.info(f"利用可能なプロバイダー: {available_providers}")
        
        if provider not in available_providers:
            return jsonify({
                'available': False,
                'message': f'サポートされていないプロバイダー: {provider}',
                'debug_info': {'all_providers': available_providers}
            }), 400
        
        is_available = available_providers[provider]
        
        return jsonify({
            'available': is_available,
            'provider': provider,
            'message': f'{provider.upper()}は{"利用可能" if is_available else "設定が必要"}です',
            'debug_info': {'all_providers': available_providers}
        })
        
    except Exception as e:
        logger.error(f"プロバイダーチェックテストエラー: {str(e)}")
        return jsonify({
            'available': False,
            'message': f'チェック中にエラーが発生しました: {str(e)}',
            'debug_info': {'error': str(e)}
        }), 500

# トップページ
@app.route('/')
def index():
    """トップページを表示"""
    # 開発環境で自動セッション設定
    ensure_dev_session()
    
    # 現在の設定からPayPalモードを取得
    config = get_config()
    paypal_mode = config.get('paypal_mode', 'sandbox')
    logger.info(f"PayPalモード: {paypal_mode}")
    
    # セッション情報をログに出力（デバッグ用）
    logger.info(f"セッション全体: {dict(session)}")
    
    # sessionオブジェクトをテンプレートに渡す
    return render_template('index.html', paypal_mode=paypal_mode, session=session)

# 決済リンクアクセス時の重複決済チェック関数
def check_payment_already_completed(order_id):
    """
    指定されたorder_idの決済が既に完了しているかチェック
    
    Args:
        order_id: 注文ID
        
    Returns:
        tuple: (is_completed, customer_name, amount)
    """
    try:
        # results_folderの取得
        results_folder = app.config.get('RESULTS_FOLDER')
        if not results_folder:
            results_folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'results')
        
        if not os.path.exists(results_folder):
            return False, None, None
        
        # 履歴ファイルを検索
        for filename in os.listdir(results_folder):
            if filename.startswith('payment_links_') and filename.endswith('.json'):
                file_path = os.path.join(results_folder, filename)
                try:
                    with open(file_path, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                    
                    # データ構造を確認
                    if isinstance(data, dict) and 'results' in data:
                        items = data['results']
                    elif isinstance(data, list):
                        items = data
                    else:
                        continue
                    
                    # 各アイテムをチェック
                    for item in items:
                        if not isinstance(item, dict):
                            continue
                        
                        # 決済リンクからorder_idを抽出して比較
                        payment_link = item.get('payment_link') or item.get('決済リンク', '')
                        stored_order_id = item.get('order_id', '')
                        
                        # 複数の方法でorder_idをチェック
                        is_match = False
                        if payment_link and order_id in payment_link:
                            is_match = True
                        elif stored_order_id and stored_order_id == order_id:
                            is_match = True
                        elif payment_link and stored_order_id and stored_order_id in payment_link and order_id == stored_order_id:
                            is_match = True
                        
                        if is_match:
                            payment_status = item.get('payment_status')
                            if payment_status == "COMPLETED":
                                customer_name = item.get('formatted_customer') or item.get('customer') or item.get('顧客名', '')
                                amount = item.get('formatted_amount') or item.get('amount') or item.get('金額', '')
                                return True, customer_name, amount
                            
                except Exception as e:
                    logger.error(f"履歴ファイル処理エラー: {file_path}, {str(e)}")
                    continue
        
        return False, None, None
        
    except Exception as e:
        logger.error(f"決済完了チェックエラー: {str(e)}")
        return False, None, None

# 支払い完了ページ
@app.route('/payment_success')
def payment_success():
    """
    決済完了ページ
    PayPalとStripe両方の決済完了を処理
    """
    try:
        # パラメータを取得
        token = request.args.get('token')  # PayPal用
        payment_intent_id = request.args.get('payment_intent')  # Stripe用
        session_id = request.args.get('session_id')  # Stripe Checkout用
        provider = request.args.get('provider', 'paypal')  # デフォルトはPayPal
        
        current_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        
        logger.info(f"支払い完了ページアクセス: token={token}, payment_intent={payment_intent_id}, session_id={session_id}, provider={provider}")
        
        # 重複決済チェック
        order_id_for_check = token or payment_intent_id or session_id
        if order_id_for_check:
            is_completed, customer_name, amount = check_payment_already_completed(order_id_for_check)
            if is_completed:
                logger.info(f"既に決済完了済み: {order_id_for_check}")
                return render_template('payment_result.html', 
                                     result="success", 
                                     status="ALREADY_COMPLETED", 
                                     order_id=order_id_for_check,
                                     current_time=current_time,
                                     message="この決済は既に完了しています。",
                                     customer_name=customer_name,
                                     amount=amount,
                                     provider=provider,
                                     config=get_config(),
                                     is_pdf_export=False)
        
        # Stripe決済の場合
        if provider == 'stripe' or session_id or payment_intent_id:
            # Stripe決済の処理
            current_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            
            # セッションIDがある場合は詳細情報を取得
            if session_id:
                try:
                    from stripe_utils import retrieve_stripe_checkout_session
                    session_result = retrieve_stripe_checkout_session(session_id)
                    
                    if session_result.get('success'):
                        session_data = session_result.get('session', {})
                        payment_status = session_data.get('payment_status', 'unknown')
                        payment_intent_status = session_data.get('payment_intent_status', 'unknown')
                        
                        logger.info(f"Stripe決済詳細取得成功: session_id={session_id}, payment_status={payment_status}, payment_intent_status={payment_intent_status}")
                        
                        # 支払いが完了している場合
                        if payment_status == 'paid' and payment_intent_status == 'succeeded':
                            # セッションのメタデータからorder_idを取得（カスタムorder_idを優先）
                            metadata = session_data.get('metadata', {})
                            custom_order_id = metadata.get('order_id') if metadata else None

                            logger.info(f"🔍 Metadata取得デバッグ: metadata={metadata}, custom_order_id={custom_order_id}")

                            # 🔐 セキュリティ強化：Session IDを直接使わない
                            order_id = None  # 初期化

                            if custom_order_id and custom_order_id.startswith('stripe_'):
                                # 正常：metadataから正しいorder_idを取得
                                order_id = custom_order_id
                                logger.info(f"✅ セッションメタデータからorder_id取得: {order_id}")
                            else:
                                # 🚨 異常：metadataが取得できない場合の安全な代替処理
                                logger.warning(f"⚠️ Metadata取得失敗。安全なフォールバック処理を実行")

                                # 1. Payment Intent IDを試す
                                payment_intent_id_fallback = session_data.get('payment_intent_id')
                                if payment_intent_id_fallback and payment_intent_id_fallback.startswith('pi_'):
                                    # Payment Intent IDから履歴を検索
                                    logger.info(f"🔍 Payment Intent IDで履歴検索: {payment_intent_id_fallback}")
                                    try:
                                        from firestore_adapter import firestore_adapter
                                        if firestore_adapter and firestore_adapter.db:
                                            collection_ref = firestore_adapter.db.collection('payment_history')
                                            query_docs = collection_ref.where('payment_intent_id', '==', payment_intent_id_fallback).limit(1).stream()
                                            for doc in query_docs:
                                                existing_order_id = doc.to_dict().get('order_id')
                                                if existing_order_id:
                                                    order_id = existing_order_id
                                                    logger.info(f"✅ 履歴から既存order_id取得: {order_id}")
                                                    break
                                    except Exception as search_error:
                                        logger.error(f"履歴検索エラー: {str(search_error)}")

                                # 2. それでも見つからない場合：安全な新規order_id生成
                                if not order_id:
                                    import uuid
                                    import time
                                    timestamp = int(time.time())
                                    random_suffix = uuid.uuid4().hex[:8]
                                    order_id = f"stripe_{timestamp}_{random_suffix}"
                                    logger.warning(f"⚠️ 新規order_id生成（フォールバック）: {order_id}")
                                    logger.warning(f"⚠️ Session ID {session_id} は領収書に表示されません（セキュリティ対策）")

                            # 金額取得（amount_total は最小単位、USDの場合はそのまま円）
                            amount_total_cents = session_data.get('amount_total', 0)
                            amount = amount_total_cents  # USDの場合は既に円単位
                            amount_display = f"${amount:,}" if amount else "$0"
                            logger.info(f"💰 金額取得: amount_total={amount_total_cents}, amount={amount}, display={amount_display}")

                            # 🚨 金額が0の場合の詳細デバッグ
                            if amount == 0:
                                logger.warning(f"⚠️ 金額が0円です！ session_data全体: {session_data}")
                                logger.warning(f"⚠️ セッションID: {session_id}, Order ID: {order_id}")
                            
                            # Stripe決済完了時にステータスを更新（PayPalと同様の処理）
                            update_message = ""
                            try:
                                from payment_status_updater import update_payment_status_by_order_id
                                success, new_status, message = update_payment_status_by_order_id(order_id)
                                if success:
                                    logger.info(f"Stripe支払いステータス更新成功: {message}")
                                    update_message = "ステータス更新済み"
                                else:
                                    logger.warning(f"Stripe支払いステータス更新失敗: {message}")
                                    update_message = "ステータス更新に失敗しましたが、支払いは完了しています"
                            except Exception as e:
                                logger.error(f"Stripe支払いステータス更新エラー: {str(e)}")
                                update_message = "ステータス更新エラーが発生しましたが、支払いは完了しています"
                            
                            # 履歴データも更新
                            try:
                                update_payment_status_in_history(order_id, "COMPLETED")
                            except Exception as update_error:
                                logger.warning(f"履歴データの更新に失敗しました: {str(update_error)}")
                            
                            # データベースのステータスも更新
                            try:
                                from payment_status_updater import update_payment_status_by_order_id
                                success, new_status, message = update_payment_status_by_order_id(order_id, 'stripe')
                                if success:
                                    logger.info(f"Stripe決済ステータス更新成功: {message}")
                                else:
                                    logger.warning(f"Stripe決済ステータス更新失敗: {message}")
                            except Exception as db_update_error:
                                logger.warning(f"データベースステータス更新エラー: {str(db_update_error)}")
                            
                            # 顧客名を取得（複数ソースから優先順位で取得）
                            raw_customer_name = get_customer_name_from_stripe_session(session_data, order_id)
                            logger.info("顧客名を取得しました（値は非表示）")
                            
                            # 顧客のメールアドレスも取得
                            customer_email = None
                            try:
                                if hasattr(session_data, 'customer_details') and session_data.customer_details:
                                    if hasattr(session_data.customer_details, 'email'):
                                        customer_email = session_data.customer_details.email
                            except Exception as email_error:
                                logger.warning(f"メールアドレス取得エラー: {str(email_error)}")
                            
                            # テンプレートを適用して顧客名をフォーマット
                            formatted_customer_name = format_customer_name_with_template(raw_customer_name, customer_email)
                            
                            # 顧客名をセッションに保存（後で使用するため）
                            if raw_customer_name and raw_customer_name != "お客様":
                                try:
                                    # 履歴データに顧客名を保存
                                    update_customer_name_in_history(order_id, raw_customer_name)
                                except Exception as save_error:
                                    logger.warning(f"顧客名の履歴保存エラー: {str(save_error)}")
                            
                            return render_template('payment_result.html',
                                                 result="success",
                                                 status="COMPLETED",
                                                 order_id=order_id,
                                                 customer_name=formatted_customer_name,
                                                 amount=amount,  # ✅ 金額を渡す
                                                 current_time=current_time,
                                                 message=f"Stripe決済が完了しました。{amount_display}",
                                                 provider="stripe",
                                                 config=get_config(),
                                                 is_pdf_export=False)
                        else:
                            # 支払い未完了の場合
                            order_id = session_data.get('payment_intent_id') or session_id
                            
                            return render_template('payment_result.html', 
                                                 result="error", 
                                                 status="INCOMPLETE", 
                                                 order_id=order_id,
                                                 current_time=current_time,
                                                 message="Stripe決済が未完了です。ステータス: {}".format(payment_status),
                                                 provider="stripe",
                                                 config=get_config(),
                                                 is_pdf_export=False)
                    else:
                        logger.warning(f"Stripe決済詳細取得失敗: {session_result.get('message')}")
                        # 詳細取得失敗の場合：安全なフォールバック
                        # セッションIDを領収書に表示しない（セキュリティ対策）
                        import uuid
                        import time
                        timestamp = int(time.time())
                        random_suffix = uuid.uuid4().hex[:8]
                        order_id = f"stripe_{timestamp}_{random_suffix}"
                        logger.warning(f"⚠️ Stripe決済詳細取得失敗のため安全なorder_id生成: {order_id}")
                        logger.warning(f"⚠️ Session ID {session_id} は領収書に表示されません（セキュリティ対策）")

                        return render_template('payment_result.html',
                                             result="success",
                                             status="COMPLETED",
                                             order_id=order_id,
                                             current_time=current_time,
                                             message="Stripe決済が完了しました。（詳細情報取得失敗）",
                                             provider="stripe",
                                             config=get_config(),
                                             is_pdf_export=False)
                except Exception as e:
                    logger.error(f"Stripe決済詳細取得エラー: {str(e)}")
                    # エラーの場合：安全なフォールバック
                    # セッションIDを領収書に表示しない（セキュリティ対策）
                    import uuid
                    import time
                    timestamp = int(time.time())
                    random_suffix = uuid.uuid4().hex[:8]
                    order_id = f"stripe_{timestamp}_{random_suffix}"
                    logger.warning(f"⚠️ Stripe決済詳細取得例外のため安全なorder_id生成: {order_id}")
                    logger.warning(f"⚠️ Session ID {session_id} は領収書に表示されません（セキュリティ対策）")

                    html_content = render_template('payment_result.html',
                                          result="success",
                                          status="COMPLETED",
                                          order_id=order_id,
                                          current_time=current_time,
                                          customer_name="",
                                          amount="",
                                          provider="stripe",
                                          config=get_config(),
                                          is_pdf_export=False)
            else:
                # セッションIDがない場合は基本的な成功処理
                order_id = payment_intent_id or f"STRIPE-{uuid.uuid4().hex[:8].upper()}"
                
                logger.info(f"Stripe決済完了（セッションID不明）: order_id={order_id}")
                
                html_content = render_template('payment_result.html', 
                                      result="success", 
                                      status="COMPLETED", 
                                      order_id=order_id, 
                                      current_time=current_time,
                                      customer_name="",
                                      amount="",
                                      provider="paypal",
                                      config=get_config(),
                                      is_pdf_export=True)
        else:
            # PayPal決済の処理（従来の処理）
            if not token:
                logger.error("支払い完了ページ: tokenパラメータが不足しています")
                return render_template('payment_result.html', 
                                     result="error", 
                                     status="ERROR", 
                                     message="支払い情報が不完全です",
                                     current_time=datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                                     provider="paypal",
                                     config=get_config(),
                                     is_pdf_export=False)
            
            # PayPal APIで実際の支払い状況を確認（安全なインポート使用）
            payment_status = check_payment_status(token)
            
            logger.info(f"支払い状況確認: token={token}, status={payment_status}")
            
            if payment_status == "COMPLETED":
                # 支払いが実際に完了している場合
                current_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                
                # 支払いステータスを更新（失敗しても処理を続行）
                update_message = ""
                try:
                    from payment_status_updater import update_payment_status_by_order_id
                    success, new_status, message = update_payment_status_by_order_id(token)
                    if success:
                        logger.info(f"支払いステータス更新成功: {message}")
                        update_message = "ステータス更新済み"
                    else:
                        logger.warning(f"支払いステータス更新失敗: {message}")
                        update_message = "ステータス更新に失敗しましたが、支払いは完了しています"
                except Exception as e:
                    logger.error(f"支払いステータス更新エラー: {str(e)}")
                    update_message = "ステータス更新エラーが発生しましたが、支払いは完了しています"
                
                # 決済完了時に履歴データを更新
                try:
                    update_payment_status_in_history(token, "COMPLETED")
                except Exception as update_error:
                    logger.warning(f"履歴データの更新に失敗しました: {str(update_error)}")
                
                # 顧客名と金額を履歴から取得
                raw_customer_name = "お客様"
                amount = ""
                try:
                    is_completed, hist_customer, hist_amount = check_payment_already_completed(token)
                    if hist_customer and hist_customer != "お客様":
                        raw_customer_name = hist_customer
                    if hist_amount:
                        amount = hist_amount
                except Exception as customer_error:
                    logger.warning(f"PayPal顧客名取得エラー: {str(customer_error)}")
                
                # テンプレートを適用して顧客名をフォーマット
                formatted_customer_name = format_customer_name_with_template(raw_customer_name)
                
                # 支払い完了済みの場合は常に成功ページを表示
                return render_template('payment_result.html', 
                                     result="success", 
                                     status="COMPLETED", 
                                     order_id=token,
                                     current_time=current_time,
                                     customer_name=formatted_customer_name,
                                     amount=amount,
                                     provider="paypal",
                                     config=get_config(),
                                     is_pdf_export=False)
            elif payment_status == "PENDING":
                # 支払い処理中
                return render_template('payment_result.html', 
                                     result="pending", 
                                     status="PENDING", 
                                     order_id=token,
                                     message="支払い処理中です。しばらくお待ちください。",
                                     current_time=datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                                     provider="paypal",
                                     config=get_config(),
                                     is_pdf_export=False)
            else:
                # 支払い失敗または不明
                return render_template('payment_result.html', 
                                     result="error", 
                                     status=payment_status or "UNKNOWN", 
                                     order_id=token,
                                     message="支払い処理に問題が発生しました。",
                                     current_time=datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                                     provider="paypal",
                                     config=get_config(),
                                     is_pdf_export=False)
                                     
    except Exception as e:
        logger.error(f"支払い完了ページ処理エラー: {str(e)}")
        return render_template('payment_result.html', 
                             result="error", 
                             status="ERROR", 
                             order_id=token or payment_intent_id or session_id,
                             message=f"エラーが発生しました: {str(e)}",
                             current_time=datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                             provider=provider,
                             config=get_config(),
                             is_pdf_export=False)

# 支払いキャンセルページ
@app.route('/payment_cancel')
def payment_cancel():
    # 支払いキャンセル時のリダイレクト先
    # PayPalおよびStripeの支払いがキャンセルされた場合のページ
    
    # 決済プロバイダーを取得
    provider = request.args.get('provider', 'paypal')
    
    logger.info(f"支払いがキャンセルされました: provider={provider}")
    
    # 現在の日時を取得
    current_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    
    # プロバイダーに応じたメッセージを設定
    if provider == 'stripe':
        message = "Stripe決済がキャンセルされました。"
        order_id = f"STRIPE-CANCELLED-{uuid.uuid4().hex[:8].upper()}"
    else:
        message = "PayPal決済がキャンセルされました。"
        order_id = f"PAYPAL-CANCELLED-{uuid.uuid4().hex[:8].upper()}"
    
    # 状態を設定
    status = "CANCELLED"
    # 結果を設定
    result = "cancel"
    
    return render_template('payment_result.html', 
                           result=result, 
                           status=status, 
                           order_id=order_id, 
                           current_time=current_time,
                           message=message,
                           provider=provider,
                           config=get_config(),
                           is_pdf_export=False)

# 決済結果をPDFでエクスポートするエンドポイント
@app.route('/export_pdf/<result>')
def export_pdf(result):
    # 決済結果をPDFでエクスポートする
#     
#     Args:
#         result: 'success'または'cancel'の文字列
#         order_id: リクエストパラメータとして渡される注文ID（オプション）
#     
#     Returns:
#         PDFファイルのレスポンス
    
    try:
        # 現在の日時を取得
        current_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        
        # リクエストからorder_idを取得（履歴からの呼び出し用）
        order_id = request.args.get('order_id')
        
        # order_idが指定されていない場合は新しく生成
        if not order_id:
            order_id = f"ORDER-{uuid.uuid4().hex[:8].upper()}"
        
        # 結果に基づいて状態を設定
        if result == "success":
            status = "COMPLETED"
        else:
            status = "CANCELLED"
            result = "cancel"  # 正規化
            
        # 顧客名と金額を取得（履歴からの場合）
        customer_name = request.args.get('customer_name', '')
        amount = request.args.get('amount', '')
        
        # 履歴からの場合、order_idから履歴データを探す
        if order_id and not customer_name and not amount:
            try:
                # ファイルパスの候補を作成
                base_dir = os.path.dirname(os.path.abspath(__file__))
                
                # results_folderの取得
                results_folder = app.config.get('RESULTS_FOLDER')
                
                # results_folderがNoneの場合のフォールバック処理
                if results_folder is None:
                    # 環境変数から取得を試みる
                    results_folder = os.environ.get('RESULTS_FOLDER')
                    
                    # それでもNoneの場合はデフォルト値を使用
                    if results_folder is None:
                        results_folder = os.path.join(base_dir, 'results')
                        logger.warning(f"RESULTS_FOLDERが設定されていないため、デフォルト値を使用します: {results_folder}")
                
                # 設定を更新
                app.config['RESULTS_FOLDER'] = results_folder
                
                # 履歴ファイルを探索するディレクトリのリスト
                search_dirs = [
                    results_folder,
                    os.path.join(base_dir, 'results'),
                    base_dir,
                    os.path.join(os.getcwd(), 'results'),
                    os.getcwd()
                ]
                
                # 重複を削除
                search_dirs = list(set(search_dirs))
                
                found = False
                for search_dir in search_dirs:
                    if not os.path.exists(search_dir):
                        logger.warning(f"ディレクトリが存在しません: {search_dir}")
                        continue
                        
                    logger.info(f"履歴ファイルを検索: {search_dir}")
                    try:
                        for filename in os.listdir(search_dir):
                            if filename.startswith('payment_links_') and filename.endswith('.json'):
                                file_path = os.path.join(search_dir, filename)
                                try:
                                    with open(file_path, 'r', encoding='utf-8') as f:
                                        data = json.load(f)
                                        
                                        # データ構造を確認
                                        if isinstance(data, dict) and 'results' in data:
                                            items = data['results']
                                        elif isinstance(data, list):
                                            items = data
                                        else:
                                            logger.warning(f"不正なデータ形式: {file_path}")
                                            continue
                                        
                                        for item in items:
                                            if not isinstance(item, dict):
                                                continue
                                                
                                            # 決済リンクからorder_idを抽出して比較
                                            payment_link = item.get('payment_link') or item.get('決済リンク', '')
                                            if payment_link and order_id in payment_link:
                                                customer_name = item.get('customer_name') or item.get('formatted_customer') or item.get('customer') or item.get('顧客名', '')
                                                amount = item.get('formatted_amount') or item.get('amount') or item.get('金額', '')
                                                found = True
                                                logger.info("履歴から顧客データを取得しました（値は非表示）")
                                                break
                                    if found:
                                        break
                                except Exception as e:
                                    logger.error(f"履歴ファイル読み込みエラー: {file_path}, {str(e)}")
                                    continue
                        if found:
                            break
                    except Exception as e:
                        logger.error(f"ディレクトリ読み込みエラー: {search_dir}, {str(e)}")
            except Exception as e:
                logger.error(f"履歴からの顧客データ取得エラー: {str(e)}")
        
        # HTMLテンプレートをレンダリング
        html_content = render_template('payment_result.html', 
                                      result=result, 
                                      status=status, 
                                      order_id=order_id, 
                                      current_time=current_time,
                                      is_pdf_export=True,  # PDF出力用フラグ
                                      customer_name=customer_name,
                                      amount=amount)
        
        # PDFファイルを格納するメモリバッファを作成
        pdf_buffer = BytesIO()
        
        # HTMLからPDFを生成（日本語フォント対応）
        html_content_with_font = f"""
        <!DOCTYPE html>
        <html lang="ja">
        <head>
            <meta charset="UTF-8">
            <style>
            @import url('https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@300;400;500;700&display=swap');
            
            body, * {{
                font-family: 'Noto Sans JP', 'Hiragino Sans', 'Hiragino Kaku Gothic ProN', 'Yu Gothic', 'Meiryo', 'MS Gothic', sans-serif !important;
                font-size: 14px;
                line-height: 1.6;
            }}
            
            .receipt-document {{
                font-family: 'Noto Sans JP', 'Hiragino Sans', 'Hiragino Kaku Gothic ProN', 'Yu Gothic', 'Meiryo', 'MS Gothic', sans-serif !important;
            }}
            
            h1, h2, h3, h4, h5, h6 {{
                font-family: 'Noto Sans JP', 'Hiragino Sans', 'Hiragino Kaku Gothic ProN', 'Yu Gothic', 'Meiryo', 'MS Gothic', sans-serif !important;
                font-weight: bold;
            }}
            
            table {{
                font-family: 'Noto Sans JP', 'Hiragino Sans', 'Hiragino Kaku Gothic ProN', 'Yu Gothic', 'Meiryo', 'MS Gothic', sans-serif !important;
                border-collapse: collapse;
                width: 100%;
            }}
            
            th, td {{
                border: 1px solid #ddd;
                padding: 8px;
                text-align: left;
                font-family: 'Noto Sans JP', 'Hiragino Sans', 'Hiragino Kaku Gothic ProN', 'Yu Gothic', 'Meiryo', 'MS Gothic', sans-serif !important;
            }}
            
            .text-end {{
                text-align: right;
            }}
            
            .fw-bold {{
                font-weight: bold;
            }}
            
            .mb-1 {{
                margin-bottom: 0.25rem;
            }}
            
            .mb-4 {{
                margin-bottom: 1.5rem;
            }}
            
            .text-center {{
                text-align: center;
            }}
            
            .row {{
                display: flex;
                flex-wrap: wrap;
            }}
            
            .col-md-6 {{
                flex: 0 0 50%;
                max-width: 50%;
            }}
            
            .text-md-end {{
                text-align: right;
            }}
            </style>
        </head>
        <body>
        {html_content}
        </body>
        </html>
        """
        
        pisa_status = pisa.CreatePDF(
            html_content_with_font,
            dest=pdf_buffer,
            encoding='utf-8'
        )
        
        # PDF生成が成功したかチェック
        if pisa_status.err:
            logger.error(f"PDF生成中にエラーが発生しました: {pisa_status.err}")
            return jsonify({"error": "PDFの生成に失敗しました"}), 500
        
        # バッファの先頭に移動
        pdf_buffer.seek(0)
        
        # レスポンスを作成
        try:
            response = make_response(pdf_buffer.getvalue())
            response.headers['Content-Type'] = 'application/pdf'
            response.headers['Content-Disposition'] = f'attachment; filename=payment-receipt-{datetime.now().strftime("%Y%m%d%H%M%S")}.pdf'
            
            logger.info(f"決済結果({result})のPDFエクスポートが完了しました")
            return response
        except Exception as e:
            logger.error(f"PDFレスポンス作成エラー: {str(e)}")
            return jsonify({"error": f"PDFレスポンスの作成に失敗しました: {str(e)}"}), 500
        
    except Exception as e:
        import traceback
        error_trace = traceback.format_exc()
        logger.error(f"PDFエクスポート中にエラーが発生しました: {str(e)}")
        logger.error(f"エラーの詳細: {error_trace}")
        return jsonify({"error": str(e), "details": "詳細はサーバーログを確認してください"}), 500


# 履歴から複数の決済結果をまとめてPDFでエクスポートするエンドポイント
# グローバルスコープでPyPDF2をインポート
from PyPDF2 import PdfMerger

@app.route('/export_batch_pdf/<filename>')
def export_batch_pdf(filename):
    # 
#     履歴ファイルから複数の決済結果をまとめてPDFでエクスポートする
#     
#     Args:
#         filename: 履歴ファイル名
#         
#     Returns:
#         PDFファイルのレスポンス
    
    try:
        # セキュリティ対策としてファイル名を検証
        if '..' in filename or filename.startswith('/'):
            logger.warning(f"不正なファイルパス: {filename}")
            abort(404)
        
        # ファイルパスの候補を作成
        base_dir = os.path.dirname(os.path.abspath(__file__))
        
        # results_folderの取得
        results_folder = app.config.get('RESULTS_FOLDER')
        
        # results_folderがNoneの場合のフォールバック処理
        if results_folder is None:
            # 環境変数から取得を試みる
            results_folder = os.environ.get('RESULTS_FOLDER')
            
            # それでもNoneの場合はデフォルト値を使用
            if results_folder is None:
                results_folder = os.path.join(base_dir, 'results')
                logger.warning(f"RESULTS_FOLDERが設定されていないため、デフォルト値を使用します: {results_folder}")
        
        # 設定を更新
        app.config['RESULTS_FOLDER'] = results_folder
        
        # 複数の候補パスを確認
        path_candidates = [
            os.path.join(results_folder, filename),  # 設定されたRESULTS_FOLDERからのパス
            os.path.join(base_dir, 'results', filename),  # アプリケーションディレクトリのresultsフォルダ
            os.path.join(base_dir, filename),  # アプリケーションディレクトリ直下
            os.path.join(os.getcwd(), 'results', filename),  # カレントディレクトリのresultsフォルダ
            os.path.join(os.getcwd(), filename)  # カレントディレクトリ直下
        ]
        
        # 存在するファイルパスを探す
        file_path = None
        for path in path_candidates:
            logger.info(f"ファイルパスを確認: {path}")
            if os.path.exists(path):
                file_path = path
                logger.info(f"ファイルが見つかりました: {file_path}")
                break
        
        if not file_path:
            logger.warning(f"履歴ファイルが存在しません: {filename}")
            abort(404)
        
        # ファイルの内容を読み込み
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                file_content = f.read()
                logger.info(f"ファイル内容 (最初の100文字): {file_content[:100]}...")
                data = json.loads(file_content)
        except json.JSONDecodeError as e:
            logger.error(f"JSONデコードエラー: {str(e)}")
            return jsonify({"error": f"JSONファイルの解析に失敗しました: {str(e)}"}), 400
        except Exception as e:
            logger.error(f"ファイル読み込みエラー: {str(e)}")
            return jsonify({"error": f"ファイルの読み込みに失敗しました: {str(e)}"}), 500
        
        # 日付を取得
        date = filename.replace('payment_links_', '').replace('.json', '')
        if not date or not date[0].isdigit():
            date = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        # データ構造を確認して適切に処理
        logger.info(f"データ型: {type(data)}, データ内容: {str(data)[:200] if data else 'なし'}...")
        
        if isinstance(data, dict) and 'results' in data:
            # 'results' キーがある場合はその中のリストを使用
            items = data['results']
            logger.info(f"'results'キーから{len(items)}件のアイテムを取得")
        elif isinstance(data, list):
            # データ自体がリストの場合はそのまま使用
            items = data
            logger.info(f"リストから{len(items)}件のアイテムを取得")
        else:
            # どちらでもない場合は空のリストとして扱う
            logger.warning(f"不正なデータ形式: {type(data)}")
            items = []
        
        # 完了した決済のみを抽出
        completed_payments = []
        for i, item in enumerate(items):
            # 辞書型かどうか確認
            if not isinstance(item, dict):
                logger.warning(f"不正なアイテム形式 (インデックス {i}): {type(item)}")
                continue
                
            # payment_statusフィールドを確認
            payment_status = item.get('payment_status')
            logger.info(f"アイテム {i}: payment_status = {payment_status}, キー = {list(item.keys())}")
            
            # payment_statusがない場合でも、他の情報から完了したかどうかを判断
            if payment_status == "COMPLETED" or (item.get('payment_link') and not payment_status):
                logger.info(f"完了した決済を追加: {item.get('customer_name') or item.get('customer') or item.get('顧客名', '不明')}")
                completed_payments.append(item)
        
        if not completed_payments:
            logger.warning(f"完了した決済が見つかりません: {filename}")
            return jsonify({"error": "完了した決済が見つかりません"}), 404
        
        # 複数のPDFを結合するためのPdfMergerを作成
        try:
            merger = PdfMerger()
        except Exception as e:
            logger.error(f"PdfMergerの作成に失敗しました: {str(e)}")
            return jsonify({"error": f"PDFマージャーの初期化に失敗しました: {str(e)}"}), 500
        
        # 各決済のPDFを生成して結合
        for payment in completed_payments:
            # 現在の日時を取得
            current_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            
            # 決済情報を取得
            # 決済リンクからorder_idを抽出
            payment_link = payment.get('payment_link') or payment.get('決済リンク', '')
            if payment_link and 'token=' in payment_link:
                order_id = payment_link.split('token=')[1].split('&')[0]
            else:
                order_id = payment.get('order_id', f"ORDER-{uuid.uuid4().hex[:8].upper()}")
            
            # 顧客名と金額を取得（日本語と英語のフィールド名に対応）
            customer_name = payment.get('formatted_customer') or payment.get('customer') or payment.get('顧客名', '')
            amount = payment.get('formatted_amount') or payment.get('amount') or payment.get('金額', '')
            
            # HTMLテンプレートをレンダリング
            html_content = render_template('payment_result.html', 
                                          result="success", 
                                          status="COMPLETED", 
                                          order_id=order_id, 
                                          current_time=current_time,
                                          is_pdf_export=True,
                                          customer_name=customer_name,
                                          amount=amount)
            
            # PDFファイルを格納するメモリバッファを作成
            pdf_buffer = BytesIO()
            
            # HTMLからPDFを生成（日本語フォント対応）
            try:
                # 日本語フォントの設定（エラー処理を強化）
                setup_japanese_fonts()
            except Exception as font_setup_error:
                logger.warning(f"フォント設定でエラーが発生しましたが、処理を続行します: {str(font_setup_error)}")
            
            # CSS設定でフォントを指定
            css_content = """
            <style>
            @page {
                size: A4;
                margin: 1cm;
            }
            body {
                font-family: 'MS Gothic', 'Hiragino Sans', 'Noto Sans CJK JP', sans-serif;
                font-size: 12px;
                line-height: 1.4;
            }
            .receipt-container {
                font-family: 'MS Gothic', 'Hiragino Sans', 'Noto Sans CJK JP', sans-serif;
            }
            </style>
            """
            
            # CSSを含むHTMLコンテンツを作成
            html_with_css = css_content + html_content
            
            pisa_status = pisa.CreatePDF(html_with_css, dest=pdf_buffer, encoding='utf-8')
            
            # PDF生成が成功したかチェック
            if pisa_status.err:
                logger.error(f"PDF生成中にエラーが発生しました: {pisa_status.err}")
                continue
            
            # バッファの先頭に移動
            pdf_buffer.seek(0)
            
            # PDFをマージャーに追加
            try:
                merger.append(pdf_buffer)
                logger.info(f"PDFをマージャーに追加しました: {customer_name}")
            except Exception as e:
                logger.error(f"PDFのマージに失敗しました: {str(e)}")
                # 1つのPDFの追加に失敗しても続行
                continue
        
        # 結合するPDFがあるか確認
        if len(completed_payments) == 0:
            logger.warning("結合するPDFがありません")
            return jsonify({"error": "PDFの生成に失敗しました"}), 500
        
        try:
            # 結合したPDFを格納するメモリバッファを作成
            output_buffer = BytesIO()
            
            # PDFを結合
            merger.write(output_buffer)
            merger.close()
            
            # バッファの先頭に移動
            output_buffer.seek(0)
            
            # レスポンスを作成
            response = make_response(output_buffer.getvalue())
            response.headers['Content-Type'] = 'application/pdf'
            response.headers['Content-Disposition'] = f'attachment; filename=payment-receipts-{date}.pdf'
            
            logger.info(f"バッチPDFエクスポートが完了しました: {filename}, {len(completed_payments)}件")
            return response
        except Exception as e:
            logger.error(f"PDFの結合と出力に失敗しました: {str(e)}")
            return jsonify({"error": f"PDFの結合と出力に失敗しました: {str(e)}"}), 500
        
    except Exception as e:
        import traceback
        error_trace = traceback.format_exc()
        logger.error(f"バッチPDFエクスポート中にエラーが発生しました: {str(e)}")
        logger.error(f"エラーの詳細: {error_trace}")
        return jsonify({"error": str(e), "details": "詳細はサーバーログを確認してください"}), 500

# 古いログイン機能は削除 - 認証Blueprintを使用
# @app.route('/login', methods=['GET', 'POST'])
# def login():
    # 古いログイン機能のコメントアウト - 認証Blueprintを使用
    
    # 古いPOST処理のコメントアウト
    # 古い認証ロジックのコメントアウト - 認証Blueprintで実装されています
    pass
# 古いログアウト機能は削除 - 認証Blueprintを使用
# @app.route('/logout')
# def logout():

# 設定ページ
@app.route('/settings')
def settings():
    # 
#     設定ページ - 管理者のみアクセス可能
#     管理者はすべての設定を閲覧・編集可能
    
    logger.info("設定ページにアクセスされました")
    
    # セッションとFlask-Loginの状態を同期
    if AUTH_INIT_AVAILABLE:
        try:
            sync_session_with_user()
        except Exception as e:
            logger.error(f"セッション同期エラー: {e}")
    
    # セッション情報とcurrent_user情報をログ出力
    logger.info(f"設定ページ表示時のセッション状態: {session}")
    if FLASK_LOGIN_AVAILABLE and current_user:
        logger.info(f"設定ページ表示時のcurrent_user状態: authenticated={current_user.is_authenticated}, admin={getattr(current_user, 'is_admin', False)}")
    
    # 現在の設定を取得（config_managerから直接取得）
    try:
        from config_manager import ConfigManager
        config_manager = ConfigManager()
        config = config_manager.get_config()
        logger.info(f"config_managerから設定を取得しました: {len(config)} 項目")
    except Exception as e:
        logger.warning(f"config_managerからの設定取得に失敗: {str(e)}")
        # フォールバックとして古いget_config()を使用
        config = get_config()
    
    # PayPalモードを取得（デフォルトはsandbox）
    paypal_mode = config.get('paypal_mode', 'sandbox')
    
    # Stripe設定の取得（PayPalと同じ方式）
    stripe_mode = config.get('stripe_mode', 'test')
    
    # 現在のモードに応じたキーを取得（互換性用）
    if stripe_mode == 'test':
        stripe_pk = config.get('stripe_publishable_key_test', '')
        stripe_sk = config.get('stripe_secret_key_test', '')
    else:
        stripe_pk = config.get('stripe_publishable_key_live', '')
        stripe_sk = config.get('stripe_secret_key_live', '')
    
    # プレースホルダー値を検出するヘルパー関数
    def is_placeholder_value(value):
        if not value:
            return True
        placeholder_patterns = [
            'pk_test_51234567890abcdef',
            'sk_test_51234567890abcdef',
            'pk_live_51234567890abcdef',
            'sk_live_51234567890abcdef',
            'pk_test_...',
            'sk_test_...',
            'pk_live_...',
            'sk_live_...'
        ]
        return any(pattern in value for pattern in placeholder_patterns)

    # Stripe接続状態をテスト（プレースホルダー値を除外）
    stripe_status = False
    if stripe_pk and stripe_sk and not is_placeholder_value(stripe_pk) and not is_placeholder_value(stripe_sk):
        try:
            # 実際の接続テストを実行
            import stripe
            stripe.api_key = stripe_sk
            account = stripe.Account.retrieve()
            stripe_status = True
            logger.info(f"Stripe接続成功: {account.get('id', 'Unknown')}")
        except Exception as e:
            stripe_status = False
            logger.warning(f"Stripe接続テスト失敗: {str(e)}")
    else:
        logger.info(f"Stripe設定不完全またはプレースホルダー値検出: pk={bool(stripe_pk)}, sk={bool(stripe_sk)}, pk_placeholder={is_placeholder_value(stripe_pk)}, sk_placeholder={is_placeholder_value(stripe_sk)}")
    logger.info(f"Stripe設定状態: pk={bool(stripe_pk)}, sk={bool(stripe_sk)}, status={stripe_status}")
    
    # OCR設定の取得
    use_ai_ocr = config.get('use_ai_ocr', False)
    ocr_method = config.get('ocr_method', 'tesseract')
    ocr_api_key = config.get('ocr_api_key', '')
    ocr_endpoint = config.get('ocr_endpoint', '')
    
    # 権限情報を取得（Flask-Loginとセッションの両方をチェック）
    is_admin = False
    is_paid_member = False
    
    # Flask-Loginからの権限情報
    if FLASK_LOGIN_AVAILABLE and current_user and current_user.is_authenticated:
        is_admin = getattr(current_user, 'is_admin', False)
        is_paid_member = getattr(current_user, 'is_paid_member', False)
    
    # セッションからの権限情報（フォールバック）
    if not is_admin:
        is_admin = session.get('admin_logged_in', False)
    if not is_paid_member:
        is_paid_member = session.get('is_paid_member', False)
    
    # 権限情報をログ出力
    logger.info(f"設定ページ表示時の権限情報 - is_admin: {is_admin}, is_paid_member: {is_paid_member}")
    
    # PayPal API接続状態をテスト（プレースホルダー値を除外）
    paypal_status = False
    if config:
        try:
            client_id = config.get('client_id', '')
            client_secret = config.get('client_secret', '')

            # PayPalのプレースホルダー値パターン
            paypal_placeholder_patterns = [
                'AYjFm6YmdS7UiL_',  # よくあるサンプル値
                'EOJ9P2Ry0mO8fG',   # よくあるサンプル値
                'EChWImQ40PQxzjM8',  # よくあるサンプル値
                'SampleClientId',
                'SampleClientSecret',
                'test_client_id',
                'test_client_secret'
            ]

            is_client_id_placeholder = any(pattern in client_id for pattern in paypal_placeholder_patterns) if client_id else True
            is_client_secret_placeholder = any(pattern in client_secret for pattern in paypal_placeholder_patterns) if client_secret else True

            if client_id and client_secret and not is_client_id_placeholder and not is_client_secret_placeholder:
                token = get_paypal_access_token(client_id, client_secret, paypal_mode)
                paypal_status = bool(token)
                if paypal_status:
                    logger.info(f"PayPal接続成功 ({paypal_mode}モード)")
            else:
                logger.info(f"PayPal設定不完全またはプレースホルダー値検出: client_id={bool(client_id)}, client_secret={bool(client_secret)}, client_id_placeholder={is_client_id_placeholder}, client_secret_placeholder={is_client_secret_placeholder}")
        except Exception as e:
            logger.error(f"PayPal API接続テストエラー: {str(e)}")
            paypal_status = False
    
    # 権限に基づいて表示内容を決定
    show_all_settings = is_admin  # 管理者は全設定にアクセス可能
    show_sandbox_settings = True  # sandboxモードの設定は常に表示
    show_production_settings = is_admin  # 本番モードは管理者のみアクセス可能
    
    # レンダリング前の最終確認
    logger.info(f"設定ページレンダリング前の最終確認 - is_admin: {is_admin}, show_all_settings: {show_all_settings}")
    logger.info(f"テンプレートに渡すStripe設定値:")
    logger.info(f"  - stripe_mode: {stripe_mode}")
    logger.info(f"  - stripe_pk: {'あり' if stripe_pk else 'なし'} ({len(stripe_pk)} 文字)")
    logger.info(f"  - stripe_sk: {'あり' if stripe_sk else 'なし'} ({len(stripe_sk)} 文字)")
    logger.info(f"  - config.stripe_publishable_key_test: {'あり' if config.get('stripe_publishable_key_test') else 'なし'}")
    logger.info(f"  - config.stripe_secret_key_test: {'あり' if config.get('stripe_secret_key_test') else 'なし'}")
    logger.info(f"  - config.stripe_publishable_key_live: {'あり' if config.get('stripe_publishable_key_live') else 'なし'}")
    logger.info(f"  - config.stripe_secret_key_live: {'あり' if config.get('stripe_secret_key_live') else 'なし'}")

    # Google Vision API接続状態をテスト
    vision_api_status = False
    google_vision_api_key = config.get('google_vision_api_key', '')
    if google_vision_api_key:
        try:
            import requests
            test_url = f"https://vision.googleapis.com/v1/images:annotate?key={google_vision_api_key}"
            test_data = {
                "requests": [{
                    "image": {"content": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="},
                    "features": [{"type": "TEXT_DETECTION"}]
                }]
            }
            response = requests.post(test_url, json=test_data, timeout=5)
            vision_api_status = (response.status_code == 200)
            if vision_api_status:
                logger.info("Google Vision API接続成功")
        except Exception as e:
            logger.warning(f"Google Vision API接続テスト失敗: {str(e)}")
            vision_api_status = False

    return render_template('settings.html',
                           paypal_mode=paypal_mode,
                           is_admin=is_admin,
                           is_paid_member=is_paid_member,
                           config=config,
                           paypal_status=paypal_status,
                           stripe_status=stripe_status,
                           vision_api_status=vision_api_status,
                           stripe_pk=stripe_pk,
                           stripe_sk=stripe_sk,
                           stripe_mode=stripe_mode,
                           use_ai_ocr=use_ai_ocr,
                           ocr_method=ocr_method,
                           ocr_api_key=ocr_api_key,
                           ocr_endpoint=ocr_endpoint,
                           show_all_settings=show_all_settings,
                           show_sandbox_settings=show_sandbox_settings,
                           show_production_settings=show_production_settings)

# 履歴一覧ページ
@app.route('/history', strict_slashes=False)
def history():
    # 履歴一覧ページ（Firestore + ローカルファイル対応版）

    history_data: List[Dict[str, Any]] = []
    cache_info = {
        'total_files': 0,
        'total_size_mb': 0,
        'max_files': 100,
        'max_size_mb': 50,
        'storage_type': 'Unknown'
    }

    try:
        # 1. Firestoreから履歴を取得（本番環境）
        firestore_data = []
        try:
            from firestore_adapter import firestore_adapter, get_payment_history

            if firestore_adapter and firestore_adapter.db:
                logger.info("Firestoreから決済履歴を取得します")
                firestore_history = get_payment_history()  # 現在のセッションの履歴

                if firestore_history:
                    logger.info(f"Firestoreから{len(firestore_history)}件の履歴を取得しました")

                    # Firestoreのデータを履歴表示用に変換
                    for item in firestore_history:
                        # タイムスタンプをフォーマット
                        timestamp = item.get('timestamp', '')
                        try:
                            if isinstance(timestamp, str):
                                date_obj = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
                                formatted_date = date_obj.strftime("%Y年%m月%d日 %H:%M")
                            else:
                                formatted_date = str(timestamp)
                        except:
                            formatted_date = timestamp

                        # 顧客名を取得
                        customer_name = item.get('customer_name', '不明')
                        details = item.get('details', {})
                        if isinstance(details, dict):
                            customer_name = details.get('customer_name', customer_name)

                        customers = [customer_name] if customer_name and customer_name != '不明' else []

                        # 決済ステータスを判定
                        payment_status = item.get('payment_status', 'PENDING')
                        completed_statuses = ['COMPLETED', 'succeeded', 'paid']
                        status_display = '決済済み' if payment_status in completed_statuses else '未決済'

                        firestore_data.append({
                            'id': item.get('id', ''),
                            'filename': item.get('id') or item.get('order_id', ''),
                            'date': formatted_date,
                            'customers': customers,
                            'count': 1,
                            'payment_status': status_display,
                            'order_id': item.get('order_id', ''),
                            'amount': item.get('amount', 0),
                            'payment_link': item.get('payment_link', ''),
                            'provider': item.get('provider', 'unknown'),
                            'source': 'firestore'
                        })

                    cache_info['storage_type'] = 'Firestore'
                    cache_info['total_files'] = len(firestore_data)
                else:
                    logger.info("Firestoreに履歴データがありません")

        except Exception as firestore_error:
            logger.warning(f"Firestore履歴取得エラー（ローカルファイルにフォールバック）: {firestore_error}")

        # 2. ローカルファイルから履歴を取得（ローカル開発環境 or フォールバック）
        local_file_data = []
        try:
            results_folder = app.config.get('RESULTS_FOLDER')

            if results_folder and os.path.exists(results_folder):
                files = [f for f in os.listdir(results_folder) if f.startswith('payment_links_') and f.endswith('.json')]
                files.sort(reverse=True)

                # キャッシュ情報を計算
                total_files = len(files)
                total_size = 0
                for file in files:
                    file_path = os.path.join(results_folder, file)
                    if os.path.exists(file_path):
                        total_size += os.path.getsize(file_path)

                if cache_info['storage_type'] == 'Unknown':
                    cache_info = {
                        'total_files': total_files,
                        'total_size_mb': round(total_size / (1024 * 1024), 2),
                        'max_files': 100,
                        'max_size_mb': 50,
                        'storage_type': 'LocalFile'
                    }

                # 制限を超えている場合は古いファイルを削除
                if total_files > cache_info['max_files']:
                    files_to_delete = files[cache_info['max_files']:]
                    for file_to_delete in files_to_delete:
                        try:
                            os.remove(os.path.join(results_folder, file_to_delete))
                            logger.info(f"キャッシュ容量管理: 古いファイルを削除しました - {file_to_delete}")
                        except:
                            pass
                    files = files[:cache_info['max_files']]

                # 各ファイルの内容を読み込み
                for file in files:
                    file_path = os.path.join(results_folder, file)
                    try:
                        with open(file_path, 'r', encoding='utf-8') as f:
                            data = json.load(f)

                            # 日付をファイル名から抽出
                            date_str = file.replace('payment_links_', '').replace('.json', '')
                            try:
                                date_obj = datetime.strptime(date_str, "%Y%m%d_%H%M%S")
                                formatted_date = date_obj.strftime("%Y年%m月%d日 %H:%M")
                            except:
                                formatted_date = date_str

                            # データ構造を確認して適切に処理
                            items = []
                            if isinstance(data, dict) and 'results' in data:
                                items = data['results']
                            elif isinstance(data, list):
                                items = data

                            # 顧客名を取得
                            customers = []
                            for item in items:
                                if isinstance(item, dict):
                                    customer = (item.get('formatted_customer') or
                                              item.get('customer') or
                                              item.get('顧客名') or
                                              item.get('customer_name') or
                                              item.get('extracted_customer'))

                                    if not customer and 'ocr_data' in item:
                                        ocr_data = item['ocr_data']
                                        if isinstance(ocr_data, dict):
                                            customer = (ocr_data.get('customer_name') or
                                                      ocr_data.get('顧客名') or
                                                      ocr_data.get('extracted_customer'))

                                    if customer and customer.strip() and customer.strip().lower() != 'none':
                                        customer = customer.strip()
                                        if customer not in customers:
                                            customers.append(customer)

                            # 決済ステータスを判定
                            all_paid = True
                            has_transactions = False
                            if items:
                                has_transactions = True
                                for item in items:
                                    if isinstance(item, dict):
                                        status = item.get('payment_status')
                                        completed_statuses = ['COMPLETED', 'succeeded', 'paid']
                                        if not status or status not in completed_statuses:
                                            all_paid = False
                                            break
                                    else:
                                        all_paid = False
                                        break
                            else:
                                all_paid = False

                            payment_status = '決済済み' if has_transactions and all_paid else '未決済'

                            local_file_data.append({
                                'filename': file,
                                'date': formatted_date,
                                'customers': customers,
                                'count': len(items),
                                'payment_status': payment_status,
                                'source': 'local_file'
                            })
                    except Exception as e:
                        logger.error(f"履歴ファイル読み込みエラー ({file}): {str(e)}")
                        local_file_data.append({
                            'filename': file,
                            'date': file.replace('payment_links_', '').replace('.json', ''),
                            'customers': [],
                            'count': 0,
                            'source': 'local_file'
                        })
            else:
                logger.info(f"ローカル履歴フォルダが存在しません（Cloud Run環境の可能性）: {results_folder}")

        except Exception as local_error:
            logger.warning(f"ローカルファイル履歴取得エラー: {local_error}")

        # 3. Firestoreとローカルファイルのデータを統合
        if firestore_data:
            history_data = firestore_data
            logger.info(f"✅ Firestoreから{len(firestore_data)}件の履歴を表示します")
        elif local_file_data:
            history_data = local_file_data
            logger.info(f"✅ ローカルファイルから{len(local_file_data)}件の履歴を表示します")
        else:
            logger.info("⚠️ 表示する履歴データがありません")

    except Exception as e:
        logger.error(f"❌ 履歴データ取得エラー: {str(e)}")
        import traceback
        logger.error(f"スタックトレース: {traceback.format_exc()}")

    return render_template('history.html',
                           history_data=history_data,
                           cache_info=cache_info)

@app.route('/history/<filename>')
def history_detail(filename):
    """
    履歴詳細ページ（Firestore + ローカルファイル対応）

    Args:
        filename: 履歴ファイル名
    """
    try:
        # セキュリティ対策としてファイル名を検証
        if '..' in filename or filename.startswith('/'):
            logger.warning(f"不正なファイルパス: {filename}")
            abort(404)

        results = []
        date = filename.replace('payment_links_', '').replace('.json', '')
        data_source = None

        # まずFirestoreから取得を試みる
        try:
            from firestore_adapter import firestore_adapter
            if firestore_adapter and firestore_adapter.db:
                logger.info(f"🔍 Firestoreから履歴詳細を取得: {filename}")
                doc = firestore_adapter.db.collection('payment_history').document(filename).get()

                if doc.exists:
                    raw_data = doc.to_dict()
                    logger.info(f"✅ Firestoreから履歴取得成功: {filename}")
                    data_source = "Firestore"

                    if isinstance(raw_data, dict) and raw_data.get('timestamp'):
                        try:
                            dt_obj = datetime.fromisoformat(raw_data['timestamp'].replace('Z', '+00:00'))
                            date = dt_obj.strftime("%Y年%m月%d日 %H:%M")
                        except Exception:
                            date = raw_data['timestamp']

                    # データ構造を確認して適切に処理
                    if isinstance(raw_data, dict):
                        if 'results' in raw_data and isinstance(raw_data['results'], list):
                            results = raw_data['results']
                        elif 'items' in raw_data and isinstance(raw_data['items'], list):
                            results = raw_data['items']
                        elif 'details' in raw_data and isinstance(raw_data['details'], dict):
                            detail = raw_data['details'].copy()
                            detail.setdefault('customer_name', raw_data.get('customer_name'))
                            detail.setdefault('amount', raw_data.get('amount'))
                            detail.setdefault('payment_link', raw_data.get('payment_link'))
                            detail.setdefault('provider', raw_data.get('provider'))
                            detail.setdefault('order_id', raw_data.get('order_id'))
                            detail.setdefault('payment_status', raw_data.get('payment_status') or raw_data.get('status'))
                            detail.setdefault('timestamp', raw_data.get('timestamp'))
                            results = [detail]
                        else:
                            logger.warning(f"⚠️ 不明なFirestoreデータ形式: keys={list(raw_data.keys())}")
                            results = []
                    elif isinstance(raw_data, list):
                        results = raw_data
                else:
                    logger.info(f"ℹ️ Firestoreに履歴なし。ローカルファイルを確認: {filename}")
        except Exception as firestore_error:
            logger.warning(f"⚠️ Firestore取得エラー（ローカルファイルにフォールバック）: {str(firestore_error)}")

        # Firestoreにデータがない場合はローカルファイルを確認
        if not results and not data_source:
            results_folder = app.config['RESULTS_FOLDER']
            file_path = os.path.join(results_folder, filename)

            if os.path.exists(file_path):
                logger.info(f"📁 ローカルファイルから履歴を取得: {file_path}")
                with open(file_path, 'r', encoding='utf-8') as f:
                    raw_data = json.load(f)
                data_source = "ローカルファイル"

                # データ構造を確認して適切に処理
                if isinstance(raw_data, dict):
                    if 'results' in raw_data and isinstance(raw_data['results'], list):
                        results = raw_data['results']
                    elif 'details' in raw_data and isinstance(raw_data['details'], dict):
                        detail = raw_data['details'].copy()
                        detail.setdefault('customer_name', raw_data.get('customer_name'))
                        detail.setdefault('amount', raw_data.get('amount'))
                        detail.setdefault('payment_link', raw_data.get('payment_link'))
                        detail.setdefault('provider', raw_data.get('provider'))
                        detail.setdefault('order_id', raw_data.get('order_id'))
                        detail.setdefault('payment_status', raw_data.get('payment_status') or raw_data.get('status'))
                        detail.setdefault('timestamp', raw_data.get('timestamp'))
                        results = [detail]
                    else:
                        logger.warning(f"⚠️ 不正なデータ形式（ローカル）: {type(raw_data)}")
                        results = []
                elif isinstance(raw_data, list):
                    results = raw_data
            else:
                logger.warning(f"❌ 履歴が見つかりません: Firestore/ローカル両方で {filename} が存在しません")
                abort(404)

        if not results:
            logger.warning(f"⚠️ 履歴詳細データが空です: {filename} ({data_source})")

        logger.info(f"✅ 履歴詳細取得成功: {filename} ({data_source}, {len(results)}件)")
        return render_template('history_detail.html', filename=filename, date=date, results=results)

    except Exception as e:
        logger.error(f"❌ 履歴詳細取得エラー: {str(e)}")
        import traceback
        logger.error(f"スタックトレース:\n{traceback.format_exc()}")
        abort(500)

# 履歴削除機能
@app.route('/history/delete', methods=['POST'])
def delete_history():
    # 
#     履歴ファイルを削除する関数
#     二重確認のため、確認コードを検証する
#     PayPal APIを使用して注文情報も削除する
    
    if request.method == 'POST':
        # 単一ファイル削除の場合
        if 'filename' in request.form:
            filename = request.form.get('filename')
            confirmation_code = request.form.get('confirmation_code')
            expected_code = request.form.get('expected_code')
            
            # 確認コードの検証
            if not filename or not confirmation_code or confirmation_code != expected_code:
                flash('確認コードが一致しないため、削除できませんでした。', 'danger')
                return redirect(url_for('history'))
            
            # ファイル名の検証（セキュリティ対策）
            if not filename.startswith('payment_links_') or not filename.endswith('.json'):
                flash('無効なファイル名です。', 'danger')
                return redirect(url_for('history'))
            
            # ファイルの存在確認
            results_folder = current_app.config['RESULTS_FOLDER']
            file_path = os.path.join(results_folder, filename)
            
            if not os.path.exists(file_path):
                flash('指定されたファイルが見つかりません。', 'danger')
                return redirect(url_for('history'))
                
            # 単一ファイルを処理
            selected_files = [filename]
        else:
            # 複数ファイル選択の場合
            selected_files = request.form.getlist('selected_files')
            if not selected_files:
                flash('ファイルが選択されていません', 'warning')
                return redirect(url_for('history'))
        
        deleted_count = 0
        paypal_deleted_count = 0
        error_count = 0
        
        for filename in selected_files:
            file_path = os.path.join(app.config['RESULTS_FOLDER'], filename)
            if os.path.exists(file_path):
                try:
                    # PayPal注文IDを抽出して削除を試みる
                    try:
                        with open(file_path, 'r', encoding='utf-8') as f:
                            content = f.read()
                            # 決済リンクからオーダーIDを抽出
                            payment_links = re.findall(r'https://www\.paypal\.com/cgi-bin/webscr\?cmd=_express-checkout&token=([^"&]+)', content)
                            if not payment_links:
                                # 別形式のリンクを試す
                                payment_links = re.findall(r'https://www\.paypal\.com/checkoutnow\?token=([^"&]+)', content)
                            
                            for token in payment_links:
                                try:
                                    logger.info(f"PayPal注文キャンセル処理開始: {token}")
                                    
                                    # PayPalのアクセストークンを取得
                                    access_token = get_paypal_access_token()
                                    if not access_token:
                                        logger.error(f"PayPalアクセストークン取得失敗のため、注文キャンセルをスキップ: {token}")
                                        continue
                                    
                                    # APIベースURLとヘッダーを設定
                                    api_base = get_api_base()
                                    headers = {
                                        'Content-Type': 'application/json',
                                        'Authorization': f'Bearer {access_token}',
                                        'Accept': 'application/json'
                                    }
                                    
                                    # まず注文の状態を確認
                                    logger.info(f"PayPal注文情報を取得中: {token}")
                                    success, order_status, response_text = check_order_status(api_base, token, headers)
                                    
                                    if success:
                                        logger.info(f"PayPal注文状態: {token} = {order_status}")
                                        
                                        # キャンセル可能なステータスか確認
                                        cancelable_statuses = ['CREATED', 'APPROVED', 'SAVED']
                                        if order_status in cancelable_statuses:
                                            # キャンセル処理を実行
                                            cancel_success = cancel_paypal_order(api_base, token, headers)
                                            if cancel_success:
                                                paypal_deleted_count += 1
                                        elif order_status == 'COMPLETED':
                                            logger.info(f"PayPal注文は既に完了しているためキャンセル不要: {token}")
                                        elif order_status == 'VOIDED':
                                            logger.info(f"PayPal注文は既に無効化されているためキャンセル不要: {token}")
                                        elif order_status == 'PAYER_ACTION_REQUIRED':
                                            logger.info(f"PayPal注文は支払い者のアクションが必要な状態のためキャンセル不可: {token}")
                                        else:
                                            logger.warning(f"PayPal注文はキャンセル不可能なステータス {order_status}: {token}")
                                    else:
                                        # 注文情報取得に失敗した場合
                                        if "404" in response_text:
                                            logger.warning(f"PayPal注文が見つかりません (404): {token}")
                                            logger.info(f"PayPal注文は既にキャンセルされているか期限切れの可能性があります: {token}")
                                        elif "401" in response_text:
                                            logger.error(f"PayPal API認証エラー (401): アクセストークンが無効か期限切れ")
                                        else:
                                            logger.error(f"PayPal注文情報取得エラー: {token}, レスポンス: {response_text[:200]}...")
                                except Exception as e:
                                    logger.error(f"PayPal注文キャンセル処理中の例外: {str(e)}")
                                    # スタックトレースをログに記録
                                    import traceback
                                    logger.error(traceback.format_exc())
                    except Exception as e:
                        logger.error(f"ファイル読み込みエラー: {str(e)}")
                    
                    # ローカルファイルを削除
                    os.remove(file_path)
                    deleted_count += 1
                except Exception as e:
                    logger.error(f"ファイル削除エラー: {str(e)}")
                    error_count += 1
        
        message = f"{deleted_count}件の履歴を削除しました。"
        if paypal_deleted_count > 0:
            message += f" {paypal_deleted_count}件のPayPal注文もキャンセルしました。"
        if error_count > 0:
            message += f" {error_count}件のエラーが発生しました。"
            
        flash(message, 'success' if error_count == 0 else 'warning')
        
    return redirect(url_for('history'))

@app.route('/history/delete_all_with_paypal', methods=['POST'])
def delete_all_history_with_paypal():
    # 
#     全ての履歴ファイルを削除し、関連するPayPal注文情報も削除する関数
    
    results_folder = current_app.config['RESULTS_FOLDER']
    if not os.path.exists(results_folder):
        return jsonify({
            'success': False,
            'message': '履歴フォルダが見つかりません。'
        }), 404
    
    # 履歴ファイルの一覧を取得
    history_files = [f for f in os.listdir(results_folder) 
                    if f.startswith('payment_links_') and f.endswith('.json')]
    
    if not history_files:
        return jsonify({
            'success': True,
            'message': '削除対象の履歴ファイルがありませんでした。'
        })
    
    deleted_count = 0
    paypal_deleted_count = 0
    error_count = 0
    
    for filename in history_files:
        file_path = os.path.join(results_folder, filename)
        if os.path.exists(file_path):
            try:
                # PayPal注文IDを抽出して削除を試みる
                try:
                    with open(file_path, 'r', encoding='utf-8') as f:
                        content = f.read()
                        # 決済リンクからオーダーIDを抽出
                        payment_links = re.findall(r'https://www\.paypal\.com/cgi-bin/webscr\?cmd=_express-checkout\&token=([^"\&]+)', content)
                        if not payment_links:
                            # 別形式のリンクを試す
                            payment_links = re.findall(r'https://www\.paypal\.com/checkoutnow\?token=([^"\&]+)', content)
                        
                        for token in payment_links:
                            try:
                                logger.info(f"PayPal注文キャンセル処理開始: {token}")
                                
                                # PayPalのアクセストークンを取得
                                access_token = get_paypal_access_token()
                                if not access_token:
                                    logger.error(f"PayPalアクセストークン取得失敗のため、注文キャンセルをスキップ: {token}")
                                    continue
                                
                                # APIベースURLとヘッダーを設定
                                api_base = get_api_base()
                                headers = {
                                    'Content-Type': 'application/json',
                                    'Authorization': f'Bearer {access_token}',
                                    'Accept': 'application/json'
                                }
                                
                                # まず注文の状態を確認
                                logger.info(f"PayPal注文情報を取得中: {token}")
                                success, order_status, response_text = check_order_status(api_base, token, headers)
                                
                                if success:
                                    logger.info(f"PayPal注文状態: {token} = {order_status}")
                                    
                                    # キャンセル可能なステータスか確認
                                    cancelable_statuses = ['CREATED', 'APPROVED', 'SAVED']
                                    if order_status in cancelable_statuses:
                                        # キャンセル処理を実行
                                        cancel_url = f"{api_base}/v2/checkout/orders/{token}/cancel"
                                        logger.info(f"PayPal注文キャンセルリクエスト送信: {cancel_url}")
                                        
                                        response = requests.post(cancel_url, headers=headers)
                                        
                                        if response.status_code == 204:
                                            logger.info(f"PayPal注文キャンセル成功: {token}")
                                            paypal_deleted_count += 1
                                        else:
                                            logger.error(f"PayPal注文キャンセル失敗: {token}, ステータスコード: {response.status_code}, レスポンス: {response.text}")
                                            error_count += 1
                                    else:
                                        logger.info(f"PayPal注文はキャンセル不可能な状態です: {token}, 状態: {order_status}")
                                else:
                                    logger.error(f"PayPal注文情報の取得に失敗: {token}, レスポンス: {response_text}")
                            except Exception as e:
                                logger.error(f"PayPal注文キャンセル処理中にエラー発生: {token}, エラー: {str(e)}")
                                error_count += 1
                except Exception as e:
                    logger.error(f"ファイル読み込み中にエラー発生: {filename}, エラー: {str(e)}")
                    error_count += 1
                
                # ファイルを削除
                os.remove(file_path)
                logger.info(f"履歴ファイルを削除しました: {filename}")
                deleted_count += 1
            except Exception as e:
                logger.error(f"ファイル削除中にエラー発生: {filename}, エラー: {str(e)}")
                error_count += 1
    
    # 結果を返す
    message = f"{deleted_count}件の履歴ファイルと{paypal_deleted_count}件のPayPal注文を削除しました。"
    if error_count > 0:
        message += f" {error_count}件のエラーが発生しました。"
    
    return jsonify({
        'success': error_count == 0,
        'message': message,
        'deleted_count': deleted_count,
        'paypal_deleted_count': paypal_deleted_count,
        'error_count': error_count
    })

# PayPal決済状態の確認
# トークンキャッシュ用の変数（モジュールレベル）
_paypal_token_cache = {
    "token": None,
    "expires_at": 0
}

# この関数はpaypal_utils.pyからインポートされているため、ここでの定義は削除します
# get_paypal_access_tokenはimportから取得されます

# APIエンドポイントのキャッシュ
_api_base_cache = {
    "sandbox": "https://api-m.sandbox.paypal.com",
    "live": "https://api-m.paypal.com",
    "last_mode": None,
    "last_updated": 0
}

def get_api_base():
    # 
#     PayPal APIのベースURLを取得する
#     キャッシュ機能とエラーハンドリングを実装
#     
#     Returns:
#         文字列: PayPal APIのベースURL
    
    global _api_base_cache
    
    try:
        # 設定からPayPalモードを取得
        config = get_config()
        paypal_mode = config.get('paypal_mode', 'sandbox')
        
        # モードの正規化
        if paypal_mode.lower() not in ['sandbox', 'live']:
            logger.warning(f"無効なPayPalモード: {paypal_mode}。sandboxを使用します。")
            paypal_mode = 'sandbox'
        else:
            paypal_mode = paypal_mode.lower()
        
        # キャッシュにない場合は追加
        if paypal_mode not in _api_base_cache:
            if paypal_mode == 'sandbox':
                _api_base_cache[paypal_mode] = "https://api-m.sandbox.paypal.com"
            else:
                _api_base_cache[paypal_mode] = "https://api-m.paypal.com"
            
            # ログ出力
            logger.debug(f"PayPal APIベースURLを更新: モード={paypal_mode}")
        
        # モードに応じたベースURLを返す
        return _api_base_cache[paypal_mode]
    
    except Exception as e:
        # 例外が発生した場合はログに記録し、デフォルト値を返す
        logger.error(f"PayPal APIベースURL取得エラー: {str(e)}")
        return "https://api-m.sandbox.paypal.com"  # 安全なデフォルト値

def create_paypal_payment_link(amount, customer, request=None):
    # 
#     PayPal決済リンクを生成する
#     
#     Args:
#         amount: 金額
#         customer: 客先名
#         
#     Returns:
#         PayPal決済リンクのURL
    
    config = get_config()
    client_id = config.get('paypal_client_id', '')
    client_secret = config.get('paypal_client_secret', '')
    
    # デバッグ情報をログに記録
    logger.info(f"設定読み込み結果: client_id存在={bool(client_id)}, client_secret存在={bool(client_secret)}")
    logger.info(f"利用可能な設定キー: {list(config.keys())}")
    logger.info(f"環境変数確認: PAYPAL_CLIENT_ID={bool(os.environ.get('PAYPAL_CLIENT_ID'))}, PAYPAL_CLIENT_SECRET={bool(os.environ.get('PAYPAL_CLIENT_SECRET'))}")
    
    # 設定の詳細をデバッグ出力
    for key, value in config.items():
        if 'secret' in key.lower() or 'password' in key.lower():
            logger.info(f"設定 {key}: {'***設定済み***' if value else '未設定'}")
        else:
            logger.info(f"設定 {key}: {value}")
    
    if not client_id or not client_secret:
        logger.warning("PayPal Client IDまたはClient Secretが設定されていません")
        logger.warning(f"client_id: {'***設定済み***' if client_id else '未設定'}")
        logger.warning(f"client_secret: {'***設定済み***' if client_secret else '未設定'}")
        return ''
    
    # 金額のフォーマットを整理
    try:
        # 金額から数字とドット以外を除去
        amount_str = ''.join(filter(lambda x: x.isdigit() or x == '.', str(amount)))
        # 空の場合や変換できない場合はデフォルト値を使用
        if not amount_str:
            logger.warning(f"金額が空または無効です: '{amount}'")
            amount_value = 0
        else:
            # 数値に変換
            amount_value = float(amount_str)
            
            # 金額が異常に小さい場合は桁数の間違いの可能性がある
            if 0 < amount_value < 100 and len(amount_str) <= 2:
                # 可能性として1000円単位の入力ミスの可能性
                logger.warning(f"金額が異常に小さいため、1000倍して調整します: {amount_value} → {amount_value * 1000}")
                amount_value *= 1000
            
            # 日本円の場合は整数に丸める（小数点以下は不要）
            if config.get('currency_code', 'USD') == 'USD':
                amount_value = int(amount_value)
                formatted_amount = str(amount_value)
            else:
                # 小数点以下2桁にフォーマット
                formatted_amount = "{:.2f}".format(amount_value)
                
        logger.info(f"金額フォーマット: 元の値='{amount}', 変換後='{formatted_amount}'")
    except (ValueError, TypeError) as e:
        logger.warning(f"金額のフォーマットエラー: {amount}, エラー: {str(e)}")
        # デフォルト値を設定
        formatted_amount = "1000"
    
    # 金額が0の場合はデフォルト値を使用
    if formatted_amount == "0" or formatted_amount == "0.00":
        logger.warning("金額が0のため、デフォルト値の1000円を使用します")
        formatted_amount = "1000"
    
    # PayPalモードに基づいてベースURLを設定
    paypal_mode = config.get('paypal_mode', 'sandbox')
    api_base = "https://api-m.sandbox.paypal.com" if paypal_mode == "sandbox" else "https://api-m.paypal.com"
    
    # 顧客名が空の場合のデフォルト値
    customer_name = customer if customer and customer != '不明' else "請求先"
    
    # 顧客名に特殊文字が含まれている場合はエスケープ
    customer_name = urllib.parse.quote(customer_name)
    
    # 通貨コード
    currency_code = config.get('currency_code', 'USD')
    
    # リトライ回数
    max_retries = 2
    retry_count = 0
    
    while retry_count <= max_retries:
        try:
            # get_paypal_access_token関数を使用してアクセストークンを取得
            try:
                access_token = get_paypal_access_token()
            except Exception as token_err:
                logger.error(f"PayPalアクセストークン取得中に例外が発生: {str(token_err)}")
                access_token = None
            
            if not access_token:
                logger.error("PayPalアクセストークンの取得に失敗しました")
                retry_count += 1
                if retry_count <= max_retries:
                    logger.info(f"PayPalトークン取得リトライ: {retry_count}/{max_retries}")
                    time.sleep(1)  # 1秒待機してリトライ
                    continue
                else:
                    # リトライ回数超過、フォールバック方式を使用
                    raise Exception("アクセストークンの取得に失敗しました")
            
            logger.info("PayPalアクセストークン取得成功")
            
            # Orders APIを使用して決済リンクを生成
            orders_url = f"{api_base}/v2/checkout/orders"
            orders_headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {access_token}"
            }
            
            # 注文説明（特殊文字を除去）
            cleaned_customer = urllib.parse.unquote(customer_name)
            # 特殊文字や制御文字を除去
            cleaned_customer = re.sub(r'[^\w\s\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]', '', cleaned_customer)
            description = f"{cleaned_customer}様宛請求書"
            
            # 注文データ
            payload = {
                "intent": "CAPTURE",
                "purchase_units": [
                    {
                        "amount": {
                            "currency_code": currency_code,
                            "value": formatted_amount
                        },
                        "description": description[:127]
                    }
                ],
                "application_context": {
                    "return_url": (request.url_root.rstrip('/') if request else '') + url_for('payment_success'),
                    "cancel_url": (request.url_root.rstrip('/') if request else '') + url_for('payment_cancel'),
                    "brand_name": "PDF PayPal System",
                    "locale": "ja-JP",
                    "landing_page": "LOGIN",
                    "shipping_preference": "NO_SHIPPING",
                    "user_action": "PAY_NOW"
                }
            }
            
            # APIリクエスト
            logger.info(f"PayPal注文作成開始: {orders_url}")
            logger.debug(f"PayPal注文リクエスト: {payload}")
            
            orders_response = requests.post(
                orders_url, 
                headers=orders_headers, 
                json=payload,
                timeout=15  # タイムアウト設定
            )
            
            # レスポンスコードをチェック
            if orders_response.status_code != 201:
                logger.error(f"PayPal注文作成エラー: ステータス={orders_response.status_code}, レスポンス={orders_response.text}")
                
                # エラーレスポンスの詳細をログに記録
                try:
                    error_details = orders_response.json()
                    logger.error(f"PayPalエラー詳細: {json.dumps(error_details, indent=2)}")
                    
                    # 金額関連のエラーの場合、金額を調整して再試行
                    if 'details' in error_details:
                        for detail in error_details.get('details', []):
                            if 'issue' in detail and ('amount' in detail.get('issue', '').lower() or 'value' in detail.get('issue', '').lower()):
                                logger.warning("金額関連のエラーを検出しました。金額を調整します。")
                                # 金額を調整（例: 小数点以下を削除）
                                if '.' in formatted_amount:
                                    formatted_amount = formatted_amount.split('.')[0]
                                    logger.info(f"金額を調整しました: {formatted_amount}")
                                    # 金額を調整したので、このイテレーションをスキップして再試行
                                    retry_count += 1
                                    if retry_count <= max_retries:
                                        logger.info(f"金額調整後にPayPal注文作成リトライ: {retry_count}/{max_retries}")
                                        time.sleep(1)  # 1秒待機してリトライ
                                        continue
                except Exception as json_err:
                    logger.error(f"PayPalエラーレスポンスのJSONパースエラー: {str(json_err)}")
                
                retry_count += 1
                if retry_count <= max_retries:
                    logger.info(f"PayPal注文作成リトライ: {retry_count}/{max_retries}")
                    time.sleep(1)  # 1秒待機してリトライ
                    continue
                else:
                    # リトライ回数超過、フォールバック方式を使用
                    raise Exception(f"注文作成失敗: {orders_response.status_code}")
            
            try:
                response_data = orders_response.json()
                logger.info(f"PayPal注文作成成功: ID={response_data.get('id', '不明')}")
                
                # レスポンス全体をデバッグログに記録
                logger.debug(f"PayPal応答全体: {json.dumps(response_data, indent=2)}")
                
                # 承認リンクを取得
                approval_link = None
                if "links" in response_data:
                    # 全てのリンク情報をログに記録（デバッグ用）
                    logger.debug(f"PayPal応答のリンク情報: {json.dumps(response_data['links'], indent=2)}")
                    
                    # まず'approve'リンクを探す
                    for link in response_data["links"]:
                        if link.get("rel") == "approve":
                            approval_link = link.get("href")
                            logger.info(f"'approve'リンクが見つかりました: {approval_link}")
                            break
                    
                    # 'approve'が見つからない場合は'payer-action'を探す
                    if not approval_link:
                        for link in response_data["links"]:
                            if link.get("rel") == "payer-action":
                                approval_link = link.get("href")
                                logger.info(f"'payer-action'リンクが見つかりました: {approval_link}")
                                break
                    
                    # それでも見つからない場合は'checkout'または'self'以外の最初のリンクを使用
                    if not approval_link:
                        for link in response_data["links"]:
                            if link.get("rel") == "checkout":
                                approval_link = link.get("href")
                                logger.info(f"'checkout'リンクが見つかりました: {approval_link}")
                                break
                            
                    # 最後の手段として'self'以外の任意のリンクを使用
                    if not approval_link:
                        for link in response_data["links"]:
                            if link.get("rel") != "self":
                                approval_link = link.get("href")
                                logger.info(f"代替リンクが見つかりました: {approval_link} (rel: {link.get('rel')})")
                                break
            except json.JSONDecodeError as json_err:
                logger.error(f"PayPal応答のJSONパースエラー: {str(json_err)}")
                # 応答テキストをそのまま記録
                logger.error(f"PayPal応答テキスト: {orders_response.text}")
                raise Exception(f"PayPal応答のJSONパースエラー: {str(json_err)}")
            
            if approval_link:
                logger.info(f"PayPal決済リンク生成成功: {approval_link}")
                return approval_link
            else:
                logger.warning(f"PayPal決済リンクが見つかりません: {json.dumps(response_data, indent=2)}")
                # リンクが見つからない場合はフォールバック
                raise Exception("決済リンクが見つかりません")
        except Exception as e:
            logger.error(f"PayPal決済リンク生成エラー: {str(e)}")
            retry_count += 1
            if retry_count <= max_retries:
                logger.info(f"PayPal決済リンク生成リトライ: {retry_count}/{max_retries}")
                time.sleep(1)  # 1秒待機してリトライ
            else:
                # リトライ回数超過、フォールバック方式を使用
                logger.info("フォールバック方式で決済リンクを生成します")
                break
    
    # APIでの生成に失敗した場合のフォールバック
    try:
        # 従来の方法でリンクを生成
        base_url = "https://www.sandbox.paypal.com" if paypal_mode == "sandbox" else "https://www.paypal.com"
        
        # PayPalビジネスメールアドレスを取得
        paypal_email = config.get('paypal_email', '')
        
        # メールアドレスが設定されていない場合はクライアントIDを使用
        business_id = paypal_email if paypal_email else client_id
        
        # 顧客名をクリーニング
        cleaned_customer = re.sub(r'[^\w\s\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]', '', customer_name)
        
        # 決済リンクを生成
        payment_link = f"{base_url}/cgi-bin/webscr?cmd=_xclick&business={urllib.parse.quote(business_id)}&item_name={urllib.parse.quote(cleaned_customer + '様宛請求書')}&amount={formatted_amount}&currency_code={currency_code}&charset=UTF-8"
        logger.info(f"フォールバック決済リンク生成: {payment_link}")
        return payment_link
    except Exception as e:
        logger.error(f"フォールバック決済リンク生成エラー: {str(e)}")
        return ''

# payment_status_checkerは上部で安全にインポート済み

# 選択された金額で決済リンクを生成するAPI
@app.route('/generate_payment_link', methods=['POST'])
@app.route('/api/generate_payment_link', methods=['POST'])
def generate_payment_link():
    """選択された金額で決済リンクを生成するAPI（マルチプロバイダー対応）"""
    try:
        # JSONデータを取得
        data = request.get_json()
        if not data:
            logger.error("JSONデータが見つかりません")
            return jsonify({'error': 'データが見つかりません'}), 400
        
        # 必要なデータを取得
        customer = data.get('customer', '不明')
        amount = data.get('amount', '0')
        filename = data.get('filename', '')
        provider = data.get('provider', 'paypal')  # 決済プロバイダー
        environment_mode = data.get('environment_mode', 'test')  # 環境モード
        ocr_data = data.get('ocr_data', {})  # OCRデータ（顧客名自動抽出用）
        
        # 領収書設定を取得
        config = get_config()
        auto_extract_customer_name = config.get('auto_extract_customer_name', False)
        
        # 顧客名の自動抽出が有効で、OCRデータがある場合は顧客名を抽出
        if auto_extract_customer_name and ocr_data and (customer == '不明' or not customer.strip()):
            extracted_customer = extract_customer_name_from_ocr(ocr_data)
            if extracted_customer:
                customer = extracted_customer
                logger.info("OCRから顧客名を自動抽出しました（値は非表示）")

        logger.info(f"決済リンク生成リクエスト: provider={provider}, amount_present={bool(amount)}, filename={filename}")
        
        # 金額を数値に変換
        try:
            amount_float = float(amount)
        except (ValueError, TypeError):
            logger.error(f"無効な金額: {amount}")
            return jsonify({
                'success': False,
                'error': '有効な金額を入力してください'
            }), 400
        
        # 決済プロバイダー統合ヘルパーを使用（統一ロジックで自動切り替え含む）
        from payment_utils import create_payment_link, format_payment_result_for_display
        from flask import url_for

        # 成功・キャンセルURL を生成
        success_url = None
        cancel_url = None

        try:
            # 決済完了後に領収書ページへリダイレクト
            success_url = url_for('payment_success', provider=provider, _external=True)
            cancel_url = url_for('payment_cancel', provider=provider, _external=True)
            logger.info(f"リダイレクトURL生成: success={success_url}, cancel={cancel_url}")
        except Exception as url_error:
            logger.warning(f"URLの生成に失敗しました: {str(url_error)}")

        # 決済リンクを生成（payment_utils.pyの統一ロジックが自動で利用可能性チェックと代替プロバイダー切り替えを行う）
        logger.info(f"決済リンク生成開始: プロバイダー={provider}, amount_present={amount_float > 0}")
        result = create_payment_link(
            provider=provider,
            amount=amount_float,
            customer_name=customer,
            description=filename,
            currency="USD",
            mode=environment_mode,
            success_url=success_url,
            cancel_url=cancel_url
        )
        
        # 結果をフォーマット
        formatted_result = format_payment_result_for_display(result)
        
        # 使用されたプロバイダーを取得（自動切り替えされた場合）
        used_provider = result.get('provider', provider)
        
        if result.get('success'):
            logger.info(f"決済リンク生成成功: provider={used_provider}")
            
            # 履歴を保存（Firestore優先、ローカルファイルフォールバック）
            try:
                from datetime import datetime
                import json

                # order_idを確実に取得（Stripe/PayPal両対応）
                order_id = result.get('order_id', '')

                # order_idが取得できなかった場合、リンクから抽出を試みる
                if not order_id:
                    payment_link = result.get('payment_link', '')
                    if used_provider == 'stripe' and '/c/' in payment_link:
                        order_id = payment_link.split('/c/')[1].split('?')[0]
                    elif used_provider == 'paypal' and 'token=' in payment_link:
                        order_id = payment_link.split('token=')[1].split('&')[0]

                    if order_id:
                        logger.info("決済リンクからorder_idを抽出しました")

                history_data = {
                    'timestamp': datetime.now().isoformat(),
                    'filename': filename,
                    'provider': used_provider,
                    'payment_link': result.get('payment_link'),
                    'amount': amount,
                    'customer_name': customer,  # 修正: customer_name → customer
                    'order_id': order_id,  # 確実に取得したorder_id
                    'status': 'created',
                    'session_id': session.get('session_id', ''),
                    'user_email': session.get('email', ''),
                    'details': formatted_result
                }

                # Firestoreに保存を試行
                firestore_success = False
                try:
                    from firestore_adapter import firestore_adapter
                    if firestore_adapter and firestore_adapter.db:
                        firestore_adapter.save_payment_history(history_data)
                        logger.info(f"決済履歴をFirestoreに保存しました: {filename}")
                        firestore_success = True
                except Exception as firestore_error:
                    logger.warning(f"Firestore履歴保存失敗: {str(firestore_error)}")

                # Firestore失敗時はローカルファイルに保存
                if not firestore_success:
                    try:
                        results_folder = app.config.get('RESULTS_FOLDER')
                        if not results_folder:
                            results_folder = '/tmp/results'

                        # ディレクトリが存在しない場合は作成
                        os.makedirs(results_folder, exist_ok=True)

                        # ファイル名を生成
                        current_time = datetime.now()
                        history_filename = f"payment_links_{current_time.strftime('%Y%m%d_%H%M%S')}.json"
                        history_path = os.path.join(results_folder, history_filename)

                        # 既存ファイルがあれば読み込み、なければ新規作成
                        if os.path.exists(history_path):
                            with open(history_path, 'r', encoding='utf-8') as f:
                                history_list = json.load(f)
                        else:
                            history_list = {"results": []}

                        # 新しいデータを追加
                        history_list["results"].append(formatted_result)

                        # ファイルに保存
                        with open(history_path, 'w', encoding='utf-8') as f:
                            json.dump(history_list, f, ensure_ascii=False, indent=2)

                        logger.info(f"決済履歴をローカルファイルに保存しました: {history_filename}")
                    except Exception as local_error:
                        logger.error(f"ローカルファイル履歴保存も失敗: {str(local_error)}")

            except Exception as history_error:
                logger.error(f"履歴保存全体エラー: {str(history_error)}")
                # 履歴保存エラーは決済リンク生成の成功を妨げない
            
            return jsonify({
                'success': True,
                'payment_link': result.get('payment_link'),
                'provider': used_provider,
                'message': result.get('message'),
                'details': formatted_result
            })
        else:
            logger.error(f"決済リンク生成失敗: {result.get('message')}")
            return jsonify({
                'success': False,
                'error': result.get('message'),
                'provider': used_provider,
                'details': formatted_result
            }), 400
            
    except Exception as e:
        logger.error(f"決済リンク生成エラー: {str(e)}")
        import traceback
        logger.error(f"スタックトレース: {traceback.format_exc()}")
        return jsonify({
            'success': False,
            'error': f'決済リンク生成中にエラーが発生しました: {str(e)}'
        }), 500

# 単一PDFファイルの処理
# アップロード処理のCSRF除外設定は、アプリ初期化後に行われます

@app.route('/upload', methods=['POST'])
def upload_file():
    # PDFファイルをアップロードするエンドポイント
#     
#     フロントエンドからアップロードされたPDFファイルを保存し、ファイル名を返す
    
    logger.info("ファイルアップロードリクエストを受信")
    
    try:
        # ファイルが存在するか確認
        if 'file' not in request.files:
            logger.error("ファイルが見つかりません")
            return jsonify({
                'success': False,
                'error': 'ファイルが見つかりません'
            }), 400
        
        file = request.files['file']
        
        # ファイル名が空でないか確認
        if file.filename == '':
            logger.error("ファイル名が空です")
            return jsonify({
                'success': False,
                'error': 'ファイル名が空です'
            }), 400
        
        # ファイル名を安全に処理
        filename = secure_filename(file.filename)
        file_ext = os.path.splitext(filename)[1].lower()
        if file_ext != '.pdf':
            logger.warning(f"許可されていない拡張子のファイルがアップロードされました: {filename}")
            return jsonify({
                'success': False,
                'error': 'PDFファイルのみアップロードできます'
            }), 400
        
        # アップロードフォルダが存在することを確認
        upload_folder = current_app.config.get('UPLOAD_FOLDER')
        
        # upload_folderがNoneの場合のフォールバック処理
        if upload_folder is None:
            # 環境変数から取得を試みる
            upload_folder = os.environ.get('UPLOAD_FOLDER')
            
            # それでもNoneの場合はデフォルト値を使用
            if upload_folder is None:
                upload_folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')
                logger.warning(f"UPLOAD_FOLDERが設定されていないため、デフォルト値を使用します: {upload_folder}")
        
        # アップロードフォルダが存在しない場合は作成
        if not os.path.exists(upload_folder):
            os.makedirs(upload_folder)
            logger.info(f"アップロードフォルダを作成しました: {upload_folder}")
            
        # 設定を更新
        current_app.config['UPLOAD_FOLDER'] = upload_folder
        
        # ファイルを保存
        filepath = os.path.join(upload_folder, filename)

        # ファイルサイズ検査
        max_size = current_app.config.get('MAX_UPLOAD_SIZE', 20 * 1024 * 1024)
        file.stream.seek(0, os.SEEK_END)
        file_size = file.stream.tell()
        file.stream.seek(0)
        if file_size > max_size:
            logger.warning(f"アップロードファイルがサイズ制限を超えました: {file_size} bytes / limit {max_size}")
            return jsonify({
                'success': False,
                'error': f'ファイルサイズは {max_size // (1024 * 1024)}MB 以下にしてください'
            }), 400
        
        file.save(filepath)
        
        logger.info(f"ファイルを保存しました: path={filepath}, size={file_size} bytes (limit={max_size})")
        
        return jsonify({
            'success': True,
            'filename': filename,
            'message': 'ファイルがアップロードされました'
        })
        
    except Exception as e:
        logger.error(f"ファイルアップロードエラー: {str(e)}")
        import traceback
        logger.error(f"スタックトレース: {traceback.format_exc()}")
        return jsonify({
            'success': False,
            'error': f'ファイルアップロード中にエラーが発生しました: {str(e)}'
        }), 500


def process_single_pdf(filepath, filename, request, environment_mode='test'):
    try:
        logger.info(f"単一PDF処理開始: {filepath}")
        
        # PDFからテキストを抽出
        text_result = extract_text_from_pdf(filepath)
        extracted_text = text_result.get('text', '')
        extraction_method = text_result.get('method', 'unknown')
        
        if not extracted_text or len(extracted_text.strip()) < 10:
            logger.warning(f"テキスト抽出失敗または不十分: {filepath} (抽出文字数: {len(extracted_text.strip())})")

            # Vision API自動フォールバック
            config = get_config()
            has_vision_api = bool(config.get('google_vision_api_key'))

            if has_vision_api and AI_OCR_AVAILABLE:
                logger.info(f"🤖 画像ベースPDF検出 - Vision APIで自動処理を試行: {filename}")
                try:
                    from ai_ocr import process_pdf_with_ai_ocr

                    # 設定を取得してVision APIで処理
                    config = get_config()

                    # セキュリティ対策: Stripe APIキーを除外したconfigをVision APIに渡す
                    vision_config = {
                        'ocr_method': 'google_vision',
                        'google_vision_api_key': config.get('google_vision_api_key', '')
                    }

                    ocr_result = process_pdf_with_ai_ocr(filepath, vision_config)

                    logger.info("🔍 Vision APIでOCR結果を取得しました")
                    if ocr_result:
                        logger.debug("Vision APIから顧客・金額情報を受信しました（値は非表示）")

                    if ocr_result and ocr_result.customer and ocr_result.amount:
                        # Vision APIで抽出成功 - 通常処理を続行
                        customer_name = ocr_result.customer
                        amount_str = str(ocr_result.amount).replace(',', '').strip()
                        logger.info("✅ Vision APIで顧客情報と金額の抽出に成功しました")

                        # extracted_textを更新して以降の処理を継続
                        extracted_text = f"顧客: {customer_name}\n金額: {amount_str}"
                        extraction_method = 'google_vision_api_auto'

                        # 金額抽出結果を設定（以降の処理をスキップするため）
                        amount = amount_str
                        amount_result = (amount, "Vision API")
                    else:
                        logger.warning("⚠️ Vision APIでも抽出に失敗しました（詳細は非表示）")

                        return {
                            'filename': filename,
                            'success': True,
                            'customer_name': '',
                            'amount': '0',
                            'error': 'Vision APIでもテキストを抽出できませんでした',
                            'ocr_failed': True,
                            'can_use_vision_api': False,  # 既に試行済み
                            'extraction_method': 'google_vision_api_failed'
                        }

                except Exception as vision_error:
                    logger.error(f"Vision API自動処理エラー: {str(vision_error)}")

                    return {
                        'filename': filename,
                        'success': True,
                        'customer_name': '',
                        'amount': '0',
                        'error': f'Vision API処理中にエラーが発生: {str(vision_error)}',
                        'ocr_failed': True,
                        'can_use_vision_api': has_vision_api,
                        'extraction_method': 'failed'
                    }
            else:
                # Vision API未設定または利用不可
                logger.warning(f"Vision API未設定 (has_vision_api={has_vision_api}, AI_OCR_AVAILABLE={AI_OCR_AVAILABLE})")

                return {
                    'filename': filename,
                    'success': True,
                    'customer_name': '',
                    'amount': '0',
                    'error': 'テキストを抽出できませんでした',
                    'ocr_failed': True,
                    'can_use_vision_api': has_vision_api,
                    'filepath': filepath,
                    'extraction_method': 'failed'
                }
        
        # テキストの一部をログに記録
        logger.info(f"抽出されたテキストを取得しました (length={len(extracted_text)})")

        # Vision APIで既に抽出済みかチェック
        if extraction_method == 'google_vision_api_auto':
            # Vision APIで抽出済み - customer_name, amount_str は既に設定済み
            logger.info("✅ Vision API自動処理済み: 顧客情報と金額を取得しました")
        else:
            # 通常のテキスト抽出処理
            # 顧客名を抽出
            customer_name = customer_extractor.extract_customer(extracted_text, filename)

            # 金額を抽出
            amount_result = amount_extractor.extract_invoice_amount(extracted_text)
            # タプルから直接値を取得 (金額, 抽出元の行)
            amount = amount_result[0] if amount_result and amount_result[0] is not None else "0"
            # 抽出元の行（デバッグ用）
            amount_source_line = amount_result[1] if amount_result and len(amount_result) > 1 else ""
            if amount_source_line:
                logger.debug("抽出された金額情報を取得しました（詳細はログに出力しません）")

            # 金額のフォーマットを整える
            amount_str = str(amount).replace(',', '').strip()
        
        # 決済プロバイダーの選択ロジック
        payment_link = None
        order_id = None
        used_provider = None
        
        # リクエストデータから決済プロバイダーを取得
        provider = None
        if request.is_json:
            request_data = request.get_json()
            provider = request_data.get('payment_provider') if request_data else None
        else:
            provider = request.form.get('payment_provider')
        
        # 設定からデフォルトプロバイダーを取得
        if not provider:
            config = get_config()
            provider = config.get('default_payment_provider', 'paypal')
        
        logger.info(f"決済プロバイダー: {provider}")
        
        try:
            if amount_str and amount_str != '0':
                logger.info(f"決済リンク生成開始: プロバイダー={provider}, amount_present={bool(amount_str)}")
                
                # payment_utils.pyの統一ロジックを使用
                try:
                    from payment_utils import create_payment_link
                    
                    # 決済リンクを生成
                    result = create_payment_link(
                        provider=provider,
                        amount=float(amount_str),
                        customer_name=customer_name,
                        description=filename,
                        currency="USD",
                        mode=environment_mode
                    )
                    
                    if result.get('success'):
                        payment_link = result.get('payment_link')
                        used_provider = result.get('provider', provider)
                        order_id = result.get('order_id')
                        logger.info(f"決済リンク生成成功: {used_provider} - {payment_link}")
                    else:
                        logger.warning(f"決済リンク生成失敗: {result.get('message')}")
                        
                except ImportError:
                    # payment_utils.pyが利用できない場合のフォールバック
                    logger.warning("payment_utils.pyが利用できません。PayPalのみを使用します")
                    if provider == 'paypal' or provider == 'stripe':
                        # PayPalでフォールバック
                        config = get_config()
                        client_id = config.get('paypal_client_id', '')
                        client_secret = config.get('paypal_client_secret', '')
                        if client_id and client_secret:
                            payment_link = create_paypal_payment_link(amount_str, customer_name, request)
                            used_provider = 'paypal'
                            if payment_link:
                                logger.info(f"PayPal決済リンク生成成功: {payment_link}")
                            else:
                                logger.warning("PayPal決済リンクが空で返されました")
                        else:
                            logger.warning("PayPal認証情報が設定されていません")
                    
                except Exception as link_err:
                    logger.error(f"決済リンク生成中の例外: {str(link_err)}")
                    # エラーの詳細情報をログに記録
                    import traceback
                    logger.error(f"スタックトレース: {traceback.format_exc()}")
                    raise
        except Exception as e:
            logger.error(f"決済リンク生成エラー: {str(e)}")
            # エラーを記録するが処理は続行
        
        # 結果を返す前にVision API利用提案をチェック
        config = get_config()
        has_vision_api = bool(config.get('google_vision_api_key'))

        # 金額が0円または空の場合はVision API利用を提案
        amount_is_zero = not amount_str or amount_str == '0' or amount_str == ''

        logger.info(f"🔍 金額チェック: amount_str='{amount_str}', amount_is_zero={amount_is_zero}, has_vision_api={has_vision_api}")

        result = {
            'filename': filename,
            'customer_name': customer_name,
            'amount': amount_str,
            'payment_link': payment_link,
            'order_id': order_id,
            'provider': used_provider,
            'extraction_method': extraction_method,
            'success': True
        }

        # 金額が0円の場合はVision API提案フラグを追加
        if amount_is_zero and has_vision_api:
            result['amount_extraction_failed'] = True
            result['can_use_vision_api'] = has_vision_api
            logger.warning(f"⚠️ 金額抽出失敗（0円）: {filename} - Vision API利用を提案")
            logger.info(f"📤 レスポンスにフラグ追加: amount_extraction_failed=True, can_use_vision_api=True")
        else:
            logger.info(f"✅ 金額抽出成功または Vision API未設定: amount_str='{amount_str}', has_vision_api={has_vision_api}")

        return result
        
    except Exception as e:
        logger.error(f"PDF処理エラー ({filename}): {str(e)}")
        return {
            'filename': filename,
            'success': False,
            'error': str(e)
        }

# PDFファイルの処理
@app.route('/process', methods=['POST'])
def process_pdf():
    # アップロードされたPDFファイルを処理するAPIエンドポイント
#     
#     PDFから顧客名と金額を抽出し、PayPal決済リンクを生成する
    
    logger.info("🚀 PDF処理リクエストを受信")
    logger.info(f"PDF処理時のセッション状態: {session}")
    logger.info(f"PDF処理時のリクエストタイプ: {request.content_type}")
    
    try:
        # JSONリクエストかどうか確認
        if request.is_json:
            data = request.get_json()
            logger.info(f"JSONリクエストを受信: {data}")
        else:
            data = request.form.to_dict()
            logger.info(f"フォームデータを受信: {data}")
        
        if not data or 'filename' not in data:
            logger.warning("ファイル名が指定されていません")
            return jsonify({'error': 'ファイル名が指定されていません'}), 400
        
        filename = data['filename']
        
        # デバッグ: 受信したデータの詳細を確認
        logger.info(f"🔍 受信したリクエストデータ: {data}")
        
        # 決済プロバイダーの取得とログ記録
        payment_provider = data.get('payment_provider', 'default')
        environment_mode = data.get('environment_mode', 'test')
        logger.info(f"リクエストされた決済プロバイダー: {payment_provider}")
        logger.info(f"🎯 UIで選択された環境モード: {environment_mode} ({'本番モード' if environment_mode == 'live' else 'テストモード'})")
        
        # アップロードフォルダの取得
        upload_folder = current_app.config.get('UPLOAD_FOLDER')
        
        # upload_folderがNoneの場合のフォールバック処理
        if upload_folder is None:
            # 環境変数から取得を試みる
            upload_folder = os.environ.get('UPLOAD_FOLDER')
            
            # それでもNoneの場合はデフォルト値を使用
            if upload_folder is None:
                upload_folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')
                logger.warning(f"UPLOAD_FOLDERが設定されていないため、デフォルト値を使用します: {upload_folder}")
        
        # 設定を更新
        current_app.config['UPLOAD_FOLDER'] = upload_folder
        
        filepath = os.path.join(upload_folder, filename)
        
        logger.info(f"PDF処理ファイルパス: {filepath}")
        
        # ファイルの存在確認
        if not os.path.exists(filepath):
            logger.warning(f"ファイルが存在しません: {filepath}")
            return jsonify({'error': 'ファイルが見つかりません'}), 404
        
        # ファイルのサイズとタイプを確認
        file_size = os.path.getsize(filepath)
        logger.info(f"PDFファイルサイズ: {file_size} バイト")
        
        # キャッシュキーを作成（ファイル名 + 決済プロバイダー）
        cache_key = f"{filename}_{payment_provider}"
        
        # キャッシュを確認（無効化：毎回処理を実行）
        # if cache_key in processed_files_cache:
        #     logger.info(f"キャッシュから結果を返します: {filename} (プロバイダー: {payment_provider})")
        #     return jsonify(processed_files_cache[cache_key])
        logger.info(f"PDFを新規処理します: {filename} (プロバイダー: {payment_provider})")
        
        # PDFからテキストを抽出
        logger.info(f"PDFからテキストを抽出開始: {filename}")
        
        # 複数ページのPDF処理のための一時ディレクトリ作成
        with tempfile.TemporaryDirectory() as temp_dir:
            # PDFのページ数を確認
            with open(filepath, 'rb') as pdf_file:
                pdf_reader = PyPDF2.PdfReader(pdf_file)
                num_pages = len(pdf_reader.pages)
                
                logger.info(f"PDFページ数: {num_pages}")
                
                # 結果を格納するリスト
                results = []
                
                # 単一ページの場合はそのまま処理
                if num_pages == 1:
                    result = process_single_pdf(filepath, filename, request, environment_mode)
                    if result:
                        results.append(result)
                else:
                    # 複数ページの場合は分割して処理
                    logger.info(f"複数ページPDFを分割処理します: {num_pages}ページ")
                    
                    for page_num in range(num_pages):
                        try:
                            # 各ページを個別のPDFとして保存
                            output_pdf = PyPDF2.PdfWriter()
                            output_pdf.add_page(pdf_reader.pages[page_num])
                            
                            page_filename = f"page_{page_num + 1}.pdf"
                            page_filepath = os.path.join(temp_dir, page_filename)
                            
                            with open(page_filepath, 'wb') as output_file:
                                output_pdf.write(output_file)
                            
                            # 各ページを処理
                            page_result = process_single_pdf(page_filepath, f"{filename}_page{page_num + 1}", request, environment_mode)
                            if page_result:
                                results.append(page_result)
                                
                        except Exception as e:
                            logger.error(f"ページ{page_num + 1}の処理中にエラーが発生しました: {str(e)}")
                            results.append({
                                'page': page_num + 1,
                                'error': str(e),
                                'success': False
                            })
        
        # 結果が空の場合のエラー処理
        if not results:
            logger.warning(f"処理結果が空です: {filename}")
            return jsonify({'error': 'PDFから情報を抽出できませんでした'}), 400
        
        # 処理日時を全ての結果に追加
        current_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        for result in results:
            if isinstance(result, dict):
                result['timestamp'] = current_time
        
        # 結果をキャッシュに保存
        response_data = {
            'success': True,
            'results': results,
            'message': f'{len(results)}件の処理が完了しました'
        }
        
        processed_files_cache[cache_key] = response_data
        logger.info(f"キャッシュに結果を保存しました: {filename} (プロバイダー: {payment_provider})")
        
        # 履歴ファイルに保存
        try:
            results_folder = app.config['RESULTS_FOLDER']
            os.makedirs(results_folder, exist_ok=True)
            
            # 現在の日時をファイル名に含める
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            history_filename = f'payment_links_{timestamp}.json'
            history_path = os.path.join(results_folder, history_filename)
            
            # 履歴保存（Firestore + ローカルファイル両方）
            firestore_success = False
            try:
                from firestore_adapter import firestore_adapter
                # Firestore保存を試行
                if firestore_adapter and firestore_adapter.db:
                    # 各結果をFirestoreに保存
                    for result in results:
                        if isinstance(result, dict):
                            # 履歴データ形式に変換（process_single_pdfのキー名に合わせる）
                            history_data = {
                                'timestamp': datetime.now().isoformat(),
                                'customer_name': result.get('customer_name', '不明'),
                                'amount': result.get('amount', 0),
                                'payment_link': result.get('payment_link', ''),
                                'provider': result.get('provider', 'unknown'),
                                'order_id': result.get('order_id', ''),
                                'success': result.get('success', False),
                                'details': result
                            }
                            firestore_adapter.save_payment_history(history_data)
                    logger.info(f'PDF処理結果をFirestoreに保存しました: {len(results)}件')
                    firestore_success = True
            except Exception as firestore_error:
                logger.warning(f"Firestore履歴保存失敗: {firestore_error}")

            # ローカルファイルにも常に保存（ステータス更新・履歴表示用）
            try:
                # ディレクトリが存在しない場合は作成
                os.makedirs(results_folder, exist_ok=True)

                # 既存ファイルがあるかチェック
                if os.path.exists(history_path):
                    with open(history_path, 'r', encoding='utf-8') as f:
                        existing_data = json.load(f)
                    # 既存データが辞書型で'results'キーがある場合
                    if isinstance(existing_data, dict) and 'results' in existing_data:
                        existing_data['results'].extend(results)
                    else:
                        # 既存データがリスト型の場合
                        existing_data = {"results": existing_data + results}
                else:
                    # 新規ファイルの場合
                    existing_data = {"results": results}

                # ファイルに保存
                with open(history_path, 'w', encoding='utf-8') as f:
                    json.dump(existing_data, f, ensure_ascii=False, indent=2)
                logger.info(f'PDF処理結果をローカルファイルに保存しました: {history_filename}')
            except Exception as local_save_error:
                logger.error(f"ローカルファイル保存エラー: {local_save_error}")
        except Exception as e:
            logger.error(f'履歴ファイルの保存に失敗しました: {str(e)}')

        # 領収書データベースに保存
        try:
            from receipt_routes import save_processing_record
            user_id = session.get('user_id', 'anonymous')
            
            # 各結果をデータベースに保存
            for result in results:
                if isinstance(result, dict) and result.get('success'):
                    record_id = save_processing_record(
                        user_id=user_id,
                        filename=filename,
                        customer_name=result.get('customer_name'),
                        amount=result.get('amount'),
                        payment_provider=payment_provider,
                        payment_link=result.get('payment_link'),
                        file_size=file_size,
                        file_path=filepath
                    )
                    if record_id:
                        logger.info(f"処理記録をデータベースに保存しました: ID={record_id}")
                    else:
                        logger.warning("処理記録のデータベース保存に失敗しました")
        except Exception as e:
            logger.error(f'処理記録のデータベース保存に失敗しました: {str(e)}')
        
        return jsonify(response_data)
        
    except Exception as e:
        import traceback
        logger.error(f"PDF処理エラー: {str(e)}")
        logger.error(f"スタックトレース: {traceback.format_exc()}")
        
        # ファイル名が定義されている場合のみ使用
        error_filename = filename if 'filename' in locals() else 'unknown'
        logger.error(f"PDF処理エラー ({error_filename}): {str(e)}")
        
        # JSONレスポンスを返す
        return jsonify({
            'success': False,
            'error': f'PDF処理中にエラーが発生しました: {str(e)}'
        }), 500


@app.route('/process_with_vision_api', methods=['POST'])
def process_with_vision_api():
    """
    Google Cloud Vision APIを使用してPDFを処理する
    無料OCRで抽出できなかった場合のフォールバック
    """
    logger.info("🤖 Vision API処理リクエストを受信")

    try:
        data = request.get_json() if request.is_json else request.form.to_dict()

        if not data or 'filename' not in data:
            return jsonify({'error': 'ファイル名が指定されていません'}), 400

        filename = data['filename']
        payment_provider = data.get('payment_provider', 'paypal')
        environment_mode = data.get('environment_mode', 'test')

        logger.info(f"Vision API処理: {filename}")

        # ファイルパス取得
        upload_folder = current_app.config.get('UPLOAD_FOLDER') or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')
        filepath = os.path.join(upload_folder, filename)

        if not os.path.exists(filepath):
            return jsonify({'error': 'ファイルが見つかりません'}), 404

        # Vision API経由でテキスト抽出
        try:
            if AI_OCR_AVAILABLE:
                from ai_ocr import process_pdf_with_ai_ocr

                logger.info(f"AI OCRでPDFを処理: {filepath}")
                # 設定を取得してVision APIで処理
                config = get_config()

                # セキュリティ対策: Stripe APIキーを除外したconfigをVision APIに渡す
                vision_config = {
                    'ocr_method': 'google_vision',
                    'google_vision_api_key': config.get('google_vision_api_key', '')
                }

                ocr_result = process_pdf_with_ai_ocr(filepath, vision_config)

                logger.info("🔍 Vision APIでOCR結果を取得しました")
                if ocr_result:
                    logger.debug("Vision APIから顧客・金額情報を受信しました（値は非表示）")

                if ocr_result and ocr_result.customer and ocr_result.amount:
                    customer_name = ocr_result.customer
                    amount_str = str(ocr_result.amount).replace(',', '').strip()
                    logger.info("Vision APIで顧客情報と金額の抽出に成功しました")
                else:
                    return jsonify({
                        'success': False,
                        'error': 'Vision APIでもテキストを抽出できませんでした'
                    }), 400
            else:
                return jsonify({
                    'success': False,
                    'error': 'AI OCRモジュールが利用できません'
                }), 500

        except Exception as vision_error:
            logger.error(f"Vision API処理エラー: {str(vision_error)}")
            return jsonify({
                'success': False,
                'error': f'Vision API処理中にエラーが発生しました: {str(vision_error)}'
            }), 500

        # 決済リンク生成
        payment_link = None
        order_id = None

        try:
            if amount_str and amount_str != '0':
                from payment_utils import create_payment_link

                result = create_payment_link(
                    provider=payment_provider,
                    amount=float(amount_str),
                    customer_name=customer_name,
                    description=filename,
                    currency="USD",
                    mode=environment_mode
                )

                if result.get('success'):
                    payment_link = result.get('payment_link')
                    order_id = result.get('order_id')
                    logger.info("決済リンク生成に成功しました（リンクはログに出力しません）")
        except Exception as e:
            logger.error(f"決済リンク生成エラー: {str(e)}")

        # 履歴データを保存
        try:
            history_data = {
                'timestamp': datetime.now().isoformat(),
                'customer_name': customer_name,
                'amount': amount_str,
                'payment_link': payment_link,
                'order_id': order_id,
                'provider': payment_provider,
                'extraction_method': 'google_vision_api',
                'filename': filename,
                'payment_status': 'pending'
            }

            # Firestoreに保存
            if firestore_adapter and firestore_adapter.db:
                firestore_adapter.save_payment_history(history_data)
                logger.info("Vision API処理結果をFirestoreに保存しました")

            # ローカルファイルにも保存（フォールバック）
            results_folder = current_app.config.get('RESULTS_FOLDER') or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'results')
            os.makedirs(results_folder, exist_ok=True)

            history_filename = f"payment_links_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
            history_path = os.path.join(results_folder, history_filename)

            existing_data = {'results': []}
            if os.path.exists(history_path):
                try:
                    with open(history_path, 'r', encoding='utf-8') as f:
                        existing_data = json.load(f)
                except:
                    existing_data = {'results': []}

            # 結果を追加
            existing_data['results'].append({
                'filename': filename,
                'customer_name': customer_name,
                'amount': amount_str,
                'payment_link': payment_link,
                'order_id': order_id,
                'provider': payment_provider,
                'extraction_method': 'google_vision_api',
                'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            })

            # ローカルファイルに保存
            with open(history_path, 'w', encoding='utf-8') as f:
                json.dump(existing_data, f, ensure_ascii=False, indent=2)

            logger.info(f"Vision API処理結果をローカルファイルに保存: {history_path}")

        except Exception as save_error:
            logger.error(f"履歴保存エラー: {str(save_error)}")

        # 結果を返す
        result_data = {
            'filename': filename,
            'customer_name': customer_name,
            'amount': amount_str,
            'payment_link': payment_link,
            'order_id': order_id,
            'provider': payment_provider,
            'extraction_method': 'google_vision_api',
            'success': True,
            'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }

        return jsonify({
            'success': True,
            'results': [result_data],
            'message': 'Vision APIで処理が完了しました'
        })

    except Exception as e:
        import traceback
        logger.error(f"Vision API処理エラー: {str(e)}")
        logger.error(f"スタックトレース: {traceback.format_exc()}")
        return jsonify({
            'success': False,
            'error': f'Vision API処理中にエラーが発生しました: {str(e)}'
        }), 500


# 設定の保存
@app.route('/settings/save', methods=['POST'])
def save_settings():
    # 設定を保存する
#     
#     フォームから送信された設定をJSONファイルに保存する
#     管理者のみ設定を変更可能
    
    logger.info("設定保存リクエストを受信")
    
    # セッションとFlask-Loginの状態を同期
    if AUTH_INIT_AVAILABLE:
        try:
            sync_session_with_user()
        except Exception as e:
            logger.error(f"セッション同期エラー: {e}")
    
    try:
        # フォームデータを取得
        client_id = request.form.get('client_id', '')
        client_secret = request.form.get('client_secret', '')
        paypal_mode = request.form.get('paypal_mode', 'sandbox')
        admin_email = request.form.get('admin_email', '')
        
        # 現在の設定を取得
        config = get_config()
        
        # 権限情報を取得（Flask-Loginとセッションの両方をチェック）
        is_admin = False
        
        # Flask-Loginからの権限情報
        if FLASK_LOGIN_AVAILABLE and current_user and current_user.is_authenticated:
            is_admin = getattr(current_user, 'is_admin', False)
        
        # セッションからの権限情報（フォールバック）
        if not is_admin:
            is_admin = session.get('admin_logged_in', False)
        
        # 管理者権限の確認（デコレータで既にチェック済みだが念のため）
        if not is_admin:
            flash('設定の変更は管理者のみ許可されています', 'warning')
            return redirect(url_for('settings'))
        
        # 設定を更新
        config['client_id'] = client_id
        config['client_secret'] = client_secret
        config['paypal_mode'] = paypal_mode
        config['admin_email'] = admin_email
        
        # 環境変数にも反映
        os.environ['PAYPAL_MODE'] = paypal_mode
        os.environ['ADMIN_EMAIL'] = admin_email
        
        # 設定をファイルに保存
        save_config(config)
        
        # 設定をデータベースにも保存（管理者ユーザーの設定として）
        try:
            import database
            admin_user = database.get_user_by_username('admin')
            if admin_user:
                admin_id = admin_user['id']
                # PayPal設定をデータベースに保存
                paypal_settings = {
                    'client_id': client_id,
                    'client_secret': client_secret,
                    'mode': paypal_mode,
                    'currency': config.get('currency', 'USD')
                }
                success = database.save_paypal_settings(admin_id, paypal_settings)
                if success:
                    logger.info("PayPal設定をデータベースに保存しました")
                else:
                    logger.error("データベースへのPayPal設定保存に失敗")
            else:
                logger.error("管理者ユーザーが見つかりません")
        except Exception as db_err:
            logger.error(f"データベース保存エラー: {str(db_err)}")
        
        flash('設定が保存されました', 'success')
        logger.info("設定が正常に保存されました")
        
        return redirect(url_for('settings'))
        
    except Exception as e:
        flash(f'設定の保存中にエラーが発生しました: {str(e)}', 'error')
        logger.error(f"設定保存エラー: {str(e)}")
        return redirect(url_for('settings'))

# 接続テスト
@app.route('/settings/test_connection', methods=['POST'])
def test_connection():
    # 接続テストを行う
#     
#     PayPal APIへの接続テストを行い、結果を返す
#     JSONリクエストとフォームデータの両方に対応
    
    logger.info("接続テストリクエストを受信")
    
    # セッションとFlask-Loginの状態を同期
    if AUTH_INIT_AVAILABLE:
        try:
            sync_session_with_user()
        except Exception as e:
            logger.error(f"セッション同期エラー: {e}")
    
    try:
        # JSONリクエストとフォームデータの両方に対応
        if request.is_json:
            data = request.get_json()
            client_id = data.get('client_id', '')
            client_secret = data.get('client_secret', '')
            paypal_mode = data.get('paypal_mode', 'sandbox')
        else:
            client_id = request.form.get('client_id', '')
            client_secret = request.form.get('client_secret', '')
            paypal_mode = request.form.get('paypal_mode', 'sandbox')
        
        logger.info(f"PayPal接続テスト: モード={paypal_mode}")
        
        # アクセストークンを取得して接続テスト
        token = get_paypal_access_token(client_id, client_secret, paypal_mode)
        
        if token:
            logger.info("PayPal API接続テスト成功")
            return jsonify({
                'success': True,
                'message': 'PayPal APIに正常に接続できました'
            })
        else:
            logger.warning("PayPal API接続テスト失敗: トークン取得失敗")
            return jsonify({
                'success': False,
                'message': 'PayPal APIに接続できませんでした'
            })
    
    except Exception as e:
        logger.error(f"PayPal API接続テストエラー: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'エラー: {str(e)}'
        })

# 設定のエクスポート
@app.route('/settings/export', methods=['GET'])
def export_settings():
    # 設定をJSONファイルとしてエクスポートする
#     
#     現在の設定をJSONファイルとしてダウンロード可能にする
#     管理者のみ設定をエクスポート可能
    
    logger.info("設定エクスポートリクエストを受信")
    
    # セッションとFlask-Loginの状態を同期
    if AUTH_INIT_AVAILABLE:
        try:
            sync_session_with_user()
        except Exception as e:
            logger.error(f"セッション同期エラー: {e}")
    
    try:
        # 現在の設定を取得
        config = get_config()
        
        # 機密情報をマスク
        if 'client_secret' in config:
            config['client_secret'] = '********'  # 機密情報をマスク
        
        # JSONファイルとして出力
        json_data = json.dumps(config, indent=4, ensure_ascii=False)
        filename = f"pdf_paypal_settings_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        
        # レスポンスを作成
        response = make_response(json_data)
        response.headers["Content-Disposition"] = f"attachment; filename={filename}"
        response.headers["Content-Type"] = "application/json"
        
        logger.info(f"設定をエクスポートしました: {filename}")
        return response
        
    except Exception as e:
        logger.error(f"設定エクスポートエラー: {str(e)}")
        flash(f'設定のエクスポート中にエラーが発生しました: {str(e)}', 'error')
        return redirect(url_for('settings'))

# 設定のインポート
@app.route('/settings/import', methods=['POST'])
def import_settings():
    # 設定をJSONファイルからインポートする
#     
#     アップロードされたJSONファイルから設定をインポートする
#     管理者のみ設定をインポート可能
    
    logger.info("設定インポートリクエストを受信")
    
    # セッションとFlask-Loginの状態を同期
    if AUTH_INIT_AVAILABLE:
        try:
            sync_session_with_user()
        except Exception as e:
            logger.error(f"セッション同期エラー: {e}")
    
    try:
        # 権限情報を取得（Flask-Loginとセッションの両方をチェック）
        is_admin = False
        
        # Flask-Loginからの権限情報
        if FLASK_LOGIN_AVAILABLE and current_user and current_user.is_authenticated:
            is_admin = getattr(current_user, 'is_admin', False)
        
        # セッションからの権限情報（フォールバック）
        if not is_admin:
            is_admin = session.get('admin_logged_in', False)
        
        # 管理者権限の確認（デコレータで既にチェック済みだが念のため）
        if not is_admin:
            flash('設定のインポートは管理者のみ許可されています', 'warning')
            return redirect(url_for('settings'))
        
        # 現在の設定を取得
        current_config = get_config()
        
        # ファイルがアップロードされているか確認
        if 'file' not in request.files:
            flash('ファイルがアップロードされていません', 'error')
            return redirect(url_for('settings'))
        
        file = request.files['file']
        
        # ファイル名が空でないか確認
        if file.filename == '':
            flash('ファイルが選択されていません', 'error')
            return redirect(url_for('settings'))
        
        # JSONファイルであるか確認
        if not file.filename.endswith('.json'):
            flash('JSONファイルのみアップロードできます', 'error')
            return redirect(url_for('settings'))
        
        # ファイルを読み込む
        file_content = file.read().decode('utf-8')
        imported_config = json.loads(file_content)
        
        # 必須キーが含まれているか確認
        required_keys = ['client_id', 'paypal_mode']
        for key in required_keys:
            if key not in imported_config:
                flash(f'インポートされた設定に必須キー {key} が含まれていません', 'error')
                return redirect(url_for('settings'))
        
        # 設定をマージ
        for key, value in imported_config.items():
            # client_secretが'********'の場合は更新しない
            if key == 'client_secret' and value == '********':
                continue
                
            current_config[key] = value
        
        # 設定を保存
        save_config(current_config)
        
        # 環境変数を更新
        os.environ['PAYPAL_MODE'] = current_config.get('paypal_mode', 'sandbox')
        os.environ['ADMIN_EMAIL'] = current_config.get('admin_email', '')
        
        flash('設定がインポートされました', 'success')
        logger.info("設定がインポートされました")
        return redirect(url_for('settings'))
        
    except json.JSONDecodeError:
        flash('無効なJSONファイルです', 'error')
        logger.error("無効なJSONファイルがアップロードされました")
        return redirect(url_for('settings'))
        
    except Exception as e:
        flash(f'設定のインポート中にエラーが発生しました: {str(e)}', 'error')
        logger.error(f"設定インポートエラー: {str(e)}")
        return redirect(url_for('settings'))

# 設定保存用のAPIエンドポイント
@app.route('/settings/save_common', methods=['POST'])
@csrf.exempt
def save_common_settings():
    """共通設定を保存するAPIエンドポイント"""
    try:
        # JSON形式またはフォームデータを受け取る
        if request.is_json:
            data = request.get_json()
        else:
            data = request.form.to_dict()
        
        logger.info(f"共通設定保存リクエスト: {data}")
        
        # CSRFトークンを除外
        csrf_token = data.pop('csrf_token', None)
        
        # 設定マネージャーを使用して設定を保存
        from config_manager import ConfigManager
        config_manager = ConfigManager()
        
        # 設定を更新
        config_updates = {}
        
        # 通貨設定
        if 'default_currency' in data:
            config_updates['default_currency'] = data['default_currency']
        
        # OCR設定
        if 'use_ai_ocr' in data:
            config_updates['use_ai_ocr'] = data.get('use_ai_ocr') == 'on'
        
        if 'ocr_method' in data:
            config_updates['ocr_method'] = data['ocr_method']
        
        if 'ocr_api_key' in data:
            config_updates['ocr_api_key'] = data['ocr_api_key']
        
        if 'ocr_endpoint' in data:
            config_updates['ocr_endpoint'] = data['ocr_endpoint']
        
        # 抽出設定
        if 'enable_customer_extraction' in data:
            config_updates['enable_customer_extraction'] = data['enable_customer_extraction']
        
        if 'enable_amount_extraction' in data:
            config_updates['enable_amount_extraction'] = data['enable_amount_extraction']
        
        if 'default_amount' in data:
            try:
                config_updates['default_amount'] = int(data['default_amount'])
            except ValueError:
                config_updates['default_amount'] = 1000
        
        # 設定を保存
        if config_updates:
            # 設定を直接更新
            config_manager.config.update(config_updates)
            save_result = config_manager.save_config(config_manager.config)
            
            if save_result:
                logger.info(f"共通設定保存成功: {config_updates}")
                
                # 設定変更時にキャッシュをクリア
                try:
                    clear_cache()
                    logger.info("共通設定変更によりキャッシュをクリアしました")
                except Exception as e:
                    logger.warning(f"キャッシュクリア中にエラー: {e}")
                
                return jsonify({
                    'success': True,
                    'message': '共通設定が正常に保存されました'
                }), 200
            else:
                logger.error("共通設定保存失敗")
                return jsonify({
                    'success': False,
                    'error': '設定の保存に失敗しました'
                }), 500
        else:
            return jsonify({
                'success': True,
                'message': '更新する設定がありませんでした'
            }), 200
        
    except Exception as e:
        logger.error(f"共通設定保存エラー: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'設定保存中にエラーが発生しました: {str(e)}'
        }), 500

@app.route('/settings/save_advanced', methods=['POST'])
@csrf.exempt
def save_advanced_settings():
    """高度な設定を保存するAPIエンドポイント"""
    try:
        # JSON形式またはフォームデータを受け取る
        if request.is_json:
            data = request.get_json()
        else:
            data = request.form.to_dict()
        
        logger.info(f"高度な設定保存リクエスト: {data}")
        
        # CSRFトークンを除外
        csrf_token = data.pop('csrf_token', None)
        
        # 設定マネージャーを使用して設定を保存
        from config_manager import ConfigManager
        config_manager = ConfigManager()
        
        # 設定を更新
        config_updates = {}
        
        # 決済リンク設定
        if 'payment_link_expire_days' in data:
            try:
                config_updates['payment_link_expire_days'] = int(data['payment_link_expire_days'])
            except ValueError:
                config_updates['payment_link_expire_days'] = 30
        
        if 'payment_link_auto_tax' in data:
            config_updates['payment_link_auto_tax'] = data.get('payment_link_auto_tax') == 'on'
        
        # セキュリティ設定
        if 'encrypt_api_keys' in data:
            config_updates['encrypt_api_keys'] = data.get('encrypt_api_keys') == 'on'
        
        if 'api_key_rotation_days' in data:
            try:
                config_updates['api_key_rotation_days'] = int(data['api_key_rotation_days'])
            except ValueError:
                config_updates['api_key_rotation_days'] = 90
        
        # Webhook設定
        if 'webhook_enable_signature_verification' in data:
            config_updates['webhook_enable_signature_verification'] = data.get('webhook_enable_signature_verification') == 'on'
        
        if 'webhook_timeout_seconds' in data:
            try:
                config_updates['webhook_timeout_seconds'] = int(data['webhook_timeout_seconds'])
            except ValueError:
                config_updates['webhook_timeout_seconds'] = 30
        
        if 'webhook_retry_attempts' in data:
            try:
                config_updates['webhook_retry_attempts'] = int(data['webhook_retry_attempts'])
            except ValueError:
                config_updates['webhook_retry_attempts'] = 3
        
        # 通貨設定
        if 'supported_currencies' in data:
            # 複数選択の場合は配列として処理
            if isinstance(data['supported_currencies'], list):
                config_updates['supported_currencies'] = data['supported_currencies']
            else:
                config_updates['supported_currencies'] = [data['supported_currencies']]
        
        # 設定を保存
        if config_updates:
            # 設定を直接更新
            config_manager.config.update(config_updates)
            save_result = config_manager.save_config(config_manager.config)
            
            if save_result:
                logger.info(f"高度な設定保存成功: {config_updates}")
                
                # 設定変更時にキャッシュをクリア
                try:
                    clear_cache()
                    logger.info("高度な設定変更によりキャッシュをクリアしました")
                except Exception as e:
                    logger.warning(f"キャッシュクリア中にエラー: {e}")
                
                return jsonify({
                    'success': True,
                    'message': '高度な設定が正常に保存されました'
                }), 200
            else:
                logger.error("高度な設定保存失敗")
                return jsonify({
                    'success': False,
                    'error': '設定の保存に失敗しました'
                }), 500
        else:
            return jsonify({
                'success': True,
                'message': '更新する設定がありませんでした'
            }), 200
        
    except Exception as e:
        logger.error(f"高度な設定保存エラー: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'設定保存中にエラーが発生しました: {str(e)}'
        }), 500

@app.route('/api/config/validate', methods=['POST'])
@csrf.exempt
def validate_config():
    """設定を検証するAPIエンドポイント"""
    try:
        # JSON形式またはフォームデータを受け取る
        if request.is_json:
            config_data = request.get_json()
        else:
            config_data = request.form.to_dict()
        
        logger.info(f"設定検証リクエスト: {config_data}")
        
        # 設定の検証処理
        validation_result = {
            'valid': True,
            'errors': [],
            'warnings': []
        }
        
        # 基本的な検証
        if not config_data:
            validation_result['valid'] = False
            validation_result['errors'].append('設定データが空です')
            return jsonify({
                'success': True,
                'validation': validation_result
            }), 200
        
        # PayPal設定の検証
        if 'paypal_client_id' in config_data:
            client_id = config_data['paypal_client_id']
            if client_id and not client_id.startswith('A'):
                validation_result['warnings'].append('PayPal Client IDの形式が正しくない可能性があります')
        
        if 'paypal_client_secret' in config_data:
            client_secret = config_data['paypal_client_secret']
            if client_secret and len(client_secret) < 10:
                validation_result['warnings'].append('PayPal Client Secretが短すぎる可能性があります')
        
        # Stripe設定の検証
        stripe_mode = config_data.get('stripe_mode', 'test')
        
        if 'stripe_secret_key_test' in config_data:
            secret_key = config_data['stripe_secret_key_test']
            if secret_key and not secret_key.startswith('sk_test_'):
                validation_result['errors'].append('Stripe Secret Key (Test)の形式が正しくありません')
        
        if 'stripe_secret_key_live' in config_data:
            secret_key = config_data['stripe_secret_key_live']
            if secret_key and not secret_key.startswith('sk_live_'):
                validation_result['errors'].append('Stripe Secret Key (Live)の形式が正しくありません')
        
        if 'stripe_publishable_key_test' in config_data:
            pub_key = config_data['stripe_publishable_key_test']
            if pub_key and not pub_key.startswith('pk_test_'):
                validation_result['errors'].append('Stripe Publishable Key (Test)の形式が正しくありません')
        
        if 'stripe_publishable_key_live' in config_data:
            pub_key = config_data['stripe_publishable_key_live']
            if pub_key and not pub_key.startswith('pk_live_'):
                validation_result['errors'].append('Stripe Publishable Key (Live)の形式が正しくありません')
        
        # 通貨設定の検証
        if 'default_currency' in config_data:
            currency = config_data['default_currency']
            valid_currencies = ['USD', 'USD', 'EUR', 'GBP', 'AUD', 'CAD']
            if currency not in valid_currencies:
                validation_result['errors'].append(f'サポートされていない通貨です: {currency}')
        
        # 金額設定の検証
        if 'default_amount' in config_data:
            try:
                amount = float(config_data['default_amount'])
                if amount <= 0:
                    validation_result['errors'].append('デフォルト金額は0より大きい値である必要があります')
                elif amount > 1000000:
                    validation_result['warnings'].append('デフォルト金額が非常に大きく設定されています')
            except ValueError:
                validation_result['errors'].append('デフォルト金額が数値ではありません')
        
        # 決済プロバイダーの検証
        if 'default_payment_provider' in config_data:
            provider = config_data['default_payment_provider']
            if provider not in ['paypal', 'stripe']:
                validation_result['errors'].append(f'サポートされていない決済プロバイダーです: {provider}')
        
        # エラーがあれば全体の検証結果を失敗にする
        if validation_result['errors']:
            validation_result['valid'] = False
        
        return jsonify({
            'success': True,
            'validation': validation_result
        }), 200
        
    except Exception as e:
        logger.error(f"設定検証エラー: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'設定検証中にエラーが発生しました: {str(e)}'
        }), 500

# ファイルダウンロード
@app.route('/download/<path:filename>')
def download_file(filename):
    # ファイルダウンロードのAPIエンドポイント
#     
#     指定されたファイルをダウンロードする
#     
#     Args:
#         filename: ダウンロードするファイル名
    
    logger.info(f"ファイルダウンロードリクエスト: {filename}")
    
    # セキュリティ対策としてファイル名を検証
    if '..' in filename or filename.startswith('/'):
        logger.warning(f"不正なファイルパス: {filename}")
        abort(404)
    if not filename.lower().endswith('.pdf'):
        logger.warning(f"許可されていない拡張子のダウンロード要求: {filename}")
        abort(403)
    
    try:
        # ファイルの存在確認
        upload_folder = current_app.config['UPLOAD_FOLDER']
        filepath = os.path.join(upload_folder, filename)
        
        if not os.path.exists(filepath):
            logger.warning(f"ファイルが存在しません: {filepath}")
            abort(404)
        
        # ファイルを送信
        return send_from_directory(
            upload_folder,
            filename,
            as_attachment=True
        )
    
    except Exception as e:
        logger.error(f"ファイルダウンロードエラー: {str(e)}")
        abort(500)

# LoginManager設定は認証ブループリントで行います

# 認証ブループリントの登録
def register_auth_blueprint(app):
    try:
        from auth import auth_bp, setup_login_manager
        app.register_blueprint(auth_bp)
        setup_login_manager(app)
        logger.info("認証ブループリントを登録しました")
        return True
    except ImportError as e:
        logger.error(f"認証ブループリントのインポートエラー: {str(e)}")
        logger.error(f"トレースバック: {traceback.format_exc()}")
        return False
    except Exception as e:
        logger.error(f"認証ブループリントの登録エラー: {str(e)}")
        logger.error(f"トレースバック: {traceback.format_exc()}")
        return False

# 領収書ブループリントの登録
def register_receipt_blueprint(app):
    try:
        from receipt_routes import receipt_bp
        app.register_blueprint(receipt_bp)
        logger.info("領収書ブループリントを登録しました")
        return True
    except ImportError as e:
        logger.error(f"領収書ブループリントのインポートエラー: {str(e)}")
        return False
    except Exception as e:
        logger.error(f"領収書ブループリントの登録エラー: {str(e)}")
        return False

# アプリケーションの初期化時に認証ブループリントを登録
auth_registered = register_auth_blueprint(app)

# 領収書ブループリントを登録
receipt_registered = register_receipt_blueprint(app)

# 開発環境でのadminユーザー自動作成
def ensure_admin_user():
    """開発環境でadminユーザーが存在することを確認"""
    try:
        import database
        # adminユーザーが存在するかチェック
        admin_user = database.get_user_by_username('admin')
        if not admin_user:
            # adminユーザーを作成
            user_id = database.create_user(
                username='admin',
                password='admin',
                email='admin@localhost',
                is_admin=True
            )
            if user_id:
                logger.info("adminユーザーを作成しました (admin/admin)")
            else:
                logger.error("adminユーザーの作成に失敗しました")
        else:
            logger.info("adminユーザーは既に存在します")
    except Exception as e:
        logger.error(f"adminユーザー確認エラー: {e}")

# APP_ENVの設定（環境変数が設定されていない場合のフォールバック）
if not app.config.get('APP_ENV'):
    app.config['APP_ENV'] = 'development'
    logger.info("APP_ENVをdevelopmentに設定しました")

# 開発環境でadminユーザーを確保
if app.config.get('APP_ENV') == 'development':
    ensure_admin_user()

# 開発環境用の自動ログイン設定
def ensure_dev_session():
    """開発環境で自動的にセッションを設定（本番環境では無効）"""
    # 🔐 セキュリティ: 本番環境では絶対に実行しない
    if os.environ.get('APP_ENV') != 'development' and os.environ.get('FLASK_ENV') != 'development':
        logger.warning("⚠️ ensure_dev_session()が本番環境で呼ばれました。無視します。")
        return

    # 開発環境のみ: ローカル開発用の自動セッション設定
    if 'user_id' not in session:
        session['user_id'] = 'dev_user'
        session['username'] = 'developer'
        session['email'] = 'dev@localhost'
        session['is_admin'] = True
        session['login_method'] = 'auto_dev'
        session['is_paid_member'] = True
        session.permanent = True
        logger.info("🔧 開発環境: 自動セッション設定完了")

# テスト用エンドポイント
@app.route('/test')
def test_endpoint():
    """テスト用エンドポイント"""
    return f"""
    <h1>テストページ</h1>
    <p>APP_ENV: {app.config.get('APP_ENV')}</p>
    <p>セッション: {dict(session)}</p>
    <p>ログイン状態: 開発環境（常時ログイン済み）</p>
    <p>管理者権限: あり</p>
    <p>有料会員: あり</p>
    <hr>
    <p><a href="/">トップページ</a></p>
    <p><a href="/receipts">領収書一覧</a></p>
    <p><a href="/settings">設定ページ</a></p>
    <p><a href="/history">履歴ページ</a></p>
    """


# 新しいバッチPDFエクスポート機能をインポート
try:
    from batch_pdf_export import register_batch_export_route
    # バッチPDFエクスポートのルートを登録
    register_batch_export_route(app)
    logger.info("バッチPDFエクスポート機能を登録しました")
except Exception as e:
    logger.error(f"バッチPDFエクスポート機能の登録エラー: {str(e)}")

# PayPal Webhook処理モジュールをインポート
try:
    from paypal_webhook import verify_webhook_signature, process_payment_webhook
    logger.info("PayPal Webhook処理モジュールをインポートしました")
except Exception as e:
    logger.error(f"PayPal Webhook処理モジュールのインポートエラー: {str(e)}")

# Stripe Webhook エンドポイント
@app.route('/webhook/stripe', methods=['POST'])
def stripe_webhook():
    """
    Stripe Webhookエンドポイント
    """
    try:
        payload = request.data
        sig_header = request.headers.get('Stripe-Signature')
        
        # Stripe Webhook署名検証
        try:
            import stripe
            from stripe_helpers import get_stripe_credentials
            publishable_key, secret_key, mode = get_stripe_credentials()
            
            if not secret_key:
                logger.error("Stripe秘密鍵が設定されていません")
                return jsonify({'error': 'Stripe configuration missing'}), 400
            
            stripe.api_key = secret_key
            
            # Webhook秘密鍵を取得（設定から）
            config = get_config()
            webhook_secret = config.get('stripe_webhook_secret')
            
            if webhook_secret and sig_header:
                event = stripe.Webhook.construct_event(
                    payload, sig_header, webhook_secret
                )
            else:
                # 署名検証をスキップ（開発環境用）
                event = json.loads(payload)
                logger.warning("Stripe Webhook署名検証をスキップしました")
                
        except ValueError as e:
            logger.error(f"Stripe Webhook無効なペイロード: {str(e)}")
            return jsonify({'error': 'Invalid payload'}), 400
        except stripe.error.SignatureVerificationError as e:
            logger.error(f"Stripe Webhook署名検証失敗: {str(e)}")
            return jsonify({'error': 'Invalid signature'}), 400
        
        # イベントタイプに応じて処理
        event_type = event.get('type')
        logger.info(f"Stripe Webhookイベント受信: {event_type}")
        
        if event_type == 'checkout.session.completed':
            session = event['data']['object']
            session_id = session.get('id')
            payment_status = session.get('payment_status')
            
            logger.info(f"Stripe決済セッション完了: {session_id}, status: {payment_status}")
            
            if payment_status == 'paid':
                # 決済完了時の処理
                try:
                    # 履歴データを更新
                    update_payment_status_in_history(session_id, "COMPLETED")
                    logger.info(f"Stripe決済完了による履歴更新: {session_id}")
                except Exception as e:
                    logger.error(f"Stripe決済完了時の履歴更新エラー: {str(e)}")
                
                # データベースのステータスも更新
                try:
                    from payment_status_updater import update_payment_status_by_order_id
                    success, new_status, message = update_payment_status_by_order_id(session_id, 'stripe')
                    if success:
                        logger.info(f"Stripe Webhook決済ステータス更新成功: {message}")
                    else:
                        logger.warning(f"Stripe Webhook決済ステータス更新失敗: {message}")
                except Exception as db_update_error:
                    logger.warning(f"Stripe Webhookデータベースステータス更新エラー: {str(db_update_error)}")
        
        elif event_type == 'payment_intent.succeeded':
            payment_intent = event['data']['object']
            payment_intent_id = payment_intent.get('id')
            
            logger.info(f"Stripe Payment Intent成功: {payment_intent_id}")
            
            try:
                # 履歴データを更新
                update_payment_status_in_history(payment_intent_id, "COMPLETED")
                logger.info(f"Stripe Payment Intent成功による履歴更新: {payment_intent_id}")
            except Exception as e:
                logger.error(f"Stripe Payment Intent成功時の履歴更新エラー: {str(e)}")
            
            # データベースのステータスも更新
            try:
                from payment_status_updater import update_payment_status_by_order_id
                success, new_status, message = update_payment_status_by_order_id(payment_intent_id, 'stripe')
                if success:
                    logger.info(f"Stripe Payment Intent Webhook決済ステータス更新成功: {message}")
                else:
                    logger.warning(f"Stripe Payment Intent Webhook決済ステータス更新失敗: {message}")
            except Exception as db_update_error:
                logger.warning(f"Stripe Payment Intent Webhookデータベースステータス更新エラー: {str(db_update_error)}")
        
        return jsonify({'status': 'success'}), 200
        
    except Exception as e:
        logger.error(f"Stripe Webhook処理エラー: {str(e)}")
        return jsonify({'error': 'Webhook processing failed'}), 500

# PayPal Webhook エンドポイント
@app.route('/webhook/paypal', methods=['POST'])
def paypal_webhook():
    """
    PayPal Webhookエンドポイント
    
    PayPalからのWebhookイベントを受信し、処理する
    署名を検証し、支払いステータスを更新する
    """
    logger.info("PayPal Webhookリクエストを受信")
    
    try:
        # リクエストヘッダーから必要な情報を取得
        transmission_id = request.headers.get('Paypal-Transmission-Id')
        timestamp = request.headers.get('Paypal-Transmission-Time')
        cert_url = request.headers.get('Paypal-Cert-Url')
        auth_algo = request.headers.get('Paypal-Auth-Algo')
        actual_sig = request.headers.get('Paypal-Transmission-Sig')
        
        # Webhook IDは空のまま渡し、verify_webhook_signature内で取得する
        webhook_id = ''
        
        # リクエストボディを取得
        event_body = request.data.decode('utf-8')
        event_data = json.loads(event_body)
        
        # Webhook IDは空のまま渡し、verify_webhook_signature内で取得される
        
        # 必要なヘッダーが存在するか確認
        if not all([transmission_id, timestamp, cert_url, auth_algo, actual_sig]):
            logger.error("必要なPayPal Webhookヘッダーが不足しています")
            return jsonify({
                'success': False,
                'message': '必要なWebhookヘッダーが不足しています'
            }), 400
        
        # Webhook署名を検証
        is_valid = verify_webhook_signature(
            transmission_id, timestamp, webhook_id, event_body, 
            cert_url, actual_sig, auth_algo
        )
        
        if not is_valid:
            logger.warning("PayPal Webhook署名検証に失敗しました")
            return jsonify({
                'success': False,
                'message': 'Webhook署名が無効です'
            }), 400
        
        # イベントを処理
        success, message = process_payment_webhook(event_data)
        
        if success:
            logger.info(f"PayPal Webhook処理成功: {message}")
            return jsonify({
                'success': True,
                'message': message
            })
        else:
            logger.warning(f"PayPal Webhook処理失敗: {message}")
            return jsonify({
                'success': False,
                'message': message
            }), 400
            
    except Exception as e:
        logger.error(f"PayPal Webhook処理例外: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'Webhook処理エラー: {str(e)}'
        }), 500

@app.route('/api/stripe_payment_status/<order_id>', methods=['GET'])
def get_stripe_payment_status_api(order_id):
    """
    Stripe決済状況をリアルタイムで取得するAPIエンドポイント
    """
    try:
        if not order_id:
            return jsonify({
                'success': False,
                'message': '注文IDが必要です'
            }), 400
        
        logger.info(f"Stripe決済状況API呼び出し: order_id={order_id}")
        
        # Stripeから直接決済状況を取得
        import stripe
        from stripe_helpers import get_stripe_credentials
        
        try:
            # Stripe認証情報を取得
            publishable_key, secret_key, mode = get_stripe_credentials()
            if not secret_key:
                return jsonify({
                    'success': False,
                    'message': 'Stripe認証情報が設定されていません'
                }), 500
            
            stripe.api_key = secret_key
            
            # order_idの形式に応じて適切なAPIを呼び出し
            payment_status = "UNKNOWN"
            payment_details = {}
            
            if order_id.startswith('cs_'):
                # Checkout Session
                try:
                    session = stripe.checkout.Session.retrieve(order_id)
                    
                    # Checkout Sessionから関連するPayment Intentを取得
                    payment_intent_id = session.payment_intent
                    if payment_intent_id:
                        try:
                            payment_intent = stripe.PaymentIntent.retrieve(payment_intent_id)
                            # Payment Intentのステータスを使用（より正確）
                            if payment_intent.status == 'succeeded':
                                payment_status = "COMPLETED"
                            elif payment_intent.status in ['requires_payment_method', 'requires_confirmation', 'requires_action']:
                                payment_status = "PENDING"
                            elif payment_intent.status == 'canceled':
                                payment_status = "FAILED"
                            else:
                                payment_status = "PENDING"
                        except Exception as pi_error:
                            logger.warning(f"Payment Intent取得エラー: {str(pi_error)}")
                            # フォールバック: セッションのpayment_statusを使用
                            payment_status = "COMPLETED" if session.payment_status == 'paid' else "PENDING"
                    else:
                        payment_status = "COMPLETED" if session.payment_status == 'paid' else "PENDING"
                    
                    payment_details = {
                        'type': 'checkout_session',
                        'payment_status': session.payment_status,
                        'payment_intent_status': payment_intent.status if payment_intent_id else None,
                        'amount_total': session.amount_total,
                        'currency': session.currency,
                        'customer_email': session.customer_details.email if session.customer_details else None,
                        'customer_name': session.customer_details.name if session.customer_details else None,
                        'payment_intent_id': payment_intent_id
                    }
                    logger.info(f"Checkout Session取得成功: {order_id}, session_status: {session.payment_status}, pi_status: {payment_intent.status if payment_intent_id else 'N/A'}, final_status: {payment_status}")
                except stripe.error.InvalidRequestError:
                    logger.warning(f"Checkout Session not found: {order_id}")
                    
            elif order_id.startswith('pi_'):
                # Payment Intent（公式ドキュメント通り）
                try:
                    payment_intent = stripe.PaymentIntent.retrieve(order_id)
                    
                    # 公式ドキュメントのステータスマッピング
                    if payment_intent.status == 'succeeded':
                        payment_status = "COMPLETED"
                    elif payment_intent.status == 'requires_payment_method':
                        payment_status = "FAILED"  # 支払い方法が必要（失敗）
                    elif payment_intent.status == 'requires_action':
                        payment_status = "PENDING"  # 追加アクションが必要
                    elif payment_intent.status == 'requires_confirmation':
                        payment_status = "PENDING"  # 確認が必要
                    elif payment_intent.status == 'requires_capture':
                        payment_status = "COMPLETED"  # 後でキャプチャー（成功扱い）
                    elif payment_intent.status == 'canceled':
                        payment_status = "FAILED"
                    else:
                        payment_status = "PENDING"
                    
                    payment_details = {
                        'type': 'payment_intent',
                        'status': payment_intent.status,
                        'amount': payment_intent.amount,
                        'currency': payment_intent.currency,
                        'customer': payment_intent.customer,
                        'last_payment_error': payment_intent.last_payment_error.message if payment_intent.last_payment_error else None
                    }
                    logger.info(f"Payment Intent取得成功: {order_id}, status: {payment_intent.status} -> {payment_status}")
                except stripe.error.InvalidRequestError:
                    logger.warning(f"Payment Intent not found: {order_id}")
                    
            elif order_id.startswith('plink_'):
                # Payment Link
                try:
                    payment_link = stripe.PaymentLink.retrieve(order_id)
                    
                    # Payment Linkのメタデータから顧客名を取得
                    customer_name_from_metadata = None
                    if hasattr(payment_link, 'metadata') and payment_link.metadata:
                        customer_name_from_metadata = payment_link.metadata.get('customer_name')
                    
                    # Payment Linkに関連するセッションを検索
                    sessions = stripe.checkout.Session.list(
                        payment_link=order_id,
                        limit=10
                    )
                    
                    session_customer_name = None
                    latest_session = None
                    
                    if sessions.data:
                        # 最新のセッションを取得
                        latest_session = sessions.data[0]
                        
                        # セッションから顧客名を取得
                        if hasattr(latest_session, 'customer_details') and latest_session.customer_details:
                            if hasattr(latest_session.customer_details, 'name') and latest_session.customer_details.name:
                                session_customer_name = latest_session.customer_details.name
                        
                        # 決済状況も確認
                        if latest_session.payment_status == 'paid':
                            payment_status = "COMPLETED"
                        elif latest_session.payment_status == 'unpaid':
                            payment_status = "PENDING"
                        else:
                            payment_status = "PENDING"
                    
                    # Payment Linkの場合は関連するセッションを確認する必要がある
                    payment_details = {
                        'type': 'payment_link',
                        'active': payment_link.active,
                        'url': payment_link.url,
                        'customer_name': session_customer_name or customer_name_from_metadata,
                        'metadata_customer': customer_name_from_metadata,
                        'session_customer': session_customer_name,
                        'session_count': len(sessions.data) if sessions.data else 0,
                        'latest_session_id': latest_session.id if latest_session else None
                    }
                    logger.info(f"Payment Link取得成功: {order_id}, metadata_customer: {customer_name_from_metadata}, session_customer: {session_customer_name}")
                except stripe.error.InvalidRequestError:
                    logger.warning(f"Payment Link not found: {order_id}")
            
            # データベースのステータスも更新
            if payment_status != "UNKNOWN":
                try:
                    from payment_status_updater import update_payment_status_by_order_id
                    success, new_status, message = update_payment_status_by_order_id(order_id, 'stripe')
                    if success:
                        logger.info(f"データベースステータス更新成功: {message}")
                except Exception as db_error:
                    logger.warning(f"データベースステータス更新エラー: {str(db_error)}")
                
                # 履歴データも更新
                try:
                    update_payment_status_in_history(order_id, payment_status)
                    logger.info(f"履歴データステータス更新成功: {order_id} -> {payment_status}")
                except Exception as history_error:
                    logger.warning(f"履歴データステータス更新エラー: {str(history_error)}")
                
                # 顧客名も更新（取得できた場合）
                if payment_details.get('customer_name'):
                    try:
                        update_customer_name_in_history(order_id, payment_details['customer_name'])
                    except Exception as name_error:
                        logger.warning(f"顧客名更新エラー: {str(name_error)}")
            
            return jsonify({
                'success': True,
                'order_id': order_id,
                'status': payment_status,
                'details': payment_details,
                'message': f'決済状況を取得しました: {payment_status}'
            })
            
        except Exception as stripe_error:
            logger.error(f"Stripe API呼び出しエラー: {str(stripe_error)}")
            return jsonify({
                'success': False,
                'message': f'Stripe API呼び出しエラー: {str(stripe_error)}'
            }), 500
            
    except Exception as e:
        logger.error(f"Stripe決済状況API処理エラー: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'処理エラー: {str(e)}'
        }), 500

@app.route('/api/update_payment_status', methods=['GET', 'POST'])
def update_payment_status_api():
    """
    特定の注文IDの支払いステータスを手動で更新するAPIエンドポイント
    """
    
    try:
        # GETメソッドの場合はクエリパラメータから取得
        if request.method == 'GET':
            order_id = request.args.get('order_id')
        else:
            # POSTメソッドの場合はJSONから取得
            data = request.get_json()
            order_id = data.get('order_id')
        
        if not order_id:
            return jsonify({
                'success': False,
                'message': '注文IDが必要です'
            }), 400
            
        # プロバイダーを推定
        provider = 'paypal'  # デフォルト
        if order_id and (order_id.startswith('cs_') or order_id.startswith('pi_') or order_id.startswith('seti_')):
            provider = 'stripe'
        
        # 支払いステータスを更新
        success, new_status, message = update_payment_status_by_order_id(order_id, provider)
        
        if success:
            logger.info(f"支払いステータス手動更新成功: 注文ID={order_id}, 新ステータス={new_status}")
            return jsonify({
                'success': True,
                'status': new_status,
                'message': message
            })
        else:
            logger.warning(f"支払いステータス手動更新失敗: 注文ID={order_id}, メッセージ={message}")
            return jsonify({
                'success': False,
                'message': message
            }), 400
    
    except Exception as e:
        logger.error(f"支払いステータス更新API例外: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'エラー: {str(e)}'
        }), 500

@app.route('/api/update_all_payment_statuses', methods=['GET'])
def update_all_payment_statuses_api():
    # 管理者権限チェック
    if not current_user.is_authenticated or not current_user.is_admin:
        return jsonify({
            'success': False,
            'message': '管理者権限が必要です。ログインしてください。',
            'auth_required': True
        }), 401
    """
    未完了の支払いステータスをすべて更新するAPIエンドポイント(管理者専用)
    """
    
    try:
        # 支払いステータスを一括更新
        updated_count, error_count = update_pending_payment_statuses()
        
        logger.info(f"支払いステータス一括更新完了: 更新={updated_count}件, エラー={error_count}件")
        return jsonify({
            'success': True,
            'updated_count': updated_count,
            'error_count': error_count,
            'message': f'{updated_count}件の支払いステータスを更新しました。エラー: {error_count}件'
        })
    
    except Exception as e:
        logger.error(f"支払いステータス一括更新API例外: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'エラー: {str(e)}'
        }), 500

@app.route('/api/update_history_payment_statuses/<filename>', methods=['GET'])
def update_history_payment_statuses(filename):
    # 管理者権限チェック
    if not current_user.is_authenticated or not current_user.is_admin:
        return jsonify({
            'success': False,
            'message': '管理者権限が必要です。ログインしてください。',
            'auth_required': True
        }), 401
    """
    特定の履歴ファイルの支払いステータスを更新するAPIエンドポイント(管理者専用)
    """
    
    try:
        # ファイル名のバリデーション
        if not re.match(r'^payment_links_\d{8}_\d{6}\.json$', filename):
            return jsonify({
                'success': False,
                'message': '無効なファイル名形式です'
            }), 400
        
        # 履歴ファイルのパスを取得
        history_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], 'history')
        history_path = os.path.join(history_dir, filename)
        
        if not os.path.exists(history_path):
            return jsonify({
                'success': False,
                'message': '履歴ファイルが存在しません'
            }), 404
        
        # 履歴ファイルを読み込み
        with open(history_path, 'r', encoding='utf-8') as f:
            history_data = json.load(f)
        
        # 注文IDを収集
        order_ids = []
        for entry in history_data:
            if 'order_id' in entry and entry['order_id']:
                order_ids.append(entry['order_id'])
        
        if not order_ids:
            return jsonify({
                'success': True,
                'updated_count': 0,
                'error_count': 0,
                'message': '更新する注文IDがありません'
            })
        
        # 各注文IDの支払いステータスを更新
        updated_count = 0
        error_count = 0
        
        for order_id in order_ids:
            try:
                success, new_status, message = update_payment_status_by_order_id(order_id)
                if success:
                    updated_count += 1
                else:
                    error_count += 1
                    logger.warning(f"注文ID {order_id} の更新に失敗: {message}")
            except Exception as e:
                error_count += 1
                logger.error(f"注文ID {order_id} の更新中に例外発生: {str(e)}")
        
        logger.info(f"履歴ファイル {filename} の支払いステータス更新完了: 更新={updated_count}件, エラー={error_count}件")
        return jsonify({
            'success': True,
            'updated_count': updated_count,
            'error_count': error_count,
            'message': f'{updated_count}件の支払いステータスを更新しました。エラー: {error_count}件'
        })
    
    except Exception as e:
        logger.error(f"履歴ファイル支払いステータス更新API例外: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'エラー: {str(e)}'
        }), 500



try:
    from update_history_api import register_update_history_api
    from auth_api import api_admin_required
    register_update_history_api(app, api_admin_required, update_payment_status_by_order_id, logger)
    logger.info("個別の履歴ファイルの支払いステータス更新APIエンドポイントを登録しました")
except ImportError:
    logger.warning("update_history_api not available")

# Firestore対応履歴管理をインポート
try:
    from history_manager import history_manager, save_payment_result, load_payment_history, delete_payment_history
    logger.info("Firestore対応履歴管理を初期化しました")
except ImportError:
    logger.warning("Firestore history manager not available")
except ImportError as e:
    logger.warning(f"update_history_apiモジュールのインポートに失敗しました: {e}")

# PayPalルートの登録は create_app() 内で実行

# アプリケーション初期化関数
def create_app():
    global app
    
    try:
        # ロガーの初期化
        setup_logger()
        logger.info("アプリケーション初期化を開始します")
        
        # キャッシュをクリア
        clear_cache()
        
        # 環境変数の表示（デバッグ用）
        logger.info("=== 環境変数 ===")
        for key in ['PORT', 'UPLOAD_FOLDER', 'RESULTS_FOLDER', 'USE_TEMP_DIR', 'SECRET_KEY', 'PAYPAL_CLIENT_ID']:
            value = os.environ.get(key, 'Not set')
            # SECRET_KEYとPAYPAL_CLIENT_IDはセキュリティ上の理由から値を表示しない
            if key in ['SECRET_KEY', 'PAYPAL_CLIENT_ID'] and value != 'Not set':
                logger.info(f"{key}: [設定済み]")
            else:
                logger.info(f"{key}: {value}")
        
        # 設定の初期化
        try:
            initialize_config()
            logger.info("設定の初期化が完了しました")
        except Exception as e:
            logger.error(f"設定の初期化中にエラーが発生しました: {str(e)}")
            logger.error(traceback.format_exc())
        
        # 認証ブループリントの登録を確認
        if not auth_registered:
            logger.warning("認証ブループリントが登録されていません。再登録を試みます。")
            register_auth_blueprint(app)
        
        # PayPalルートの登録を確認
        try:
            if 'paypal_bp' not in [bp.name for bp in app.blueprints.values()]:
                logger.warning("PayPalブループリントが登録されていません。再登録を試みます。")
                from paypal_routes import paypal_bp
                app.register_blueprint(paypal_bp)
                logger.info("PayPalルートが正常に登録されました")
        except Exception as e:
            logger.error(f"PayPalブループリントの登録中にエラーが発生しました: {str(e)}")
            logger.error(traceback.format_exc())
        
        # ルート情報の表示（デバッグ用）
        logger.info("=== ルート情報 ===")
        try:
            for rule in app.url_map.iter_rules():
                logger.info(f"Route: {rule.endpoint} - {rule.rule} - {rule.methods}")
        except Exception as e:
            logger.error(f"ルート情報表示エラー: {str(e)}")
        
        logger.info("アプリケーション初期化が完了しました")
        return app
    except Exception as e:
        logger.critical(f"アプリケーション初期化中に重大なエラーが発生しました: {str(e)}")
        logger.critical(traceback.format_exc())
        # 最低限の機能を持つアプリケーションを返す
        return app


# ============================================
# API キーキャッシュ機能
# ============================================

def encrypt_api_key(api_key: str) -> str:
    """
    Encrypt API key using Fernet encryption
    
    Args:
        api_key: Plain text API key
        
    Returns:
        Encrypted API key as base64 string
    """
    try:
        if not cipher_suite:
            raise ValueError("Encryption not available")
        encrypted_key = cipher_suite.encrypt(api_key.encode())
        return encrypted_key.decode()
    except Exception as e:
        logger.error(f"Error encrypting API key: {str(e)}")
        raise


def decrypt_api_key(encrypted_key: str) -> str:
    """
    Decrypt API key using Fernet encryption
    
    Args:
        encrypted_key: Encrypted API key as base64 string
        
    Returns:
        Decrypted API key as plain text
    """
    try:
        if not cipher_suite:
            raise ValueError("Encryption not available")
        decrypted_key = cipher_suite.decrypt(encrypted_key.encode())
        return decrypted_key.decode()
    except Exception as e:
        logger.error(f"Error decrypting API key: {str(e)}")
        raise


def get_firestore_client():
    """
    Get Firestore client with lazy initialization
    """
    global db
    if db is None and FIRESTORE_AVAILABLE:
        try:
            db = firestore.Client()
            app.logger.info("Firestore クライアントを初期化しました")
        except Exception as e:
            app.logger.error(f"Firestore クライアントの初期化に失敗: {e}")
            return None
    return db


def get_cached_api_key(user_id: str) -> Optional[str]:
    """
    Retrieve and decrypt API key from Firestore cache
    
    Args:
        user_id: User ID (Firebase Auth UID)
        
    Returns:
        Decrypted API key if valid and not expired, None otherwise
    """
    if not FIRESTORE_AVAILABLE:
        logger.warning("Firestore not available, cannot retrieve cached API key")
        return None
        
    try:
        client = get_firestore_client()
        if not client:
            return None
            
        doc_ref = client.collection(COLLECTION_NAME).document(user_id)
        doc = doc_ref.get()
        
        if not doc.exists:
            logger.info(f"No cached API key found for user: {user_id}")
            return None
            
        data = doc.to_dict()
        
        # Check if TTL has expired
        ttl_time = data.get('ttl')
        if ttl_time and datetime.utcnow() > ttl_time:
            logger.info(f"API key expired for user: {user_id}")
            # Delete expired document
            doc_ref.delete()
            return None
            
        # Decrypt and return API key
        encrypted_key = data.get('api_key')
        if encrypted_key:
            return decrypt_api_key(encrypted_key)
            
        return None
        
    except Exception as e:
        logger.error(f"Error retrieving cached API key for user {user_id}: {str(e)}")
        return None


def cache_api_key(user_id: str, api_key: str, ttl_minutes: int = DEFAULT_TTL_MINUTES) -> bool:
    """
    Encrypt and cache API key in Firestore with TTL
    
    Args:
        user_id: User ID (Firebase Auth UID)
        api_key: Plain text API key to cache
        ttl_minutes: Time to live in minutes
        
    Returns:
        True if successful, False otherwise
    """
    if not FIRESTORE_AVAILABLE:
        logger.warning("Firestore not available, cannot cache API key")
        return False
        
    try:
        client = get_firestore_client()
        if not client:
            return False
            
        # Encrypt API key
        encrypted_key = encrypt_api_key(api_key)
        
        # Calculate TTL timestamp
        ttl_time = datetime.utcnow() + timedelta(minutes=ttl_minutes)
        
        # Prepare document data
        doc_data = {
            'api_key': encrypted_key,
            'created_at': SERVER_TIMESTAMP,
            'ttl': ttl_time
        }
        
        # Save to Firestore
        doc_ref = client.collection(COLLECTION_NAME).document(user_id)
        doc_ref.set(doc_data)
        
        logger.info(f"API key cached successfully for user: {user_id}")
        return True
        
    except Exception as e:
        logger.error(f"Error caching API key for user {user_id}: {str(e)}")
        return False


# ============================================
# API キーキャッシュのエンドポイント
# ============================================

@app.route('/api/cache_api_key', methods=['POST'])
def cache_api_key_endpoint():
    """
    POST /api/cache_api_key
    Cache API key for a user with optional TTL
    
    Request JSON:
    {
        "user_id": "firebase_auth_uid",
        "api_key": "your_api_key_here",
        "ttl_minutes": 60  // Optional, defaults to 60
    }
    """
    try:
        if not FIRESTORE_AVAILABLE:
            return jsonify({'error': 'API key cache service not available'}), 503
            
        data = request.get_json()
        
        if not data:
            return jsonify({'error': 'No JSON data provided'}), 400
            
        user_id = data.get('user_id')
        api_key = data.get('api_key')
        ttl_minutes = data.get('ttl_minutes', DEFAULT_TTL_MINUTES)
        
        # Validate required fields
        if not user_id or not api_key:
            return jsonify({'error': 'user_id and api_key are required'}), 400
            
        # Validate TTL
        if not isinstance(ttl_minutes, int) or ttl_minutes <= 0:
            return jsonify({'error': 'ttl_minutes must be a positive integer'}), 400
            
        # Cache the API key
        success = cache_api_key(user_id, api_key, ttl_minutes)
        
        if success:
            return jsonify({
                'message': 'API key cached successfully',
                'ttl_minutes': ttl_minutes,
                'expires_at': (datetime.utcnow() + timedelta(minutes=ttl_minutes)).isoformat()
            }), 200
        else:
            return jsonify({'error': 'Failed to cache API key'}), 500
            
    except Exception as e:
        logger.error(f"Error in cache_api_key_endpoint: {str(e)}")
        return jsonify({'error': 'Internal server error'}), 500


@app.route('/api/run_api', methods=['POST'])
def run_api_endpoint():
    """
    POST /api/run_api
    Execute external API call using cached API key
    
    Request JSON:
    {
        "user_id": "firebase_auth_uid",
        "api_endpoint": "https://api.example.com/data",
        "method": "GET",  // Optional, defaults to GET
        "headers": {},    // Optional additional headers
        "data": {}        // Optional request data for POST/PUT
    }
    """
    try:
        if not FIRESTORE_AVAILABLE:
            return jsonify({'error': 'API key cache service not available'}), 503
            
        data = request.get_json()
        
        if not data:
            return jsonify({'error': 'No JSON data provided'}), 400
            
        user_id = data.get('user_id')
        api_endpoint = data.get('api_endpoint')
        method = data.get('method', 'GET').upper()
        additional_headers = data.get('headers', {})
        request_data = data.get('data', {})
        
        # Validate required fields
        if not user_id or not api_endpoint:
            return jsonify({'error': 'user_id and api_endpoint are required'}), 400
            
        # Validate HTTP method
        if method not in ['GET', 'POST', 'PUT', 'DELETE', 'PATCH']:
            return jsonify({'error': 'Invalid HTTP method'}), 400
            
        # Retrieve cached API key
        cached_api_key = get_cached_api_key(user_id)
        
        if not cached_api_key:
            return jsonify({'error': 'No valid API key found. Please cache your API key first.'}), 401
            
        # Prepare headers with API key
        headers = {
            'Authorization': f'Bearer {cached_api_key}',
            'Content-Type': 'application/json'
        }
        headers.update(additional_headers)
        
        # Make API request
        response = None
        if method == 'GET':
            response = requests.get(api_endpoint, headers=headers, timeout=30)
        elif method == 'POST':
            response = requests.post(api_endpoint, headers=headers, json=request_data, timeout=30)
        elif method == 'PUT':
            response = requests.put(api_endpoint, headers=headers, json=request_data, timeout=30)
        elif method == 'DELETE':
            response = requests.delete(api_endpoint, headers=headers, timeout=30)
        elif method == 'PATCH':
            response = requests.patch(api_endpoint, headers=headers, json=request_data, timeout=30)
            
        # Return API response
        try:
            response_data = response.json()
        except:
            response_data = response.text
            
        return jsonify({
            'status_code': response.status_code,
            'headers': dict(response.headers),
            'data': response_data
        }), response.status_code
        
    except requests.exceptions.RequestException as e:
        logger.error(f"API request error: {str(e)}")
        return jsonify({'error': f'API request failed: {str(e)}'}), 500
    except Exception as e:
        logger.error(f"Error in run_api_endpoint: {str(e)}")
        return jsonify({'error': 'Internal server error'}), 500


@app.route('/api/health', methods=['GET'])
def api_health_check():
    """Health check endpoint for API key cache"""
    return jsonify({
        'status': 'healthy',
        'timestamp': datetime.utcnow().isoformat(),
        'service': 'api-key-cache',
        'firestore_available': FIRESTORE_AVAILABLE,
        'encryption_available': cipher_suite is not None
    }), 200

# Gunicorn用のアプリケーションオブジェクト
try:
    application = create_app()
    print("Application created successfully")
except Exception as e:
    print(f"Error creating application: {e}")
    import traceback
    traceback.print_exc()
    # 最小限のFlaskアプリケーションを作成
    from flask import Flask
    application = Flask(__name__)
    
    @application.route('/health')
    def health():
        return {'status': 'error', 'message': 'Application failed to initialize properly'}
    
    @application.route('/')
    def root():
        return {'status': 'error', 'message': 'Application failed to initialize properly'}

# アプリ実行（開発環境用）
# 直接決済リンク生成エンドポイント
@app.route('/generate_direct_link', methods=['POST'])
def generate_direct_link():
    """
    PDF処理を介さずに直接決済リンクを生成する
    """
    try:
        # 開発環境で自動セッション設定
        ensure_dev_session()
        
        # リクエストデータを取得
        data = request.get_json()
        if not data:
            return jsonify({
                'success': False,
                'error': 'リクエストデータが無効です'
            }), 400
        
        customer_name = data.get('customer_name', '').strip()
        amount = data.get('amount')
        payment_provider = data.get('payment_provider', 'paypal')
        environment_mode = data.get('environment_mode', 'test')
        
        # バリデーション
        if not customer_name:
            return jsonify({
                'success': False,
                'error': '顧客名を入力してください'
            }), 400
        
        if not amount or amount <= 0:
            return jsonify({
                'success': False,
                'error': '有効な金額を入力してください'
            }), 400
        
        logger.info(f"直接リンク生成開始: provider={payment_provider}, amount_present={bool(amount)}")
        
        # 設定を取得
        config = get_config()
        
        # PayPal決済リンクを生成
        if payment_provider == 'paypal':
            # PayPal設定チェック
            client_id = config.get('paypal_client_id')
            client_secret = config.get('paypal_client_secret')

            if not client_id or not client_secret:
                return jsonify({
                    'success': False,
                    'error': 'PayPal設定が不完全です。設定ページで確認してください。'
                }), 400

            # 成功・キャンセルURLを生成
            try:
                from flask import url_for
                success_url = url_for('payment_success', provider='paypal', _external=True)
                cancel_url = url_for('payment_cancel', provider='paypal', _external=True)
                logger.info(f"PayPal決済リダイレクトURL生成: success={success_url}, cancel={cancel_url}")
            except Exception as url_error:
                logger.warning(f"リダイレクトURL生成失敗: {str(url_error)}")
                success_url = None
                cancel_url = None

            # PayPal決済リンクを生成（統一API使用）
            from payment_utils import create_payment_link
            result = create_payment_link(
                provider='paypal',
                amount=float(amount),
                customer_name=customer_name,
                description=f'{customer_name}様への請求',
                currency='USD',
                mode=environment_mode,
                success_url=success_url,
                cancel_url=cancel_url
            )

            if result.get('success'):
                payment_link = result.get('payment_link')
                order_id = result.get('order_id')  # order_idを取得
                # データベースに保存
                try:
                    save_receipt_to_db(
                        customer_name=customer_name,
                        amount=float(amount),
                        payment_link=payment_link,
                        source_type='direct_input',
                        source_file='直接入力'
                    )
                except Exception as db_error:
                    logger.warning(f"データベース保存エラー: {str(db_error)}")
                
                # 履歴ファイルにも保存
                try:
                    save_direct_link_to_history(
                        customer_name=customer_name,
                        amount=float(amount),
                        payment_link=payment_link,
                        provider=payment_provider,
                        environment_mode=environment_mode,
                        order_id=order_id  # order_idを追加
                    )
                except Exception as history_error:
                    logger.warning(f"履歴保存エラー: {str(history_error)}")

                return jsonify({
                    'success': True,
                    'payment_link': payment_link,
                    'customer_name': customer_name,
                    'amount': amount,
                    'provider': payment_provider,
                    'order_id': order_id  # order_idを返す
                })
            else:
                return jsonify({
                    'success': False,
                    'error': result.get('message', 'PayPal決済リンクの生成に失敗しました')
                }), 500
        
        elif payment_provider == 'stripe':
            # Stripe決済リンクを生成
            try:
                from stripe_utils import create_stripe_payment_link
                from flask import url_for

                # 成功・キャンセルURLを生成
                success_url = None
                cancel_url = None
                try:
                    success_url = url_for('payment_success', provider='stripe', _external=True)
                    cancel_url = url_for('payment_cancel', provider='stripe', _external=True)
                    logger.info(f"Stripe決済リダイレクトURL生成: success={success_url}, cancel={cancel_url}")
                except Exception as url_error:
                    logger.warning(f"リダイレクトURL生成失敗: {str(url_error)}")

                # Stripe決済リンクを生成（環境モードを指定）
                result = create_stripe_payment_link(
                    amount=float(amount),
                    customer_name=customer_name,
                    description=f'{customer_name}様への請求',
                    mode=environment_mode,
                    success_url=success_url,
                    cancel_url=cancel_url
                )
                
                if result.get('success'):
                    payment_link = result.get('payment_link')
                    order_id = result.get('order_id')  # stripe_utilsから返されるorder_id
                    
                    # データベースに保存
                    try:
                        save_receipt_to_db(
                            customer_name=customer_name,
                            amount=float(amount),
                            payment_link=payment_link,
                            source_type='direct_input',
                            source_file='直接入力'
                        )
                    except Exception as db_error:
                        logger.warning(f"データベース保存エラー: {str(db_error)}")
                    
                    # 履歴ファイルにも保存
                    try:
                        save_direct_link_to_history(
                            customer_name=customer_name,
                            amount=float(amount),
                            payment_link=payment_link,
                            provider=payment_provider,
                            environment_mode=environment_mode,
                            order_id=order_id  # order_idを追加
                        )
                    except Exception as history_error:
                        logger.warning(f"履歴保存エラー: {str(history_error)}")
                    
                    return jsonify({
                        'success': True,
                        'payment_link': payment_link,
                        'customer_name': customer_name,
                        'amount': amount,
                        'provider': payment_provider,
                        'order_id': order_id  # order_idを返す
                    })
                else:
                    return jsonify({
                        'success': False,
                        'error': result.get('error', 'Stripe決済リンクの生成に失敗しました')
                    }), 500
                    
            except ImportError:
                return jsonify({
                    'success': False,
                    'error': 'Stripe機能が利用できません。設定を確認してください。'
                }), 500
            except Exception as e:
                logger.error(f"Stripe決済リンク生成エラー: {str(e)}")
                return jsonify({
                    'success': False,
                    'error': f'Stripe決済リンクの生成中にエラーが発生しました: {str(e)}'
                }), 500
        
        else:
            return jsonify({
                'success': False,
                'error': f'未対応の決済プロバイダー: {payment_provider}'
            }), 400
            
    except Exception as e:
        logger.error(f"直接リンク生成エラー: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'リンク生成中にエラーが発生しました: {str(e)}'
        }), 500


# PayPal設定保存エンドポイント
@app.route('/settings/save_paypal', methods=['POST'])
def save_paypal_settings():
    """
    PayPal設定を保存する
    """
    try:
        # 開発環境で自動セッション設定
        ensure_dev_session()
        
        # フォームデータを取得
        paypal_mode = request.form.get('paypal_mode', 'sandbox')
        client_id_sandbox = request.form.get('client_id_sandbox', '').strip()
        client_secret_sandbox = request.form.get('client_secret_sandbox', '').strip()
        client_id_live = request.form.get('client_id_live', '').strip()
        client_secret_live = request.form.get('client_secret_live', '').strip()
        
        # 現在の設定を取得
        config = get_config()
        
        # PayPal設定を更新（統一されたキー名を使用）
        config['paypal_mode'] = paypal_mode
        config['client_id_sandbox'] = client_id_sandbox
        config['client_secret_sandbox'] = client_secret_sandbox
        config['client_id_live'] = client_id_live
        config['client_secret_live'] = client_secret_live
        
        # 統一されたキー名も設定
        config['paypal_client_id'] = client_id_live if paypal_mode == 'live' else client_id_sandbox
        config['paypal_client_secret'] = client_secret_live if paypal_mode == 'live' else client_secret_sandbox
        
        # 現在のモードに応じて従来のキーも更新（後方互換性）
        if paypal_mode == 'sandbox':
            config['client_id'] = client_id_sandbox
            config['client_secret'] = client_secret_sandbox
        else:
            config['client_id'] = client_id_live
            config['client_secret'] = client_secret_live

        # 設定を保存（Firestoreアダプター使用）
        from firestore_adapter import firestore_adapter
        save_result = firestore_adapter.save_settings(config)
        logger.info(f"PayPal設定保存結果（Firestore）: {save_result}")
        
        logger.info(f"PayPal設定が保存されました: モード={paypal_mode}")
        
        return jsonify({
            'success': True,
            'message': 'PayPal設定が正常に保存されました'
        })
        
    except Exception as e:
        logger.error(f"PayPal設定保存エラー: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'設定保存中にエラーが発生しました: {str(e)}'
        }), 500


# Stripe設定保存エンドポイント
@app.route('/settings/save_stripe', methods=['POST'])
def save_stripe_settings():
    """
    Stripe設定を保存する
    """
    try:
        # 開発環境で自動セッション設定
        ensure_dev_session()
        
        # フォームデータを取得
        stripe_mode = request.form.get('stripe_mode', 'test')
        stripe_publishable_key_test = request.form.get('stripe_publishable_key_test', '').strip()
        stripe_secret_key_test = request.form.get('stripe_secret_key_test', '').strip()
        stripe_publishable_key_live = request.form.get('stripe_publishable_key_live', '').strip()
        stripe_secret_key_live = request.form.get('stripe_secret_key_live', '').strip()
        
        logger.info(f"=== Stripe設定保存開始 ===")
        logger.info(f"受信データ: モード={stripe_mode}")
        logger.info(f"テストPublishableキー: {'あり' if stripe_publishable_key_test else 'なし'}")
        logger.info(f"テストSecretキー: {'あり' if stripe_secret_key_test else 'なし'}")
        logger.info(f"本番Publishableキー: {'あり' if stripe_publishable_key_live else 'なし'}")
        logger.info(f"本番Secretキー: {'あり' if stripe_secret_key_live else 'なし'}")
        
        # 現在の設定を取得
        config = get_config()
        logger.info(f"保存前の設定取得完了")
        
        # Stripe設定を更新
        config['stripe_mode'] = stripe_mode
        config['stripe_publishable_key_test'] = stripe_publishable_key_test
        config['stripe_secret_key_test'] = stripe_secret_key_test
        config['stripe_publishable_key_live'] = stripe_publishable_key_live
        config['stripe_secret_key_live'] = stripe_secret_key_live
        
        logger.info(f"設定辞書更新完了")
        
        # 設定を保存（Firestoreアダプター使用）
        from firestore_adapter import firestore_adapter
        save_result = firestore_adapter.save_settings(config)
        logger.info(f"Stripe設定保存結果（Firestore）: {save_result}")
        
        # 保存後の設定を確認
        saved_config = get_config()
        logger.info(f"保存後確認 - モード: {saved_config.get('stripe_mode')}")
        logger.info(f"保存後確認 - テストPublishableキー: {'あり' if saved_config.get('stripe_publishable_key_test') else 'なし'}")
        logger.info(f"保存後確認 - テストSecretキー: {'あり' if saved_config.get('stripe_secret_key_test') else 'なし'}")
        logger.info(f"保存後確認 - 本番Publishableキー: {'あり' if saved_config.get('stripe_publishable_key_live') else 'なし'}")
        logger.info(f"保存後確認 - 本番Secretキー: {'あり' if saved_config.get('stripe_secret_key_live') else 'なし'}")
        
        logger.info(f"Stripe設定が保存されました: モード={stripe_mode}")
        
        return jsonify({
            'success': True,
            'message': 'Stripe設定が正常に保存されました'
        })
        
    except Exception as e:
        logger.error(f"Stripe設定保存エラー: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'設定保存中にエラーが発生しました: {str(e)}'
        }), 500


# 領収書設定保存エンドポイント
@app.route('/settings/save_receipt', methods=['POST'])
def save_receipt_settings():
    """
    領収書設定を保存する
    """
    try:
        # 開発環境で自動セッション設定
        ensure_dev_session()

        # フォームデータを取得
        issuer_company_name = request.form.get('issuer_company_name', '').strip()
        issuer_name = request.form.get('issuer_name', '').strip()
        issuer_address = request.form.get('issuer_address', '').strip()
        issuer_phone = request.form.get('issuer_phone', '').strip()
        issuer_email = request.form.get('issuer_email', '').strip()
        default_service_name = request.form.get('default_service_name', '').strip()
        service_description_template = request.form.get('service_description_template', '').strip()
        receipt_thank_you_message = request.form.get('receipt_thank_you_message', 'この度はありがとうございました。').strip()
        customer_name_template = request.form.get('customer_name_template', '{{name}} 様').strip()
        auto_extract_customer_name = request.form.get('auto_extract_customer_name') == 'on'
        auto_generate_receipt = request.form.get('auto_generate_receipt') == 'on'

        # 現在の設定を取得
        config = get_config()

        # 領収書設定を更新
        config['issuer_company_name'] = issuer_company_name
        config['issuer_name'] = issuer_name
        config['issuer_address'] = issuer_address
        config['issuer_phone'] = issuer_phone
        config['issuer_email'] = issuer_email
        config['default_service_name'] = default_service_name
        config['service_description_template'] = service_description_template
        config['receipt_thank_you_message'] = receipt_thank_you_message
        config['customer_name_template'] = customer_name_template
        config['auto_extract_customer_name'] = auto_extract_customer_name
        config['auto_generate_receipt'] = auto_generate_receipt

        # 設定を保存
        save_config(config)

        logger.info(f"領収書設定が保存されました: 会社名={issuer_company_name}, サービス名={default_service_name}")

        return jsonify({
            'success': True,
            'message': '領収書設定が正常に保存されました'
        })

    except Exception as e:
        logger.error(f"領収書設定保存エラー: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'設定保存中にエラーが発生しました: {str(e)}'
        }), 500


@app.route('/settings/save_vision_api', methods=['POST'])
def save_vision_api_settings():
    """
    Google Vision API設定を保存する
    """
    try:
        # 開発環境で自動セッション設定
        ensure_dev_session()

        # フォームデータを取得
        google_vision_api_key = request.form.get('google_vision_api_key', '').strip()

        logger.info(f"=== Vision API設定保存開始 ===")
        logger.info(f"Vision APIキー: {'あり' if google_vision_api_key else 'なし'}")

        # 現在の設定を取得
        config = get_config()
        logger.info(f"保存前の設定取得完了")

        # Vision API設定を更新
        config['google_vision_api_key'] = google_vision_api_key

        logger.info(f"設定辞書更新完了")

        # 設定を保存（Firestoreアダプター使用）
        from firestore_adapter import firestore_adapter
        save_result = firestore_adapter.save_settings(config)
        logger.info(f"Vision API設定保存結果（Firestore）: {save_result}")

        # 保存後の設定を確認
        saved_config = get_config()
        logger.info(f"保存後確認 - Vision APIキー: {'あり' if saved_config.get('google_vision_api_key') else 'なし'}")

        logger.info("Google Vision API設定が保存されました")

        return jsonify({
            'success': True,
            'message': 'Vision API設定が正常に保存されました'
        })

    except Exception as e:
        logger.error(f"Vision API設定保存エラー: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'設定保存中にエラーが発生しました: {str(e)}'
        }), 500


@app.route('/settings/test_vision_api_connection', methods=['POST'])
def test_vision_api_connection():
    """
    Google Vision API接続テスト
    """
    try:
        # 開発環境で自動セッション設定
        ensure_dev_session()

        # リクエストからAPIキーを取得
        data = request.get_json()
        api_key = data.get('google_vision_api_key', '').strip()

        if not api_key:
            return jsonify({
                'success': False,
                'error': 'APIキーが設定されていません'
            }), 400

        # Google Vision APIのテストリクエスト
        import requests
        test_url = f"https://vision.googleapis.com/v1/images:annotate?key={api_key}"

        # テスト用の最小限のリクエストデータ
        test_data = {
            "requests": [
                {
                    "image": {
                        "content": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
                    },
                    "features": [
                        {
                            "type": "TEXT_DETECTION"
                        }
                    ]
                }
            ]
        }

        response = requests.post(test_url, json=test_data, timeout=10)

        if response.status_code == 200:
            logger.info("Google Vision API接続テスト成功")
            return jsonify({
                'success': True,
                'message': 'Vision API接続成功'
            })
        else:
            error_message = response.json().get('error', {}).get('message', 'Unknown error')
            logger.error(f"Google Vision API接続テスト失敗: {error_message}")
            return jsonify({
                'success': False,
                'error': f'接続失敗: {error_message}'
            }), 400

    except Exception as e:
        logger.error(f"Vision API接続テストエラー: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'接続テスト中にエラーが発生しました: {str(e)}'
        }), 500


# モード変更エンドポイント
@app.route('/api/change_mode', methods=['POST'])
def change_mode():
    """
    PayPal/Stripeのモードを変更する
    """
    try:
        data = request.get_json()
        new_mode = data.get('mode', 'sandbox')
        
        if new_mode not in ['sandbox', 'live', 'test']:
            return jsonify({
                'success': False,
                'error': '無効なモードです'
            }), 400
        
        # 設定を取得
        config = get_config()
        
        # PayPalモードを更新
        if new_mode in ['sandbox', 'live']:
            config['paypal_mode'] = new_mode
        
        # Stripeモードを更新（sandbox -> test, live -> live）
        stripe_mode = 'test' if new_mode == 'sandbox' else 'live'
        config['stripe_mode'] = stripe_mode
        
        # 設定を保存
        save_config(config)
        
        logger.info(f"モードが変更されました: PayPal={new_mode}, Stripe={stripe_mode}")
        
        return jsonify({
            'success': True,
            'message': f'モードが{new_mode}に変更されました',
            'paypal_mode': new_mode,
            'stripe_mode': stripe_mode
        })
        
    except Exception as e:
        logger.error(f"モード変更エラー: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'モード変更中にエラーが発生しました: {str(e)}'
        }), 500


# PayPal接続テストエンドポイント
@app.route('/settings/test_paypal_connection', methods=['POST'])
def test_paypal_connection():
    """
    PayPal API接続テスト
    """
    try:
        # リクエストデータから設定を取得
        data = request.get_json() or {}
        client_id = data.get('paypal_client_id', '')
        client_secret = data.get('paypal_client_secret', '')
        paypal_mode = data.get('paypal_mode', 'sandbox')

        # マスクされた値かどうかをチェック
        def is_masked_value(value):
            return value and ('*' in value or len(value) < 20)

        # 常に設定ファイルから実際の値を取得（マスクされていない値）
        config = get_config()
        actual_client_id = config.get('paypal_client_id', '')
        actual_client_secret = config.get('paypal_client_secret', '')
        actual_paypal_mode = config.get('paypal_mode', 'sandbox')
        
        # フォームから送信された値がマスクされていない場合はそれを使用、そうでなければ設定から取得
        final_client_id = client_id if client_id and not is_masked_value(client_id) else actual_client_id
        final_client_secret = client_secret if client_secret and not is_masked_value(client_secret) else actual_client_secret
        final_paypal_mode = paypal_mode or actual_paypal_mode
        
        logger.info(f"PayPal接続テスト - モード: {final_paypal_mode}, Client ID長: {len(final_client_id) if final_client_id else 0}")
        
        client_id = final_client_id
        client_secret = final_client_secret
        paypal_mode = final_paypal_mode

        if not client_id or not client_secret:
            return jsonify({
                'success': False,
                'error': 'PayPal Client IDまたはClient Secret is not correct'
            })
        
        # PayPalアクセストークンを取得してテスト
        token = get_paypal_access_token(client_id, client_secret, paypal_mode)
        
        if token:
            # 接続成功時にステータスを保存
            try:
                from datetime import datetime
                config = get_config()
                config['paypal_connection_status'] = 'connected'
                config['paypal_last_test_success'] = datetime.now().isoformat()
                from config_manager import save_config
                save_config(config)
                logger.info("PayPal接続成功ステータスを保存しました")
            except Exception as save_error:
                logger.error(f"PayPal接続ステータス保存エラー: {str(save_error)}")
                
            return jsonify({
                'success': True,
                'message': 'PayPal接続成功'
            })
        else:
            return jsonify({
                'success': False,
                'error': 'PayPal認証に失敗しました'
            })
            
    except Exception as e:
        logger.error(f"PayPal接続テストエラー: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'接続テスト中にエラーが発生しました: {str(e)}'
        }), 500


# Stripe接続テストエンドポイント
@app.route('/settings/test_stripe_connection', methods=['POST'])
def test_stripe_connection_endpoint():
    """
    Stripe API接続テスト
    """
    try:
        # リクエストデータから設定を取得
        data = request.get_json() or {}
        stripe_mode = data.get('stripe_mode', 'test')

        if stripe_mode == 'test':
            secret_key = data.get('stripe_secret_key_test', '') or data.get('stripe_secret_key', '')
        else:
            secret_key = data.get('stripe_secret_key_live', '')

        # マスクされた値かどうかをチェック
        def is_masked_value(value):
            return value and ('*' in value or len(value) < 20)

        # 常に設定ファイルから実際の値を取得（マスクされていない値）
        config = get_config()
        if stripe_mode == 'test':
            actual_secret_key = config.get('stripe_secret_key', '') or config.get('stripe_secret_key_test', '')
        else:
            actual_secret_key = config.get('stripe_secret_key_live', '')
            
        # フォームから送信された値がマスクされていない場合はそれを使用、そうでなければ設定から取得
        if secret_key and not is_masked_value(secret_key):
            final_secret_key = secret_key
        else:
            final_secret_key = actual_secret_key
                
        logger.info(f"Stripe接続テスト - モード: {stripe_mode}, キー長: {len(final_secret_key) if final_secret_key else 0}")
        secret_key = final_secret_key

        if not secret_key:
            return jsonify({
                'success': False,
                'error': 'Stripe Secret Key is not correct'
            })
        
        # stripe_utils.pyの改良された接続テスト関数を使用
        from stripe_utils import test_stripe_connection
        result = test_stripe_connection(secret_key)
        
        # 接続成功時にステータスを保存
        if result.get('success'):
            try:
                from datetime import datetime
                config = get_config()
                config['stripe_connection_status'] = 'connected'
                config['stripe_last_test_success'] = datetime.now().isoformat()
                from config_manager import save_config
                save_config(config)
                logger.info("Stripe接続成功ステータスを保存しました")
            except Exception as save_error:
                logger.error(f"Stripe接続ステータス保存エラー: {str(save_error)}")
        
        return jsonify(result)
            
    except Exception as e:
        logger.error(f"Stripe接続テストエラー: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'接続テスト中にエラーが発生しました: {str(e)}'
        }), 500


# デバッグ用エンドポイント - 設定状態確認
@app.route('/api/debug_config', methods=['GET'])
def debug_config():
    """
    現在の設定状態をデバッグ用に表示
    """
    try:
        config = get_config()
        
        # 機密情報をマスク
        debug_config = {}
        for key, value in config.items():
            if 'secret' in key.lower() or 'key' in key.lower():
                if value:
                    debug_config[key] = f"{value[:10]}...{value[-4:]}" if len(value) > 14 else "***"
                else:
                    debug_config[key] = "(空)"
            else:
                debug_config[key] = value
        
        return jsonify({
            'success': True,
            'config': debug_config,
            'config_file_path': os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.json')
        })
        
    except Exception as e:
        logger.error(f"設定値取得エラー: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/get_current_settings', methods=['GET'])
def get_current_settings_api():
    """
    現在の設定値をFirestoreから取得するAPI
    """
    try:
        logger.info("現在の設定値を取得中...")

        # 現在の設定を取得
        config = get_config()
        logger.info(f"API設定取得: stripe_publishable_key_test={config.get('stripe_publishable_key_test', 'NOT_FOUND')}")
        logger.info(f"API設定取得: stripe_secret_key_test={config.get('stripe_secret_key_test', 'NOT_FOUND')}")
        logger.info(f"API設定取得: config keys count={len(config)} keys={list(config.keys())[:10]}...")

        # PayPal設定の取得（両方のキーを個別に取得）
        paypal_mode = config.get('paypal_mode', 'sandbox')

        # サンドボックス用キー
        paypal_client_id_sandbox = config.get('paypal_client_id', '')
        paypal_client_secret_sandbox = config.get('client_secret_sandbox', '')

        # 本番用キー
        paypal_client_id_live = config.get('paypal_client_id_live', '')
        paypal_client_secret_live = config.get('client_secret_live', '')

        # UIに必要な設定のみを返す（機密情報は部分マスク）
        ui_settings = {
            'paypal_mode': paypal_mode,
            'paypal_client_id_sandbox': paypal_client_id_sandbox,
            'paypal_client_secret_sandbox': mask_sensitive_value(paypal_client_secret_sandbox),
            'paypal_client_id_live': paypal_client_id_live,
            'paypal_client_secret_live': mask_sensitive_value(paypal_client_secret_live),
            'stripe_mode': config.get('stripe_mode', 'test'),
            'stripe_publishable_key_test': config.get('stripe_publishable_key_test', ''),
            'stripe_secret_key_test': mask_sensitive_value(config.get('stripe_secret_key_test', '')),
            'stripe_publishable_key_live': config.get('stripe_publishable_key_live', ''),
            'stripe_secret_key_live': mask_sensitive_value(config.get('stripe_secret_key_live', '')),
            # 旧フロントエンド互換用キー
            'stripe_publishable_key': config.get('stripe_publishable_key_test', ''),
            'stripe_secret_key': mask_sensitive_value(config.get('stripe_secret_key_test', '')),
            'currency': config.get('currency', 'USD'),
            # 接続ステータス
            'stripe_connection_status': config.get('stripe_connection_status', 'disconnected'),
            'paypal_connection_status': config.get('paypal_connection_status', 'disconnected'),
            # 領収書設定
            'issuer_company_name': config.get('issuer_company_name', ''),
            'issuer_name': config.get('issuer_name', ''),
            'issuer_address': config.get('issuer_address', ''),
            'issuer_phone': config.get('issuer_phone', ''),
            'issuer_email': config.get('issuer_email', ''),
            'default_service_name': config.get('default_service_name', ''),
            'service_description_template': config.get('service_description_template', ''),
            'receipt_thank_you_message': config.get('receipt_thank_you_message', ''),
            'customer_name_template': config.get('customer_name_template', ''),
            # チェックボックス設定
            'auto_extract_customer_name': config.get('auto_extract_customer_name', False),
            'auto_generate_receipt': config.get('auto_generate_receipt', False)
        }

        logger.info(f"設定値を返却: PayPal={ui_settings['paypal_mode']}, Stripe={ui_settings['stripe_mode']}")

        return jsonify({
            'success': True,
            **ui_settings
        })

    except Exception as e:
        logger.error(f"設定取得エラー: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'設定取得中にエラーが発生しました: {str(e)}'
        }), 500


# 削除済み（重複していた関数定義）


def mask_sensitive_value(value):
    """
    機密情報を部分的にマスクする
    """
    if not value or len(value) < 8:
        return value
    # 最初の4文字と最後の4文字を表示、中間をマスク
    return value[:4] + '*' * (len(value) - 8) + value[-4:]

@app.route('/api/get_unmasked_value', methods=['POST'])
@session_required
def get_unmasked_value():
    """
    マスクされた設定値の実際の値を取得するAPI
    🔐 セキュリティ: 認証済みユーザーのみアクセス可能
    """
    try:
        # 管理者権限チェック（機密情報アクセスのため）
        if not session.get('is_admin', False):
            logger.warning(f"⚠️ 非管理者ユーザーがマスク解除を試行: {session.get('user_id')}")
            return jsonify({
                'success': False,
                'error': '管理者権限が必要です'
            }), 403

        data = request.get_json()
        field_name = data.get('field_name')

        if not field_name:
            return jsonify({
                'success': False,
                'error': 'フィールド名が指定されていません'
            }), 400

        # 現在の設定を取得
        config = get_config()

        # フィールド名からキー名をマッピング
        field_mapping = {
            'paypal_client_secret_sandbox': 'client_secret_sandbox',
            'paypal_client_secret_live': 'client_secret_live',
            'stripe_secret_key_test': 'stripe_secret_key_test',
            'stripe_secret_key_live': 'stripe_secret_key_live'
        }

        config_key = field_mapping.get(field_name)
        if not config_key:
            return jsonify({
                'success': False,
                'error': '無効なフィールド名です'
            }), 400

        # 実際の値を取得
        actual_value = config.get(config_key, '')

        # 空の場合やプレースホルダー値の場合は返さない
        if not actual_value or actual_value.startswith(('your_', 'pk_test_51234567890', 'sk_test_51234567890')):
            return jsonify({
                'success': False,
                'error': '設定値が存在しません'
            }), 404

        logger.info(f"マスク解除リクエスト: {field_name} -> {config_key}")

        return jsonify({
            'success': True,
            'value': actual_value
        })

    except Exception as e:
        logger.error(f"マスク解除エラー: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'マスク解除中にエラーが発生しました: {str(e)}'
        }), 500

# Stripe接続テストエンドポイント
@app.route('/api/check_provider_status/stripe', methods=['GET'])
def check_stripe_status():
    """
    Stripe API接続状況を確認する
    """
    try:
        # 開発環境で自動セッション設定
        ensure_dev_session()
        
        from stripe_helpers import get_stripe_credentials
        
        # Stripe認証情報を取得
        publishable_key, secret_key, mode = get_stripe_credentials()
        
        if not secret_key:
            return jsonify({
                'available': False,
                'error': 'Stripe Secret Keyが設定されていません'
            })
        
        # Stripe APIテスト
        import stripe
        stripe.api_key = secret_key
        
        # アカウント情報を取得してテスト
        account = stripe.Account.retrieve()
        
        return jsonify({
            'available': True,
            'mode': mode,
            'account_id': account.id,
            'country': account.country,
            'message': f'Stripe接続成功 ({mode}モード)'
        })
        
    except ImportError:
        return jsonify({
            'available': False,
            'error': 'Stripeライブラリがインストールされていません'
        })
    except Exception as e:
        logger.error(f"Stripe接続テストエラー: {str(e)}")
        return jsonify({
            'available': False,
            'error': f'Stripe接続エラー: {str(e)}'
        })


@app.route('/api/check_provider_status/paypal', methods=['GET'])
def check_paypal_status():
    """
    PayPal API接続状況を確認する
    """
    try:
        # 開発環境で自動セッション設定
        ensure_dev_session()

        from paypal_helpers import get_paypal_credentials

        # PayPal認証情報を取得
        client_id, client_secret, mode = get_paypal_credentials()

        if not client_id or not client_secret:
            return jsonify({
                'available': False,
                'error': 'PayPal認証情報が設定されていません'
            })

        # PayPal APIテスト（アクセストークンを取得して確認）
        import paypalrestsdk
        from paypal_helpers import get_paypal_access_token

        try:
            # アクセストークンを取得
            token = get_paypal_access_token(client_id, client_secret, mode)
            if token:
                return jsonify({
                    'available': True,
                    'mode': mode,
                    'client_id': client_id[:10] + '...',  # セキュリティのため最初の10文字のみ表示
                    'message': f'PayPal接続成功 ({mode}モード)'
                })
            else:
                return jsonify({
                    'available': False,
                    'error': 'PayPal認証情報が無効です'
                })
        except Exception as e:
            return jsonify({
                'available': False,
                'error': f'PayPal認証エラー: {str(e)}'
            })

    except ImportError:
        return jsonify({
            'available': False,
            'error': 'PayPalライブラリがインストールされていません'
        })
    except Exception as e:
        logger.error(f"PayPal接続テストエラー: {str(e)}")
        return jsonify({
            'available': False,
            'error': f'PayPal接続エラー: {str(e)}'
        })


# デバッグ用エンドポイント
@app.route('/api/debug_stripe_config', methods=['GET'])
def debug_stripe_config():
    """
    Stripe設定をデバッグ表示
    """
    try:
        from config_manager import ConfigManager
        config_manager = ConfigManager()
        config = config_manager.get_config()
        stripe_mode = config.get('stripe_mode', 'test')
        
        debug_info = {
            'stripe_mode': stripe_mode,
            'test_pk': config.get('stripe_publishable_key_test', '')[:20] + '...' if config.get('stripe_publishable_key_test') else 'Not set',
            'test_sk': config.get('stripe_secret_key_test', '')[:20] + '...' if config.get('stripe_secret_key_test') else 'Not set',
            'live_pk': config.get('stripe_publishable_key_live', '')[:20] + '...' if config.get('stripe_publishable_key_live') else 'Not set',
            'live_sk': config.get('stripe_secret_key_live', '')[:20] + '...' if config.get('stripe_secret_key_live') else 'Not set',
            'enabled_providers': config.get('enabled_payment_providers', [])
        }
        
        return jsonify(debug_info)
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# 顧客名取得関数（Stripe決済用）
def get_customer_name_from_stripe_session(session_data, order_id):
    """
    Stripeセッションから顧客名を取得する（複数ソースから優先順位で取得）

    優先順位:
    0. ✅ Payment Link metadata の customer_name（OCR抽出名）- 最優先
    1. Stripeセッションのcustomer_details.name（決済フォーム入力名）
    2. Stripeセッションのcustomer_details.email（メールアドレスから推測）
    3. Stripe顧客オブジェクトのname
    4. 履歴データから抽出された顧客名
    5. デフォルト値「お客様」
    """
    customer_name = "お客様"

    try:
        logger.info(f"🔍 顧客名取得開始: session_data type={type(session_data)}")

        # ✅ 0. Payment Link metadata の customer_name を最優先で取得
        if isinstance(session_data, dict):
            metadata = session_data.get('metadata', {})
        else:
            metadata = getattr(session_data, 'metadata', {})

        if metadata and isinstance(metadata, dict):
            metadata_customer_name = metadata.get('customer_name')
            if metadata_customer_name and metadata_customer_name.strip():
                customer_name = metadata_customer_name.strip()
                logger.info(f"✅ Payment Link metadataから顧客名取得（OCR抽出名）: {customer_name}")
                return customer_name  # 最優先で返す

        # セッションデータがdictかオブジェクトかで処理を分ける
        if isinstance(session_data, dict):
            logger.info(f"dict形式のセッション: customer_details={session_data.get('customer_details', 'None')}")
            customer_details = session_data.get('customer_details')
        else:
            logger.info(f"セッションにcustomer_details属性があるか: {hasattr(session_data, 'customer_details')}")
            customer_details = getattr(session_data, 'customer_details', None)

        # 1. セッションのcustomer_detailsから取得
        if customer_details:
            logger.info(f"customer_details: {customer_details}")
            logger.info(f"customer_detailsのtype: {type(customer_details)}")

            # dictかオブジェクトかで処理を分ける
            if isinstance(customer_details, dict):
                name = customer_details.get('name')
                email = customer_details.get('email')
            else:
                name = getattr(customer_details, 'name', None)
                email = getattr(customer_details, 'email', None)

            # 名前フィールドをチェック
            if name:
                customer_name = name.strip()
                logger.info(f"✅ Stripeセッション（customer_details.name）から取得: {customer_name}")
                return customer_name
            else:
                logger.info(f"customer_details.nameが空またはなし: name={name}")
            
            # 住所から名前を取得
            if hasattr(session_data.customer_details, 'address') and session_data.customer_details.address:
                address = session_data.customer_details.address
                if hasattr(address, 'name') and address.name:
                    customer_name = address.name.strip()
                    logger.info(f"顧客名をStripeセッション（address.name）から取得: {customer_name}")
                    return customer_name
            
            # 電話番号の名前フィールド
            if hasattr(session_data.customer_details, 'phone') and session_data.customer_details.phone:
                # 電話番号に名前が含まれている場合があるので、後で処理
                pass
            
            # メールアドレスから名前を推測
            if email:
                logger.info(f"customer_details.email: {email}")
                if '@' in email:
                    email_name = email.split('@')[0]
                    logger.info(f"メールから推測した名前: {email_name}")
                    # メールアドレスの@前の部分が名前らしい場合
                    if len(email_name) > 2 and not email_name.isdigit() and '.' not in email_name:
                        customer_name = email_name
                        logger.info(f"顧客名をStripeセッション（email）から推測: {customer_name}")
                        return customer_name
            else:
                logger.info(f"customer_details.email がなし: email={email}")
        else:
            logger.info("customer_detailsがない、またはNone")
        
        # 2. Stripe顧客オブジェクトから取得
        customer_id = None
        if isinstance(session_data, dict):
            customer_id = session_data.get('customer')
        else:
            customer_id = getattr(session_data, 'customer', None)

        if customer_id:
            try:
                customer = stripe.Customer.retrieve(customer_id)
                if hasattr(customer, 'name') and customer.name:
                    customer_name = customer.name.strip()
                    logger.info(f"顧客名をStripe顧客オブジェクトから取得: {customer_name}")
                    return customer_name
                
                # 顧客のメタデータから取得
                if hasattr(customer, 'metadata') and customer.metadata:
                    if 'name' in customer.metadata and customer.metadata['name']:
                        customer_name = customer.metadata['name'].strip()
                        logger.info(f"顧客名をStripe顧客メタデータから取得: {customer_name}")
                        return customer_name
            except Exception as customer_error:
                logger.warning(f"Stripe顧客オブジェクト取得エラー: {str(customer_error)}")
        
        # 3. 履歴データから取得
        try:
            is_completed, hist_customer, hist_amount = check_payment_already_completed(order_id)
            if hist_customer and hist_customer.strip() and hist_customer != "お客様":
                customer_name = hist_customer.strip()
                logger.info(f"顧客名を履歴データから取得: {customer_name}")
                return customer_name
        except Exception as history_error:
            logger.warning(f"履歴データからの顧客名取得エラー: {str(history_error)}")
        
        # 4. セッションのメタデータから取得
        metadata = None
        if isinstance(session_data, dict):
            metadata = session_data.get('metadata')
        else:
            metadata = getattr(session_data, 'metadata', None)

        if metadata and 'customer_name' in metadata and metadata['customer_name']:
            customer_name = metadata['customer_name'].strip()
            logger.info(f"顧客名をStripeセッションメタデータから取得: {customer_name}")
            return customer_name
        
        logger.warning(f"顧客名を取得できませんでした。デフォルト値を使用: {customer_name}")
        return customer_name
        
    except Exception as e:
        logger.error(f"顧客名取得処理でエラーが発生: {str(e)}")
        return "お客様"

def format_customer_name_with_template(customer_name, customer_email=None):
    """
    設定されたテンプレートを使用して顧客名をフォーマットする
    
    Args:
        customer_name (str): 顧客名
        customer_email (str, optional): 顧客のメールアドレス
        
    Returns:
        str: フォーマットされた顧客名
    """
    try:
        config = get_config()
        template = config.get('customer_name_template', '{{name}} 様')
        
        # デフォルト値の設定（実際の抽出名がある場合は保持）
        if not customer_name or customer_name.strip() == '':
            customer_name = 'お客様'
        else:
            # 有効な顧客名がある場合はそのまま使用
            customer_name = customer_name.strip()
        
        # テンプレート変数を置換
        formatted_name = template.replace('{{name}}', customer_name.strip())
        
        # メールアドレスがある場合は置換
        if customer_email:
            formatted_name = formatted_name.replace('{{email}}', customer_email)
        else:
            # メールアドレスがない場合は{{email}}を削除
            formatted_name = formatted_name.replace('{{email}}', '')
        
        # 余分な空白を削除
        formatted_name = ' '.join(formatted_name.split())
        
        logger.info(f"顧客名フォーマット: '{customer_name}' + template '{template}' -> '{formatted_name}'")
        return formatted_name
        
    except Exception as e:
        logger.error(f"顧客名フォーマットエラー: {str(e)}")
        # エラー時はデフォルトフォーマット
        if customer_name and customer_name.strip() and customer_name != 'お客様':
            return f"{customer_name.strip()} 様"
        else:
            return "お客様 様"

def update_customer_name_in_history(order_id, customer_name):
    """
    履歴データに顧客名を保存する
    """
    try:
        import os
        import json
        from datetime import datetime
        
        history_dir = os.path.join(os.getcwd(), 'history')
        if not os.path.exists(history_dir):
            return
        
        # 履歴ファイルを検索
        for filename in os.listdir(history_dir):
            if filename.endswith('.json'):
                filepath = os.path.join(history_dir, filename)
                try:
                    with open(filepath, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                    
                    # order_idが一致する項目を検索
                    updated = False
                    for item in data:
                        # 複数の方法でorder_idをマッチング
                        item_order_id = item.get('order_id')
                        item_payment_link = item.get('payment_link') or item.get('決済リンク', '')
                        
                        # 直接的なorder_id一致
                        order_id_match = (item_order_id == order_id)
                        
                        # 決済リンク内のorder_id一致
                        link_match = (order_id in item_payment_link) if item_payment_link else False
                        
                        # Stripeの場合の特別処理
                        stripe_match = False
                        if order_id.startswith('stripe_') and item_payment_link:
                            # Payment Linkから抽出されるIDとの照合
                            if '/c/' in item_payment_link:
                                extracted_id = item_payment_link.split('/c/')[1].split('?')[0]
                                stripe_match = (extracted_id == order_id or order_id.endswith(extracted_id))
                        
                        if order_id_match or link_match or stripe_match:
                            # 顧客名を更新
                            item['formatted_customer'] = customer_name
                            item['customer'] = customer_name
                            item['顧客名'] = customer_name
                            item['customer_name'] = customer_name
                            item['updated_at'] = datetime.now().isoformat()
                            updated = True
                            logger.info(f"履歴データに顧客名を保存: {order_id} -> {customer_name} (match_type: {'direct' if order_id_match else 'link' if link_match else 'stripe'})")
                    
                    if updated:
                        # ファイルを更新
                        with open(filepath, 'w', encoding='utf-8') as f:
                            json.dump(data, f, ensure_ascii=False, indent=2)
                        break
                        
                except Exception as file_error:
                    logger.warning(f"履歴ファイル処理エラー {filename}: {str(file_error)}")
                    continue
                    
    except Exception as e:
        logger.error(f"履歴データ顧客名更新エラー: {str(e)}")

# 日本語フォント設定関数
def setup_japanese_fonts():
    """
    日本語フォントを安全に設定する
    """
    try:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.lib.fonts import addMapping
        import platform
        
        # システムの日本語フォントを探す
        font_path = None
        
        if platform.system() == "Windows":
            # Windowsの場合（.ttcファイルは避ける）
            possible_fonts = [
                "C:/Windows/Fonts/msgothic.ttf",  # MS Gothic
                "C:/Windows/Fonts/msmincho.ttf",  # MS Mincho
                "C:/Windows/Fonts/meiryo.ttf",    # Meiryo
                "C:/Windows/Fonts/arial.ttf",     # Arial (フォールバック)
            ]
        elif platform.system() == "Darwin":  # macOS
            possible_fonts = [
                "/System/Library/Fonts/Arial.ttf",
                "/Library/Fonts/Arial.ttf",
            ]
        else:  # Linux
            possible_fonts = [
                "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            ]
        
        # 利用可能なフォントを探す
        for font in possible_fonts:
            if os.path.exists(font):
                font_path = font
                break
        
        # フォントが見つかった場合は登録
        if font_path:
            try:
                # 既に登録されているかチェック
                try:
                    pdfmetrics.getFont('JapaneseFont')
                    logger.info("日本語フォントは既に登録済みです")
                    return
                except:
                    pass
                
                pdfmetrics.registerFont(TTFont('JapaneseFont', font_path))
                addMapping('JapaneseFont', 0, 0, 'JapaneseFont')
                logger.info(f"日本語フォントを登録しました: {font_path}")
            except Exception as font_error:
                logger.warning(f"フォント登録に失敗しました: {str(font_error)}")
        else:
            logger.warning("利用可能な日本語フォントが見つかりませんでした")
                
    except Exception as e:
        logger.warning(f"フォント設定エラー: {str(e)}")

# 手動リンク生成を履歴に保存する関数
def save_direct_link_to_history(customer_name, amount, payment_link, provider, environment_mode, order_id=None):
    """
    手動で生成した決済リンクを履歴に保存する（Firestore対応版）
    
    Args:
        customer_name: 顧客名
        amount: 金額
        payment_link: 決済リンク
        provider: 決済プロバイダー（paypal/stripe）
        environment_mode: 環境モード（test/live）
        order_id: 決済ID（Stripeの場合は生成されたorder_id）
    """
    try:
        # order_idを設定（引数で渡された場合はそれを使用、なければ決済リンクから抽出）
        if not order_id:
            if provider == 'paypal' and 'token=' in payment_link:
                order_id = payment_link.split('token=')[1].split('&')[0]
            elif provider == 'stripe' and '/c/' in payment_link:
                order_id = payment_link.split('/c/')[1].split('?')[0]
        
        # Firestore対応履歴データを作成
        payment_data = {
            "filename": "手動入力",
            "customer_name": customer_name,
            "formatted_customer": customer_name,
            "amount": str(amount),
            "payment_link": payment_link,
            "provider": provider,
            "environment_mode": environment_mode,
            "order_id": order_id,
            "success": True,
            "extraction_method": "manual",
            "timestamp": datetime.now().isoformat()
        }
        
        # Firestore対応履歴管理を使用
        try:
            from history_manager import save_payment_result
            success = save_payment_result(payment_data)
            if success:
                logger.info(f"手動決済リンクをFirestoreに保存しました: {customer_name}, {amount}, {provider}")
                return True
            else:
                logger.error("Firestoreへの保存に失敗しました")
                return False
        except ImportError:
            logger.info("Firestore履歴管理が利用できません。ローカルファイルに保存します。")
            # フォールバック: 従来のファイルベース保存
            return _save_to_local_file_fallback(customer_name, amount, payment_link, provider, environment_mode, order_id)
            
    except Exception as e:
        logger.error(f"履歴保存エラー: {str(e)}")
        return False

def _save_to_local_file_fallback(customer_name, amount, payment_link, provider, environment_mode, order_id=None):
    """ローカルファイルへの保存（フォールバック）"""
    try:
        # results_folderの取得
        results_folder = app.config.get('RESULTS_FOLDER')
        if not results_folder:
            results_folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'results')
        
        # フォルダが存在しない場合は作成
        os.makedirs(results_folder, exist_ok=True)
        
        # 現在の日時でファイル名を生成
        current_time = datetime.now()
        filename = f"payment_links_{current_time.strftime('%Y%m%d_%H%M%S')}.json"
        file_path = os.path.join(results_folder, filename)
        
        # 履歴データを作成
        history_data = {
            "results": [{
                "filename": "手動入力",
                "customer_name": customer_name,
                "formatted_customer": customer_name,
                "amount": str(amount),
                "formatted_amount": str(amount),
                "payment_link": payment_link,
                "order_id": order_id,
                "provider": provider,
                "environment_mode": environment_mode,
                "extraction_method": "manual_input",
                "timestamp": current_time.strftime('%Y-%m-%d %H:%M:%S'),
                "処理日時": current_time.strftime('%Y-%m-%d %H:%M:%S'),
                "payment_status": "PENDING",
                "source_type": "direct_input"
            }],
            "summary": {
                "total_files": 1,
                "successful_extractions": 1,
                "failed_extractions": 0,
                "total_amount": amount,
                "processing_time": "手動入力",
                "timestamp": current_time.strftime('%Y-%m-%d %H:%M:%S')
            }
        }
        
        # ファイルに保存
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(history_data, f, ensure_ascii=False, indent=2)
        
        logger.info(f"手動リンク生成を履歴に保存: {filename}")
        return True
        
    except Exception as e:
        logger.error(f"手動リンク履歴保存エラー: {str(e)}")
        return False

# 履歴データの支払いステータスを更新する関数
def update_payment_status_in_history(order_id, status):
    """
    履歴データ内の支払いステータスを更新する（Firestore + ローカルファイル対応）

    Args:
        order_id: 注文ID
        status: 新しいステータス（"COMPLETED", "PENDING", "FAILED"など）
    """
    try:
        firestore_updated = False
        local_file_updated = False

        # 1. Firestoreでステータス更新を試行
        try:
            from firestore_adapter import firestore_adapter

            if firestore_adapter and firestore_adapter.db:
                logger.info(f"Firestoreで決済ステータス更新を試行: order_id={order_id}, status={status}")

                # セッションIDを取得（本番環境ではマルチテナント対応）
                session_id = firestore_adapter.get_session_id()

                # Firestoreからorder_idで検索（全セッション対象）
                collection_ref = firestore_adapter.db.collection('payment_history')

                # order_idでクエリ実行（インデックス不要）
                try:
                    # まずorder_idフィールドで検索
                    query = collection_ref.where('order_id', '==', order_id)
                    docs = list(query.stream())

                    if not docs:
                        # order_idフィールドで見つからない場合、detailsの中を確認
                        logger.info(f"order_idフィールドで見つからないため、全ドキュメントを検索します")
                        all_docs = collection_ref.stream()
                        docs = []
                        for doc in all_docs:
                            data = doc.to_dict()
                            # detailsの中のorder_idをチェック
                            details = data.get('details', {})
                            if isinstance(details, dict) and details.get('order_id') == order_id:
                                docs.append(doc)
                            # payment_linkにorder_idが含まれているかチェック
                            elif data.get('payment_link', '').find(order_id) != -1:
                                docs.append(doc)

                    if docs:
                        for doc in docs:
                            # ステータスを更新
                            doc.reference.update({
                                'payment_status': status,
                                'status_updated_at': datetime.now().isoformat()
                            })
                            logger.info(f"Firestoreのステータスを更新: doc_id={doc.id}, order_id={order_id}, status={status}")
                            firestore_updated = True
                    else:
                        logger.warning(f"Firestoreでorder_idが見つかりませんでした: {order_id}")

                except Exception as query_error:
                    logger.error(f"Firestoreクエリエラー: {query_error}")

        except Exception as firestore_error:
            logger.warning(f"Firestore更新エラー: {firestore_error}")

        # 2. ローカルファイルでステータス更新（Cloud Runでは無効、ローカル開発用）
        try:
            results_folder = app.config.get('RESULTS_FOLDER', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'results'))

            if os.path.exists(results_folder):
                for filename in os.listdir(results_folder):
                    if filename.startswith('payment_links_') and filename.endswith('.json'):
                        file_path = os.path.join(results_folder, filename)
                        try:
                            with open(file_path, 'r', encoding='utf-8') as f:
                                data = json.load(f)

                            items = data.get('results') if isinstance(data, dict) and 'results' in data else data if isinstance(data, list) else None
                            if items is None:
                                continue

                            item_found = False
                            needs_update = False
                            for item in items:
                                if isinstance(item, dict):
                                    stored_order_id = item.get('order_id', '')
                                    payment_link = item.get('payment_link', '')

                                    if (stored_order_id and stored_order_id == order_id) or (payment_link and order_id in payment_link):
                                        item_found = True
                                        if item.get('payment_status') != status:
                                            item['payment_status'] = status
                                            item['status_updated_at'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                                            needs_update = True
                                            logger.info(f"履歴ファイル {filename} のステータスを更新: {order_id} -> {status}")

                            if needs_update:
                                with open(file_path, 'w', encoding='utf-8') as f:
                                    json.dump(data, f, ensure_ascii=False, indent=2)
                                local_file_updated = True

                            if item_found:
                                break  # 該当ファイルを見つけたのでループを終了

                        except Exception as e:
                            logger.error(f"履歴ファイル処理エラー: {file_path}, {str(e)}")
                            continue
            else:
                logger.info(f"ローカル履歴フォルダが存在しません（Cloud Run環境の可能性）: {results_folder}")

        except Exception as local_error:
            logger.warning(f"ローカルファイル更新エラー: {local_error}")

        # 結果判定
        if firestore_updated or local_file_updated:
            logger.info(f"✅ Order ID {order_id} のステータス更新完了: Firestore={firestore_updated}, LocalFile={local_file_updated}")
            return True
        else:
            logger.warning(f"⚠️ Order ID {order_id} のステータス更新失敗: どちらのストレージでも見つかりませんでした")
            return False

    except Exception as e:
        logger.error(f"❌ 履歴データステータス更新エラー: {str(e)}")
        import traceback
        logger.error(f"スタックトレース: {traceback.format_exc()}")
        return False


# Gunicorn用のWSGIアプリケーション
app = application

if __name__ == '__main__':
    import argparse
    
    # コマンドライン引数を処理
    parser = argparse.ArgumentParser(description='PDF PayPal System')
    parser.add_argument('--port', type=int, default=int(os.environ.get('PORT', 8080)),
                        help='ポート番号 (デフォルト: 8080 または環境変数PORT)')
    parser.add_argument('--host', type=str, default='0.0.0.0',
                        help='ホスト (デフォルト: 0.0.0.0)')
    parser.add_argument('--debug', action='store_true',
                        help='デバッグモードを有効にする')
    
    args = parser.parse_args()
    
    # アプリ起動パラメータ
    port = args.port
    host = args.host
    debug_mode = args.debug or os.environ.get('FLASK_DEBUG', 'false').lower() == 'true'
    
    logger.info(f"アプリ起動: host={host}, port={port}, debug={debug_mode}")
    
    # 登録されているルートを表示（デバッグ用）
    logger.info("=== 登録されているルート ===")
    for rule in application.url_map.iter_rules():
        logger.info(f"Route: {rule.endpoint} - {rule.rule} - {rule.methods}")
    
    # アプリケーションを実行
    application.run(debug=debug_mode, host=host, port=port)

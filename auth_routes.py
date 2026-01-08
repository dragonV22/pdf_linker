#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Authentication related routes

Routes providing authentication-related functionality such as login, logout, and user management
"""

import os
import logging
import traceback
from flask import Blueprint, render_template, redirect, url_for, request, flash, session, current_app
from flask_wtf import FlaskForm

# CSRF protection related
try:
    from flask_wtf.csrf import validate_csrf, CSRFError
    CSRF_AVAILABLE = True
except ImportError:
    CSRF_AVAILABLE = False
from wtforms import StringField, PasswordField, SubmitField, BooleanField, SelectField
from wtforms.validators import DataRequired, Length, EqualTo, ValidationError
from werkzeug.security import check_password_hash, generate_password_hash

# Flask-Login
try:
    from flask_login import login_user, logout_user, login_required, current_user
    FLASK_LOGIN_AVAILABLE = True
    print("✓ auth_routes: flask_login import successful")
except ImportError as e:
    print(f"⚠ auth_routes: flask_login import failed: {e}")
    FLASK_LOGIN_AVAILABLE = False
    # Define dummy functions for fallback
    def login_user(user, remember=False): return False
    def logout_user(): return None
    def login_required(f): return f
    current_user = None

# Import database module
import database

# Logger configuration
logger = logging.getLogger(__name__)

# Create Blueprint
auth_bp = Blueprint('auth', __name__)

# Handler executed before all requests
@auth_bp.before_request
def sync_user_session():
    # Synchronize Flask-Login and session state
    if FLASK_LOGIN_AVAILABLE:
        try:
            # If auth_init module is available
            try:
                from auth_init import sync_session_with_user
                sync_session_with_user()
                logger.debug("Synchronized Flask-Login and session state")
            except ImportError:
                logger.debug("auth_init module cannot be imported")
        except Exception as e:
            logger.error(f"Session synchronization error: {e}")


# Login form
class LoginForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired()])
    password = PasswordField('Password', validators=[DataRequired()])
    remember = BooleanField('Keep logged in')
    submit = SubmitField('Login')

# User registration form
class RegisterForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired(), Length(min=3, max=50)])
    password = PasswordField('Password', validators=[DataRequired(), Length(min=6)])
    confirm_password = PasswordField('Password (confirm)', 
                                    validators=[DataRequired(), EqualTo('password')])
    is_admin = BooleanField('Administrator privileges')
    submit = SubmitField('Register')
    
    def validate_username(self, username):
        user = database.get_user_by_username(username.data)
        if user:
            raise ValidationError('This username is already in use. Please choose another username.')

# PayPal settings form
class PayPalSettingsForm(FlaskForm):
    client_id = StringField('PayPal Client ID', validators=[DataRequired()])
    client_secret = StringField('PayPal Client Secret', validators=[DataRequired()])
    mode = SelectField('Mode', choices=[('sandbox', 'Sandbox (Test)'), ('live', 'Live (Production)')], validators=[DataRequired()])
    currency = StringField('Currency code', validators=[DataRequired()], default='USD')
    submit = SubmitField('Save')

# Login route
@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    # Redirect to top page if already logged in
    if FLASK_LOGIN_AVAILABLE and current_user and current_user.is_authenticated:
        return redirect(url_for('index'))
    elif 'user_id' in session:
        return redirect(url_for('index'))
    
    form = LoginForm()
    
    if form.validate_on_submit():
        username = form.username.data
        password = form.password.data
        remember = form.remember.data
        
        user = database.get_user_by_username(username)
        
        if user and check_password_hash(user['password_hash'], password):
            logger.info(f"Password authentication successful: {username}")
            
            # Save user information to session
            try:
                logger.info("Starting to save user information to session")
                session['user_id'] = user['id']
                logger.info(f"Set user_id: {user['id']}")
                session['username'] = user['username']
                logger.info(f"Set username: {user['username']}")
                session['is_admin'] = user['is_admin']
                logger.info(f"Set is_admin: {user['is_admin']}")
                session['is_paid_member'] = user.get('is_paid_member', False)
                logger.info(f"Set is_paid_member: {user.get('is_paid_member', False)}")
                # Also set admin_logged_in for consistency
                session['admin_logged_in'] = user['is_admin']
                logger.info(f"Set admin_logged_in: {user['is_admin']}")
                
                # If keeping login state
                if remember:
                    session.permanent = True
                    logger.info("Set session persistence")
                
                # Explicitly save session
                session.modified = True
                logger.info("Set session modification flag")
                logger.info(f"After session save: {dict(session)}")
                
                # Debug output of session contents
                logger.info(f"user_id: {session.get('user_id')}")
                logger.info(f"username: {session.get('username')}")
                logger.info(f"is_admin: {session.get('is_admin')}")
                logger.info(f"admin_logged_in: {session.get('admin_logged_in')}")
                
            except Exception as e:
                logger.error(f"Session save error: {e}")
                logger.error(f"Traceback: {traceback.format_exc()}")
                flash('Login failed (session error)', 'danger')
                return render_template('login.html', form=form)
            
            # Login using Flask-Login
            if FLASK_LOGIN_AVAILABLE:
                try:
                    # Get User object from database and log in
                    import database
                    user_obj = database.get_user_by_id(user['id'])
                    if user_obj:
                        login_user(user_obj, remember=bool(remember))
                        logger.info(f"Logged in user '{username}' with Flask-Login")
                        # Synchronize session and Flask-Login state
                        try:
                            from auth_init import sync_session_with_user
                            sync_session_with_user()
                        except Exception as sync_e:
                            logger.warning(f"Session synchronization error: {sync_e}")
                    else:
                        logger.error(f"Could not retrieve User object for user ID {user['id']}")
                except Exception as e:
                    logger.error(f"Flask-Login login error: {e}")
            
            logger.info(f"User '{username}' logged in")
            flash(f'Welcome, {username}!', 'success')
            
            # Redirect to specified page if available, otherwise to top page
            next_page = request.args.get('next')
            if next_page:
                logger.info(f"Redirect destination: {next_page}")
            else:
                logger.info("Redirecting to top page")
            
            # Save session again before redirecting
            session.modified = True
            return redirect(next_page or url_for('index'))
        else:
            logger.warning(f"Login attempt failed for user '{username}'")
            flash('Invalid username or password', 'danger')
    
    return render_template('login.html', form=form)

# Logout route
@auth_bp.route('/logout')
def logout():
    # Get user information from session
    username = session.get('username')
    
    # Logout using Flask-Login
    if FLASK_LOGIN_AVAILABLE:
        try:
            logout_user()
            logger.info(f"User logged out with Flask-Login")
        except Exception as e:
            logger.error(f"Flask-Login logout error: {e}")
    
    # Remove user information from session
    session.pop('user_id', None)
    session.pop('username', None)
    session.pop('is_admin', None)
    session.pop('admin_logged_in', None)
    session.pop('is_paid_member', None)
    
    # Clear session
    session.clear()
    
    if username:
        logger.info(f"User '{username}' logged out")
    
    flash('You have been logged out.', 'info')
    return redirect(url_for('index'))

# User registration route (admin only)
@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    # Deny access if not admin
    if not session.get('is_admin', False):
        flash('You do not have permission to access this page', 'danger')
        return redirect(url_for('auth.login'))
    
    form = RegisterForm()
    if form.validate_on_submit():
        username = form.username.data
        password = form.password.data
        is_admin = form.is_admin.data
        
        # Hash password
        password_hash = generate_password_hash(password)
        
        # Register user in database
        try:
            user_id = database.create_user(username, password_hash, is_admin)
            logger.info(f"New user '{username}' registered (admin: {is_admin})")
            flash(f'User "{username}" registered', 'success')
            return redirect(url_for('auth.user_list'))
        except Exception as e:
            logger.error(f"User registration error: {str(e)}")
            flash(f'An error occurred during user registration: {str(e)}', 'danger')
    
    return render_template('register.html', form=form)

# User list route (admin only)
@auth_bp.route('/users')
def user_list():
    # Deny access if not admin
    if not session.get('is_admin', False):
        flash('You do not have permission to access this page', 'danger')
        return redirect(url_for('auth.login'))
    
    try:
        users = database.get_all_users()
        return render_template('user_list.html', users=users)
    except Exception as e:
        logger.error(f"User list retrieval error: {str(e)}")
        flash(f'An error occurred while retrieving user list: {str(e)}', 'danger')
        return redirect(url_for('index'))

# User deletion route (admin only)
@auth_bp.route('/users/delete/<int:user_id>', methods=['POST'])
def delete_user(user_id):
    # Deny access if not admin
    if not session.get('is_admin', False):
        flash('You do not have permission to access this page', 'danger')
        return redirect(url_for('auth.login'))
    
    # Cannot delete yourself
    if user_id == session.get('user_id'):
        flash('You cannot delete yourself', 'danger')
        return redirect(url_for('auth.user_list'))
    
    try:
        user = database.get_user_by_id(user_id)
        if user:
            database.delete_user(user_id)
            logger.info(f"User '{user['username']}' deleted")
            flash(f'User "{user["username"]}" deleted', 'success')
        else:
            flash('Specified user not found', 'danger')
    except Exception as e:
        logger.error(f"User deletion error: {str(e)}")
        flash(f'An error occurred during user deletion: {str(e)}', 'danger')
    
    return redirect(url_for('auth.user_list'))

# PayPal settings route
@auth_bp.route('/paypal_settings', methods=['GET', 'POST'])
def paypal_settings():
    # Redirect to login page if not logged in
    if 'user_id' not in session:
        return redirect(url_for('auth.login', next=request.url))
    
    user_id = session['user_id']
    form = PayPalSettingsForm()
    
    # Handle form submission
    if form.validate_on_submit():
        try:
            # Save PayPal settings
            settings = {
                'client_id': form.client_id.data,
                'client_secret': form.client_secret.data,
                'mode': form.mode.data,
                'currency': form.currency.data
            }
            
            database.save_paypal_settings(user_id, settings)
            logger.info(f"PayPal settings updated for user ID {user_id}")
            flash('PayPal settings saved', 'success')
            return redirect(url_for('auth.paypal_settings'))
        
        except Exception as e:
            logger.error(f"PayPal settings save error: {str(e)}")
            flash(f'An error occurred while saving settings: {str(e)}', 'danger')
    
    # GET request: retrieve and display current settings
    elif request.method == 'GET':
        try:
            settings = database.get_paypal_settings(user_id)
            if settings:
                form.client_id.data = settings['client_id']
                form.client_secret.data = settings['client_secret']
                form.mode.data = settings['mode']
                form.currency.data = settings['currency']
        except Exception as e:
            logger.error(f"PayPal settings retrieval error: {str(e)}")
            flash(f'An error occurred while retrieving settings: {str(e)}', 'danger')
    
    return render_template('paypal_settings.html', form=form)

# User profile route
@auth_bp.route('/profile')
def profile():
    # Redirect to login page if not logged in
    if 'user_id' not in session:
        return redirect(url_for('auth.login', next=request.url))
    
    user_id = session['user_id']
    
    try:
        # Get user information
        user = database.get_user_by_id(user_id)
        
        # Get PayPal settings
        paypal_settings = database.get_paypal_settings(user_id)
        
        # Get processing history
        history = database.get_user_processing_history(user_id, limit=10)
        
        return render_template('profile.html', user=user, paypal_settings=paypal_settings, history=history)
    
    except Exception as e:
        logger.error(f"Profile information retrieval error: {str(e)}")
        flash(f'An error occurred while retrieving profile information: {str(e)}', 'danger')
        return redirect(url_for('index'))

# Password change route
@auth_bp.route('/change_password', methods=['GET', 'POST'])
def change_password():
    # Redirect to login page if not logged in
    if 'user_id' not in session:
        return redirect(url_for('auth.login', next=request.url))
    
    if request.method == 'POST':
        current_password = request.form.get('current_password')
        new_password = request.form.get('new_password')
        confirm_password = request.form.get('confirm_password')
        
        # Input validation
        if not current_password or not new_password or not confirm_password:
            flash('Please enter all fields', 'danger')
            return redirect(url_for('auth.change_password'))
        
        if new_password != confirm_password:
            flash('New password and confirmation password do not match', 'danger')
            return redirect(url_for('auth.change_password'))
        
        # Verify current password
        user_id = session['user_id']
        user = database.get_user_by_id(user_id)
        
        if not user or not check_password_hash(user['password_hash'], current_password):
            flash('Current password is incorrect', 'danger')
            return redirect(url_for('auth.change_password'))
        
        # Update password
        try:
            new_password_hash = generate_password_hash(new_password)
            database.update_user_password(user_id, new_password_hash)
            logger.info(f"Password changed for user ID {user_id}")
            flash('Password changed', 'success')
            return redirect(url_for('auth.profile'))
        
        except Exception as e:
            logger.error(f"Password change error: {str(e)}")
            flash(f'An error occurred while changing password: {str(e)}', 'danger')
    
    return render_template('change_password.html')

# Initial admin user creation function
def create_initial_admin():
    try:
        # Check if admin user exists
        admin_exists = database.admin_user_exists()
        
        if not admin_exists:
            # Get admin password from environment variable, or generate random one
            admin_password = os.environ.get('ADMIN_PASSWORD')
            if not admin_password:
                import secrets
                import string
                # Generate 16-character random password
                chars = string.ascii_letters + string.digits
                admin_password = ''.join(secrets.choice(chars) for _ in range(16))
                logger.info(f"Admin password not set in environment variable, generated random password: {admin_password}")
                print(f"Initial admin password: {admin_password}")
            
            # Hash password
            password_hash = generate_password_hash(admin_password)
            
            # Create admin user
            admin_id = database.create_user('admin', password_hash, True)
            logger.info(f"Initial admin user 'admin' created (ID: {admin_id})")
            
            # Create initial PayPal settings (from environment variables)
            paypal_settings = {
                'client_id': os.environ.get('PAYPAL_CLIENT_ID', ''),
                'client_secret': os.environ.get('PAYPAL_CLIENT_SECRET', ''),
                'mode': os.environ.get('PAYPAL_MODE', 'sandbox'),
                'currency': os.environ.get('PAYPAL_CURRENCY', 'USD')
            }
            
            # Save if settings are not empty
            if paypal_settings['client_id'] and paypal_settings['client_secret']:
                database.save_paypal_settings(admin_id, paypal_settings)
                logger.info(f"Initial admin user's PayPal settings created from environment variables")
    
    except Exception as e:
        logger.error(f"Initial admin user creation error: {str(e)}")

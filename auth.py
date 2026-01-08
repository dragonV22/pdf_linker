#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Authentication module
Provides authentication functionality using email address and password
"""

import os
import logging
from flask import Blueprint, redirect, url_for, session, request, flash, render_template, current_app
from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, BooleanField, validators
from flask_login import LoginManager, login_user, logout_user, login_required, UserMixin, current_user
from werkzeug.security import check_password_hash, generate_password_hash
from functools import wraps

# Import database module
import database

# Logger configuration
logger = logging.getLogger(__name__)

# Create Blueprint
auth_bp = Blueprint('auth', __name__)

# Create LoginManager
login_manager = LoginManager()

# User class from database module is used, so definition here is not needed

# User loader function
@login_manager.user_loader
def load_user(user_id):
    # get_user_by_id function from database module already returns User object
    return database.get_user_by_id(int(user_id))

# LoginManager configuration
def setup_login_manager(app):
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'
    login_manager.login_message = 'Login is required to use this feature'
    login_manager.login_message_category = 'info'
    logger.info("Initialized LoginManager")

# Decorator for administrator privilege check
def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin:
            flash('Administrator privileges are required to use this feature', 'danger')
            return redirect(url_for('auth.login'))
        return f(*args, **kwargs)
    return decorated_function

# Login form definition
class LoginForm(FlaskForm):
    username = StringField('Username', [validators.DataRequired(message='Username is required')])
    password = PasswordField('Password', [validators.DataRequired(message='Password is required')])
    remember = BooleanField('Keep logged in')

# Login route
@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    """Login processing"""
    # Redirect to top page if user is already logged in
    if current_user.is_authenticated:
        return redirect(url_for('index'))
        
    # Create form including CSRF token validation
    form = LoginForm()
    
    # POST request and form validation
    if request.method == 'POST' and form.validate_on_submit():
        username = form.username.data
        password = form.password.data
        remember = form.remember.data
        
        logger.info(f"Login attempt: {username}, CSRF token validation successful")
        
        # Input validation
        if not username or not password:
            flash('Please enter username and password', 'danger')
            return render_template('login.html', form=form)

        # User authentication
        user = database.get_user_by_username(username)
        if user and user.check_password(password):
            login_user(user, remember=remember)
            
            # Login success log
            logger.info(f"User {username} logged in")
            
            # Update login time
            database.update_last_login(user.id)
            
            # Redirect to specified destination if present, otherwise to top page
            next_page = request.args.get('next')
            if next_page:
                return redirect(next_page)
            return redirect(url_for('index'))
        else:
            flash('Username or password is incorrect', 'danger')
            logger.warning(f"Login failed: {username}")
    else:
        # GET request or POST request with validation error
        if request.method == 'POST' and not form.validate():
            logger.warning(f"CSRF token validation failed or form validation error: {form.errors}")
            flash('CSRF token is invalid or there is a problem with form input', 'danger')

    return render_template('login.html', form=form)

# User registration route
@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    """User registration processing"""
    # Redirect to top page if user is already logged in
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        password = request.form.get('password')
        password_confirm = request.form.get('password_confirm')

        # Input validation
        if not username or not email or not password:
            flash('Please enter all fields', 'danger')
            return render_template('register.html')

        if password != password_confirm:
            flash('Passwords do not match', 'danger')
            return render_template('register.html')

        # Grant administrator privileges to first user
        user_count = database.get_user_count()
        is_admin = (user_count == 0) or (username.lower() == 'admin')
        
        # Create user
        success, message = database.create_user(username, password, email=email, is_admin=is_admin)
        if success:
            # Get created user and log in
            user = database.get_user_by_username(username)
            if user:
                login_user(user)
                if is_admin:
                    flash('Administrator account created and logged in', 'success')
                    logger.info(f"New administrator registration and login: {email}")
                else:
                    flash('Account created and logged in', 'success')
                    logger.info(f"New user registration and login: {email}")
                return redirect(url_for('index'))
            else:
                flash('Account was created but login failed', 'warning')
                return redirect(url_for('auth.login'))
        else:
            flash(message, 'danger')
            logger.warning(f"User registration failed: {message}")

    return render_template('register.html')

# Logout route
@auth_bp.route('/logout')
@login_required
def logout():
    """Logout processing"""
    logger.info(f"User {current_user.email} logged out")
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('auth.login'))

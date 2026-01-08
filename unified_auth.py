#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Unified authentication system

System integrating Google OAuth, email authentication, and traditional login
"""

import os
import logging
import traceback
import hashlib
from flask import Blueprint, render_template, redirect, url_for, request, flash, session
from werkzeug.security import check_password_hash

# Logger configuration
logger = logging.getLogger(__name__)

# Create Blueprint
unified_auth_bp = Blueprint('unified_auth', __name__)

@unified_auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    """Unified login page"""
    if request.method == 'GET':
        return render_template('login.html')
    
    # Traditional login processing for POST requests
    username = request.form.get('username')
    password = request.form.get('password')
    remember = request.form.get('remember')
    
    if not username or not password:
        flash('Please enter username and password', 'danger')
        return render_template('login.html')
    
    try:
        # Search for user from Google Sheets
        from config.sheets_integration import SheetsIntegration
        sheets_db = SheetsIntegration()
        user = sheets_db.get_user_by_email(username)

        # Verify password with SHA256 hash
        password_hash = hashlib.sha256(password.encode()).hexdigest()
        if user and user['password_hash'] == password_hash:
            # Login successful
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['is_admin'] = user['is_admin']
            session['admin_logged_in'] = user['is_admin']
            session['is_paid_member'] = user.get('is_paid_member', False)
            
            if remember:
                session.permanent = True
            
            logger.info(f"User '{username}' logged in")
            flash(f'Welcome, {username}!', 'success')
            
            # Redirect to specified destination if present, otherwise to top page
            next_page = request.args.get('next')
            return redirect(next_page or url_for('main_app'))
        else:
            flash('Username or password is incorrect', 'danger')
            
    except Exception as e:
        logger.error(f"Login processing error: {str(e)}")
        flash('An error occurred during login processing', 'danger')
    
    return render_template('login.html')

@unified_auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    """New registration via email authentication"""
    if request.method == 'GET':
        return render_template('register.html')
    
    email = request.form.get('email')
    password = request.form.get('password')
    confirm_password = request.form.get('confirm_password')
    
    if not email or not password or not confirm_password:
        flash('Please enter all fields', 'danger')
        return render_template('register.html')
    
    if password != confirm_password:
        flash('Passwords do not match', 'danger')
        return render_template('register.html')
    
    try:
        # Generate and send email authentication token
        import secrets
        import hashlib
        from werkzeug.security import generate_password_hash
        
        # Register as temporary user in Google Sheets (status="pending")
        from config.sheets_integration import SheetsIntegration
        sheets_db = SheetsIntegration()

        # Register as temporary user
        user_id, message = sheets_db.create_user(email, password, plan="free", status="pending")

        if not user_id:
            flash(f'Registration failed: {message}', 'danger')
            return render_template('register.html')

        # Generate email authentication token
        token = sheets_db.create_email_verification(user_id, email)
        
        # Send authentication email
        try:
            send_verification_email(email, token)
            flash('Authentication email sent. Please click the link in the email to complete registration.', 'success')
            return redirect(url_for('unified_auth.login'))
        except Exception as email_error:
            logger.error(f"Email sending error: {str(email_error)}")
            # Delete temporary data
            session.pop(f'temp_user_{token}', None)
            
            error_msg = str(email_error)
            if "smtp" in error_msg.lower() or "mail" in error_msg.lower():
                flash('Failed to send authentication email. Please check your mail server settings.', 'danger')
            elif "network" in error_msg.lower() or "connection" in error_msg.lower():
                flash('Could not send authentication email due to network error. Please check your internet connection.', 'danger')
            elif "authentication" in error_msg.lower():
                flash('Mail server authentication failed. Please contact the system administrator.', 'danger')
            else:
                flash(f'Failed to send authentication email. (Error: {error_msg[:100]})', 'danger')
            return render_template('register.html')
        
    except Exception as e:
        error_msg = str(e)
        logger.error(f"Registration processing error: {error_msg}")
        
        if "database" in error_msg.lower() or "sql" in error_msg.lower():
            flash('A database connection error occurred. Please try again later.', 'danger')
        elif "validation" in error_msg.lower():
            flash('There is a problem with the input data. Please check your input.', 'danger')
        else:
            flash(f'An error occurred during registration processing. (Error: {error_msg[:100]})', 'danger')
    
    return render_template('register.html')

@unified_auth_bp.route('/verify/<token>')
def verify_email(token):
    """Email authentication confirmation (Google Sheets based)"""
    try:
        from config.sheets_integration import SheetsIntegration
        sheets_db = SheetsIntegration()

        # Verify token and activate user
        user_id, message = sheets_db.verify_email_token(token)

        if not user_id:
            flash(f'Authentication failed: {message}', 'warning')
            return redirect(url_for('unified_auth.login'))

        # Get activated user information
        user = sheets_db.get_user_by_id(user_id)

        if not user:
            flash('Failed to retrieve user information.', 'danger')
            return redirect(url_for('unified_auth.login'))

        # Auto login
        session['user_id'] = user['id']
        session['username'] = user['username']
        session['is_admin'] = user['is_admin']
        session['admin_logged_in'] = user['is_admin']
        session['is_paid_member'] = user.get('is_paid_member', False)

        logger.info(f"New user '{user['email']}' authenticated and logged in")
        flash(f'Email authentication completed. Welcome, {user["email"]}!', 'success')

        return redirect(url_for('main_app'))
        
    except Exception as e:
        error_msg = str(e)
        logger.error(f"Email authentication error: {error_msg}")
        
        if "database" in error_msg.lower() or "sql" in error_msg.lower():
            flash('A database error occurred during account creation. Please try again.', 'danger')
        elif "duplicate" in error_msg.lower() or "exists" in error_msg.lower():
            flash('This email address is already registered. Please try logging in.', 'warning')
        else:
            flash(f'An error occurred during authentication processing. (Error: {error_msg[:100]})', 'danger')
        
        return redirect(url_for('unified_auth.login'))

def send_verification_email(email, token):
    """Send authentication email (using unified implementation from email_utils.py)"""
    try:
        from email_utils import send_email

        # Generate authentication URL
        verify_url = url_for('unified_auth.verify_email', token=token, _external=True)

        # HTML email content
        html_body = f"""
        <html>
            <body>
                <h2>PDF Payment System - Email Authentication</h2>
                <p>Thank you for registering with the PDF Payment System.</p>
                <p>Please click the button below to complete email address authentication:</p>
                <p style="margin: 20px 0;">
                    <a href="{verify_url}"
                       style="background-color: #007bff; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px;">
                        Verify Email Address
                    </a>
                </p>
                <p>Or copy the following URL directly into your browser:</p>
                <p><a href="{verify_url}">{verify_url}</a></p>
                <p><small>This link is valid for 24 hours.</small></p>
                <hr>
                <p><small>PDF Payment System</small></p>
            </body>
        </html>
        """

        # Text format fallback
        text_body = f"""
PDF Payment System - Email Authentication

Thank you for registering with the PDF Payment System.

Please click the link below to complete email address authentication:
{verify_url}

This link is valid for 24 hours.

---
PDF Payment System
        """

        # Use unified email sending functionality from email_utils.py
        send_email(
            to=email,
            subject="PDF Payment System - Email Authentication",
            html_body=html_body,
            text_body=text_body
        )

        logger.info(f"Authentication email sent: {email}")

    except Exception as e:
        logger.error(f"Authentication email sending error: {str(e)}")
        raise Exception(f"Failed to send authentication email: {str(e)}")


def _old_send_verification_email(email, token):
    """Old implementation (for reference)"""
    try:
        import smtplib
        from email.mime.text import MIMEText
        from email.mime.multipart import MIMEMultipart

        # Get SMTP settings from environment variables
        smtp_host = os.environ.get('SMTP_HOST', 'smtp.gmail.com')
        smtp_port = int(os.environ.get('SMTP_PORT', '587'))
        smtp_user = os.environ.get('SMTP_USER')
        smtp_pass = os.environ.get('SMTP_PASS')
        smtp_from_email = os.environ.get('SMTP_FROM_EMAIL', smtp_user)
        smtp_from_name = os.environ.get('SMTP_FROM_NAME', 'PDF Payment System')
        smtp_use_tls = os.environ.get('SMTP_USE_TLS', 'true').lower() == 'true'

        if not smtp_user or not smtp_pass:
            logger.error("SMTP settings are incomplete")
            raise Exception("Email sending settings are not configured correctly. Please contact the system administrator.")

        # Generate authentication URL
        verify_url = url_for('unified_auth.verify_email', token=token, _external=True)

        # Create email content
        msg = MIMEMultipart()
        msg['From'] = f"{smtp_from_name} <{smtp_from_email}>"
        msg['To'] = email
        msg['Subject'] = "PDF Payment System - Email Authentication"

        body = f"""
Thank you for registering with the PDF Payment System.

Please click the link below to complete email address authentication:

{verify_url}

This link is valid for 24 hours.

---
PDF Payment System
        """

        msg.attach(MIMEText(body, 'plain', 'utf-8'))

        # Send email
        with smtplib.SMTP(smtp_host, smtp_port) as server:
            if smtp_use_tls:
                server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)

        logger.info(f"Authentication email sent: {email}")

    except smtplib.SMTPAuthenticationError as e:
        logger.error(f"SMTP authentication error: {str(e)}")
        raise Exception("Mail server authentication failed. Please check your email settings.")
    except smtplib.SMTPConnectError as e:
        logger.error(f"SMTP connection error: {str(e)}")
        raise Exception("Could not connect to mail server. Please check your network connection.")
    except smtplib.SMTPRecipientsRefused as e:
        logger.error(f"SMTP recipient refused error: {str(e)}")
        raise Exception("Email address is invalid. Please enter a valid email address.")
    except smtplib.SMTPException as e:
        logger.error(f"SMTP general error: {str(e)}")
        raise Exception(f"An error occurred while sending email: {str(e)}")
    except Exception as e:
        logger.error(f"Email sending error: {str(e)}")
        raise Exception(f"An unexpected error occurred: {str(e)}")

@unified_auth_bp.route('/logout')
def logout():
    """Logout"""
    username = session.get('username')
    
    # Clear session
    session.clear()
    
    if username:
        logger.info(f"User '{username}' logged out")
    
    flash('You have been logged out.', 'info')
    return redirect(url_for('unified_auth.login'))

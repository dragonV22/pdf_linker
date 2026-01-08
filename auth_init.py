#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Authentication initialization module
Initializes and configures Flask-Login
"""

import os
import logging
from flask import Flask, session
from flask_login import LoginManager, current_user

# Import database module
import database

# Logger configuration
logger = logging.getLogger(__name__)

def init_login_manager(app):
    """
    Initialize and configure Flask-Login
    
    Args:
        app: Flask application instance
    """
    try:
        # Initialize LoginManager
        login_manager = LoginManager(app)
        login_manager.login_view = 'auth.login'
        login_manager.login_message = 'Login required to use this feature'
        login_manager.login_message_category = 'info'
        
        # Configure user loader function
        @login_manager.user_loader
        def load_user(user_id):
            """
            Get user object from user ID
            
            Args:
                user_id (str): User ID
                
            Returns:
                User: User object, None if not found
            """
            try:
                user = database.get_user_by_id(int(user_id))
                if user:
                    # Synchronize session variables with Flask-Login state
                    if 'user_id' in session and int(session['user_id']) == user.id:
                        # Update session variables
                        session['is_admin'] = user.is_admin
                        session['admin_logged_in'] = user.is_admin
                        session['is_paid_member'] = user.is_paid_member
                    return user
                return None
            except Exception as e:
                logger.error(f"Error occurred while loading user: {str(e)}")
                return None
        
        logger.info("Flask-Login initialization completed")
        return login_manager
    
    except Exception as e:
        logger.error(f"Error occurred during Flask-Login initialization: {str(e)}")
        return None

def sync_session_with_user():
    """
    Synchronize current user state with session variables
    Called after login or page transitions
    """
    try:
        if current_user.is_authenticated:
            # Reflect Flask-Login user information to session
            session['user_id'] = current_user.id
            session['username'] = current_user.username
            session['is_admin'] = current_user.is_admin
            session['admin_logged_in'] = current_user.is_admin
            session['is_paid_member'] = current_user.is_paid_member
            logger.debug(f"Synchronized user state to session: {current_user.username}, admin={current_user.is_admin}")
        else:
            # Clear session variables if not authenticated
            if 'user_id' in session:
                session.pop('user_id', None)
            if 'username' in session:
                session.pop('username', None)
            if 'is_admin' in session:
                session.pop('is_admin', None)
            if 'admin_logged_in' in session:
                session.pop('admin_logged_in', None)
            if 'is_paid_member' in session:
                session.pop('is_paid_member', None)
            logger.debug("Unauthenticated user: cleared session authentication variables")
    except Exception as e:
        logger.error(f"Error occurred during session synchronization: {str(e)}")

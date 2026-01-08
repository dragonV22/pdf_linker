#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Helper module for Stripe integration functionality
A collection of helper functions with enhanced error tolerance
"""

import os
import logging
from typing import Dict, Any, Optional, Union, Tuple

# Logger configuration
logger = logging.getLogger(__name__)

# Import existing Stripe integration module
import stripe
import database

def get_stripe_credentials(user_id: int = None, override_mode: str = None) -> Tuple[str, str, str]:
    """
    Get Stripe credentials (user-specific settings take priority, with fallback to environment variables and system settings for backward compatibility)
    
    Args:
        user_id (int, optional): User ID. If not specified, retrieved from session
        override_mode (str, optional): Force mode to use ('test' or 'live')
        
    Returns:
        Tuple[str, str, str]: publishable_key, secret_key, mode
    """
    try:
        # Debug log: confirm received override_mode
        logger.info(f"get_stripe_credentials: override_mode={override_mode}")
        # Determine user ID (retrieve from session)
        if user_id is None:
            try:
                from flask import session
                user_id = session.get('user_id')
            except:
                user_id = None
        
        # Prioritize user-specific settings
        if user_id:
            try:
                user_credentials = database.get_user_stripe_credentials(user_id)
                
                if user_credentials:
                    mode = user_credentials.get('mode', 'test')
                    
                    if mode == 'test':
                        publishable_key = user_credentials.get('publishable_key_test', '')
                        secret_key = user_credentials.get('secret_key_test', '')
                    else:  # live mode
                        publishable_key = user_credentials.get('publishable_key_live', '')
                        secret_key = user_credentials.get('secret_key_live', '')
                    
                    # Return user-specific settings if complete
                    if publishable_key and secret_key:
                        logger.info(f"Using Stripe settings for user ID {user_id}: {mode} mode")
                        return str(publishable_key), str(secret_key), str(mode)
                    else:
                        logger.info(f"User ID {user_id} Stripe settings incomplete, falling back to system settings")
                        
            except Exception as e:
                logger.warning(f"Error retrieving user Stripe settings: {e}")
        
        # Fallback to system-wide settings
        logger.info("Using system-wide Stripe settings")
        return get_system_stripe_credentials(override_mode)
        
    except Exception as e:
        logger.error(f"Error retrieving Stripe credentials: {e}")
        return '', '', 'test'

def get_system_stripe_credentials(override_mode: str = None) -> Tuple[str, str, str]:
    """
    Get system-wide Stripe credentials
    
    Returns:
        Tuple[str, str, str]: publishable_key, secret_key, mode
    """
    try:
        # Use override_mode if specified, otherwise get from environment variables
        stripe_mode = override_mode if override_mode else os.environ.get('STRIPE_MODE', 'test')
        
        if stripe_mode == 'test':
            publishable_key = os.environ.get('STRIPE_PUBLISHABLE_KEY_TEST', '')
            secret_key = os.environ.get('STRIPE_SECRET_KEY_TEST', '')
        else:  # live mode
            publishable_key = os.environ.get('STRIPE_PUBLISHABLE_KEY_LIVE', '')
            secret_key = os.environ.get('STRIPE_SECRET_KEY_LIVE', '')
        
        # For backward compatibility
        if not publishable_key:
            publishable_key = os.environ.get('STRIPE_PUBLISHABLE_KEY', '')
        if not secret_key:
            secret_key = os.environ.get('STRIPE_SECRET_KEY', '')
        
        # Get from database if not set in environment variables
        if not publishable_key or not secret_key:
            try:
                # Get default user settings
                from config_manager import get_config
                config = get_config()
                
                stripe_mode = override_mode if override_mode else config.get('stripe_mode', 'test')
                
                if stripe_mode == 'test':
                    publishable_key = config.get('stripe_publishable_key_test', '')
                    secret_key = config.get('stripe_secret_key_test', '')
                else:  # live mode
                    publishable_key = config.get('stripe_publishable_key_live', '')
                    secret_key = config.get('stripe_secret_key_live', '')
                
                # For backward compatibility
                if not publishable_key:
                    publishable_key = config.get('stripe_publishable_key', '')
                if not secret_key:
                    secret_key = config.get('stripe_secret_key', '')
                    
            except Exception as db_err:
                logger.warning(f"Error retrieving Stripe settings from database: {str(db_err)}")
        
        logger.info(f"System Stripe settings: {stripe_mode} mode")
        # Always return string type
        return str(publishable_key), str(secret_key), str(stripe_mode)
        
    except Exception as e:
        logger.error(f"Error retrieving system Stripe credentials: {e}")
        # Return default values on error
        return '', '', 'test'

#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Stripe settings related routes
Handles Stripe settings save, connection test, etc.
"""

import os
import json
import logging
from flask import Blueprint, request, jsonify, flash, redirect, url_for
from stripe_utils import test_stripe_connection

# Logger configuration
logger = logging.getLogger(__name__)

# Create Blueprint
stripe_bp = Blueprint('stripe', __name__, url_prefix='/settings')

@stripe_bp.route('/test_stripe_connection', methods=['POST'])
def test_stripe_connection_route():
    """
    Stripe connection test endpoint
    """
    try:
        # Get JSON data
        data = request.get_json()
        if not data:
            return jsonify({
                'success': False,
                'message': 'No request data'
            }), 400
        
        # Get required data
        publishable_key = data.get('publishable_key', '')
        secret_key = data.get('secret_key', '')
        stripe_mode = data.get('stripe_mode', 'test')
        
        logger.info(f"Stripe connection test: mode={stripe_mode}")
        
        # Validate credentials
        if not secret_key:
            return jsonify({
                'success': False,
                'message': 'Stripe Secret Key is not set'
            }), 400
        
        # Secret Key format check
        expected_prefix = 'sk_test_' if stripe_mode == 'test' else 'sk_live_'
        if not secret_key.startswith(expected_prefix):
            return jsonify({
                'success': False,
                'message': f'Secret Key format is incorrect. {stripe_mode} environment requires a key starting with {expected_prefix}'
            }), 400
        
        # Publishable Key format check (optional)
        if publishable_key:
            expected_pk_prefix = 'pk_test_' if stripe_mode == 'test' else 'pk_live_'
            if not publishable_key.startswith(expected_pk_prefix):
                logger.warning(f"Publishable Key format may be incorrect: {publishable_key[:20]}...")
        
        # Execute Stripe connection test
        result = test_stripe_connection(secret_key)
        
        if result.get('success'):
            logger.info(f"Stripe connection test successful: {result.get('message')}")
        else:
            logger.warning(f"Stripe connection test failed: {result.get('message')}")
        
        return jsonify(result)
        
    except Exception as e:
        logger.error(f"Stripe connection test error: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'An error occurred during connection test: {str(e)}'
        }), 500

@stripe_bp.route('/save_stripe', methods=['POST'])
def save_stripe_settings():
    """
    Stripe settings save endpoint
    """
    try:
        # Get form data
        stripe_publishable_key = request.form.get('stripe_publishable_key', '').strip()
        stripe_secret_key = request.form.get('stripe_secret_key', '').strip()
        stripe_mode = request.form.get('stripe_mode', 'test')
        default_payment_provider = request.form.get('default_payment_provider', 'paypal')
        
        logger.info(f"Saving Stripe settings: mode={stripe_mode}, default_provider={default_payment_provider}")
        
        # Save settings using config manager
        from config_manager import ConfigManager
        config_manager = ConfigManager()
        
        # Update settings
        config_updates = {}
        
        # Save keys according to mode
        if stripe_mode == 'test':
            if stripe_publishable_key:
                config_updates['stripe_publishable_key_test'] = stripe_publishable_key
            if stripe_secret_key:
                config_updates['stripe_secret_key_test'] = stripe_secret_key
        else:
            if stripe_publishable_key:
                config_updates['stripe_publishable_key_live'] = stripe_publishable_key
            if stripe_secret_key:
                config_updates['stripe_secret_key_live'] = stripe_secret_key
        
        # Common settings
        config_updates['stripe_mode'] = stripe_mode
        config_updates['default_payment_provider'] = default_payment_provider
        
        # Save settings
        if config_updates:
            # Update settings directly
            config_manager.config.update(config_updates)
            save_result = config_manager.save_config(config_manager.config)
            
            if save_result:
                logger.info(f"Stripe settings saved successfully: {config_updates}")
                
                # Also update environment variables (for backward compatibility)
                if stripe_mode == 'test':
                    if stripe_publishable_key:
                        os.environ['STRIPE_PUBLISHABLE_KEY_TEST'] = stripe_publishable_key
                    if stripe_secret_key:
                        os.environ['STRIPE_SECRET_KEY_TEST'] = stripe_secret_key
                else:
                    if stripe_publishable_key:
                        os.environ['STRIPE_PUBLISHABLE_KEY_LIVE'] = stripe_publishable_key
                    if stripe_secret_key:
                        os.environ['STRIPE_SECRET_KEY_LIVE'] = stripe_secret_key
                
                os.environ['STRIPE_MODE'] = stripe_mode
                os.environ['DEFAULT_PAYMENT_PROVIDER'] = default_payment_provider
                
                # Clear cache when provider settings change
                try:
                    from app import clear_cache
                    clear_cache()
                    logger.info("Cleared cache due to payment provider settings change")
                except ImportError:
                    logger.warning("Could not import cache clear function")
                except Exception as e:
                    logger.warning(f"Error during cache clear: {e}")
                
                # Always return JSON response (for Ajax processing on frontend)
                return jsonify({
                    'success': True,
                    'message': 'Stripe settings saved successfully'
                }), 200
            else:
                logger.error("Stripe settings save failed")
                return jsonify({
                    'success': False,
                    'error': 'Failed to save settings'
                }), 500
        else:
            return jsonify({
                'success': True,
                'message': 'No settings to update'
            }), 200
        
    except Exception as e:
        logger.error(f"Stripe settings save error: {str(e)}")
        return jsonify({
            'success': False,
            'error': f'An error occurred while saving settings: {str(e)}'
        }), 500
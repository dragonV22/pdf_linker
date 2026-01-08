#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Stripe Subscription Blueprint
Blueprint for subscription management, Checkout, Portal, and Webhook routes
"""

import os
import json
import logging
from flask import Blueprint, request, jsonify, redirect, session, current_app
from flask_login import login_required, current_user
from stripe_utils import (
    create_subscription_checkout_session,
    create_customer_portal_session,
    verify_webhook_signature,
    process_stripe_webhook,
    get_stripe_keys
)

# Logger configuration
logger = logging.getLogger(__name__)

# Create Blueprint
stripe_bp = Blueprint('stripe', __name__, url_prefix='/api/stripe')

@stripe_bp.route('/checkout', methods=['POST'])
@login_required
def create_checkout():
    """
    Create subscription Checkout Session
    
    Body: {"plan": "monthly" | "yearly"}
    """
    try:
        data = request.get_json()
        if not data or 'plan' not in data:
            return jsonify({
                'success': False,
                'message': 'Plan not specified'
            }), 400
        
        plan = data['plan']
        if plan not in ['monthly', 'yearly']:
            return jsonify({
                'success': False,
                'message': 'Invalid plan'
            }), 400
        
        # Build success/cancel URLs
        base_url = request.host_url.rstrip('/')
        success_url = f"{base_url}/payment_success?provider=stripe"
        cancel_url = f"{base_url}/payment_cancel?provider=stripe"
        
        # Create Checkout Session
        result = create_subscription_checkout_session(
            user_id=current_user.id,
            plan=plan,
            success_url=success_url,
            cancel_url=cancel_url
        )
        
        if result['success']:
            logger.info(f"Checkout Session created: user_id={current_user.id}, plan={plan}")
            return jsonify({
                'success': True,
                'checkout_url': result['checkout_url'],
                'session_id': result.get('session_id')
            })
        else:
            logger.error(f"Checkout Session creation failed: {result['message']}")
            return jsonify({
                'success': False,
                'message': result['message']
            }), 500
            
    except Exception as e:
        logger.error(f"Checkout Session creation error: {str(e)}")
        return jsonify({
            'success': False,
            'message': 'Internal error occurred'
        }), 500

@stripe_bp.route('/portal', methods=['GET'])
@login_required
def customer_portal():
    """
    Create Stripe Customer Portal session and redirect
    """
    try:
        # Set return URL
        return_url = os.environ.get('STRIPE_PORTAL_RETURN_URL')
        if not return_url:
            return_url = f"{request.host_url.rstrip('/')}/settings"
        
        # Create Portal Session
        result = create_customer_portal_session(
            user_id=current_user.id,
            return_url=return_url
        )
        
        if result['success']:
            logger.info(f"Portal Session created: user_id={current_user.id}")
            return redirect(result['portal_url'])
        else:
            logger.error(f"Portal Session creation failed: {result['message']}")
            return jsonify({
                'success': False,
                'message': result['message']
            }), 500
            
    except Exception as e:
        logger.error(f"Portal Session creation error: {str(e)}")
        return jsonify({
            'success': False,
            'message': 'Internal error occurred'
        }), 500

@stripe_bp.route('/webhook', methods=['POST'])
def stripe_webhook():
    """
    Stripe Webhook endpoint
    """
    try:
        # Get payload and signature
        payload = request.get_data()
        signature = request.headers.get('Stripe-Signature')
        
        if not signature:
            logger.error("Webhook: Stripe-Signature header missing")
            return jsonify({'error': 'Missing signature'}), 400
        
        # Get Webhook secret key
        webhook_secret = os.environ.get('STRIPE_WEBHOOK_SECRET')
        if not webhook_secret:
            logger.error("Webhook: STRIPE_WEBHOOK_SECRET not configured")
            return jsonify({'error': 'Webhook secret not configured'}), 500
        
        # Verify signature
        if not verify_webhook_signature(payload, signature, webhook_secret):
            logger.error("Webhook: Signature verification failed")
            return jsonify({'error': 'Invalid signature'}), 400
        
        # Parse event data
        try:
            event = json.loads(payload)
        except json.JSONDecodeError:
            logger.error("Webhook: Invalid JSON payload")
            return jsonify({'error': 'Invalid JSON'}), 400
        
        # Process event
        result = process_stripe_webhook(event)
        
        if result['success']:
            logger.info(f"Webhook processing succeeded: {event.get('type')} - {result['message']}")
            return jsonify({'received': True}), 200
        else:
            logger.error(f"Webhook processing failed: {event.get('type')} - {result['message']}")
            return jsonify({'error': result['message']}), 500
            
    except Exception as e:
        logger.error(f"Webhook error: {str(e)}")
        return jsonify({'error': 'Internal server error'}), 500

@stripe_bp.route('/config', methods=['GET'])
@login_required
def get_stripe_config():
    """
    Get Stripe configuration information (for frontend)
    """
    try:
        keys = get_stripe_keys()
        
        # Return only information needed for frontend
        return jsonify({
            'publishable_key': keys['publishable_key'],
            'mode': keys['mode'],
            'configured': bool(keys['secret_key'] and keys['publishable_key'])
        })
        
    except Exception as e:
        logger.error(f"Stripe configuration retrieval error: {str(e)}")
        return jsonify({
            'error': 'Configuration retrieval error'
        }), 500

def register_stripe_blueprint(app):
    """
    Register Stripe Blueprint to app
    
    Args:
        app: Flask application instance
    """
    try:
        app.register_blueprint(stripe_bp)
        logger.info("Stripe Blueprint registered")
    except Exception as e:
        logger.error(f"Stripe Blueprint registration error: {str(e)}")
        raise

# Integration function with existing app
def integrate_with_existing_app(app):
    """
    Integration with existing app.py
    
    Args:
        app: Flask application instance
    """
    # Register Blueprint
    register_stripe_blueprint(app)
    
    # Process Stripe session in existing /payment_success route
    def handle_stripe_payment_success():
        """
        Integrate Stripe payment success processing into existing route
        """
        session_id = request.args.get('session_id')
        provider = request.args.get('provider')
        
        if provider == 'stripe' and session_id:
            logger.info(f"Stripe payment success: session_id={session_id}")
            # Set success message in session
            session['payment_success_message'] = 'Subscription registration completed.'
    
    return handle_stripe_payment_success

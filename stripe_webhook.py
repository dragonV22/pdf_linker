#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Stripe Webhook processing module
Processes payment completion notifications from Stripe
"""

import os
import json
import logging
import stripe
from typing import Dict, Any, Optional
from datetime import datetime
from flask import Blueprint, request, jsonify

# Logger configuration
logger = logging.getLogger(__name__)

# Create Blueprint
stripe_webhook_bp = Blueprint('stripe_webhook', __name__, url_prefix='/webhook')

# Webhook endpoint secret (retrieved from environment variable)
STRIPE_WEBHOOK_SECRET = os.environ.get('STRIPE_WEBHOOK_SECRET', '')

def verify_stripe_webhook_signature(payload: bytes, signature: str, secret: str) -> bool:
    """
    Verify Stripe Webhook signature
    
    Args:
        payload (bytes): Request body
        signature (str): Signature sent from Stripe
        secret (str): Webhook endpoint secret
        
    Returns:
        bool: Verification result
    """
    try:
        stripe.Webhook.construct_event(payload, signature, secret)
        return True
    except stripe.error.SignatureVerificationError as e:
        logger.error(f"Stripe Webhook signature verification failed: {str(e)}")
        return False
    except Exception as e:
        logger.error(f"Stripe Webhook verification error: {str(e)}")
        return False

def process_payment_completed(event_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Process payment completed event
    
    Args:
        event_data (Dict[str, Any]): Stripe event data
        
    Returns:
        Dict[str, Any]: Processing result
    """
    try:
        # Get object from event
        stripe_object = event_data.get('data', {}).get('object', {})
        object_type = stripe_object.get('object')
        
        logger.info(f"Starting payment completed event processing: {object_type}")
        
        if object_type == 'checkout.session':
            # When Checkout Session is completed
            session_id = stripe_object.get('id')
            customer_email = stripe_object.get('customer_details', {}).get('email')
            amount_total = stripe_object.get('amount_total')
            currency = stripe_object.get('currency')
            payment_status = stripe_object.get('payment_status')
            
            payment_info = {
                'session_id': session_id,
                'customer_email': customer_email,
                'amount': amount_total / 100 if amount_total else 0,  # Convert from cents
                'currency': currency.upper() if currency else 'USD',
                'status': payment_status,
                'timestamp': datetime.now().isoformat()
            }
            
        elif object_type == 'payment_intent':
            # When Payment Intent is completed
            payment_intent_id = stripe_object.get('id')
            amount = stripe_object.get('amount')
            currency = stripe_object.get('currency')
            status = stripe_object.get('status')
            
            payment_info = {
                'payment_intent_id': payment_intent_id,
                'amount': amount / 100 if amount else 0,  # Convert from cents
                'currency': currency.upper() if currency else 'USD',
                'status': status,
                'timestamp': datetime.now().isoformat()
            }
            
        else:
            logger.warning(f"Unsupported object type: {object_type}")
            return {
                'success': False,
                'message': f'Unsupported object type: {object_type}'
            }
        
        # Save payment information to database
        save_result = save_payment_completion(payment_info)
        
        # Send completion notification (notify external systems if needed)
        notification_result = send_payment_notification(payment_info)
        
        logger.info(f"Payment completed event processing finished: {payment_info}")
        
        return {
            'success': True,
            'message': 'Payment completed event processed successfully',
            'payment_info': payment_info,
            'save_result': save_result,
            'notification_result': notification_result
        }
        
    except Exception as e:
        logger.error(f"Payment completed event processing error: {str(e)}")
        return {
            'success': False,
            'message': f'Payment completed event processing error: {str(e)}'
        }

def save_payment_completion(payment_info: Dict[str, Any]) -> Dict[str, Any]:
    """
    Save payment completion information to database
    
    Args:
        payment_info (Dict[str, Any]): Payment information
        
    Returns:
        Dict[str, Any]: Save result
    """
    try:
        # Database connection (using existing database.py)
        import database
        
        conn = database.get_db_connection()
        cursor = conn.cursor()
        
        # Save to stripe_payments table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS stripe_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT,
                payment_intent_id TEXT,
                customer_email TEXT,
                amount REAL,
                currency TEXT,
                status TEXT,
                payment_timestamp TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        cursor.execute('''
            INSERT INTO stripe_payments 
            (session_id, payment_intent_id, customer_email, amount, currency, status, payment_timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (
            payment_info.get('session_id'),
            payment_info.get('payment_intent_id'),
            payment_info.get('customer_email'),
            payment_info.get('amount'),
            payment_info.get('currency'),
            payment_info.get('status'),
            payment_info.get('timestamp')
        ))
        
        conn.commit()
        conn.close()
        
        logger.info(f"Stripe payment information saved to database: {payment_info}")
        
        return {
            'success': True,
            'message': 'Successfully saved to database'
        }
        
    except Exception as e:
        logger.error(f"Payment information save error: {str(e)}")
        return {
            'success': False,
            'message': f'Database save error: {str(e)}'
        }

def send_payment_notification(payment_info: Dict[str, Any]) -> Dict[str, Any]:
    """
    Send payment completion notification (implement as needed)
    
    Args:
        payment_info (Dict[str, Any]): Payment information
        
    Returns:
        Dict[str, Any]: Notification result
    """
    try:
        # Add email notifications, Slack notifications, etc. here if needed
        logger.info(f"Payment completion notification: {payment_info}")
        
        # Currently notification functionality is not implemented, only log output
        return {
            'success': True,
            'message': 'Notification processing completed (currently log output only)'
        }
        
    except Exception as e:
        logger.error(f"Payment completion notification error: {str(e)}")
        return {
            'success': False,
            'message': f'Notification send error: {str(e)}'
        }

@stripe_webhook_bp.route('/stripe', methods=['POST'])
def handle_stripe_webhook():
    """
    Stripe Webhook endpoint
    """
    try:
        # Get request body and signature
        payload = request.get_data()
        signature = request.headers.get('Stripe-Signature', '')
        
        logger.info(f"Stripe Webhook received: signature={'present' if signature else 'missing'}")
        
        # Signature verification (required in production)
        if STRIPE_WEBHOOK_SECRET:
            if not verify_stripe_webhook_signature(payload, signature, STRIPE_WEBHOOK_SECRET):
                logger.error("Stripe Webhook signature verification failed")
                return jsonify({'error': 'Invalid signature'}), 400
        else:
            logger.warning("Skipping Stripe Webhook signature verification (STRIPE_WEBHOOK_SECRET not set)")
        
        # Parse event data
        try:
            event = json.loads(payload)
        except json.JSONDecodeError as e:
            logger.error(f"Stripe Webhook JSON parse failed: {str(e)}")
            return jsonify({'error': 'Invalid JSON'}), 400
        
        event_type = event.get('type')
        event_id = event.get('id')
        
        logger.info(f"Stripe Webhook event: {event_type} (ID: {event_id})")
        
        # Branch processing based on event type
        if event_type in ['checkout.session.completed', 'payment_intent.succeeded']:
            # Payment completed event
            result = process_payment_completed(event)
            
            if result.get('success'):
                logger.info(f"Stripe Webhook processing succeeded: {event_type}")
                return jsonify({'received': True, 'result': result}), 200
            else:
                logger.error(f"Stripe Webhook processing failed: {result.get('message')}")
                return jsonify({'error': result.get('message')}), 500
        
        elif event_type in ['payment_intent.payment_failed', 'checkout.session.expired']:
            # Payment failure/expired event
            logger.info(f"Stripe payment failure/expired event: {event_type}")
            return jsonify({'received': True, 'message': 'Payment failure logged'}), 200
        
        else:
            # Other events (currently ignored)
            logger.info(f"Stripe unsupported event: {event_type}")
            return jsonify({'received': True, 'message': 'Event type not handled'}), 200
    
    except Exception as e:
        logger.error(f"Stripe Webhook processing error: {str(e)}")
        return jsonify({'error': f'Webhook processing error: {str(e)}'}), 500

@stripe_webhook_bp.route('/stripe/test', methods=['POST'])
def test_stripe_webhook():
    """
    Stripe Webhook test endpoint (for development)
    """
    try:
        # Mock event data for testing
        test_event = {
            'type': 'checkout.session.completed',
            'id': 'evt_test_webhook',
            'data': {
                'object': {
                    'object': 'checkout.session',
                    'id': 'cs_test_session',
                    'customer_details': {
                        'email': 'test@example.com'
                    },
                    'amount_total': 10000,  # $100 (in cents)
                    'currency': 'USD',
                    'payment_status': 'paid'
                }
            }
        }
        
        result = process_payment_completed(test_event)
        
        logger.info("Stripe Webhook test execution completed")
        
        return jsonify({
            'test': True,
            'result': result
        }), 200
        
    except Exception as e:
        logger.error(f"Stripe Webhook test error: {str(e)}")
        return jsonify({'error': f'Test error: {str(e)}'}), 500
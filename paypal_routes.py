#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Route definitions for PayPal payment processing
Provides endpoints for payment completion and cancellation processing
"""

import os
import json
import logging
from datetime import datetime
from flask import Blueprint, request, render_template, redirect, url_for, jsonify, session, flash
from payment_status_checker import check_payment_status
from payment_status_updater import update_payment_status_by_order_id
from database import update_payment_status

# Logger configuration
logger = logging.getLogger(__name__)

# Create Blueprint
paypal_bp = Blueprint('paypal', __name__, url_prefix='/paypal')

@paypal_bp.route('/success', methods=['GET'])
def payment_success():
    """
    Redirect destination after PayPal payment completion
    Displays completion page after confirming payment is actually completed
    """
    try:
        # Get query parameters from PayPal
        token = request.args.get('token')
        order_id = request.args.get('token')  # PayPal includes order_id in token parameter
        
        if not order_id:
            # Try alternative method to extract order_id from URL
            payer_id = request.args.get('PayerID')
            if payer_id:
                # Search for order_id in processing history
                history = get_processing_history_by_order_id(token)
                if history:
                    order_id = history.get('order_id')
        
        if not order_id:
            logger.error("Payment completion page: order_id not found")
            return render_template('payment_error.html', 
                                  error_message="Order ID not found. Please contact administrator.",
                                  query_params=dict(request.args))
        
        # Check payment status
        logger.info(f"Checking payment status: order_id={order_id}")
        payment_status = check_payment_status(order_id)
        
        if payment_status == "COMPLETED":
            # Update database if payment is completed
            success, new_status, message = update_payment_status_by_order_id(order_id)
            
            if success:
                # Customer information to be implemented later
                customer_name = 'Customer'
                amount = 'Unknown'
                
                return render_template('payment_success.html', 
                                      order_id=order_id,
                                      customer_name=customer_name,
                                      amount=amount,
                                      payment_status=payment_status)
            else:
                logger.error(f"Payment status update failed: {message}")
                return render_template('payment_error.html', 
                                      error_message=f"Payment completed but system update failed: {message}",
                                      payment_status=payment_status,
                                      order_id=order_id)
        
        elif payment_status == "PENDING":
            # If payment is processing
            return render_template('payment_pending.html', 
                                  order_id=order_id,
                                  message="Payment is being processed. Please wait a moment.")
        
        else:
            # If payment failed or status is unknown
            logger.error(f"Payment failed or unknown status: {payment_status}, order_id={order_id}")
            return render_template('payment_error.html', 
                                  error_message=f"An issue occurred during payment processing. Status: {payment_status}",
                                  payment_status=payment_status,
                                  order_id=order_id)
    
    except Exception as e:
        logger.error(f"Error during payment completion page processing: {str(e)}", exc_info=True)
        return render_template('payment_error.html', 
                              error_message=f"An error occurred: {str(e)}",
                              query_params=dict(request.args))

@paypal_bp.route('/cancel', methods=['GET'])
def payment_cancel():
    """
    Redirect destination after PayPal payment cancellation
    """
    try:
        # Get query parameters from PayPal
        token = request.args.get('token')
        
        logger.info(f"Payment was cancelled: token={token}")
        
        # Customer information to be implemented later
        customer_name = 'Customer'
        
        return render_template('payment_cancel.html', 
                              token=token,
                              customer_name=customer_name)
    
    except Exception as e:
        logger.error(f"Error during payment cancellation page processing: {str(e)}", exc_info=True)
        return render_template('payment_error.html', 
                              error_message=f"An error occurred: {str(e)}",
                              query_params=dict(request.args))

@paypal_bp.route('/check_status/<order_id>', methods=['GET'])
def check_payment_status_api(order_id):
    """
    API to check payment status
    Called via Ajax from frontend to check payment state
    """
    try:
        if not order_id:
            return jsonify({
                'success': False,
                'message': 'Order ID not specified'
            }), 400
        
        # Check payment status
        payment_status = check_payment_status(order_id)
        
        # Update database
        if payment_status != "UNKNOWN":
            update_payment_status(order_id, payment_status)
        
        return jsonify({
            'success': True,
            'order_id': order_id,
            'status': payment_status,
            'timestamp': str(datetime.now())
        })
    
    except Exception as e:
        logger.error(f"Error during payment status check API processing: {str(e)}", exc_info=True)
        return jsonify({
            'success': False,
            'message': f'An error occurred: {str(e)}'
        }), 500

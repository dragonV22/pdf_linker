"""
API endpoint for updating payment statuses in individual history files

This file is imported and used in app.py.
"""

# Required imports
from flask import Flask, jsonify, request
import os
import re
import json
import logging

# update_history_payment_statuses_api endpoint
def register_update_history_api(app, admin_required, update_payment_status_by_order_id, logger):
    """
    Function to register API endpoint for updating payment statuses in individual history files in app.py
    """
    @app.route('/api/update_history_payment_statuses/<filename>', methods=['GET'])
    @admin_required
    def update_history_payment_statuses_api(filename):
        # API endpoint to update all incomplete payment statuses in a specific history file (admin only)
        try:
            # Validate filename
            if not re.match(r'^[\w\-\.]+\.json$', filename):
                logger.warning(f"Invalid filename format: {filename}")
                return jsonify({
                    'success': False,
                    'message': 'Invalid filename format'
                }), 400
                
            # Get history file path
            history_file_path = os.path.join(app.config['RESULTS_FOLDER'], filename)
            
            # Check if file exists
            if not os.path.exists(history_file_path):
                logger.warning(f"History file not found: {history_file_path}")
                return jsonify({
                    'success': False,
                    'message': 'History file not found'
                }), 404
                
            # Read history file
            try:
                with open(history_file_path, 'r', encoding='utf-8') as f:
                    history_data = json.load(f)
            except Exception as e:
                logger.error(f"History file read error: {str(e)}")
                return jsonify({
                    'success': False,
                    'message': f'Failed to read history file: {str(e)}'
                }), 500
                
            # Collect PayPal order IDs to update
            order_ids = []
            for item in history_data.get('items', []):
                if item.get('paypal_order_id') and item.get('payment_status') not in ['COMPLETED', 'REFUNDED', 'CANCELLED']:
                    order_ids.append(item.get('paypal_order_id'))
            
            if not order_ids:
                logger.info(f"No order IDs to update: {filename}")
                return jsonify({
                    'success': True,
                    'updated_count': 0,
                    'message': 'No order IDs to update'
                })
            
            # Update payment status for each order ID
            updated_count = 0
            error_count = 0
            
            for order_id in order_ids:
                try:
                    success, new_status, message = update_payment_status_by_order_id(order_id)
                    if success:
                        updated_count += 1
                    else:
                        error_count += 1
                        logger.warning(f"Failed to update order ID {order_id}: {message}")
                except Exception as e:
                    error_count += 1
                    logger.error(f"Exception occurred while updating order ID {order_id}: {str(e)}")
            
            logger.info(f"Payment status update completed for history file {filename}: updated={updated_count} items, errors={error_count} items")
            return jsonify({
                'success': True,
                'updated_count': updated_count,
                'error_count': error_count,
                'message': f'Updated {updated_count} payment statuses. Errors: {error_count} items'
            })
        
        except Exception as e:
            logger.error(f"History file payment status update API exception: {str(e)}")
            return jsonify({
                'success': False,
                'message': f'Error: {str(e)}'
            }), 500
    
    return update_history_payment_statuses_api

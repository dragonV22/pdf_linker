from flask import Blueprint, jsonify, session, request
import os
import json
import logging
from paypal_utils import cancel_order
from flask import current_app

# Log configuration
logger = logging.getLogger(__name__)

# Create Blueprint
history_bp = Blueprint('history', __name__)

@history_bp.route('/delete_all_with_paypal', methods=['POST'])
def delete_all_with_paypal():
    """
    Endpoint to delete all history files and related PayPal order information
    Only accessible by administrators or paid members
    """
    try:
        # Administrator privilege check
        is_admin = session.get('admin_logged_in', False)
        is_paid_member = session.get('is_paid_member', False)
        
        if not (is_admin or is_paid_member):
            logger.warning(f"Unauthorized user attempted to delete all history: {session.get('user_id', 'unknown')}")
            return jsonify({"success": False, "error": "You do not have permission to perform this operation. Only administrators or paid members can access this."}), 403
        
        # History file storage directory
        app = current_app
        base_dir = os.path.dirname(os.path.abspath(__file__))
        results_folder = app.config.get('RESULTS_FOLDER', os.path.join(base_dir, 'results'))
        
        # Search for all JSON files in history directory
        deleted_files = []
        paypal_orders = []
        
        # Check if directory exists
        if os.path.exists(results_folder) and os.path.isdir(results_folder):
            for filename in os.listdir(results_folder):
                if filename.endswith('.json'):
                    file_path = os.path.join(results_folder, filename)
                    
                    # Collect PayPal order IDs
                    try:
                        with open(file_path, 'r', encoding='utf-8') as f:
                            data = json.load(f)
                            for entry in data:
                                if isinstance(entry, dict) and 'paypal_order_id' in entry and entry['paypal_order_id']:
                                    paypal_orders.append(entry['paypal_order_id'])
                    except Exception as e:
                        logger.error(f"History file read error: {str(e)}, file: {file_path}")
                    
                    # Delete file
                    try:
                        os.remove(file_path)
                        deleted_files.append(filename)
                        logger.info(f"Deleted history file: {file_path}")
                    except Exception as e:
                        logger.error(f"History file deletion error: {str(e)}, file: {file_path}")
        
        # Attempt to cancel PayPal orders
        cancelled_orders = []
        for order_id in paypal_orders:
            try:
                # Get user ID
                user_id = 'admin' if session.get('admin_logged_in', False) else session.get('user_id', session.sid)
                
                # Cancel order
                success = cancel_order(order_id, user_id=user_id)
                if success:
                    cancelled_orders.append(order_id)
                    logger.info(f"Cancelled PayPal order: {order_id}")
                else:
                    logger.warning(f"Failed to cancel PayPal order: {order_id}")
            except Exception as e:
                logger.error(f"PayPal order cancellation error: {str(e)}, order ID: {order_id}")
        
        # 結果を返す
        return jsonify({
            "success": True,
            "deleted_files": deleted_files,
            "deleted_files_count": len(deleted_files),
            "cancelled_orders": cancelled_orders,
            "cancelled_orders_count": len(cancelled_orders),
            "failed_orders_count": len(paypal_orders) - len(cancelled_orders)
        })
        
    except Exception as e:
        logger.error(f"全履歴削除処理中にエラーが発生: {str(e)}")
        return jsonify({"success": False, "error": f"処理中にエラーが発生しました: {str(e)}"}), 500

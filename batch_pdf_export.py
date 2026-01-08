#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Batch PDF export functionality for PDF PayPal System
"""

import os
import json
import uuid
import logging
from datetime import datetime
from io import BytesIO
from xhtml2pdf import pisa
from PyPDF2 import PdfMerger
from flask import make_response, jsonify, render_template, abort

# Configure logging
logger = logging.getLogger(__name__)

def export_batch_pdf(app, filename):
    """
    Export multiple payment results from history file as a combined PDF
    
    Args:
        app: Flask application instance
        filename: History file name
        
    Returns:
        PDF file response
    """
    try:
        # Validate filename for security
        if '..' in filename or filename.startswith('/'):
            logger.warning(f"Invalid file path: {filename}")
            return jsonify({"error": "Invalid file path"}), 404
            
        # Get base directory
        base_dir = os.path.dirname(os.path.abspath(__file__))
        results_folder = os.path.join(base_dir, 'results')
        file_path = os.path.join(results_folder, filename)
        
        logger.info(f"File path: {file_path}")
        logger.info(f"File exists: {os.path.exists(file_path)}")
        
        if not os.path.exists(file_path):
            logger.warning(f"History file does not exist: {file_path}")
            return jsonify({"error": "History file does not exist"}), 404
        
        # Read file content
        with open(file_path, 'r', encoding='utf-8') as f:
            file_content = f.read()
            logger.info(f"File content (first 200 characters): {file_content[:200]}...")
            data = json.loads(file_content)
        
        # Get date
        date = filename.replace('payment_links_', '').replace('.json', '')
        
        # Check data structure and process appropriately
        logger.info(f"Data type: {type(data)}, Data content: {str(data)[:200]}...")
        
        if isinstance(data, dict) and 'results' in data:
            # Use list in 'results' key if present
            items = data['results']
            logger.info(f"Retrieved {len(items)} items from 'results' key")
        elif isinstance(data, list):
            # Use data as-is if it's a list
            items = data
            logger.info(f"Retrieved {len(items)} items from list")
        else:
            # Treat as empty list if neither
            logger.warning(f"Invalid data format: {type(data)}")
            items = []
        
        # Extract only completed payments
        completed_payments = []
        for i, item in enumerate(items):
            # Check if dictionary type
            if not isinstance(item, dict):
                logger.warning(f"Invalid item format (index {i}): {type(item)}")
                continue
                
            # Check payment_status field
            payment_status = item.get('payment_status')
            logger.info(f"Item {i}: payment_status = {payment_status}, keys = {list(item.keys())}")
            if payment_status == "COMPLETED":
                logger.info(f"Adding completed payment: {item.get('customer') or item.get('顧客名', 'Unknown')}")
                completed_payments.append(item)
        
        if not completed_payments:
            logger.warning(f"No completed payments found: {filename}")
            return jsonify({"error": "No completed payments found"}), 404
        
        # Create PyPDF2 PdfMerger to combine multiple PDFs
        merger = PdfMerger()
        
        # Generate and combine PDF for each payment
        for payment in completed_payments:
            # Get current date and time
            current_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            
            # Get payment information
            # Extract order_id from payment link
            payment_link = payment.get('payment_link') or payment.get('決済リンク', '')
            if payment_link and 'token=' in payment_link:
                order_id = payment_link.split('token=')[1].split('&')[0]
            else:
                order_id = payment.get('order_id', f"ORDER-{uuid.uuid4().hex[:8].upper()}")
            
            # Get customer name and amount (support both Japanese and English field names)
            customer_name = payment.get('formatted_customer') or payment.get('customer') or payment.get('顧客名', '')
            amount = payment.get('formatted_amount') or payment.get('amount') or payment.get('金額', '')
            
            # Render HTML template
            html_content = render_template('payment_result.html', 
                                          result="success", 
                                          status="COMPLETED", 
                                          order_id=order_id, 
                                          current_time=current_time,
                                          is_pdf_export=True,
                                          customer_name=customer_name,
                                          amount=amount)
            
            # Create memory buffer to store PDF file
            pdf_buffer = BytesIO()
            
            # Generate PDF from HTML
            pisa_status = pisa.CreatePDF(html_content, dest=pdf_buffer)
            
            # Check if PDF generation succeeded
            if pisa_status.err:
                logger.error(f"Error occurred during PDF generation: {pisa_status.err}")
                continue
            
            # Move to beginning of buffer
            pdf_buffer.seek(0)
            
            # Add PDF to merger
            merger.append(pdf_buffer)
        
        # Create memory buffer to store combined PDF
        output_buffer = BytesIO()
        
        # Combine PDFs
        merger.write(output_buffer)
        merger.close()
        
        # Move to beginning of buffer
        output_buffer.seek(0)
        
        # Create response
        response = make_response(output_buffer.getvalue())
        response.headers['Content-Type'] = 'application/pdf'
        response.headers['Content-Disposition'] = f'attachment; filename=payment-receipts-{date}.pdf'
        
        logger.info(f"Batch PDF export completed: {filename}, {len(completed_payments)} items")
        return response
        
    except Exception as e:
        logger.error(f"Error occurred during batch PDF export: {str(e)}")
        return jsonify({"error": str(e)}), 500

# Helper function to add route to Flask application
def register_batch_export_route(app):
    @app.route('/batch_export/<filename>')
    def batch_export(filename):
        return export_batch_pdf(app, filename)

#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Command-line tool for batch PDF export functionality
This script can be run directly to generate batch PDFs from history JSON files
"""

import os
import json
import uuid
import logging
import argparse
from datetime import datetime
from io import BytesIO
from xhtml2pdf import pisa
from PyPDF2 import PdfMerger
from jinja2 import Environment, FileSystemLoader

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

def render_template(template_name, **context):
    """
    Render Jinja2 template
    Includes mock Flask functions
    """
    base_dir = os.path.dirname(os.path.abspath(__file__))
    template_dir = os.path.join(base_dir, 'templates')
    env = Environment(loader=FileSystemLoader(template_dir))
    
    # Mock Flask functions
    def mock_url_for(endpoint, **kwargs):
        if endpoint == 'index':
            return '/'
        elif endpoint == 'static':
            return f"/static/{kwargs.get('filename', '')}"
        else:
            return f"/{endpoint}"
    
    # Add global functions
    env.globals['url_for'] = mock_url_for
    
    template = env.get_template(template_name)
    return template.render(**context)

def export_batch_pdf(filename, output_filename=None):
    """
    Export multiple payment results from history file as a combined PDF
    
    Args:
        filename: History file name
        output_filename: Output file name
        
    Returns:
        Path to generated PDF file
    """
    try:
        # Validate filename for security
        if '..' in filename or filename.startswith('/'):
            logger.warning(f"Invalid file path: {filename}")
            return None
            
        # Create file path candidates
        base_dir = os.path.dirname(os.path.abspath(__file__))
        path_candidates = [
            # If specified as absolute path
            filename if os.path.isabs(filename) else None,
            # Relative path from base directory
            os.path.join(base_dir, filename),
            # File in results folder
            os.path.join(base_dir, 'results', filename),
            # Relative path from current directory
            os.path.join(os.getcwd(), filename),
            # File in results folder of current directory
            os.path.join(os.getcwd(), 'results', filename),
        ]
        
        # Exclude None
        path_candidates = [p for p in path_candidates if p]
        
        # Find path where file exists
        file_path = None
        for path in path_candidates:
            logger.info(f"Checking file path: {path}")
            if os.path.exists(path):
                file_path = path
                logger.info(f"File found: {file_path}")
                break
        
        if not file_path:
            logger.warning(f"History file not found: {filename}")
            return None
        
        # Read file content
        with open(file_path, 'r', encoding='utf-8') as f:
            file_content = f.read()
            logger.info(f"File content (first 200 characters): {file_content[:200]}...")
            data = json.loads(file_content)
        
        # Get date
        date_str = os.path.basename(filename).replace('payment_links_', '').replace('.json', '')
        if not date_str or not date_str[0].isdigit():
            date_str = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        # Check data structure and process appropriately
        logger.info(f"Data type: {type(data)}, Keys: {list(data.keys()) if isinstance(data, dict) else 'list'}")
        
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
            return None
        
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
        
        # Determine output filename
        if not output_filename:
            output_filename = f"payment-receipts-{date_str}.pdf"
        
        # Create output directory
        output_dir = os.path.join(base_dir, 'exports')
        os.makedirs(output_dir, exist_ok=True)
        
        # Create output file path
        output_path = os.path.join(output_dir, output_filename)
        
        # Combine and save PDF
        with open(output_path, 'wb') as f:
            merger.write(f)
        merger.close()
        
        logger.info(f"Batch PDF export completed: {output_path}, {len(completed_payments)} items")
        return output_path
        
    except Exception as e:
        logger.error(f"Error occurred during batch PDF export: {str(e)}")
        import traceback
        logger.error(traceback.format_exc())
        return None

def main():
    """
    Entry point for command-line execution
    """
    parser = argparse.ArgumentParser(description='Tool to export multiple payment results from history file as a combined PDF')
    parser.add_argument('filename', help='History JSON file name')
    parser.add_argument('-o', '--output', help='Output file name')
    args = parser.parse_args()
    
    output_path = export_batch_pdf(args.filename, args.output)
    if output_path:
        print(f"PDF file generated: {output_path}")
    else:
        print("Failed to generate PDF file")
        exit(1)

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Local development application
Test in local environment using Firebase Emulator
"""

import os
import sys
import json
import logging
from datetime import datetime
from flask import Flask, request, jsonify, render_template_string, send_from_directory
from werkzeug.utils import secure_filename
import tempfile

# Import existing modules
try:
    from config_manager import get_config
    from customer_extractor import extract_customer
    from amount_extractor import extract_invoice_amount
    import paypal_utils
    import stripe_utils
except ImportError as e:
    print(f"Existing module import error: {e}")
    print("Using Firebase version modules")

# Log configuration
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Flask app
app = Flask(__name__)
app.secret_key = 'local-dev-secret-key'

# Local settings (load from environment variables or config file)
def get_local_config():
    """Get local development settings"""
    config_path = 'config.json'
    if os.path.exists(config_path):
        with open(config_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    
    # Default settings
    return {
        'paypal_mode': 'sandbox',
        'paypal_client_id': os.environ.get('PAYPAL_CLIENT_ID', ''),
        'paypal_client_secret': os.environ.get('PAYPAL_CLIENT_SECRET', ''),
        'stripe_secret_key': os.environ.get('STRIPE_SECRET_KEY', ''),
        'stripe_publishable_key': os.environ.get('STRIPE_PUBLISHABLE_KEY', ''),
        'default_currency': 'USD',
        'default_amount': 1000,
    }

# Load settings
config = get_local_config()

@app.route('/')
def index():
    """Main page"""
    return render_template_string("""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>PDF PayPal System - Local Development Version</title>
    <style>
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            max-width: 800px;
            margin: 0 auto;
            padding: 20px;
            background-color: #f5f5f5;
        }
        .container {
            background: white;
            padding: 30px;
            border-radius: 10px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
        }
        h1 {
            color: #333;
            text-align: center;
            margin-bottom: 30px;
        }
        .dev-notice {
            background: #fff3cd;
            border: 1px solid #ffeaa7;
            padding: 15px;
            border-radius: 5px;
            margin-bottom: 20px;
            text-align: center;
        }
        .upload-area {
            border: 2px dashed #ddd;
            border-radius: 10px;
            padding: 40px;
            text-align: center;
            margin: 20px 0;
            background-color: #fafafa;
        }
        .form-group {
            margin: 20px 0;
        }
        label {
            display: block;
            margin-bottom: 5px;
            color: #555;
            font-weight: bold;
        }
        input, select {
            width: 100%;
            padding: 10px;
            border: 1px solid #ddd;
            border-radius: 5px;
            font-size: 16px;
        }
        button {
            background-color: #007cba;
            color: white;
            padding: 12px 24px;
            border: none;
            border-radius: 5px;
            cursor: pointer;
            font-size: 16px;
            margin: 10px 5px;
        }
        button:hover {
            background-color: #005a87;
        }
        button:disabled {
            background-color: #ccc;
            cursor: not-allowed;
        }
        .results {
            margin-top: 30px;
            display: none;
        }
        .payment-link {
            background: #e8f5e8;
            padding: 15px;
            border-radius: 5px;
            margin: 10px 0;
            border-left: 4px solid #28a745;
        }
        .error {
            background: #f8d7da;
            color: #721c24;
            padding: 15px;
            border-radius: 5px;
            margin: 10px 0;
            border-left: 4px solid #dc3545;
        }
    </style>
</head>
<body>
    <div class="container">
        <h1>PDF PayPal System</h1>
        <div class="dev-notice">
            <strong>🛠️ Local Development Version</strong><br>
            This version is for local development and testing
        </div>

        <form id="uploadForm" enctype="multipart/form-data">
            <div class="upload-area" onclick="document.getElementById('fileInput').click()">
                <p>Click to select PDF file</p>
                <input type="file" id="fileInput" name="file" accept=".pdf" style="display: none;">
            </div>

            <div class="form-group">
                <label for="paymentProvider">Payment Method</label>
                <select id="paymentProvider" name="payment_provider" required>
                    <option value="stripe">Stripe</option>
                    <option value="paypal">PayPal</option>
                </select>
            </div>

            <div class="form-group">
                <label for="currency">Currency</label>
                <select id="currency" name="currency" required>
                    <option value="USD">USD (Japanese Yen)</option>
                    <option value="USD">USD (US Dollar)</option>
                </select>
            </div>

            <div class="form-group">
                <label for="defaultAmount">Default Amount</label>
                <input type="number" id="defaultAmount" name="default_amount" min="1" value="1000" required>
            </div>

            <button type="submit" id="processBtn">Start PDF Processing</button>
        </form>

        <div id="results" class="results">
            <h2>Processing Results</h2>
            <div id="resultContent"></div>
        </div>
    </div>

    <script>
        const fileInput = document.getElementById('fileInput');
        const uploadForm = document.getElementById('uploadForm');
        const results = document.getElementById('results');
        const resultContent = document.getElementById('resultContent');

        fileInput.addEventListener('change', function() {
            const file = this.files[0];
            if (file) {
                document.querySelector('.upload-area p').textContent = `Selected file: ${file.name}`;
            }
        });

        uploadForm.addEventListener('submit', async function(e) {
            e.preventDefault();
            
            const formData = new FormData(this);
            const processBtn = document.getElementById('processBtn');
            
            if (!fileInput.files[0]) {
                alert('Please select a PDF file');
                return;
            }

            processBtn.disabled = true;
            processBtn.textContent = 'Processing...';
            results.style.display = 'none';

            try {
                const response = await fetch('/api/process-pdf', {
                    method: 'POST',
                    body: formData
                });

                const data = await response.json();
                
                if (data.success) {
                    showResults(data);
                } else {
                    showError(data.error || 'Processing failed');
                }

            } catch (error) {
                console.error('Processing error:', error);
                showError('An error occurred during processing: ' + error.message);
            } finally {
                processBtn.disabled = false;
                processBtn.textContent = 'Start PDF Processing';
            }
        });

        function showResults(data) {
            results.style.display = 'block';
            resultContent.innerHTML = '';

            if (data.payments && data.payments.length > 0) {
                data.payments.forEach((payment, index) => {
                    const paymentDiv = document.createElement('div');
                    paymentDiv.className = 'payment-link';
                    paymentDiv.innerHTML = `
                        <h3>Payment Link ${index + 1}</h3>
                        <p><strong>Customer:</strong> ${payment.customer || 'Unknown'}</p>
                        <p><strong>Amount:</strong> ${payment.amount} ${payment.currency}</p>
                        <p><strong>Payment Method:</strong> ${payment.provider}</p>
                        <p><a href="${payment.link}" target="_blank" style="color: #007cba;">Open Payment Page</a></p>
                    `;
                    resultContent.appendChild(paymentDiv);
                });
            } else {
                showError('Payment links were not generated');
            }
        }

        function showError(message) {
            results.style.display = 'block';
            resultContent.innerHTML = `<div class="error">${message}</div>`;
        }
    </script>
</body>
</html>
    """)

@app.route('/api/process-pdf', methods=['POST'])
def process_pdf():
    """PDF processing API (local version)"""
    try:
        if 'file' not in request.files:
            return jsonify({'success': False, 'error': 'No file selected'})
        
        file = request.files['file']
        if file.filename == '':
            return jsonify({'success': False, 'error': 'No file selected'})
        
        if not file.filename.lower().endswith('.pdf'):
            return jsonify({'success': False, 'error': 'Please select a PDF file'})
        
        # Get form data
        payment_provider = request.form.get('payment_provider', 'stripe')
        currency = request.form.get('currency', 'USD')
        default_amount = int(request.form.get('default_amount', 1000))
        
        # Save to temporary file
        with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as tmp_file:
            file.save(tmp_file.name)
            temp_path = tmp_file.name
        
        try:
            # PDF processing (using existing logic)
            results = process_pdf_file(temp_path, payment_provider, currency, default_amount)
            return jsonify({
                'success': True,
                'payments': results
            })
            
        finally:
            # Delete temporary file
            if os.path.exists(temp_path):
                os.unlink(temp_path)
        
    except Exception as e:
        logger.error(f"PDF processing error: {str(e)}")
        return jsonify({'success': False, 'error': str(e)})

def process_pdf_file(pdf_path, payment_provider, currency, default_amount):
    """PDF file processing (simplified version)"""
    try:
        # Use existing extraction logic (with error handling)
        customer_info = "Test Customer"  # Default value
        amount = default_amount  # Default value
        
        # Use existing modules if available
        try:
            customer_info = extract_customer(pdf_path)
            if not customer_info:
                customer_info = "Unknown Customer"
        except Exception as e:
            logger.warning(f"Customer extraction error: {e}")
        
        try:
            extracted_amount = extract_invoice_amount(pdf_path)
            if extracted_amount and extracted_amount > 0:
                amount = extracted_amount
        except Exception as e:
            logger.warning(f"Amount extraction error: {e}")
        
        # Generate payment link (mock version)
        if payment_provider == 'stripe':
            payment_link = f"https://checkout.stripe.com/pay/test#{amount}_{currency}"
        else:  # paypal
            payment_link = f"https://www.sandbox.paypal.com/cgi-bin/webscr?amount={amount}&currency_code={currency}"
        
        return [{
            'customer': customer_info,
            'amount': amount,
            'currency': currency,
            'provider': payment_provider,
            'link': payment_link
        }]
        
    except Exception as e:
        logger.error(f"PDF processing error: {str(e)}")
        raise

@app.route('/health')
def health_check():
    """Health check"""
    return jsonify({
        'status': 'healthy',
        'timestamp': datetime.now().isoformat(),
        'version': 'local-dev'
    })

@app.route('/config')
def show_config():
    """Endpoint for configuration check"""
    safe_config = config.copy()
    # Mask sensitive information
    for key in ['paypal_client_secret', 'stripe_secret_key']:
        if key in safe_config and safe_config[key]:
            safe_config[key] = '*' * 10
    
    return jsonify(safe_config)

if __name__ == '__main__':
    print("🚀 Starting local development server...")
    print("📋 Configuration check: http://localhost:5000/config")
    print("🏥 Health check: http://localhost:5000/health")
    print("📄 Main page: http://localhost:5000")
    
    app.run(debug=True, host='0.0.0.0', port=5000)
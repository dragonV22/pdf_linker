import os
import pdfplumber
import requests
import json
import csv
import logging
from datetime import datetime
from dotenv import load_dotenv
from extractors import extract_amount_and_customer, ExtractionResult

# Logger configuration
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

PDF_DIR = "pdfs"
RESULTS_DIR = "results"

load_dotenv()
PAYPAL_CLIENT_ID = os.getenv("PAYPAL_CLIENT_ID")
PAYPAL_CLIENT_SECRET = os.getenv("PAYPAL_CLIENT_SECRET")
PAYPAL_MODE = os.getenv("PAYPAL_MODE", "sandbox")

# PayPal API base URL (changes based on mode)
API_BASE = "https://api-m.sandbox.paypal.com" if PAYPAL_MODE == "sandbox" else "https://api-m.paypal.com"

def extract_text_from_pdf(pdf_path: str) -> str:
    """Extract text from PDF"""
    with pdfplumber.open(pdf_path) as pdf:
        return "\n".join(page.extract_text() or '' for page in pdf.pages)

def get_paypal_access_token() -> str:
    """Get PayPal API access token"""
    url = f"{API_BASE}/v1/oauth2/token"
    headers = {
        "Accept": "application/json",
        "Accept-Language": "en_US"
    }
    data = {"grant_type": "client_credentials"}
    response = requests.post(
        url, 
        auth=(PAYPAL_CLIENT_ID, PAYPAL_CLIENT_SECRET),
        headers=headers,
        data=data
    )
    response.raise_for_status()
    return response.json()["access_token"]

def create_paypal_payment_link(amount: int, currency: str = "USD", description: str = "") -> str:
    """Create PayPal payment link"""
    access_token = get_paypal_access_token()
    url = f"{API_BASE}/v2/checkout/orders"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {access_token}"
    }
    payload = {
        "intent": "CAPTURE",
        "purchase_units": [
            {
                "amount": {
                    "currency_code": currency,
                    "value": str(amount)
                },
                "description": description[:127] if description else "PDF Payment"
            }
        ],
        "application_context": {
            "return_url": "https://example.com/return",
            "cancel_url": "https://example.com/cancel"
        }
    }
    response = requests.post(url, headers=headers, json=payload)
    response.raise_for_status()
    response_data = response.json()
    
    # Search for link
    for link in response_data["links"]:
        if link["rel"] == "approve":
            return link["href"]
    
    # If link not found
    return "Could not retrieve link"

def save_to_csv(results):
    """Save processing results to CSV file"""
    if not os.path.exists(RESULTS_DIR):
        os.makedirs(RESULTS_DIR)
        
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = os.path.join(RESULTS_DIR, f"payment_links_{timestamp}.csv")
    
    with open(filename, 'w', newline='', encoding='utf-8-sig') as csvfile:
        fieldnames = ['Filename', 'Customer Name', 'Amount', 'Payment Link', 'Processing Date']
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()
        for result in results:
            writer.writerow(result)
    
    return filename

def main():
    if not PAYPAL_CLIENT_ID or not PAYPAL_CLIENT_SECRET:
        logger.error("PayPal API keys are not set. Please check the .env file.")
        return
        
    if not os.path.exists(PDF_DIR):
        logger.info(f"{PDF_DIR} folder does not exist. Creating it.")
        os.makedirs(PDF_DIR)
        logger.info(f"Please place PDF files in the {PDF_DIR} folder and run again.")
        return
        
    pdf_files = [f for f in os.listdir(PDF_DIR) if f.lower().endswith('.pdf')]
    if not pdf_files:
        logger.warning("No PDF files found.")
        return
        
    results = []
    for pdf_file in pdf_files:
        pdf_path = os.path.join(PDF_DIR, pdf_file)
        logger.info(f"\n--- Processing: {pdf_file} ---")
        
        # Extract text from PDF
        text = extract_text_from_pdf(pdf_path)
        logger.info(f"Text extraction completed: {len(text)} characters")
        
        # Extract customer name and amount (using named tuple)
        extraction_result = extract_amount_and_customer(text)
        customer_name = extraction_result.customer
        amount = extraction_result.amount
        
        if not amount:
            logger.warning("Warning: Could not automatically detect amount. Using default value.")
            amount = 1000  # Default amount
        
        customer_display = customer_name if customer_name else "Unknown"
        logger.info(f"Customer name: {customer_display}")
        logger.info(f"Amount: {amount} yen")
        
        # Create payment link
        description = f"{customer_display if customer_display != 'Unknown' else ''} {pdf_file}".strip()
        try:
            payment_url = create_paypal_payment_link(amount, "USD", description)
            logger.info(f"Payment link generation completed: {payment_url}")
            status = "Success"
        except Exception as e:
            payment_url = "Error: " + str(e)
            logger.error(f"Payment link generation failed: {str(e)}")
            status = "Failed"
        
        # Record results
        results.append({
            'Filename': pdf_file,
            'Customer Name': customer_display,
            'Amount': amount,
            'Payment Link': payment_url,
            'Processing Date': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        })
    
    # Save results to CSV
    if results:
        csv_path = save_to_csv(results)
        logger.info(f"\nProcessing results saved to CSV: {csv_path}")
        logger.info(f"Processed PDFs: {len(results)} files")

if __name__ == "__main__":
    main()

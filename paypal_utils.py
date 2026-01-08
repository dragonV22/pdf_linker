import os
import time
import json
import logging
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# Logger configuration
logger = logging.getLogger(__name__)

# PayPal token cache
_paypal_token_cache = {
    "token": "",
    "expires_at": 0
}

def get_api_base():
    """
    Get PayPal API base URL
    
    Returns:
        str: PayPal API base URL
    """
    from config_manager import get_config
    
    try:
        # Get PayPal mode from settings
        config = get_config()
        paypal_mode = config.get('paypal_mode', 'sandbox')
        
        # Normalize mode
        if paypal_mode.lower() not in ['sandbox', 'live']:
            logger.warning(f"Invalid PayPal mode: {paypal_mode}. Using sandbox.")
            paypal_mode = 'sandbox'
        else:
            paypal_mode = paypal_mode.lower()
        
        # Return base URL according to mode
        if paypal_mode == 'sandbox':
            return "https://api-m.sandbox.paypal.com"
        else:
            return "https://api-m.paypal.com"
    
    except Exception as e:
        # Log exception and return default value
        logger.error(f"PayPal API base URL retrieval error: {str(e)}")
        return "https://api-m.sandbox.paypal.com"  # Safe default value

def get_paypal_access_token(client_id=None, client_secret=None, paypal_mode=None):
    """
    Get PayPal API access token
    Implements caching and retry logic
    
    Args:
        client_id (str, optional): PayPal Client ID. If not specified, retrieved from settings
        client_secret (str, optional): PayPal Client Secret. If not specified, retrieved from settings
        paypal_mode (str, optional): PayPal mode ('sandbox' or 'live'). If not specified, retrieved from settings
    
    Returns:
        str: PayPal access token, None if retrieval fails
    """
    global _paypal_token_cache
    
    # Get current time (always get it for later use)
    current_time = time.time()
    
    # Use cache only if arguments are not specified
    if client_id is None and client_secret is None:
        # Reuse cached token if available and within expiration time
        if _paypal_token_cache["token"] and current_time < _paypal_token_cache["expires_at"]:
            remaining_time = int(_paypal_token_cache["expires_at"] - current_time)
            logger.debug(f"Using cached PayPal token. Remaining validity: {remaining_time} seconds")
            return _paypal_token_cache["token"]
    
    # Get credentials from settings if not specified in arguments
    if client_id is None or client_secret is None:
        from config_manager import get_config
        config = get_config()
        if client_id is None:
            client_id = config.get('client_id', '')
            # Also check old format key name
            if not client_id:
                client_id = config.get('paypal_client_id', '')
        if client_secret is None:
            client_secret = config.get('client_secret', '')
            # Also check old format key name
            if not client_secret:
                client_secret = config.get('paypal_client_secret', '')
    
    if not client_id or not client_secret:
        logger.warning("PayPal Client ID or Client Secret is not set")
        return None
    
    # Get API base URL
    if paypal_mode:
        # Determine API base URL based on specified mode
        if paypal_mode.lower() == 'sandbox':
            api_base = "https://api-m.sandbox.paypal.com"
        else:
            api_base = "https://api-m.paypal.com"
    else:
        # Get from settings if mode is not specified
        api_base = get_api_base()
    
    # Retry configuration
    max_retries = 3
    retry_count = 0
    retry_delay = 1  # Initial retry delay (seconds)
    
    while retry_count < max_retries:
        try:
            # Get access token
            token_url = f"{api_base}/v1/oauth2/token"
            token_headers = {
                "Accept": "application/json",
                "Accept-Language": "en_US"
            }
            token_data = {"grant_type": "client_credentials"}
            
            logger.info(f"Starting PayPal access token retrieval: {token_url} (attempt: {retry_count + 1}/{max_retries})")
            
            # Session configuration (timeout, retry)
            session = requests.Session()
            retry_strategy = Retry(
                total=2,  # Connection-level retry
                backoff_factor=0.5,
                status_forcelist=[429, 500, 502, 503, 504]
            )
            adapter = HTTPAdapter(max_retries=retry_strategy)
            session.mount("http://", adapter)
            session.mount("https://", adapter)
            
            # Token retrieval request
            token_response = session.post(
                token_url,
                auth=(client_id, client_secret),
                headers=token_headers,
                data=token_data,
                timeout=(5, 15)  # Connection timeout 5 seconds, read timeout 15 seconds
            )
            
            # Check response code
            if token_response.status_code == 200:
                try:
                    token_data = token_response.json()
                    if "access_token" in token_data:
                        access_token = token_data["access_token"]
                        # Calculate token expiration (default 3600 seconds, subtract 60 seconds as buffer)
                        expires_in = token_data.get("expires_in", 3600) - 60
                        
                        # Update cache
                        _paypal_token_cache = {
                            "token": access_token,
                            "expires_at": current_time + expires_in
                        }
                        
                        logger.info(f"PayPal access token retrieved successfully. Validity period: {expires_in} seconds")
                        return access_token
                    else:
                        logger.error(f"PayPal token response does not contain access_token: {token_data}")
                except json.JSONDecodeError as e:
                    logger.error(f"PayPal token response JSON parsing error: {str(e)}")
            else:
                # Log error details
                error_msg = f"PayPal token retrieval error: status={token_response.status_code}"
                try:
                    error_details = token_response.json()
                    if 'error' in error_details:
                        error_msg += f", error: {error_details['error']}"
                    if 'error_description' in error_details:
                        error_msg += f", details: {error_details['error_description']}"
                except:
                    error_msg += f", response: {token_response.text}"
                logger.error(error_msg)
            
            # Retry
            retry_count += 1
            if retry_count < max_retries:
                # Exponential backoff (gradually increase retry interval)
                wait_time = retry_delay * (2 ** (retry_count - 1))
                logger.info(f"PayPal token retrieval retry {retry_count}/{max_retries}. Retrying in {wait_time} seconds...")
                time.sleep(wait_time)
        
        except requests.exceptions.RequestException as e:
            logger.error(f"Network error during PayPal token retrieval: {str(e)}")
            retry_count += 1
            if retry_count < max_retries:
                wait_time = retry_delay * (2 ** (retry_count - 1))
                logger.info(f"PayPal token retrieval retry {retry_count}/{max_retries}. Retrying in {wait_time} seconds...")
                time.sleep(wait_time)
        except Exception as e:
            logger.error(f"Unexpected error during PayPal token retrieval: {str(e)}")
            retry_count += 1
            if retry_count < max_retries:
                wait_time = retry_delay * (2 ** (retry_count - 1))
                logger.info(f"PayPal token retrieval retry {retry_count}/{max_retries}. Retrying in {wait_time} seconds...")
                time.sleep(wait_time)
    
    logger.error(f"PayPal access token retrieval failed: exceeded maximum retry count ({max_retries})")
    return None

def cancel_paypal_order(api_base, order_id, headers):
    """
    Function to cancel PayPal order
    
    Args:
        api_base: PayPal API base URL
        order_id: ID of order to cancel
        headers: Request headers (including authentication token)
        
    Returns:
        bool: True on successful cancellation, False on failure
    """
    # Set maximum 3 retries
    max_retries = 3
    retry_count = 0
    cancel_success = False
    
    logger.info(f"Executing PayPal order cancellation: {order_id}")
    
    # Configure HTTP retry using session
    session = requests.Session()
    retry_strategy = Retry(
        total=2,  # Connection-level retry
        backoff_factor=0.5,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["POST"]
    )
    adapter = HTTPAdapter(max_retries=retry_strategy)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    
    while retry_count < max_retries and not cancel_success:
        try:
            # Correct endpoint and method to cancel PayPal order
            # In PayPal Orders API v2, to cancel an order, call actions/void with POST method
            cancel_url = f"{api_base}/v2/checkout/orders/{order_id}/void"
            # Request body not needed
            cancel_response = session.post(cancel_url, headers=headers, timeout=15)
            
            if cancel_response.status_code in [200, 204]:
                logger.info(f"PayPal order cancellation successful: {order_id}")
                cancel_success = True
            elif cancel_response.status_code == 404:
                # Detailed log output for 404 error
                logger.warning(f"PayPal order not found (404): {order_id}")
                logger.debug(f"Detailed response: {cancel_response.text}")
                # No point in retrying for 404, so exit
                break
            elif cancel_response.status_code == 401:
                # Authentication error
                logger.error(f"PayPal API authentication error (401): Access token is invalid or expired")
                # Token refresh needed, but simply treat as failure here
                break
            elif cancel_response.status_code == 422:
                # Validation error
                logger.error(f"PayPal order cancellation processing error (422): {order_id}")
                logger.debug(f"Detailed response: {cancel_response.text}")
                # Order status is already in a state where cancellation is not possible (e.g., already completed)
                break
            else:
                logger.error(f"PayPal order cancellation error: {order_id}, status: {cancel_response.status_code}")
                logger.debug(f"Response: {cancel_response.text[:500]}")
                
                retry_count += 1
                if retry_count < max_retries:
                    # Retry with exponential backoff (1 second, 2 seconds, 4 seconds...)
                    wait_time = 2 ** (retry_count - 1)
                    logger.info(f"Retry {retry_count}/{max_retries} will be executed in {wait_time} seconds...")
                    time.sleep(wait_time)
        except requests.exceptions.RequestException as e:
            logger.error(f"PayPal API connection error: {str(e)}")
            retry_count += 1
            if retry_count < max_retries:
                # Retry with exponential backoff
                wait_time = 2 ** (retry_count - 1)
                logger.info(f"Retry {retry_count}/{max_retries} will be executed in {wait_time} seconds...")
                time.sleep(wait_time)
    
    return cancel_success

def check_order_status(api_base, order_id, headers):
    """
    Function to check PayPal order status
    
    Args:
        api_base: PayPal API base URL
        order_id: ID of order to check
        headers: Request headers (including authentication token)
        
    Returns:
        tuple: (whether successful, order status, response body)
    """
    try:
        # Configure HTTP retry using session
        session = requests.Session()
        retry_strategy = Retry(
            total=2,
            backoff_factor=0.5,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET"]
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        
        # Get order information
        get_url = f"{api_base}/v2/checkout/orders/{order_id}"
        get_response = session.get(get_url, headers=headers, timeout=15)
        
        if get_response.status_code == 200:
            order_data = get_response.json()
            order_status = order_data.get('status', '')
            logger.info(f"PayPal order status: {order_id} = {order_status}")
            return True, order_status, get_response.text
        else:
            logger.error(f"PayPal order information retrieval error: {order_id}, status: {get_response.status_code}")
            return False, None, get_response.text
    
    except requests.exceptions.RequestException as e:
        logger.error(f"PayPal API connection error: {str(e)}")
        return False, None, str(e)
    except Exception as e:
        logger.error(f"Exception during PayPal order status check: {str(e)}")
        return False, None, str(e)

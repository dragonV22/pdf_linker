#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Payment provider integration utility
Provides unified interface for PayPal and Stripe
"""

import os
import logging
from typing import Dict, Any, Optional
from flask import url_for, request

# Logger configuration
logger = logging.getLogger(__name__)

def get_available_payment_providers() -> Dict[str, bool]:
    """
    Get available payment providers

    Returns:
        Dict[str, bool]: Availability status of each provider
    """
    try:
        # Load settings from Firestore adapter
        from firestore_adapter import firestore_adapter
        config = firestore_adapter.get_settings()

        # Get from conventional method if settings cannot be retrieved from Firestore
        if not config:
            from config_manager import get_config
            config = get_config()
            logger.info(f"Enabled payment providers loaded from config file: {config.get('enabled_payment_providers', [])}")
        else:
            logger.info(f"Enabled payment providers loaded from Firestore: {config.get('enabled_payment_providers', [])}")
        
        # Check PayPal availability - determined by presence of settings
        paypal_enabled = True  # Always treat as enabled, determined by presence of settings
        try:
            from paypal_helpers import get_paypal_credentials
            client_id, client_secret, mode = get_paypal_credentials(user_id=None, mode=None)
            paypal_configured = bool(client_id and client_secret)
        except ImportError:
            # For backward compatibility - check multiple key name patterns
            # PayPal settings are saved with multiple key names
            paypal_configured = bool(
                # Unified key names
                (config.get('paypal_client_id') and config.get('paypal_client_secret')) or
                # Mode-specific key names
                (config.get('client_id_sandbox') and config.get('client_secret_sandbox')) or
                (config.get('client_id_live') and config.get('client_secret_live')) or
                # Legacy key names
                (config.get('client_id') and config.get('client_secret'))
            )
            logger.info(f"PayPal settings check - paypal_client_id: {'present' if config.get('paypal_client_id') else 'not present'}")
            logger.info(f"PayPal settings check - client_id_sandbox: {'present' if config.get('client_id_sandbox') else 'not present'}")
            logger.info(f"PayPal settings check - client_id_live: {'present' if config.get('client_id_live') else 'not present'}")
            logger.info(f"PayPal settings check - client_id: {'present' if config.get('client_id') else 'not present'}")
        
        paypal_available = paypal_enabled and paypal_configured
        logger.info(f"PayPal status - enabled: {paypal_enabled}, configured: {paypal_configured}, available: {paypal_available}")
        
        # Check Stripe availability - determined by presence of settings
        stripe_enabled = True  # Always treat as enabled, determined by presence of settings
        try:
            from stripe_helpers import get_stripe_credentials
            publishable_key, secret_key, mode = get_stripe_credentials()
            stripe_configured = bool(publishable_key and secret_key)
        except ImportError:
            # For backward compatibility - use Firestore settings keys
            stripe_configured = bool(
                config.get('stripe_publishable_key') and 
                config.get('stripe_secret_key')
            )
        
        stripe_available = stripe_enabled and stripe_configured
        logger.info(f"Stripe status - enabled: {stripe_enabled}, configured: {stripe_configured}, available: {stripe_available}")
        
        result = {
            'paypal': paypal_available,
            'stripe': stripe_available
        }
        logger.info(f"Available payment providers result: {result}")
        return result
        
    except Exception as e:
        logger.error(f"Payment provider check error: {str(e)}")
        return {
            'paypal': False,
            'stripe': False
        }

def create_payment_link(
    provider: str,
    amount: float,
    customer_name: str,
    description: str = "",
    currency: str = "USD",
    mode: str = "test",
    success_url: str = None,
    cancel_url: str = None
) -> Dict[str, Any]:
    """
    Create payment link with specified payment provider

    Args:
        provider (str): Payment provider ('paypal' or 'stripe')
        amount (float): Amount
        customer_name (str): Customer name
        description (str): Payment description
        currency (str): Currency code
        mode (str): Operation mode ('test' or 'live')

    Returns:
        Dict[str, Any]: Payment link creation result
    """
    try:
        # Debug log: check received parameters
        logger.info(f"create_payment_link: provider={provider}, mode={mode}, amount={amount}, customer={customer_name}")
        
        # Check available providers
        available_providers = get_available_payment_providers()
        logger.info(f"Payment link creation: available providers={available_providers}, specified provider={provider}")
        
        # Check if specified provider exists
        if provider not in available_providers:
            logger.warning(f"Unknown payment provider specified: {provider}")
            return {
                'success': False,
                'message': f'Unknown payment provider: {provider}',
                'payment_link': None,
                'provider': provider
            }
        
        # Check if provider settings are complete
        if not available_providers[provider]:
            # Find available alternative provider
            original_provider = provider
            for alt_provider, available in available_providers.items():
                if available:
                    logger.warning(f"Provider {provider} is unavailable, switching to {alt_provider}")
                    provider = alt_provider
                    break
                    
            # If no available provider found
            if provider == original_provider:
                logger.error(f"{provider.upper()} settings are incomplete")
                return {
                    'success': False,
                    'message': f'{provider.upper()} settings are incomplete',
                    'payment_link': None,
                    'provider': provider
                }
            
            logger.info(f"Switched to alternative provider: {provider}")
        

        # Generate success/cancel URLs (only auto-generate if not passed as arguments)
        if success_url is None or cancel_url is None:
            try:
                if request:
                    if success_url is None:
                        success_url = url_for('payment_success', provider=provider, _external=True)
                    if cancel_url is None:
                        cancel_url = url_for('payment_cancel', provider=provider, _external=True)
            except Exception:
                logger.warning("Failed to generate URL (outside Flask context)")
        
        # Process by provider
        if provider.lower() == 'paypal':
            return create_paypal_payment_link_unified(
                amount=amount,
                customer_name=customer_name,
                description=description,
                currency=currency,
                success_url=success_url,
                cancel_url=cancel_url,
                mode=mode
            )
        
        elif provider.lower() == 'stripe':
            return create_stripe_payment_link_unified(
                amount=amount,
                customer_name=customer_name,
                description=description,
                currency=currency.lower(),
                success_url=success_url,
                cancel_url=cancel_url,
                mode=mode
            )
        
        else:
            return {
                'success': False,
                'message': f'Unsupported payment provider: {provider}',
                'payment_link': None,
                'provider': provider
            }
            
    except Exception as e:
        logger.error(f"Payment link creation error: {str(e)}")
        return {
            'success': False,
            'message': f'Payment link creation error: {str(e)}',
            'payment_link': None,
            'provider': provider
        }

def create_paypal_payment_link_unified(
    amount: float,
    customer_name: str,
    description: str = "",
    currency: str = "USD",
    success_url: str = None,
    cancel_url: str = None,
    mode: str = "test"
) -> Dict[str, Any]:
    """
    Create PayPal payment link (unified interface)
    
    Args:
        amount (float): Amount
        customer_name (str): Customer name
        description (str): Payment description
        currency (str): Currency code
        success_url (str): Redirect URL on success
        cancel_url (str): Redirect URL on cancellation
        
    Returns:
        Dict[str, Any]: Payment link creation result
    """
    try:
        # Get PayPal settings
        from paypal_helpers import get_paypal_credentials

        # PayPal "test" maps to "sandbox", "live" is used as-is
        paypal_mode = "sandbox" if mode == "test" else mode

        client_id, client_secret, _ = get_paypal_credentials(user_id=None, mode=paypal_mode)
        
        if not client_id or not client_secret:
            logger.error("PayPal credentials are not configured")
            return {
                'success': False,
                'message': 'PayPal credentials are not configured',
                'payment_link': None,
                'provider': 'paypal'
            }
        
        # Create payment link using PayPal API
        import paypalrestsdk
        from paypalrestsdk import Payment
        
        # Configure PayPal SDK
        paypalrestsdk.configure({
            "mode": paypal_mode,  # sandbox or live
            "client_id": client_id,
            "client_secret": client_secret
        })
        
        # Use customer name if description is empty
        if not description:
            description = f"Payment for {customer_name}"
        
        # Create PayPal payment
        payment = Payment({
            "intent": "sale",
            "payer": {
                "payment_method": "paypal"
            },
            "redirect_urls": {
                "return_url": success_url or "http://example.com/success",
                "cancel_url": cancel_url or "http://example.com/cancel"
            },
            "transactions": [{
                "amount": {
                    "total": str(amount),
                    "currency": currency
                },
                "description": description[:127]  # Truncate to PayPal's limit
            }]
        })
        
        # Create payment
        if payment.create():
            # Get approval URL
            for link in payment.links:
                if link.rel == "approval_url":
                    approval_url = link.href
                    payment_id = payment.id
                    
                    # Extract token from approval_url to use as order_id
                    order_id = None
                    if 'token=' in approval_url:
                        order_id = approval_url.split('token=')[1].split('&')[0]

                    logger.info(f"PayPal payment link created: {approval_url}, order_id={order_id}")

                    return {
                        'success': True,
                        'message': 'PayPal payment link created successfully',
                        'payment_link': approval_url,
                        'order_id': order_id,  # Add order_id
                        'provider': 'paypal',
                        'details': {
                            'payment_id': payment_id,
                            'amount': amount,
                            'currency': currency,
                            'customer_name': customer_name
                        }
                    }
            
            # Approval URL not found
            logger.error("PayPal approval URL not found")
            return {
                'success': False,
                'message': 'PayPal approval URL not found',
                'payment_link': None,
                'provider': 'paypal',
                'details': {'payment_id': payment.id}
            }
        else:
            # Payment creation failed
            logger.error(f"PayPal payment creation failed: {payment.error}")
            return {
                'success': False,
                'message': f'PayPal payment creation failed: {payment.error}',
                'payment_link': None,
                'provider': 'paypal'
            }
            
    except Exception as e:
        logger.error(f"PayPal payment link creation error: {str(e)}")
        return {
            'success': False,
            'message': f'PayPal payment link creation error: {str(e)}',
            'payment_link': None,
            'provider': 'paypal'
        }


def create_stripe_payment_link_unified(
    amount: float,
    customer_name: str,
    description: str = "",
    currency: str = "USD",
    success_url: str = None,
    cancel_url: str = None,
    mode: str = None
) -> Dict[str, Any]:
    """
    Create Stripe payment link (unified interface)
    
    Args:
        amount (float): Amount
        customer_name (str): Customer name
        description (str): Payment description
        currency (str): Currency code
        success_url (str): Redirect URL on success
        cancel_url (str): Redirect URL on cancellation
        
    Returns:
        Dict[str, Any]: Payment link creation result
    """
    try:
        # Debug log: check received mode parameter
        logger.info(f"create_stripe_payment_link_unified: received mode={mode}")
        
        # Set 'live' as default if mode is None
        if mode is None:
            mode = 'live'
            logger.info(f"create_stripe_payment_link_unified: mode is None, setting to 'live'")
        
        # Get Stripe settings
        from stripe_helpers import get_stripe_credentials
        publishable_key, secret_key, actual_mode = get_stripe_credentials(override_mode=mode)
        
        # Debug log: check actual mode being used
        logger.info(f"create_stripe_payment_link_unified: actual mode being used={actual_mode}")
        
        if not publishable_key or not secret_key:
            logger.error("Stripe credentials are not configured")
            return {
                'success': False, 
                'message': 'Stripe credentials are not configured', 
                'payment_link': None, 
                'provider': 'stripe'
            }
            
        # Create payment link using Stripe API
        from stripe_utils import create_stripe_payment_link
        result = create_stripe_payment_link(
            amount=amount,
            customer_name=customer_name,
            description=description,
            currency=currency,
            success_url=success_url,
            cancel_url=cancel_url,
            mode=actual_mode
        )
        
        # Add provider information
        result['provider'] = 'stripe'
        return result
        
    except ImportError as e:
        logger.error(f"Stripe module import error: {str(e)}")
        return {
            'success': False,
            'message': f'Stripe module import error: {str(e)}',
            'payment_link': None,
            'provider': 'stripe'
        }
    except Exception as e:
        logger.error(f"Stripe payment link creation error: {str(e)}")
        return {
            'success': False,
            'message': f'Stripe payment link creation error: {str(e)}',
            'payment_link': None,
            'provider': 'stripe'
        }

def test_payment_provider_connection(provider: str) -> Dict[str, Any]:
    """
    Test connection to specified payment provider
    
    Args:
        provider (str): Payment provider ('paypal' or 'stripe')
        
    Returns:
        Dict[str, Any]: Connection test result
    """
    try:
        if provider.lower() == 'paypal':
            from paypal_helpers import safe_test_paypal_connection
            return safe_test_paypal_connection()
        
        elif provider.lower() == 'stripe':
            from stripe_utils import test_stripe_connection
            return test_stripe_connection()
        
        else:
            return {
                'success': False,
                'message': f'Unsupported payment provider: {provider}',
                'details': {}
            }
            
    except Exception as e:
        logger.error(f"Payment provider connection test error: {str(e)}")
        return {
            'success': False,
            'message': f'Connection test error: {str(e)}',
            'details': {'error': str(e)}
        }

def get_default_payment_provider() -> str:
    """
    Get default payment provider
    
    Returns:
        str: Default payment provider name
    """
    try:
        from config_manager import get_config
        config = get_config()
        
        default_provider = config.get('default_payment_provider', 'paypal')
        logger.info(f"Default payment provider loaded from config file: {default_provider}")
        
        available_providers = get_available_payment_providers()
        logger.info(f"Available payment providers: {available_providers}")
        
        # Check if default provider is available
        if available_providers.get(default_provider, False):
            logger.info(f"Using default payment provider {default_provider}")
            return default_provider
        
        # Select another available provider
        for provider, available in available_providers.items():
            if available:
                logger.warning(f"Default provider ({default_provider}) is unavailable, using {provider}")
                return provider
        
        # If no provider is available
        logger.warning("No available payment providers")
        return default_provider
        
    except Exception as e:
        logger.error(f"Default payment provider retrieval error: {str(e)}")
        return 'paypal'

def format_payment_result_for_display(result: Dict[str, Any]) -> Dict[str, Any]:
    """
    Format payment result for display
    
    Args:
        result (Dict[str, Any]): Result from payment provider
        
    Returns:
        Dict[str, Any]: Formatted result for display
    """
    try:
        provider = result.get('provider', 'unknown')
        success = result.get('success', False)
        
        formatted = {
            'success': success,
            'provider': provider,
            'provider_display': provider.upper(),
            'message': result.get('message', ''),
            'payment_link': result.get('payment_link'),
            'timestamp': result.get('timestamp'),
            'details': result.get('details', {})
        }
        
        # Add provider-specific display information
        if provider == 'paypal':
            formatted['provider_display'] = 'PayPal'
            formatted['icon'] = 'fab fa-paypal'
            formatted['color'] = 'primary'
        elif provider == 'stripe':
            formatted['provider_display'] = 'Stripe'
            formatted['icon'] = 'fab fa-stripe'
            formatted['color'] = 'info'
        
        return formatted
        
    except Exception as e:
        logger.error(f"Payment result formatting error: {str(e)}")
        return {
            'success': False,
            'provider': 'unknown',
            'provider_display': 'Unknown',
            'message': 'A formatting error occurred',
            'payment_link': None,
            'icon': 'fas fa-exclamation-triangle',
            'color': 'danger'
        }

def create_payment_link_from_ocr(
    provider: str,
    ocr_data: Dict[str, Any],
    filename: str = "",
    override_amount: float = None,
    override_customer: str = None,
    mode: str = "test"
) -> Dict[str, Any]:
    """
    Create payment link from OCR extracted data (unified provider interface)
    
    Args:
        provider (str): Payment provider ('paypal' or 'stripe')
        ocr_data (Dict[str, Any]): Data extracted by OCR
        filename (str): Original filename
        override_amount (float, optional): Override amount
        override_customer (str, optional): Override customer name
        
    Returns:
        Dict[str, Any]: Payment link creation result
    """
    try:
        logger.info(f"OCR-integrated payment link creation: {provider}, file={filename}")
        
        # Check available providers
        available_providers = get_available_payment_providers()
        logger.info(f"OCR-integrated payment link creation: available providers={available_providers}")
        
        # Check if specified provider exists
        if provider not in available_providers:
            logger.warning(f"Unknown payment provider specified: {provider}")
            return {
                'success': False,
                'message': f'Unknown payment provider: {provider}',
                'payment_link': None,
                'provider': provider
            }
        
        # Check if provider settings are complete
        if not available_providers[provider]:
            # Find available alternative provider
            original_provider = provider
            for alt_provider, available in available_providers.items():
                if available:
                    logger.warning(f"Provider {provider} is unavailable, switching to {alt_provider}")
                    provider = alt_provider
                    break
                    
            # If no available provider found
            if provider == original_provider:
                logger.error(f"{provider.upper()} settings are incomplete")
                return {
                    'success': False,
                    'message': f'{provider.upper()} settings are incomplete',
                    'payment_link': None,
                    'provider': provider
                }
            
            logger.info(f"Switched to alternative provider: {provider}")
        
        # Extract customer name and amount from OCR data (provider-common processing)
        customer_name = override_customer or ocr_data.get('customer_name') or ocr_data.get('顧客名') or 'Unknown Customer'
        amount = override_amount or ocr_data.get('amount') or ocr_data.get('金額') or 0
        
        # Convert amount to numeric if it's a string
        if isinstance(amount, str):
            amount_str = amount.replace(',', '').replace('$', '').replace('円', '').strip()
            try:
                amount = float(amount_str)
            except ValueError:
                amount = 0
        
        if amount <= 0:
            return {
                'success': False,
                'message': 'Could not extract valid amount from OCR',
                'payment_link': None,
                'provider': provider
            }
        
        logger.info(f"OCR-integrated payment link creation: provider={provider}, customer_name={customer_name}, amount={amount}")
        
        # Create payment link using unified interface
        result = create_payment_link(
            provider=provider,
            amount=amount,
            customer_name=customer_name,
            description=filename,
            mode=mode
        )
        
        # Add OCR data
        if 'details' not in result:
            result['details'] = {}
            
        result['details']['ocr_data'] = {
            'extracted_customer': ocr_data.get('customer_name') or ocr_data.get('顧客名'),
            'extracted_amount': ocr_data.get('amount') or ocr_data.get('金額'),
            'filename': filename
        }
        
        return result
            
    except Exception as e:
        logger.error(f"OCR-integrated payment link creation error: {str(e)}")
        return {
            'success': False,
            'message': f'OCR-integrated payment link creation error: {str(e)}',
            'payment_link': None,
            'provider': provider
        }

def extract_and_validate_payment_data(ocr_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Extract and validate payment information from OCR data
    
    Args:
        ocr_data (Dict[str, Any]): Data extracted by OCR
        
    Returns:
        Dict[str, Any]: Extraction and validation result
    """
    try:
        result = {
            'valid': False,
            'customer_name': None,
            'amount': None,
            'formatted_amount': None,
            'currency': 'USD',
            'date': None,
            'errors': [],
            'warnings': []
        }
        
        # Extract customer name
        customer_name = (
            ocr_data.get('customer_name') or 
            ocr_data.get('顧客名') or 
            ocr_data.get('customer') or
            ''
        ).strip()
        
        if customer_name:
            result['customer_name'] = customer_name
        else:
            result['errors'].append('Could not extract customer name')
        
        # Extract and validate amount
        amount_raw = (
            ocr_data.get('amount') or 
            ocr_data.get('金額') or 
            ocr_data.get('total') or 
            0
        )
        
        if isinstance(amount_raw, str):
            # Normalize amount string
            amount_str = amount_raw.replace(',', '').replace('$', '').replace('円', '').strip()
            try:
                amount = float(amount_str)
                if amount > 0:
                    result['amount'] = amount
                    result['formatted_amount'] = f"${amount:,.0f}"
                else:
                    result['errors'].append('Amount is 0 or less')
            except ValueError:
                result['errors'].append(f'Amount format is incorrect: {amount_raw}')
        elif isinstance(amount_raw, (int, float)):
            if amount_raw > 0:
                result['amount'] = float(amount_raw)
                result['formatted_amount'] = f"${amount_raw:,.0f}"
            else:
                result['errors'].append('Amount is 0 or less')
        else:
            result['errors'].append('Could not extract amount')
        
        # Extract date (optional)
        date_info = (
            ocr_data.get('date') or 
            ocr_data.get('日付') or 
            ocr_data.get('発行日') or
            None
        )
        if date_info:
            result['date'] = str(date_info).strip()
        
        # Amount range check
        if result['amount']:
            if result['amount'] > 1000000:  # 1 million yen or more
                result['warnings'].append('Amount is high (1 million yen or more)')
            elif result['amount'] < 100:  # Less than 100 yen
                result['warnings'].append('Amount is low (less than 100 yen)')
        
        # Customer name length check
        if result['customer_name'] and len(result['customer_name']) > 50:
            result['warnings'].append('Customer name is too long (50 characters or more)')
        
        # Overall validation
        result['valid'] = len(result['errors']) == 0 and result['customer_name'] and result['amount']
        
        return result
        
    except Exception as e:
        logger.error(f"Payment data extraction and validation error: {str(e)}")
        return {
            'valid': False,
            'customer_name': None,
            'amount': None,
            'formatted_amount': None,
            'currency': 'USD',
            'date': None,
            'errors': [f'An error occurred during data extraction: {str(e)}'],
            'warnings': []
        }
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Stripe Payment Links API integration module
Payment link generation functionality using Stripe Payment Links API
"""

import os
import json
import logging
import stripe
from typing import Dict, Any, Optional
from datetime import datetime, timedelta
from database import get_db_connection

# Logger configuration
logger = logging.getLogger(__name__)

# Stripe key configuration
def configure_stripe(api_key: str = None) -> bool:
    """
    Set Stripe API key
    
    Args:
        api_key (str): Stripe Secret Key
        
    Returns:
        bool: Success/failure of setting
    """
    try:
        if not api_key:
            # Use new get_stripe_credentials function
            try:
                from stripe_helpers import get_stripe_credentials
                _, api_key, _ = get_stripe_credentials()
                if api_key:
                    logger.info("✅ Retrieved API key from stripe_helpers (value not logged)")
            except ImportError as import_err:
                logger.warning(f"stripe_helpers import failed (using backward compatibility): {str(import_err)}")
                # For backward compatibility
                from config_manager import get_config
                config = get_config()

                # Get key according to mode
                stripe_mode = config.get('stripe_mode', 'test')
                logger.info(f"🔍 Stripe mode: {stripe_mode}")

                if stripe_mode == 'test':
                    api_key = config.get('stripe_secret_key_test', '')
                    if api_key:
                        logger.info("🔍 Retrieved Stripe key for test mode (value hidden)")
                else:
                    api_key = config.get('stripe_secret_key_live', '')
                    if api_key:
                        logger.info("🔍 Retrieved Stripe key for live mode (value hidden)")

                # For backward compatibility
                if not api_key:
                    api_key = config.get('stripe_secret_key', '')
                    if api_key:
                        logger.warning("⚠️ Using backward compatible Stripe key (value hidden)")

        if not api_key:
            logger.error("❌ Stripe API key is not set")
            return False

        stripe.api_key = api_key
        logger.info("✅ Stripe API key set successfully (value not logged)")
        return True
    except Exception as e:
        logger.error(f"Stripe API key setting error: {str(e)}")
        return False

def test_stripe_connection(api_key: str = None) -> Dict[str, Any]:
    """
    Stripe API connection test
    
    Args:
        api_key (str, optional): Stripe Secret Key
        
    Returns:
        Dict[str, Any]: Test result
    """
    try:
        # Get from settings if API key is not specified
        if not api_key:
            try:
                from config_manager import get_config
                config = get_config()
                # Determine if test mode or live mode
                stripe_mode = config.get('stripe_mode', 'test')
                if stripe_mode == 'test':
                    api_key = config.get('stripe_secret_key_test', '') or config.get('stripe_secret_key', '')
                else:
                    api_key = config.get('stripe_secret_key_live', '')
                    
                if not api_key:
                    return {
                        'success': False,
                        'message': 'Stripe credentials are not set',
                        'details': {}
                    }
            except Exception as e:
                return {
                    'success': False,
                    'message': f'Failed to retrieve Stripe settings: {str(e)}',
                    'details': {}
                }
        
        # Set API key
        if api_key:
            stripe.api_key = api_key
        else:
            return {
                'success': False,
                'message': 'Stripe API key is not set',
                'details': {}
            }
        
        # In test environment, consider payment functionality as enabled
        is_test_mode = stripe.api_key.startswith('sk_test_')
        
        # Execute lightweight test to work with restricted API keys
        try:
            # Retrieve account information for test (if full permissions)
            account = stripe.Account.retrieve()
            
            effective_charges_enabled = account.get('charges_enabled') or is_test_mode
            
            return {
                'success': True,
                'message': f'Stripe connection successful: {account.get("display_name", "Unknown")}',
                'details': {
                    'account_id': account.get('id'),
                    'country': account.get('country'),
                    'default_currency': account.get('default_currency'),
                    'charges_enabled': effective_charges_enabled,
                    'payouts_enabled': account.get('payouts_enabled'),
                    'is_test_mode': is_test_mode,
                    'raw_charges_enabled': account.get('charges_enabled'),
                    'api_key_type': 'full_access'
                }
            }
        except stripe.error.PermissionError:
            # For restricted API keys, test connection by retrieving Product list
            try:
                products = stripe.Product.list(limit=1)
                return {
                    'success': True,
                    'message': 'Stripe connection successful (restricted API key)',
                    'details': {
                        'is_test_mode': is_test_mode,
                        'charges_enabled': is_test_mode,  # Consider enabled in test mode
                        'api_key_type': 'restricted_access',
                        'note': 'Some features may be limited due to restricted API key'
                    }
                }
            except Exception as restricted_error:
                logger.error(f"Restricted API key test error: {str(restricted_error)}")
                raise restricted_error
    except stripe.error.AuthenticationError as e:
        logger.error(f"Stripe authentication error: {str(e)}")
        # Provide more detailed error information
        error_details = {
            'error': str(e),
            'api_key_prefix': 'masked',
            'api_key_length': len(api_key) if api_key else 0,
            'is_live_key': api_key.startswith('sk_live_') if api_key else False,
            'is_test_key': api_key.startswith('sk_test_') if api_key else False
        }
        return {
            'success': False,
            'message': f'Stripe authentication error: API key is invalid',
            'details': error_details
        }
    except Exception as e:
        logger.error(f"Stripe connection test error: {str(e)}")
        return {
            'success': False,
            'message': f'Stripe connection error: {str(e)}',
            'details': {'error': str(e)}
        }

def create_stripe_payment_link(
    amount: float,
    customer_name: str,
    description: str = "",
    currency: str = "USD",
    success_url: str = None,
    cancel_url: str = None,
    mode: str = "test"
) -> Dict[str, Any]:
    """
    Create Stripe Payment Link
    
    Args:
        amount (float): Amount
        customer_name (str): Customer name
        description (str): Payment description
        currency (str): Currency code (default: USD)
        success_url (str): Redirect URL on success
        cancel_url (str): Redirect URL on cancel
        
    Returns:
        Dict[str, Any]: Payment link creation result
    """
    try:
        # Use get_stripe_credentials function from stripe_helpers module
        try:
            from stripe_helpers import get_stripe_credentials
            # Get Stripe credentials using the mode argument
            from config_manager import get_config
            config = get_config()
            
            # Get API key according to specified mode
            if mode == 'test':
                secret_key = config.get('stripe_secret_key_test', '')
            else:
                secret_key = config.get('stripe_secret_key_live', '')
                
            if not secret_key:
                return {
                    'success': False,
                    'message': f'Stripe {mode} mode credentials are not set',
                    'payment_link': None,
                    'details': {}
                }
            # Set Stripe API with retrieved credentials
            stripe.api_key = secret_key
        except ImportError:
            # For backward compatibility
            if not configure_stripe():
                return {
                    'success': False,
                    'message': 'Stripe configuration error',
                    'payment_link': None,
                    'details': {}
                }
        
        # Convert amount to smallest unit (USD is integer, USD is ×100)
        if currency.lower() == 'USD':
            unit_amount = int(amount)
        else:
            unit_amount = int(amount * 100)
        
        # Create product
        product_name = f"Invoice Payment - {customer_name}"
        if description:
            product_name += f" ({description})"
            
        product = stripe.Product.create(
            name=product_name,
            description=f"Customer: {customer_name}\nDescription: {description}" if description else f"Customer: {customer_name}"
        )
        
        # Create price
        price = stripe.Price.create(
            product=product.id,
            unit_amount=unit_amount,
            currency=currency.lower(),
            billing_scheme='per_unit'
        )
        
        # Generate unique order_id (for payment status tracking)
        import uuid
        order_id = f"stripe_{uuid.uuid4().hex[:12]}"

        # Create Payment Link (set for one-time use)
        payment_link_params = {
            'line_items': [{
                'price': price.id,
                'quantity': 1,
            }],
            'metadata': {
                'customer_name': customer_name,
                'description': description,
                'order_id': order_id,  # Add order_id for tracking
                'created_at': datetime.now().isoformat()
            },
            # Enable customer information collection
            'customer_creation': 'always',  # Always create customer information
            'shipping_address_collection': {
                'allowed_countries': []  # Disable shipping address collection
            },
            'billing_address_collection': 'auto',  # Automatically collect billing address
            'phone_number_collection': {
                'enabled': False  # Do not collect phone number
            },
            # Set for one-time payment
            'restrictions': {
                'completed_sessions': {
                    'limit': 1  # Disable after 1 payment completion
                }
            }
        }
        
        # Add if URL is specified
        if success_url:
            # Set redirect URL on success (add session_id parameter)
            # Stripe Payment Link uses {CHECKOUT_SESSION_ID} placeholder
            separator = '&' if '?' in success_url else '?'
            success_url_with_params = f"{success_url}{separator}session_id={{CHECKOUT_SESSION_ID}}"
            
            payment_link_params['after_completion'] = {
                'type': 'redirect',
                'redirect': {'url': success_url_with_params}
            }
            logger.info(f"Stripe Payment Link success redirect set: {success_url_with_params}")
        
        # Set redirect URL on cancel (replaced with custom text)
        if cancel_url:
            payment_link_params['custom_text'] = {
                'submit': {
                    'message': 'If you wish to cancel payment, please close your browser.'
                }
            }
            logger.info(f"Stripe Payment Link cancel guidance set: {cancel_url}")
        
        payment_link = stripe.PaymentLink.create(**payment_link_params)
        
        logger.info(f"Stripe Payment Link created successfully: {payment_link.id}")
        
        return {
            'success': True,
            'message': 'Payment link created successfully',
            'payment_link': payment_link.url,
            'order_id': order_id,  # Add order_id to return value
            'details': {
                'payment_link_id': payment_link.id,
                'product_id': product.id,
                'price_id': price.id,
                'amount': amount,
                'currency': currency,
                'customer_name': customer_name,
                'order_id': order_id
            }
        }
        
    except stripe.error.InvalidRequestError as e:
        logger.error(f"Stripe invalid request error: {str(e)}")
        return {
            'success': False,
            'message': f'Invalid request: {str(e)}',
            'payment_link': None,
            'details': {'error': str(e)}
        }
    except stripe.error.AuthenticationError as e:
        logger.error(f"Stripe authentication error: {str(e)}")
        return {
            'success': False,
            'message': 'Stripe authentication error: Please check API key',
            'payment_link': None,
            'details': {'error': str(e)}
        }
    except Exception as e:
        logger.error(f"Stripe Payment Link creation error: {str(e)}")
        return {
            'success': False,
            'message': f'Payment link creation error: {str(e)}',
            'payment_link': None,
            'details': {'error': str(e)}
        }

def retrieve_payment_link_status(payment_link_id: str) -> Dict[str, Any]:
    """
    Get Payment Link status
    
    Args:
        payment_link_id (str): Payment Link ID
        
    Returns:
        Dict[str, Any]: Status information
    """
    try:
        if not configure_stripe():
            return {
                'success': False,
                'message': 'Stripe configuration error',
                'status': None
            }
        
        payment_link = stripe.PaymentLink.retrieve(payment_link_id)
        
        return {
            'success': True,
            'message': 'Status retrieved successfully',
            'status': {
                'id': payment_link.id,
                'url': payment_link.url,
                'active': payment_link.active,
                'metadata': payment_link.metadata,
                'created': payment_link.created
            }
        }
    except Exception as e:
        logger.error(f"Payment Link status retrieval error: {str(e)}")
        return {
            'success': False,
            'message': f'Status retrieval error: {str(e)}',
            'status': None
        }

def create_stripe_payment_link_from_ocr(
    ocr_data: Dict[str, Any],
    filename: str = "",
    override_amount: float = None,
    override_customer: str = None
) -> Dict[str, Any]:
    """
    Create Stripe Payment Link from OCR extracted data
    
    Args:
        ocr_data (Dict[str, Any]): Data extracted by OCR
        filename (str): Original file name
        override_amount (float, optional): Amount override
        override_customer (str, optional): Customer name override
        
    Returns:
        Dict[str, Any]: Payment link creation result
    """
    try:
        logger.info(f"Starting Stripe payment link creation from OCR data: {filename}")
        
        # Extract customer name and amount from OCR data
        customer_name = override_customer or ocr_data.get('customer_name') or ocr_data.get('顧客名') or 'Unknown Customer'
        amount = override_amount or ocr_data.get('amount') or ocr_data.get('金額') or 0
        
        # Convert amount to numeric if it's a string
        if isinstance(amount, str):
            # Remove commas and currency symbols and convert to numeric
            amount_str = amount.replace(',', '').replace('$', '').replace('円', '').strip()
            try:
                amount = float(amount_str)
            except ValueError:
                logger.warning(f"Amount conversion failed: {amount}")
                amount = 0
        
        if amount <= 0:
            return {
                'success': False,
                'message': 'Could not extract valid amount',
                'payment_link': None,
                'details': {'ocr_data': ocr_data}
            }
        
        # Create description
        description = f"Invoice: {filename}" if filename else "Invoice from OCR auto-extraction"
        if ocr_data.get('date') or ocr_data.get('日付'):
            date_info = ocr_data.get('date') or ocr_data.get('日付')
            description += f" ({date_info})"
        
        # Create Stripe Payment Link
        result = create_stripe_payment_link(
            amount=amount,
            customer_name=customer_name,
            description=description,
            currency="USD"
        )
        
        # Add OCR data to details
        if result.get('success') and result.get('details'):
            result['details']['ocr_data'] = {
                'extracted_customer': ocr_data.get('customer_name') or ocr_data.get('顧客名'),
                'extracted_amount': ocr_data.get('amount') or ocr_data.get('金額'),
                'filename': filename,
                'processing_timestamp': datetime.now().isoformat()
            }
        
        logger.info(f"Stripe payment link creation from OCR data completed: {customer_name}, ${amount}")
        return result
        
    except Exception as e:
        logger.error(f"Stripe payment link creation from OCR data error: {str(e)}")
        return {
            'success': False,
            'message': f'Payment link creation from OCR data error: {str(e)}',
            'payment_link': None,
            'details': {'error': str(e), 'ocr_data': ocr_data}
        }

def validate_stripe_configuration() -> Dict[str, Any]:
    """
    Validate Stripe configuration
    
    Returns:
        Dict[str, Any]: Validation result
    """
    try:
        from config_manager import get_config
        config = get_config()
        
        issues = []
        warnings = []
        
        # Check required settings
        stripe_mode = config.get('stripe_mode', 'test')
        
        # Get keys according to mode
        if stripe_mode == 'test':
            stripe_secret_key = config.get('stripe_secret_key_test', config.get('stripe_secret_key', ''))
            stripe_publishable_key = config.get('stripe_publishable_key_test', config.get('stripe_publishable_key', ''))
        else:
            stripe_secret_key = config.get('stripe_secret_key_live', config.get('stripe_secret_key', ''))
            stripe_publishable_key = config.get('stripe_publishable_key_live', config.get('stripe_publishable_key', ''))
        
        if not stripe_secret_key:
            issues.append("Stripe Secret Key is not set")
        elif stripe_mode == 'test' and not stripe_secret_key.startswith('sk_test_'):
            issues.append("Test mode but Secret Key is not for testing")
        elif stripe_mode == 'live' and not stripe_secret_key.startswith('sk_live_'):
            issues.append("Live mode but Secret Key is not for production")
        
        if not stripe_publishable_key:
            warnings.append("Stripe Publishable Key is not set (required for frontend functionality)")
        elif stripe_mode == 'test' and not stripe_publishable_key.startswith('pk_test_'):
            warnings.append("Test mode but Publishable Key is not for testing")
        elif stripe_mode == 'live' and not stripe_publishable_key.startswith('pk_live_'):
            warnings.append("Live mode but Publishable Key is not for production")
        
        # Connection test
        connection_test = None
        if stripe_secret_key and not issues:
            connection_test = test_stripe_connection(stripe_secret_key)
            if not connection_test.get('success'):
                issues.append(f"Stripe connection test failed: {connection_test.get('message')}")
            else:
                # Verify payment functionality is available in test environment
                details = connection_test.get('details', {})
                if details.get('is_test_mode') and not details.get('raw_charges_enabled'):
                    warnings.append("Payment functionality is available in test environment (production requires account verification)")
        
        # Summarize results
        is_valid = len(issues) == 0
        
        return {
            'valid': is_valid,
            'mode': stripe_mode,
            'issues': issues,
            'warnings': warnings,
            'connection_test': connection_test,
            'configuration': {
                'secret_key_configured': bool(stripe_secret_key),
                'publishable_key_configured': bool(stripe_publishable_key),
                'secret_key_format': 'valid' if stripe_secret_key and (
                    (stripe_mode == 'test' and stripe_secret_key.startswith('sk_test_')) or
                    (stripe_mode == 'live' and stripe_secret_key.startswith('sk_live_'))
                ) else 'invalid',
                'publishable_key_format': 'valid' if stripe_publishable_key and (
                    (stripe_mode == 'test' and stripe_publishable_key.startswith('pk_test_')) or
                    (stripe_mode == 'live' and stripe_publishable_key.startswith('pk_live_'))
                ) else 'invalid'
            }
        }
        
    except Exception as e:
        logger.error(f"Stripe configuration validation error: {str(e)}")
        return {
            'valid': False,
            'mode': 'unknown',
            'issues': [f'Error occurred during configuration validation: {str(e)}'],
            'warnings': [],
            'connection_test': None,
            'configuration': {}
        }

def retrieve_stripe_checkout_session(session_id: str) -> Dict[str, Any]:
    """
    Get Stripe Checkout Session details

    Args:
        session_id: (str): Checkout Session ID

    Returns:
        Dict[str, Any]: Session details
    """
    try:
        # 🔍 Determine environment from Session ID prefix
        is_live_session = session_id.startswith('cs_live_')
        is_test_session = session_id.startswith('cs_test_')

        logger.info(f"🔍 Session ID environment determination: {session_id[:15]}... → {'Live' if is_live_session else 'Test' if is_test_session else 'Unknown'}")

        # Get API key according to environment
        from config_manager import get_config
        config = get_config()

        if is_live_session:
            # Use live API key for live Session ID
            api_key = config.get('stripe_secret_key_live', '')
            if not api_key:
                logger.error("❌ Live Session ID but live API key is not set")
                return {
                    'success': False,
                    'message': 'Live Stripe API key is not set',
                    'session': None
                }
            stripe.api_key = api_key
            logger.info("✅ Live API key set (value not logged)")
        elif is_test_session:
            # Use test API key for test Session ID
            api_key = config.get('stripe_secret_key_test', '')
            if not api_key:
                logger.error("❌ Test Session ID but test API key is not set")
                return {
                    'success': False,
                    'message': 'Test Stripe API key is not set',
                    'session': None
                }
            stripe.api_key = api_key
            logger.info("✅ Test API key set (value not logged)")
        else:
            # Use normal configuration if prefix is unknown
            logger.warning(f"⚠️ Session ID prefix is unknown. Using normal configuration")
            if not configure_stripe():
                return {
                    'success': False,
                    'message': 'Stripe configuration error',
                    'session': None
                }

        # Retrieve Checkout Session (also expand Payment Link information)
        session = stripe.checkout.Session.retrieve(
            session_id,
            expand=['payment_link']  # ✅ Also retrieve Payment Link information
        )

        logger.info(f"🔍 Checkout Session retrieved: id={session.id}")
        logger.info(f"🔍 Session metadata: {session.metadata}")

        # Also retrieve Payment Intent (for detailed information)
        payment_intent = None
        if session.payment_intent:
            try:
                payment_intent = stripe.PaymentIntent.retrieve(session.payment_intent)
            except Exception as e:
                logger.warning(f"Payment Intent retrieval error: {str(e)}")

        # ✅ Get orderID from Payment Link metadata (fallback)
        order_id_from_payment_link = None
        customer_name_from_payment_link = None
        if hasattr(session, 'payment_link') and session.payment_link:
            try:
                # If payment_link is expanded
                if isinstance(session.payment_link, stripe.PaymentLink):
                    payment_link_metadata = session.payment_link.metadata
                    order_id_from_payment_link = payment_link_metadata.get('order_id')
                    customer_name_from_payment_link = payment_link_metadata.get('customer_name')
                    logger.info(f"✅ Payment Link metadata retrieved: order_id={order_id_from_payment_link}, customer_name={customer_name_from_payment_link}")
                # If payment_link is only an ID, retrieve it
                elif isinstance(session.payment_link, str):
                    payment_link = stripe.PaymentLink.retrieve(session.payment_link)
                    payment_link_metadata = payment_link.metadata
                    order_id_from_payment_link = payment_link_metadata.get('order_id')
                    customer_name_from_payment_link = payment_link_metadata.get('customer_name')
                    logger.info(f"✅ Payment Link retrieved and metadata retrieved: order_id={order_id_from_payment_link}, customer_name={customer_name_from_payment_link}")
            except Exception as pl_error:
                logger.warning(f"⚠️ Payment Link metadata retrieval error: {str(pl_error)}")

        # Metadata priority: Session metadata > Payment Link metadata
        final_metadata = dict(session.metadata) if session.metadata else {}
        if order_id_from_payment_link and 'order_id' not in final_metadata:
            final_metadata['order_id'] = order_id_from_payment_link
            final_metadata['customer_name'] = customer_name_from_payment_link
            logger.info(f"✅ Merged Payment Link metadata into Session metadata: {final_metadata}")

        return {
            'success': True,
            'message': 'Session information retrieved successfully',
            'session': {
                'id': session.id,
                'payment_status': session.payment_status,
                'amount_total': session.amount_total,
                'currency': session.currency,
                'customer_email': session.customer_details.email if session.customer_details else None,
                'customer_name': session.customer_details.name if session.customer_details else None,
                'payment_intent_id': session.payment_intent,
                'payment_intent_status': payment_intent.status if payment_intent else None,
                'created': session.created,
                'metadata': final_metadata  # ✅ Return merged metadata
            }
        }
    except stripe.error.InvalidRequestError as e:
        logger.error(f"Invalid Stripe Session ID: {session_id}, error: {str(e)}")
        return {
            'success': False,
            'message': f'Invalid session ID: {session_id}',
            'session': None
        }
    except Exception as e:
        logger.error(f"Stripe Checkout Session retrieval error: {str(e)}")
        return {
            'success': False,
            'message': f'Session retrieval error: {str(e)}',
            'session': None
        }

def get_stripe_webhook_events(limit: int = 10) -> Dict[str, Any]:
    """
    Get Stripe Webhook events (for debugging)
    
    Args:
        limit (int): Number of events to retrieve
        
    Returns:
        Dict[str, Any]: Event list
    """
    try:
        if not configure_stripe():
            return {
                'success': False,
                'message': 'Stripe configuration error',
                'events': []
            }
        
        events = stripe.Event.list(limit=limit)
        
        return {
            'success': True,
            'message': f'Retrieved {len(events.data)} events',
            'events': [
                {
                    'id': event.id,
                    'type': event.type,
                    'created': event.created,
                    'data': event.data
                } for event in events.data
            ]
        }
    except Exception as e:
        logger.error(f"Stripe Webhook event retrieval error: {str(e)}")
        return {
            'success': False,
            'message': f'Event retrieval error: {str(e)}',
            'events': []
        }

# ==== Stripe Subscription Functionality ====

def get_stripe_keys() -> Dict[str, str]:
    """
    Get Stripe keys from environment variables
    
    Returns:
        Dict[str, str]: Stripe key information
    """
    return {
        'secret_key': os.environ.get('STRIPE_SECRET_KEY', ''),
        'publishable_key': os.environ.get('STRIPE_PUBLISHABLE_KEY', ''),
        'webhook_secret': os.environ.get('STRIPE_WEBHOOK_SECRET', ''),
        'price_monthly': os.environ.get('STRIPE_PRICE_MONTHLY', ''),
        'price_yearly': os.environ.get('STRIPE_PRICE_YEARLY', ''),
        'mode': 'test' if os.environ.get('STRIPE_SECRET_KEY', '').startswith('sk_test_') else 'live'
    }

def get_or_create_stripe_customer(user_id: int, email: str, name: str = None) -> Optional[str]:
    """
    Get or create Stripe customer
    
    Args:
        user_id (int): User ID
        email (str): Email address
        name (str): Customer name
        
    Returns:
        Optional[str]: Stripe Customer ID
    """
    try:
        if not configure_stripe():
            return None
            
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Check existing Stripe Customer ID
        cursor.execute("SELECT stripe_customer_id FROM users WHERE id = ?", (user_id,))
        result = cursor.fetchone()
        
        if result and result['stripe_customer_id']:
            try:
                # Verify validity of existing customer
                customer = stripe.Customer.retrieve(result['stripe_customer_id'])
                if not customer.deleted:
                    return result['stripe_customer_id']
            except stripe.error.InvalidRequestError:
                logger.warning(f"Invalid Stripe Customer ID: {result['stripe_customer_id']}")
        
        # Create new customer
        customer_params = {
            'email': email,
            'metadata': {
                'user_id': str(user_id),
                'created_at': datetime.now().isoformat()
            }
        }
        if name:
            customer_params['name'] = name
            
        customer = stripe.Customer.create(**customer_params)
        
        # Save to DB
        cursor.execute(
            "UPDATE users SET stripe_customer_id = ? WHERE id = ?",
            (customer.id, user_id)
        )
        conn.commit()
        
        logger.info(f"New Stripe customer created: {customer.id} (user_id: {user_id})")
        return customer.id
        
    except Exception as e:
        logger.error(f"Stripe customer creation error: {str(e)}")
        return None
    finally:
        if 'conn' in locals():
            conn.close()

def create_subscription_checkout_session(
    user_id: int,
    plan: str,  # 'monthly' or 'yearly'
    success_url: str,
    cancel_url: str
) -> Dict[str, Any]:
    """
    Create Checkout Session for subscription
    
    Args:
        user_id (int): User ID
        plan (str): Plan ('monthly' or 'yearly')
        success_url (str): Redirect URL on success
        cancel_url (str): Redirect URL on cancel
        
    Returns:
        Dict[str, Any]: Checkout Session information
    """
    try:
        if not configure_stripe():
            return {
                'success': False,
                'message': 'Stripe configuration error',
                'checkout_url': None
            }
        
        # Get price ID from environment variables
        if plan == 'monthly':
            price_id = os.environ.get('STRIPE_PRICE_MONTHLY')
        elif plan == 'yearly':
            price_id = os.environ.get('STRIPE_PRICE_YEARLY')
        else:
            return {
                'success': False,
                'message': f'Invalid plan: {plan}',
                'checkout_url': None
            }
        
        if not price_id:
            return {
                'success': False,
                'message': f'{plan} plan price ID is not set',
                'checkout_url': None
            }
        
        # Get user information
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT email, username FROM users WHERE id = ?", (user_id,))
        user = cursor.fetchone()
        conn.close()
        
        if not user:
            return {
                'success': False,
                'message': 'User not found',
                'checkout_url': None
            }
        
        # Get or create Stripe customer
        customer_id = get_or_create_stripe_customer(
            user_id, user['email'], user['username']
        )
        
        if not customer_id:
            return {
                'success': False,
                'message': 'Failed to create Stripe customer',
                'checkout_url': None
            }
        
        # Create Checkout Session
        session = stripe.checkout.Session.create(
            mode='subscription',
            customer=customer_id,
            line_items=[{
                'price': price_id,
                'quantity': 1
            }],
            success_url=success_url + '?session_id={CHECKOUT_SESSION_ID}',
            cancel_url=cancel_url,
            metadata={
                'user_id': str(user_id),
                'plan': plan
            },
            subscription_data={
                'trial_period_days': 30,
                'metadata': {
                    'user_id': str(user_id),
                    'plan': plan
                }
            }
        )
        
        logger.info(f"Checkout Session created successfully: {session.id} (user_id: {user_id}, plan: {plan})")
        
        return {
            'success': True,
            'message': 'Checkout Session created successfully',
            'checkout_url': session.url,
            'session_id': session.id
        }
        
    except Exception as e:
        logger.error(f"Checkout Session creation error: {str(e)}")
        return {
            'success': False,
            'message': f'Checkout Session creation error: {str(e)}',
            'checkout_url': None
        }

def create_customer_portal_session(user_id: int, return_url: str) -> Dict[str, Any]:
    """
    Create Customer Portal Session
    
    Args:
        user_id (int): User ID
        return_url (str): Return URL
        
    Returns:
        Dict[str, Any]: Portal Session information
    """
    try:
        if not configure_stripe():
            return {
                'success': False,
                'message': 'Stripe configuration error',
                'portal_url': None
            }
        
        # Get user's Stripe Customer ID
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT stripe_customer_id FROM users WHERE id = ?", (user_id,))
        result = cursor.fetchone()
        conn.close()
        
        if not result or not result['stripe_customer_id']:
            return {
                'success': False,
                'message': 'Stripe customer information not found',
                'portal_url': None
            }
        
        # Create Portal Session
        session = stripe.billing_portal.Session.create(
            customer=result['stripe_customer_id'],
            return_url=return_url
        )
        
        logger.info(f"Portal Session created successfully: {session.id} (user_id: {user_id})")
        
        return {
            'success': True,
            'message': 'Portal Session created successfully',
            'portal_url': session.url
        }
        
    except Exception as e:
        logger.error(f"Portal Session creation error: {str(e)}")
        return {
            'success': False,
            'message': f'Portal Session creation error: {str(e)}',
            'portal_url': None
        }

def verify_webhook_signature(payload: bytes, signature: str, secret: str) -> bool:
    """
    Verify Stripe Webhook signature
    
    Args:
        payload (bytes): Webhook payload
        signature (str): Stripe signature header
        secret (str): Webhook secret key
        
    Returns:
        bool: Signature validity
    """
    try:
        stripe.Webhook.construct_event(payload, signature, secret)
        return True
    except ValueError:
        logger.error("Webhook signature verification: Invalid payload")
        return False
    except stripe.error.SignatureVerificationError:
        logger.error("Webhook signature verification: Signature mismatch")
        return False

def is_webhook_event_processed(event_id: str) -> bool:
    """
    Check if Webhook event has already been processed (idempotency guarantee)
    
    Args:
        event_id (str): Stripe Event ID
        
    Returns:
        bool: Whether processed
    """
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id FROM webhook_events WHERE stripe_event_id = ?",
            (event_id,)
        )
        result = cursor.fetchone()
        conn.close()
        return result is not None
    except Exception as e:
        logger.error(f"Webhook processing status check error: {str(e)}")
        return False

def mark_webhook_event_processed(event_id: str, event_type: str, result: str = "success") -> bool:
    """
    Mark Webhook event as processed
    
    Args:
        event_id (str): Stripe Event ID
        event_type (str): Event type
        result (str): Processing result
        
    Returns:
        bool: Mark success
    """
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT OR REPLACE INTO webhook_events (stripe_event_id, event_type, processing_result) VALUES (?, ?, ?)",
            (event_id, event_type, result)
        )
        conn.commit()
        conn.close()
        return True
    except Exception as e:
        logger.error(f"Webhook event mark error: {str(e)}")
        return False

def upsert_subscription(subscription_data: Dict[str, Any]) -> bool:
    """
    Insert or update subscription information in DB
    
    Args:
        subscription_data (Dict[str, Any]): Subscription information
        
    Returns:
        bool: Processing success
    """
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Begin transaction
        cursor.execute("BEGIN")
        
        cursor.execute("""
            INSERT OR REPLACE INTO subscriptions (
                user_id, stripe_subscription_id, plan_id, status,
                current_period_start, current_period_end, cancel_at_period_end,
                trial_end, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        """, (
            subscription_data['user_id'],
            subscription_data['stripe_subscription_id'],
            subscription_data['plan_id'],
            subscription_data['status'],
            subscription_data['current_period_start'],
            subscription_data['current_period_end'],
            subscription_data['cancel_at_period_end'],
            subscription_data.get('trial_end')
        ))
        
        conn.commit()
        logger.info(f"Subscription updated successfully: {subscription_data['stripe_subscription_id']}")
        return True
        
    except Exception as e:
        logger.error(f"Subscription update error: {str(e)}")
        if 'conn' in locals():
            conn.rollback()
        return False
    finally:
        if 'conn' in locals():
            conn.close()

def handle_checkout_session_completed(event_data: Dict[str, Any]) -> bool:
    """
    Process checkout.session.completed event
    
    Args:
        event_data (Dict[str, Any]): Event data
        
    Returns:
        bool: Processing success
    """
    try:
        session = event_data.get('object', {})
        user_id = session.get('metadata', {}).get('user_id')
        
        if not user_id:
            logger.error("checkout.session.completed: user_id not found")
            return False
        
        subscription_id = session.get('subscription')
        if not subscription_id:
            logger.error("checkout.session.completed: subscription_id not found")
            return False
        
        # Get subscription details
        subscription = stripe.Subscription.retrieve(subscription_id)
        
        subscription_data = {
            'user_id': int(user_id),
            'stripe_subscription_id': subscription.id,
            'plan_id': 'Pro',
            'status': subscription.status,
            'current_period_start': datetime.fromtimestamp(subscription.current_period_start),
            'current_period_end': datetime.fromtimestamp(subscription.current_period_end),
            'cancel_at_period_end': subscription.cancel_at_period_end,
            'trial_end': datetime.fromtimestamp(subscription.trial_end) if subscription.trial_end else None
        }
        
        return upsert_subscription(subscription_data)
        
    except Exception as e:
        logger.error(f"checkout.session.completed processing error: {str(e)}")
        return False

def handle_subscription_updated(event_data: Dict[str, Any]) -> bool:
    """
    Process customer.subscription.updated event
    
    Args:
        event_data (Dict[str, Any]): Event data
        
    Returns:
        bool: Processing success
    """
    try:
        subscription = event_data.get('object', {})
        
        # Get user_id from subscription
        user_id = subscription.get('metadata', {}).get('user_id')
        if not user_id:
            # Reverse lookup user_id from Stripe Customer ID
            customer_id = subscription.get('customer')
            if customer_id:
                conn = get_db_connection()
                cursor = conn.cursor()
                cursor.execute("SELECT id FROM users WHERE stripe_customer_id = ?", (customer_id,))
                result = cursor.fetchone()
                conn.close()
                if result:
                    user_id = result['id']
        
        if not user_id:
            logger.error("subscription.updated: Could not identify user_id")
            return False
        
        subscription_data = {
            'user_id': int(user_id),
            'stripe_subscription_id': subscription['id'],
            'plan_id': 'Pro',
            'status': subscription['status'],
            'current_period_start': datetime.fromtimestamp(subscription['current_period_start']),
            'current_period_end': datetime.fromtimestamp(subscription['current_period_end']),
            'cancel_at_period_end': subscription['cancel_at_period_end'],
            'trial_end': datetime.fromtimestamp(subscription['trial_end']) if subscription.get('trial_end') else None
        }
        
        return upsert_subscription(subscription_data)
        
    except Exception as e:
        logger.error(f"subscription.updated processing error: {str(e)}")
        return False

def handle_subscription_deleted(event_data: Dict[str, Any]) -> bool:
    """
    Process customer.subscription.deleted event
    
    Args:
        event_data (Dict[str, Any]): Event data
        
    Returns:
        bool: Processing success
    """
    try:
        subscription = event_data.get('object', {})
        subscription_id = subscription.get('id')
        
        if not subscription_id:
            logger.error("subscription.deleted: subscription_id not found")
            return False
        
        # Update subscription status to 'canceled'
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE subscriptions SET status = 'canceled', updated_at = CURRENT_TIMESTAMP WHERE stripe_subscription_id = ?",
            (subscription_id,)
        )
        conn.commit()
        conn.close()
        
        logger.info(f"Subscription deletion processing completed: {subscription_id}")
        return True
        
    except Exception as e:
        logger.error(f"subscription.deleted processing error: {str(e)}")
        return False

def handle_invoice_paid(event_data: Dict[str, Any]) -> bool:
    """
    Process invoice.paid event
    
    Args:
        event_data (Dict[str, Any]): Event data
        
    Returns:
        bool: Processing success
    """
    try:
        invoice = event_data.get('object', {})
        subscription_id = invoice.get('subscription')
        
        if not subscription_id:
            logger.info("invoice.paid: Invoice is not for subscription")
            return True
        
        # Update subscription information
        subscription = stripe.Subscription.retrieve(subscription_id)
        
        # Identify user_id
        user_id = subscription.metadata.get('user_id')
        if not user_id:
            customer_id = subscription.customer
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM users WHERE stripe_customer_id = ?", (customer_id,))
            result = cursor.fetchone()
            conn.close()
            if result:
                user_id = result['id']
        
        if not user_id:
            logger.error("invoice.paid: Could not identify user_id")
            return False
        
        subscription_data = {
            'user_id': int(user_id),
            'stripe_subscription_id': subscription.id,
            'plan_id': 'Pro',
            'status': subscription.status,
            'current_period_start': datetime.fromtimestamp(subscription.current_period_start),
            'current_period_end': datetime.fromtimestamp(subscription.current_period_end),
            'cancel_at_period_end': subscription.cancel_at_period_end,
            'trial_end': datetime.fromtimestamp(subscription.trial_end) if subscription.trial_end else None
        }
        
        return upsert_subscription(subscription_data)
        
    except Exception as e:
        logger.error(f"invoice.paid processing error: {str(e)}")
        return False

def handle_invoice_payment_failed(event_data: Dict[str, Any]) -> bool:
    """
    Process invoice.payment_failed event
    
    Args:
        event_data (Dict[str, Any]): Event data
        
    Returns:
        bool: Processing success
    """
    try:
        invoice = event_data.get('object', {})
        subscription_id = invoice.get('subscription')
        
        if not subscription_id:
            logger.info("invoice.payment_failed: Invoice is not for subscription")
            return True
        
        # Update subscription information (to past_due status)
        subscription = stripe.Subscription.retrieve(subscription_id)
        
        # Identify user_id
        user_id = subscription.metadata.get('user_id')
        if not user_id:
            customer_id = subscription.customer
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM users WHERE stripe_customer_id = ?", (customer_id,))
            result = cursor.fetchone()
            conn.close()
            if result:
                user_id = result['id']
        
        if not user_id:
            logger.error("invoice.payment_failed: Could not identify user_id")
            return False
        
        subscription_data = {
            'user_id': int(user_id),
            'stripe_subscription_id': subscription.id,
            'plan_id': 'Pro',
            'status': subscription.status,  # Will become 'past_due'
            'current_period_start': datetime.fromtimestamp(subscription.current_period_start),
            'current_period_end': datetime.fromtimestamp(subscription.current_period_end),
            'cancel_at_period_end': subscription.cancel_at_period_end,
            'trial_end': datetime.fromtimestamp(subscription.trial_end) if subscription.trial_end else None
        }
        
        success = upsert_subscription(subscription_data)
        
        # Additional processing such as reminder notifications can be added here
        logger.warning(f"Payment failed: user_id={user_id}, subscription_id={subscription_id}")
        
        return success
        
    except Exception as e:
        logger.error(f"invoice.payment_failed processing error: {str(e)}")
        return False

def process_stripe_webhook(event: Dict[str, Any]) -> Dict[str, Any]:
    """
    Process Stripe Webhook event
    
    Args:
        event (Dict[str, Any]): Stripe Event
        
    Returns:
        Dict[str, Any]: Processing result
    """
    event_id = event.get('id')
    event_type = event.get('type')
    
    if not event_id or not event_type:
        return {
            'success': False,
            'message': 'Invalid event format'
        }
    
    # Idempotency check
    if is_webhook_event_processed(event_id):
        logger.info(f"Webhook already processed: {event_id}")
        return {
            'success': True,
            'message': 'Already processed'
        }
    
    try:
        success = False
        
        # Process according to event type
        if event_type == 'checkout.session.completed':
            success = handle_checkout_session_completed(event.get('data', {}))
        elif event_type == 'customer.subscription.updated':
            success = handle_subscription_updated(event.get('data', {}))
        elif event_type == 'customer.subscription.deleted':
            success = handle_subscription_deleted(event.get('data', {}))
        elif event_type == 'invoice.paid':
            success = handle_invoice_paid(event.get('data', {}))
        elif event_type == 'invoice.payment_failed':
            success = handle_invoice_payment_failed(event.get('data', {}))
        else:
            logger.info(f"Unsupported Webhook event: {event_type}")
            success = True  # Unsupported events are treated as success
        
        # Mark processing result
        mark_webhook_event_processed(
            event_id, event_type, "success" if success else "failed"
        )
        
        return {
            'success': success,
            'message': f'{event_type} processing completed' if success else f'{event_type} processing failed'
        }
        
    except Exception as e:
        logger.error(f"Webhook processing error: {str(e)}")
        mark_webhook_event_processed(event_id, event_type, f"error: {str(e)}")
        return {
            'success': False,
            'message': f'Processing error: {str(e)}'
        }

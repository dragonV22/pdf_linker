#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Configuration management module - PDF processing & PayPal payment link generation system

Handles saving, loading, exporting, and importing user settings.
Firestore-based multi-tenant version
"""

import os
import json
import logging
import paypalrestsdk
import secrets
import base64
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, Tuple, List
from dotenv import load_dotenv
from cryptography.fernet import Fernet

# Import Firestore adapter
try:
    from firestore_adapter import firestore_adapter
    FIRESTORE_ENABLED = True
except ImportError:
    FIRESTORE_ENABLED = False
    logger.warning("Firestore adapter not available. Using local file storage.")

# Load environment variables from .env file
load_dotenv()

# Logger configuration
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Default settings
DEFAULT_CONFIG = {
    # PayPal settings
    "paypal_mode": "sandbox",
    "paypal_client_id": "",
    "paypal_client_secret": "",
    
    # Stripe settings
    "stripe_mode": "test",
    "stripe_secret_key_test": "",
    "stripe_secret_key_live": "",
    "stripe_publishable_key_test": "",
    "stripe_publishable_key_live": "",
    "stripe_webhook_secret": "",
    
    # Payment provider settings
    "default_payment_provider": "paypal",  # paypal, stripe
    "enabled_payment_providers": ["paypal"],  # List of enabled payment providers
    
    # Currency and amount settings
    "default_currency": "USD",
    "supported_currencies": ["USD", "USD", "EUR"],
    "default_amount": 1000,
    
    # Payment link settings
    "payment_link_expire_days": 30,  # Payment link expiration (days)
    "payment_link_auto_tax": False,  # Automatic tax calculation
    "payment_link_allow_quantity_adjustment": False,  # Allow quantity adjustment
    
    # OCR settings
    "enable_customer_extraction": "1",
    "enable_amount_extraction": "1",
    "use_ai_ocr": False,
    "ocr_method": "tesseract",
    "ocr_endpoint": "",

    # Google Vision API settings (for AI OCR fallback)
    "google_vision_api_key": "",
    "enable_ai_ocr_fallback": True,  # Suggest AI OCR when standard OCR fails
    
    # Webhook settings
    "webhook_enable_signature_verification": True,
    "webhook_timeout_seconds": 30,
    "webhook_retry_attempts": 3,
    
    # Security settings
    "encrypt_api_keys": True,
    "api_key_rotation_days": 90
}

class ConfigManager:
    """
    Configuration management class
    Handles loading, saving, and validating settings
    """
    
    def __init__(self, config_path: str = "config.json"):
        """
        Initialize
        
        Args:
            config_path: Path to configuration file (default: config.json)
        """
        self.config_path = config_path
        self.config = self.load_config()
        
        # Update settings from environment variables (environment variables take priority)
        self.update_from_env()
    
    def load_config(self) -> Dict[str, Any]:
        """
        Load configuration file
        
        Returns:
            Configuration dictionary
        """
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, 'r', encoding='utf-8') as f:
                    config = json.load(f)
                logger.info(f"Configuration file loaded successfully: {self.config_path}")
                
                # Apply default values to old settings or missing keys
                for key, default_value in DEFAULT_CONFIG.items():
                    if key not in config:
                        config[key] = default_value
                    # If Stripe API key exists, ignore placeholder values and keep existing value
                    elif key.startswith('stripe_') and key.endswith(('_key_test', '_key_live')) and config[key].startswith(('pk_test_51234567890', 'sk_test_51234567890')):
                        logger.info(f"Placeholder value detected, overwriting with default: {key}")
                        config[key] = default_value
                    # If PayPal API key exists, ignore placeholder values and keep existing value
                    elif key.startswith(('client_id_', 'client_secret_', 'paypal_client_')) and config[key] in ['your_paypal_client_id', 'your_paypal_client_secret', 'your_client_id_sandbox', 'your_client_secret_sandbox', 'your_client_id_live', 'your_client_secret_live']:
                        logger.info(f"PayPal placeholder value detected, overwriting with default: {key}")
                        config[key] = default_value
                
                return config
            except Exception as e:
                logger.error(f"Configuration file load error: {str(e)}")
                return DEFAULT_CONFIG.copy()
        else:
            logger.info(f"Configuration file does not exist, using default settings: {self.config_path}")
            return DEFAULT_CONFIG.copy()
    
    def save_config(self, config: Dict[str, Any]) -> bool:
        """
        Save configuration file (both Firestore and local file)

        Args:
            config: Configuration dictionary to save

        Returns:
            Whether save was successful
        """
        try:
            # Update settings with passed keys (also accepts new keys)
            self.config.update(config)

            # 1. Save to Firestore (highest priority)
            firestore_success = False
            if FIRESTORE_ENABLED:
                try:
                    firestore_success = firestore_adapter.save_settings(self.config)
                    if firestore_success:
                        logger.info("Firestore settings saved successfully (user-specific settings)")
                except Exception as e:
                    logger.warning(f"Firestore settings save error (fallback): {str(e)}")

            # 2. Save to local file (fallback/backup)
            local_success = False
            try:
                with open(self.config_path, 'w', encoding='utf-8') as f:
                    json.dump(self.config, f, ensure_ascii=False, indent=2)
                logger.info(f"Local configuration file saved successfully: {self.config_path}")
                local_success = True
            except Exception as e:
                logger.error(f"Local configuration file save error: {str(e)}")

            # Return True if either one succeeds
            return firestore_success or local_success

        except Exception as e:
            logger.error(f"Settings save error: {str(e)}")
            return False
    
    def get_config(self) -> Dict[str, Any]:
        """
        Get current settings (multi-user version)

        Priority:
        1. Firestore (user-specific settings)
        2. Local file (config.json)
        3. Environment variables (Cloud Run common settings)

        Returns:
            Configuration dictionary
        """
        # 1. Get settings from Firestore (highest priority)
        if FIRESTORE_ENABLED:
            try:
                firestore_settings = firestore_adapter.get_settings()
                if firestore_settings:
                    # Merge Firestore settings and local settings
                    # Firestore settings take priority, missing items are supplemented from local
                    merged_config = self.config.copy()
                    merged_config.update(firestore_settings)

                    # Vision API key prioritizes Firestore (saved from settings screen in emulator environment)
                    if 'google_vision_api_key' in firestore_settings and firestore_settings['google_vision_api_key']:
                        merged_config['google_vision_api_key'] = firestore_settings['google_vision_api_key']
                        logger.info("Using Firestore Vision API key")
                    elif 'google_vision_api_key' in self.config and self.config['google_vision_api_key']:
                        merged_config['google_vision_api_key'] = self.config['google_vision_api_key']
                        logger.info("Using local Vision API key (fallback)")

                    logger.info("Using Firestore settings (user-specific settings)")
                    return merged_config
            except Exception as e:
                logger.warning(f"Firestore settings retrieval error (fallback): {str(e)}")

        # 2. Fallback: Local file + environment variables
        return self.config
    
    def validate_paypal_config(self) -> bool:
        """
        Verify if PayPal settings are valid
        
        Returns:
            True if valid, False if invalid
        """
        required_keys = ['paypal_client_id', 'paypal_client_secret', 'paypal_mode']
        return all(self.config.get(key) for key in required_keys)
    
    def export_config(self, export_path: Optional[str] = None) -> str:
        """
        Save settings to JSON file for export
        
        Args:
            export_path: Export destination path (auto-generated if not specified)
        
        Returns:
            Path of exported file
        """
        if export_path is None:
            export_dir = os.path.dirname(self.config_path)
            export_path = os.path.join(export_dir, "settings_export.json")
        
        try:
            with open(export_path, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, ensure_ascii=False, indent=2)
            logger.info(f"Settings export successful: {export_path}")
            return export_path
        except Exception as e:
            logger.error(f"Settings export error: {str(e)}")
            return ""
    
    def import_config(self, import_path: str) -> bool:
        """
        Import configuration file
        
        Args:
            import_path: Path to import from
        
        Returns:
            Whether import was successful
        """
        try:
            with open(import_path, 'r', encoding='utf-8') as f:
                imported_config = json.load(f)
            
            # Basic validation
            if not isinstance(imported_config, dict):
                logger.error("Invalid configuration file format")
                return False
            
            # Safe update (only required keys)
            safe_config = {}
            for key in DEFAULT_CONFIG.keys():
                if key in imported_config:
                    safe_config[key] = imported_config[key]
            
            # Update and save settings
            return self.save_config(safe_config)
        except Exception as e:
            logger.error(f"Settings import error: {str(e)}")
            return False
    
    def update_from_env(self) -> None:
        """
        Update settings from environment variables
        Environment variables take priority over configuration file
        """
        # Mapping of PayPal API credentials and app settings
        env_mapping = {
            # PayPal API credentials
            "PAYPAL_CLIENT_ID": "paypal_client_id",
            "PAYPAL_CLIENT_SECRET": "paypal_client_secret",
            "PAYPAL_MODE": "paypal_mode",
            # Stripe API credentials
            "STRIPE_SECRET_KEY": "stripe_secret_key_test",  # Default is for testing
            "STRIPE_SECRET_KEY_TEST": "stripe_secret_key_test",
            "STRIPE_SECRET_KEY_LIVE": "stripe_secret_key_live",
            "STRIPE_PUBLISHABLE_KEY": "stripe_publishable_key_test",  # Default is for testing
            "STRIPE_PUBLISHABLE_KEY_TEST": "stripe_publishable_key_test",
            "STRIPE_PUBLISHABLE_KEY_LIVE": "stripe_publishable_key_live",
            "STRIPE_WEBHOOK_SECRET": "stripe_webhook_secret",
            "STRIPE_MODE": "stripe_mode",
            # Payment provider settings
            "DEFAULT_PAYMENT_PROVIDER": "default_payment_provider",
            # App settings
            "DEFAULT_CURRENCY": "default_currency",
            "DEFAULT_AMOUNT": "default_amount",
            "ENABLE_CUSTOMER_EXTRACTION": "enable_customer_extraction",
            "ENABLE_AMOUNT_EXTRACTION": "enable_amount_extraction",
            "USE_AI_OCR": "use_ai_ocr",
            "OCR_METHOD": "ocr_method",
            "OCR_ENDPOINT": "ocr_endpoint",
            # Security settings
            "ENCRYPT_API_KEYS": "encrypt_api_keys",
            # Payment link settings
            "PAYMENT_LINK_EXPIRE_DAYS": "payment_link_expire_days"
        }
        
        updated = False
        for env_key, config_key in env_mapping.items():
            env_value = os.getenv(env_key)
            if env_value is not None and env_value.strip() != "":
                # Type conversion
                if config_key in ["default_amount", "payment_link_expire_days"]:
                    try:
                        env_value = int(env_value)
                    except ValueError:
                        logger.warning(f"Could not convert environment variable {env_key} value to integer: {env_value}")
                        continue
                elif config_key in ["use_ai_ocr", "encrypt_api_keys"]:
                    env_value = env_value.lower() in ["true", "1", "yes"]
                elif config_key in ["enabled_payment_providers"] and isinstance(env_value, str):
                    # Convert comma-separated string to list
                    env_value = [provider.strip() for provider in env_value.split(",")]
                
                # Protect user settings: do not overwrite values already set by user with environment variables
                current_value = self.config.get(config_key)
                should_update = True

                # PayPal settings protection
                if config_key.startswith(('paypal_', 'client_id', 'client_secret')) and current_value not in [None, '', 'your_paypal_client_id', 'your_paypal_client_secret']:
                    logger.info(f"PayPal settings protection: keeping user-set value {config_key}")
                    should_update = False

                # Stripe settings protection
                elif config_key.startswith('stripe_') and current_value not in [None, '', 'pk_test_51234567890abcdef', 'sk_test_51234567890abcdef']:
                    logger.info(f"Stripe settings protection: keeping user-set value {config_key}")
                    should_update = False

                # Update settings
                if should_update and env_value != current_value:
                    self.config[config_key] = env_value
                    updated = True
                    logger.debug(f"Updated setting from environment variable: {config_key} = {env_value}")
        
        # Add security-related settings
        self.config["admin_username"] = os.getenv("ADMIN_USERNAME", "admin")
        self.config["admin_password"] = os.getenv("ADMIN_PASSWORD", "")
        self.config["secret_key"] = os.getenv("SECRET_KEY", secrets.token_hex(16))
        self.config["enable_https"] = os.getenv("ENABLE_HTTPS", "").lower() in ["true", "1", "yes"]
        
        if updated:
            logger.info("Settings updated from environment variables (not saved to file)")
            
    def test_paypal_connection(self, client_id: Optional[str] = None, client_secret: Optional[str] = None, mode: Optional[str] = None) -> Tuple[bool, str]:
        """
        Test connection to PayPal API
        
        Returns:
            Whether connection was successful
        """
        # Use provided credentials if available, otherwise use stored config
        test_client_id = client_id if client_id is not None else self.config.get('paypal_client_id')
        test_client_secret = client_secret if client_secret is not None else self.config.get('paypal_client_secret')
        test_mode = mode if mode is not None else self.config.get('paypal_mode', 'sandbox')

        if not test_client_id or not test_client_secret:
            msg = "PayPal Client ID or Client Secret is not configured."
            logger.error(msg)
            return False, msg

        try:
            paypalrestsdk.configure({
                "mode": test_mode,
                "client_id": test_client_id,
                "client_secret": test_client_secret
            })
            
            # Perform a simple API call to test the connection with timeout
            import requests
            from requests.adapters import HTTPAdapter
            from urllib3.util.retry import Retry
            
            # Configure PayPalRestSDK HTTP client
            session = requests.Session()
            retry_strategy = Retry(
                total=2,  # Maximum 2 retries
                backoff_factor=1,  # Backoff factor between retries
                status_forcelist=[429, 500, 502, 503, 504]  # HTTP status codes to retry
            )
            adapter = HTTPAdapter(max_retries=retry_strategy)
            session.mount("http://", adapter)
            session.mount("https://", adapter)
            
            # Add timeout settings and call API
            paypalrestsdk.api.default_api_client.session = session
            payments = paypalrestsdk.Payment.all({'count': 1}, {'timeout': (5, 10)})  # Connection timeout 5 seconds, read timeout 10 seconds
            
            # If the above call doesn't raise an exception, the connection is successful
            msg = "Successfully connected to PayPal API."
            logger.info(msg)
            return True, msg
        except paypalrestsdk.exceptions.PayPalError as e:
            # Handle PayPal specific errors (e.g., authentication failure)
            error_message = str(e)
            if hasattr(e, 'message') and isinstance(e.message, dict) and 'message' in e.message: # type: ignore
                error_message = e.message['message'] # type: ignore
            elif hasattr(e, 'response') and hasattr(e.response, 'text'): # type: ignore
                 try:
                    error_details = json.loads(e.response.text) # type: ignore
                    if 'error_description' in error_details:
                        error_message = error_details['error_description']
                    elif 'message' in error_details:
                        error_message = error_details['message']
                 except json.JSONDecodeError:
                    error_message = e.response.text # type: ignore

            full_msg = f"PayPal API connection test error: {error_message}"
            logger.error(full_msg)
            return False, full_msg
        except Exception as e:
            # Handle other exceptions (e.g., network issues)
            full_msg = f"Unexpected error occurred during PayPal API connection test: {str(e)}"
            logger.error(full_msg)
            return False, full_msg
    
    def validate_stripe_config(self) -> Dict[str, Any]:
        """
        Validate whether Stripe settings are valid
        
        Returns:
            Dictionary containing validation result
        """
        result = {
            'valid': False,
            'errors': [],
            'warnings': [],
            'details': {}
        }
        
        stripe_mode = self.config.get('stripe_mode', 'test')
        
        # Set required keys according to mode
        if stripe_mode == 'test':
            secret_key = self.config.get('stripe_secret_key_test', '')
            publishable_key = self.config.get('stripe_publishable_key_test', '')
            key_prefix_secret = 'sk_test_'
            key_prefix_publishable = 'pk_test_'
        else:  # live mode
            secret_key = self.config.get('stripe_secret_key_live', '')
            publishable_key = self.config.get('stripe_publishable_key_live', '')
            key_prefix_secret = 'sk_live_'
            key_prefix_publishable = 'pk_live_'
        
        # Validate Secret Key
        if not secret_key:
            result['errors'].append(f'Stripe Secret Key (for {stripe_mode} mode) is not configured')
        elif not secret_key.startswith(key_prefix_secret):
            result['errors'].append(f'Stripe Secret Key format is not appropriate for {stripe_mode} mode')
        else:
            result['details']['secret_key_valid'] = True
        
        # Validate Publishable Key
        if not publishable_key:
            result['errors'].append(f'Stripe Publishable Key (for {stripe_mode} mode) is not configured')
        elif not publishable_key.startswith(key_prefix_publishable):
            result['errors'].append(f'Stripe Publishable Key format is not appropriate for {stripe_mode} mode')
        else:
            result['details']['publishable_key_valid'] = True
        
        # Validate Webhook Secret (optional)
        webhook_secret = self.config.get('stripe_webhook_secret', '')
        if webhook_secret and not webhook_secret.startswith('whsec_'):
            result['warnings'].append('Stripe Webhook Secret format may be incorrect')
        elif webhook_secret:
            result['details']['webhook_secret_valid'] = True
        
        # Validate payment provider settings
        default_provider = self.config.get('default_payment_provider', 'paypal')
        enabled_providers = self.config.get('enabled_payment_providers', ['paypal'])
        
        if default_provider not in enabled_providers:
            result['warnings'].append(f'Default payment provider "{default_provider}" is not in the enabled provider list')
        
        # Validate currency settings
        supported_currencies = self.config.get('supported_currencies', ['USD'])
        default_currency = self.config.get('default_currency', 'USD')
        
        if default_currency not in supported_currencies:
            result['warnings'].append(f'Default currency "{default_currency}" is not in the supported currency list')
        
        # Overall validity determination
        result['valid'] = len(result['errors']) == 0
        result['details']['stripe_mode'] = stripe_mode
        result['details']['enabled_providers'] = enabled_providers
        result['details']['default_provider'] = default_provider
        
        return result
    
    def test_stripe_connection(self, secret_key: Optional[str] = None, mode: Optional[str] = None) -> Tuple[bool, str, Dict[str, Any]]:
        """
        Test connection to Stripe API
        
        Args:
            secret_key: Secret Key for testing (if not specified, get from settings)
            mode: Mode for testing (if not specified, get from settings)
        
        Returns:
            Whether connection was successful, message, detailed information
        """
        try:
            import stripe
        except ImportError:
            return False, "Stripe library is not installed", {}
        
        test_mode = mode if mode is not None else self.config.get('stripe_mode', 'test')
        
        if secret_key is None:
            if test_mode == 'test':
                test_secret_key = self.config.get('stripe_secret_key_test', '')
            else:
                test_secret_key = self.config.get('stripe_secret_key_live', '')
        else:
            test_secret_key = secret_key
        
        if not test_secret_key:
            return False, f"Stripe Secret Key (for {test_mode} mode) is not configured", {}
        
        # Decryption processing (if encrypted)
        decrypted_key = self._decrypt_api_key(test_secret_key)
        if decrypted_key:
            test_secret_key = decrypted_key
        
        try:
            # Set Stripe API key
            stripe.api_key = test_secret_key
            
            # Retrieve account information for testing
            account = stripe.Account.retrieve()
            
            # For test environment, consider payment functionality as enabled
            is_test_mode = test_mode == 'test'
            effective_charges_enabled = account.charges_enabled or is_test_mode
            
            details = {
                'account_id': account.id,
                'business_profile': account.business_profile.name if account.business_profile else None,
                'country': account.country,
                'default_currency': account.default_currency,
                'charges_enabled': effective_charges_enabled,
                'payouts_enabled': account.payouts_enabled,
                'details_submitted': account.details_submitted,
                'mode': test_mode,
                'is_test_mode': is_test_mode,
                'raw_charges_enabled': account.charges_enabled
            }
            
            msg = f"Successfully connected to Stripe API ({test_mode} mode)"
            logger.info(msg)
            return True, msg, details
            
        except stripe.error.AuthenticationError as e:
            msg = f"Stripe API authentication error: {str(e)}"
            logger.error(msg)
            return False, msg, {}
        except stripe.error.APIConnectionError as e:
            msg = f"Stripe API connection error: {str(e)}"
            logger.error(msg)
            return False, msg, {}
        except Exception as e:
            msg = f"Unexpected error occurred during Stripe API connection test: {str(e)}"
            logger.error(msg)
            return False, msg, {}
    
    def get_encryption_key(self) -> bytes:
        """
        Get or generate encryption key
        
        Returns:
            Encryption key
        """
        key_file = os.path.join(os.path.dirname(self.config_path), '.encryption_key')
        
        if os.path.exists(key_file):
            with open(key_file, 'rb') as f:
                return f.read()
        else:
            # Generate new key
            key = Fernet.generate_key()
            with open(key_file, 'wb') as f:
                f.write(key)
            
            # Restrict file permissions
            os.chmod(key_file, 0o600)
            logger.info("Generated new encryption key")
            return key
    
    def _encrypt_api_key(self, api_key: str) -> str:
        """
        Encrypt API key
        
        Args:
            api_key: API key to encrypt
        
        Returns:
            Encrypted API key (Base64 encoded)
        """
        if not self.config.get('encrypt_api_keys', True):
            return api_key
        
        if not api_key:
            return api_key
        
        try:
            key = self.get_encryption_key()
            f = Fernet(key)
            encrypted = f.encrypt(api_key.encode())
            return base64.b64encode(encrypted).decode()
        except Exception as e:
            logger.error(f"API key encryption error: {str(e)}")
            return api_key
    
    def _decrypt_api_key(self, encrypted_api_key: str) -> Optional[str]:
        """
        Decrypt API key
        
        Args:
            encrypted_api_key: Encrypted API key
        
        Returns:
            Decrypted API key (None on failure)
        """
        if not self.config.get('encrypt_api_keys', True):
            return None
        
        if not encrypted_api_key:
            return None
        
        try:
            key = self.get_encryption_key()
            f = Fernet(key)
            encrypted_bytes = base64.b64decode(encrypted_api_key.encode())
            decrypted = f.decrypt(encrypted_bytes)
            return decrypted.decode()
        except Exception as e:
            logger.debug(f"API key decryption skipped (possibly plaintext): {str(e)}")
            return None
    
    def save_stripe_config(self, stripe_config: Dict[str, Any]) -> Dict[str, Any]:
        """
        Safely save Stripe settings (encryption support, Firestore support)

        Args:
            stripe_config: Stripe settings dictionary

        Returns:
            Save result
        """
        result = {
            'success': False,
            'message': '',
            'encrypted_fields': [],
            'firestore_saved': False,
            'local_saved': False
        }

        try:
            # Encrypt sensitive information
            sensitive_fields = [
                'stripe_secret_key_test',
                'stripe_secret_key_live',
                'stripe_webhook_secret'
            ]

            config_to_save = stripe_config.copy()

            if self.config.get('encrypt_api_keys', True):
                for field in sensitive_fields:
                    if field in config_to_save and config_to_save[field]:
                        encrypted_value = self._encrypt_api_key(config_to_save[field])
                        config_to_save[field] = encrypted_value
                        result['encrypted_fields'].append(field)

            # Save settings (both Firestore and local file)
            success = self.save_config(config_to_save)

            if success:
                result['success'] = True
                result['message'] = 'Stripe settings saved successfully'
                if result['encrypted_fields']:
                    result['message'] += f' (encrypted fields: {", ".join(result["encrypted_fields"])})'
            else:
                result['message'] = 'Failed to save settings'

            return result

        except Exception as e:
            result['message'] = f'Stripe settings save error: {str(e)}'
            logger.error(result['message'])
            return result
    
    def get_payment_providers_status(self) -> Dict[str, Any]:
        """
        Get status of available payment providers
        
        Returns:
            Provider status dictionary
        """
        status = {
            'providers': {},
            'default_provider': self.config.get('default_payment_provider', 'paypal'),
            'enabled_providers': self.config.get('enabled_payment_providers', ['paypal'])
        }
        
        # PayPal status
        paypal_valid = self.validate_paypal_config()
        paypal_connection = False
        
        if paypal_valid:
            try:
                paypal_connection, _ = self.test_paypal_connection()
            except:
                paypal_connection = False
        
        status['providers']['paypal'] = {
            'name': 'PayPal',
            'configured': paypal_valid,
            'connected': paypal_connection,
            'mode': self.config.get('paypal_mode', 'sandbox')
        }
        
        # Stripe status
        stripe_validation = self.validate_stripe_config()
        stripe_connection = False
        stripe_details = {}
        
        if stripe_validation['valid']:
            try:
                stripe_connection, _, stripe_details = self.test_stripe_connection()
            except:
                stripe_connection = False
        
        status['providers']['stripe'] = {
            'name': 'Stripe',
            'configured': stripe_validation['valid'],
            'connected': stripe_connection,
            'mode': self.config.get('stripe_mode', 'test'),
            'details': stripe_details
        }
        
        return status
    
    def validate_config_schema(self, config: Dict[str, Any]) -> Dict[str, Any]:
        """
        Comprehensive validation of configuration schema
        
        Args:
            config: Configuration dictionary to validate
        
        Returns:
            Validation result
        """
        result = {
            'valid': True,
            'errors': [],
            'warnings': [],
            'sections': {}
        }
        
        # PayPal settings validation
        paypal_section = {
            'valid': True,
            'errors': [],
            'warnings': []
        }
        
        if 'paypal_client_id' in config or 'paypal_client_secret' in config:
            if not config.get('paypal_client_id'):
                paypal_section['errors'].append('PayPal Client ID is not configured')
            if not config.get('paypal_client_secret'):
                paypal_section['errors'].append('PayPal Client Secret is not configured')
            
            paypal_mode = config.get('paypal_mode', 'sandbox')
            if paypal_mode not in ['sandbox', 'live']:
                paypal_section['errors'].append(f'PayPal mode is invalid: {paypal_mode}')
        
        paypal_section['valid'] = len(paypal_section['errors']) == 0
        result['sections']['paypal'] = paypal_section
        
        # Stripe settings validation
        stripe_validation = self.validate_stripe_config()
        result['sections']['stripe'] = {
            'valid': stripe_validation['valid'],
            'errors': stripe_validation['errors'],
            'warnings': stripe_validation['warnings']
        }
        
        # Currency settings validation
        currency_section = {
            'valid': True,
            'errors': [],
            'warnings': []
        }
        
        valid_currencies = ['USD', 'USD', 'EUR', 'GBP', 'AUD', 'CAD', 'CHF', 'SEK', 'NOK', 'DKK']
        default_currency = config.get('default_currency', 'USD')
        supported_currencies = config.get('supported_currencies', ['USD'])
        
        if default_currency not in valid_currencies:
            currency_section['warnings'].append(f'Default currency "{default_currency}" is not common')
        
        for currency in supported_currencies:
            if currency not in valid_currencies:
                currency_section['warnings'].append(f'Supported currency "{currency}" is not common')
        
        result['sections']['currency'] = currency_section
        
        # Payment provider settings validation
        provider_section = {
            'valid': True,
            'errors': [],
            'warnings': []
        }
        
        valid_providers = ['paypal', 'stripe']
        default_provider = config.get('default_payment_provider', 'paypal')
        enabled_providers = config.get('enabled_payment_providers', ['paypal'])
        
        if default_provider not in valid_providers:
            provider_section['errors'].append(f'Invalid default payment provider: {default_provider}')
        
        for provider in enabled_providers:
            if provider not in valid_providers:
                provider_section['errors'].append(f'Invalid payment provider: {provider}')
        
        if default_provider not in enabled_providers:
            provider_section['warnings'].append('Default payment provider is not in the enabled provider list')
        
        provider_section['valid'] = len(provider_section['errors']) == 0
        result['sections']['payment_providers'] = provider_section
        
        # Overall validity determination
        result['valid'] = all(section['valid'] for section in result['sections'].values())
        
        # Integrate all errors and warnings
        for section in result['sections'].values():
            result['errors'].extend(section['errors'])
            result['warnings'].extend(section['warnings'])
        
        return result
    
    def export_config_with_encryption(self, export_path: Optional[str] = None, include_sensitive: bool = False) -> Dict[str, Any]:
        """
        Export settings with encryption support
        
        Args:
            export_path: Export destination path
            include_sensitive: Whether to include sensitive information
        
        Returns:
            Export result
        """
        result = {
            'success': False,
            'message': '',
            'export_path': '',
            'excluded_fields': []
        }
        
        try:
            if export_path is None:
                export_dir = os.path.dirname(self.config_path)
                timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                export_path = os.path.join(export_dir, f"settings_export_{timestamp}.json")
            
            # Prepare settings for export
            export_config = self.config.copy()
            
            # Exclude sensitive information
            sensitive_fields = [
                'paypal_client_secret',
                'stripe_secret_key_test',
                'stripe_secret_key_live',
                'stripe_webhook_secret',
                'admin_password',
                'secret_key'
            ]
            
            if not include_sensitive:
                for field in sensitive_fields:
                    if field in export_config:
                        del export_config[field]
                        result['excluded_fields'].append(field)
            
            # Add metadata
            export_data = {
                'export_timestamp': datetime.now().isoformat(),
                'export_version': '1.0',
                'include_sensitive': include_sensitive,
                'config': export_config
            }
            
            # Save to file
            with open(export_path, 'w', encoding='utf-8') as f:
                json.dump(export_data, f, ensure_ascii=False, indent=2)
            
            result['success'] = True
            result['message'] = 'Settings export completed'
            result['export_path'] = export_path
            
            if result['excluded_fields']:
                result['message'] += f' (excluded fields: {", ".join(result["excluded_fields"])})'
            
            logger.info(f"Settings export successful: {export_path}")
            return result
            
        except Exception as e:
            result['message'] = f'Settings export error: {str(e)}'
            logger.error(result['message'])
            return result
    
    def import_config_with_validation(self, import_path: str, validate_before_save: bool = True) -> Dict[str, Any]:
        """
        Import settings with validation functionality
        
        Args:
            import_path: Path to import from
            validate_before_save: Whether to perform validation before saving
        
        Returns:
            Import result
        """
        result = {
            'success': False,
            'message': '',
            'validation_result': {},
            'imported_fields': []
        }
        
        try:
            with open(import_path, 'r', encoding='utf-8') as f:
                import_data = json.load(f)
            
            # Basic format check
            if not isinstance(import_data, dict):
                result['message'] = 'Invalid configuration file format'
                return result
            
            # Version-specific import processing
            if 'config' in import_data:
                # New format (with metadata)
                imported_config = import_data['config']
                import_version = import_data.get('export_version', '1.0')
                logger.info(f"Settings import: version {import_version}")
            else:
                # Old format (settings only)
                imported_config = import_data
            
            # Execute validation
            if validate_before_save:
                validation_result = self.validate_config_schema(imported_config)
                result['validation_result'] = validation_result
                
                if not validation_result['valid']:
                    result['message'] = f"Settings validation error: {', '.join(validation_result['errors'])}"
                    return result
            
            # Safe update (known keys only)
            safe_config = {}
            for key in DEFAULT_CONFIG.keys():
                if key in imported_config:
                    safe_config[key] = imported_config[key]
                    result['imported_fields'].append(key)
            
            # Additional safe keys (keys that may be added dynamically)
            additional_safe_keys = [
                'admin_username',
                'admin_password',
                'secret_key'
            ]
            
            for key in additional_safe_keys:
                if key in imported_config:
                    safe_config[key] = imported_config[key]
                    result['imported_fields'].append(key)
            
            # Update and save settings
            success = self.save_config(safe_config)
            
            if success:
                result['success'] = True
                result['message'] = f'Settings import completed ({len(result["imported_fields"])} items)'
            else:
                result['message'] = 'Failed to save settings'
            
            return result
            
        except FileNotFoundError:
            result['message'] = 'Import file not found'
            return result
        except json.JSONDecodeError as e:
            result['message'] = f'JSON parsing error: {str(e)}'
            return result
        except Exception as e:
            result['message'] = f'Settings import error: {str(e)}'
            logger.error(result['message'])
            return result


# Singleton instance
config_manager = ConfigManager()


from flask import g, has_request_context

# (ConfigManager class definition)

# (ConfigManager instantiation)

def get_config() -> Dict[str, Any]:
    """
    Get current settings (helper function)
    Firestore-compatible version
    
    Returns:
        Settings dictionary
    """
    # Prioritize g.settings if set within request context
    if has_request_context() and hasattr(g, 'settings') and g.settings is not None:
        return g.settings

    # Outside request context, or if g.settings is not set
    # Fallback: traditional file-based
    return config_manager.get_config()


def save_config(config: Dict[str, Any]) -> bool:
    """
    Save settings (helper function)
    Firestore-compatible version
    
    Args:
        config: Settings to save
        
    Returns:
        Whether save was successful
    """
    if FIRESTORE_ENABLED:
        # Save settings to Firestore
        return firestore_adapter.save_config(config)
    else:
        # Fallback: traditional file-based
        return config_manager.save_config(config)

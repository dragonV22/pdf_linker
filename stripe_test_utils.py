#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Stripe functionality test utility
Comprehensive testing for Stripe Payment Links API functionality
"""

import os
import json
import logging
from typing import Dict, Any, List
from datetime import datetime

# Logger configuration
logger = logging.getLogger(__name__)

def run_stripe_comprehensive_test() -> Dict[str, Any]:
    """
    Run comprehensive Stripe functionality tests
    
    Returns:
        Dict[str, Any]: Test results
    """
    try:
        logger.info("Starting Stripe comprehensive test")
        
        test_results = {
            'overall_success': False,
            'timestamp': datetime.now().isoformat(),
            'tests': {}
        }
        
        # 1. Configuration validation test
        logger.info("1. Running Stripe configuration validation test...")
        config_test = test_stripe_configuration()
        test_results['tests']['configuration'] = config_test
        
        # 2. Connection test
        logger.info("2. Running Stripe connection test...")
        connection_test = test_stripe_connection_comprehensive()
        test_results['tests']['connection'] = connection_test
        
        # 3. Payment Link creation test
        logger.info("3. Running Stripe Payment Link creation test...")
        payment_link_test = test_stripe_payment_link_creation()
        test_results['tests']['payment_link_creation'] = payment_link_test
        
        # 4. OCR integration test
        logger.info("4. Running Stripe OCR integration test...")
        ocr_integration_test = test_stripe_ocr_integration()
        test_results['tests']['ocr_integration'] = ocr_integration_test
        
        # 5. Error handling test
        logger.info("5. Running Stripe error handling test...")
        error_handling_test = test_stripe_error_handling()
        test_results['tests']['error_handling'] = error_handling_test
        
        # Overall success determination
        all_tests_passed = all(
            test.get('success', False) for test in test_results['tests'].values()
        )
        test_results['overall_success'] = all_tests_passed
        
        # Generate summary
        passed_count = sum(1 for test in test_results['tests'].values() if test.get('success', False))
        total_count = len(test_results['tests'])
        
        test_results['summary'] = {
            'passed': passed_count,
            'total': total_count,
            'success_rate': f"{(passed_count/total_count)*100:.1f}%" if total_count > 0 else "0%"
        }
        
        logger.info(f"Stripe comprehensive test completed: {passed_count}/{total_count} passed")
        
        return test_results
        
    except Exception as e:
        logger.error(f"Stripe comprehensive test error: {str(e)}")
        return {
            'overall_success': False,
            'timestamp': datetime.now().isoformat(),
            'error': str(e),
            'tests': {},
            'summary': {'passed': 0, 'total': 0, 'success_rate': '0%'}
        }

def test_stripe_configuration() -> Dict[str, Any]:
    """
    Stripe configuration validation test
    """
    try:
        from stripe_utils import validate_stripe_configuration
        
        result = validate_stripe_configuration()
        
        return {
            'success': result.get('valid', False),
            'message': 'Stripe configuration validation completed',
            'details': result
        }
        
    except Exception as e:
        logger.error(f"Stripe configuration validation test error: {str(e)}")
        return {
            'success': False,
            'message': f'Configuration validation test error: {str(e)}',
            'details': {}
        }

def test_stripe_connection_comprehensive() -> Dict[str, Any]:
    """
    Comprehensive Stripe connection test
    """
    try:
        from stripe_utils import test_stripe_connection
        
        result = test_stripe_connection()
        
        # Additional connection test items
        additional_tests = {}
        
        if result.get('success'):
            # Check account details
            details = result.get('details', {})
            additional_tests['account_active'] = bool(details.get('charges_enabled'))
            additional_tests['currency_support'] = details.get('default_currency') in ['USD', 'usd', 'eur']
            additional_tests['country_code'] = bool(details.get('country'))
        
        return {
            'success': result.get('success', False),
            'message': result.get('message', 'Connection test failed'),
            'details': {
                **result.get('details', {}),
                'additional_tests': additional_tests
            }
        }
        
    except Exception as e:
        logger.error(f"Stripe connection test error: {str(e)}")
        return {
            'success': False,
            'message': f'Connection test error: {str(e)}',
            'details': {}
        }

def test_stripe_payment_link_creation() -> Dict[str, Any]:
    """
    Stripe Payment Link creation test
    """
    try:
        from stripe_utils import create_stripe_payment_link
        
        # Dummy data for testing
        test_cases = [
            {
                'name': 'Basic Test',
                'amount': 1000,
                'customer_name': 'Test Customer',
                'description': 'Test Payment',
                'currency': 'USD'
            },
            {
                'name': 'High Amount Test',
                'amount': 100000,
                'customer_name': 'High Amount Test Customer',
                'description': 'High Amount Payment Test',
                'currency': 'USD'
            },
            {
                'name': 'Low Amount Test',
                'amount': 100,
                'customer_name': 'Low Amount Test Customer',
                'description': 'Low Amount Payment Test',
                'currency': 'USD'
            }
        ]
        
        test_results = []
        overall_success = True
        
        for test_case in test_cases:
            try:
                result = create_stripe_payment_link(
                    amount=test_case['amount'],
                    customer_name=test_case['customer_name'],
                    description=test_case['description'],
                    currency=test_case['currency']
                )
                
                test_success = result.get('success', False)
                if not test_success:
                    overall_success = False
                
                test_results.append({
                    'test_name': test_case['name'],
                    'success': test_success,
                    'message': result.get('message', ''),
                    'payment_link_created': bool(result.get('payment_link'))
                })
                
            except Exception as e:
                overall_success = False
                test_results.append({
                    'test_name': test_case['name'],
                    'success': False,
                    'message': f'Test error: {str(e)}',
                    'payment_link_created': False
                })
        
        return {
            'success': overall_success,
            'message': f'Payment Link creation test completed ({sum(1 for r in test_results if r["success"])}/{len(test_results)} passed)',
            'details': {
                'test_results': test_results,
                'total_tests': len(test_results),
                'passed_tests': sum(1 for r in test_results if r['success'])
            }
        }
        
    except Exception as e:
        logger.error(f"Stripe Payment Link creation test error: {str(e)}")
        return {
            'success': False,
            'message': f'Payment Link creation test error: {str(e)}',
            'details': {}
        }

def test_stripe_ocr_integration() -> Dict[str, Any]:
    """
    Stripe OCR integration test
    """
    try:
        from payment_utils import create_payment_link_from_ocr
        from payment_utils import extract_and_validate_payment_data
        
        # OCR data for testing
        test_ocr_data = [
            {
                'name': 'Valid Data',
                'data': {
                    'customer_name': 'Test Corporation',
                    'amount': '10,000',
                    'date': '2024-01-15'
                }
            },
            {
                'name': 'Data with Currency Symbol',
                'data': {
                    '顧客名': 'Sample Company',
                    '金額': '$5,500',
                    '日付': '2024-02-01'
                }
            },
            {
                'name': 'Numeric Data',
                'data': {
                    'customer_name': 'Numeric Test Company',
                    'amount': 25000,
                    'date': '2024-03-01'
                }
            }
        ]
        
        test_results = []
        overall_success = True
        
        for test_case in test_ocr_data:
            try:
                # Data extraction and validation test
                validation_result = extract_and_validate_payment_data(test_case['data'])
                
                if validation_result.get('valid'):
                    # Payment Link creation test
                    payment_result = create_payment_link_from_ocr(
                        provider='stripe',
                        ocr_data=test_case['data'],
                        filename=f"test_{test_case['name']}.pdf"
                    )
                    
                    test_success = payment_result.get('success', False)
                else:
                    test_success = False
                    payment_result = {'message': 'Data validation failed'}
                
                if not test_success:
                    overall_success = False
                
                test_results.append({
                    'test_name': test_case['name'],
                    'success': test_success,
                    'validation_result': validation_result,
                    'payment_result': {
                        'success': payment_result.get('success', False),
                        'message': payment_result.get('message', ''),
                        'payment_link_created': bool(payment_result.get('payment_link'))
                    }
                })
                
            except Exception as e:
                overall_success = False
                test_results.append({
                    'test_name': test_case['name'],
                    'success': False,
                    'error': str(e),
                    'validation_result': {},
                    'payment_result': {}
                })
        
        return {
            'success': overall_success,
            'message': f'OCR integration test completed ({sum(1 for r in test_results if r["success"])}/{len(test_results)} passed)',
            'details': {
                'test_results': test_results,
                'total_tests': len(test_results),
                'passed_tests': sum(1 for r in test_results if r['success'])
            }
        }
        
    except Exception as e:
        logger.error(f"Stripe OCR integration test error: {str(e)}")
        return {
            'success': False,
            'message': f'OCR integration test error: {str(e)}',
            'details': {}
        }

def test_stripe_error_handling() -> Dict[str, Any]:
    """
    Stripe error handling test
    """
    try:
        from stripe_utils import create_stripe_payment_link, test_stripe_connection
        
        error_test_cases = [
            {
                'name': 'Invalid Amount Test',
                'test_func': lambda: create_stripe_payment_link(
                    amount=-100,  # Negative amount
                    customer_name='Test Customer',
                    description='Error Test'
                ),
                'expected_error': True
            },
            {
                'name': 'Empty Customer Name Test',
                'test_func': lambda: create_stripe_payment_link(
                    amount=1000,
                    customer_name='',  # Empty customer name
                    description='Error Test'
                ),
                'expected_error': False  # Should be able to process even if empty
            },
            {
                'name': 'Invalid API Key Test',
                'test_func': lambda: test_stripe_connection('sk_test_invalid_key'),
                'expected_error': True
            }
        ]
        
        test_results = []
        overall_success = True
        
        for test_case in error_test_cases:
            try:
                result = test_case['test_func']()
                
                # If error is expected
                if test_case['expected_error']:
                    test_success = not result.get('success', True)  # Failure is expected
                else:
                    test_success = result.get('success', False)  # Success is expected
                
                if not test_success:
                    overall_success = False
                
                test_results.append({
                    'test_name': test_case['name'],
                    'success': test_success,
                    'expected_error': test_case['expected_error'],
                    'actual_result': result.get('success', False),
                    'message': result.get('message', '')
                })
                
            except Exception as e:
                # If exception occurred
                if test_case['expected_error']:
                    # Success if error is expected
                    test_success = True
                else:
                    # Failure if error is not expected
                    test_success = False
                    overall_success = False
                
                test_results.append({
                    'test_name': test_case['name'],
                    'success': test_success,
                    'expected_error': test_case['expected_error'],
                    'exception': str(e)
                })
        
        return {
            'success': overall_success,
            'message': f'Error handling test completed ({sum(1 for r in test_results if r["success"])}/{len(test_results)} passed)',
            'details': {
                'test_results': test_results,
                'total_tests': len(test_results),
                'passed_tests': sum(1 for r in test_results if r['success'])
            }
        }
        
    except Exception as e:
        logger.error(f"Stripe error handling test error: {str(e)}")
        return {
            'success': False,
            'message': f'Error handling test error: {str(e)}',
            'details': {}
        }

def generate_test_report(test_results: Dict[str, Any]) -> str:
    """
    Generate test results report
    
    Args:
        test_results (Dict[str, Any]): Test results
        
    Returns:
        str: HTML formatted report
    """
    try:
        report_html = f"""
        <div class="stripe-test-report">
            <h2>Stripe Functionality Test Report</h2>
            <div class="test-summary">
                <p><strong>Execution Time:</strong> {test_results.get('timestamp', 'Unknown')}</p>
                <p><strong>Overall Result:</strong> {'✅ Success' if test_results.get('overall_success') else '❌ Failed'}</p>
                <p><strong>Success Rate:</strong> {test_results.get('summary', {}).get('success_rate', '0%')}</p>
            </div>
            
            <div class="test-details">
                <h3>Test Details</h3>
        """
        
        for test_name, test_result in test_results.get('tests', {}).items():
            status_icon = '✅' if test_result.get('success') else '❌'
            report_html += f"""
                <div class="test-item">
                    <h4>{status_icon} {test_name.replace('_', ' ').title()}</h4>
                    <p><strong>Result:</strong> {test_result.get('message', 'No message')}</p>
                </div>
            """
        
        report_html += """
            </div>
        </div>
        """
        
        return report_html
        
    except Exception as e:
        logger.error(f"Test report generation error: {str(e)}")
        return f"<div class='error'>Report generation error: {str(e)}</div>"
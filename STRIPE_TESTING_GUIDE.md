# Stripe Functionality Testing Guide

## 📋 Overview

This document describes test cases and verification methods after adding Stripe payment functionality.

## 🏗️ Test Structure

### Automated Test Suite

```
tests/
├── __init__.py                     # Test module initialization
├── test_stripe_integration.py     # Stripe integration tests
├── test_performance.py            # Performance tests
├── test_security.py               # Security tests
├── test_integration.py            # System integration tests
└── test_runner.py                 # Test runner
```

### Manual Testing

- `MANUAL_TEST_PROCEDURES.md` - Detailed manual testing procedures

## 🚀 Quick Start

### 1. Test Environment Setup

```bash
# Install test dependencies
pip install -r requirements-test.txt

# Set environment variables
export STRIPE_SECRET_KEY_TEST=sk_test_your_key
export STRIPE_PUBLISHABLE_KEY_TEST=pk_test_your_key
export STRIPE_MODE=test
```

### 2. Run Smoke Tests

```bash
# Verify basic functionality (within 1 minute)
python tests/test_runner.py --mode smoke
```

### 3. Run Full Tests

```bash
# Run all tests (with coverage)
python tests/test_runner.py --mode full

# Quick tests (excluding heavy tests)
python tests/test_runner.py --mode quick --no-coverage
```

## 🧪 Test Case Details

### 1. Stripe API Connection Test

**Target**: `test_stripe_integration.py::TestStripeAPIConnection`

```bash
# Run individually
pytest tests/test_stripe_integration.py::TestStripeAPIConnection -v
```

**Test Content**:
- ✅ Valid Stripe connection
- ✅ Invalid API key handling
- ✅ Stripe configuration validation
- ✅ API error handling

### 2. Payment Link Generation Test

**Target**: `test_stripe_integration.py::TestStripePaymentLinkGeneration`

```bash
# Run payment link tests
pytest tests/test_stripe_integration.py::TestStripePaymentLinkGeneration -v
```

**Test Content**:
- ✅ Basic payment link creation
- ✅ Currency conversion handling (USD, USD, EUR)
- ✅ Invalid amount handling
- ✅ Long customer name handling

### 3. OCR Integration Test

**Target**: `test_stripe_integration.py::TestOCRIntegration`

```bash
# Run OCR integration tests
pytest tests/test_stripe_integration.py::TestOCRIntegration -v
```

**Test Content**:
- ✅ OCR data extraction and validation
- ✅ Stripe payment link creation from OCR
- ✅ Japanese data processing
- ✅ Invalid data handling

### 4. Provider Switching Test

**Target**: `test_stripe_integration.py::TestProviderSwitching`

```bash
# Run provider switching tests
pytest tests/test_stripe_integration.py::TestProviderSwitching -v
```

**Test Content**:
- ✅ PayPal ⇔ Stripe switching
- ✅ Invalid provider handling
- ✅ Behavior changes based on configuration

### 5. Error Handling Test

**Target**: `test_stripe_integration.py::TestErrorHandling`

```bash
# Run error handling tests
pytest tests/test_stripe_integration.py::TestErrorHandling -v
```

**Test Content**:
- ✅ Stripe API errors
- ✅ Network timeout
- ✅ Rate limit handling

### 6. Japanese Language Support Test

**Target**: `test_stripe_integration.py::TestJapaneseLanguageSupport`

```bash
# Run Japanese language support tests
pytest tests/test_stripe_integration.py::TestJapaneseLanguageSupport -v
```

**Test Content**:
- ✅ Japanese character processing
- ✅ Special character processing (㈱, full-width numbers)
- ✅ Encoding verification

## ⚡ Performance Tests

### Execution Method

```bash
# Lightweight performance tests
pytest tests/test_performance.py -m "not slow" -v

# Full performance tests (time-consuming)
pytest tests/test_performance.py --include-slow -v
```

### Measurement Items

| Item | Benchmark | Measurement Content |
|------|-----------|---------------------|
| Single payment link creation | <1s | Basic processing time |
| 10 consecutive requests | Average <500ms | Processing stability |
| 5 concurrent requests | Efficiency >0.5 | Concurrent processing effectiveness |
| Large data processing | <3s | Scalability |
| Memory usage | Increase <50MB | Memory leak verification |

### Performance Benchmarks

```python
# Benchmark definitions (in test_performance.py)
PERFORMANCE_BENCHMARKS = {
    'single_request_max_time': 1.0,     # seconds
    'average_request_max_time': 0.5,    # seconds
    'concurrent_efficiency_min': 0.5,   # efficiency
    'large_data_max_time': 3.0,         # seconds
    'memory_increase_max': 50.0         # MB
}
```

## 🔒 Security Tests

### Execution Method

```bash
# Run security tests
pytest tests/test_security.py -v
```

### Test Items

#### API Key Security
- ✅ API key encryption and decryption
- ✅ Prevention of API key leakage in logs
- ✅ Error message sanitization
- ✅ Encrypted key file permissions

#### Configuration Security
- ✅ Exclusion of sensitive data during export
- ✅ Injection attack prevention
- ✅ Secure configuration import

#### Input Validation
- ✅ Amount input validation
- ✅ Customer name sanitization
- ✅ File upload validation

#### Webhook Security
- ✅ Signature verification
- ✅ Payload verification
- ✅ Invalid format data handling

## 🔧 Integration Tests

### Execution Method

```bash
# Run integration tests
pytest tests/test_integration.py -v
```

### Test Categories

#### Full Workflow
- ✅ Complete flow: PDF→OCR→Stripe payment
- ✅ Provider failover
- ✅ Configuration persistence
- ✅ Error recovery

#### Concurrent Operations
- ✅ Concurrent payment link creation
- ✅ Concurrent configuration access

#### Data Persistence
- ✅ Payment history integration
- ✅ Configuration backup and restore

#### System Resilience
- ✅ Partial service failures
- ✅ Database connection failures
- ✅ File system issues

## 📊 Test Reports

### Automatic Report Generation

```bash
# Run with HTML report
python tests/test_runner.py --mode full

# Generated files:
# test_reports/test_report_YYYYMMDD_HHMMSS.html
# test_reports/test_report_YYYYMMDD_HHMMSS.json
```

### Report Contents

- **Summary**: Success rate, execution time, statistics
- **Test Suite Details**: Results for each category
- **Coverage Report**: Code coverage
- **Recommended Actions**: Solutions when issues occur

### Sample Report

```
📊 Test Results Summary
┌─────────────┬─────┬─────┬─────────┬──────────┐
│             │Pass │Fail │ Skip    │Success % │
├─────────────┼─────┼─────┼─────────┼──────────┤
│ Integration │ 25  │  0  │   1     │ 100.0%   │
│ Performance │ 15  │  1  │   2     │  93.8%   │
│ Security    │ 20  │  0  │   0     │ 100.0%   │
│ Overall     │ 12  │  0  │   1     │ 100.0%   │
└─────────────┴─────┴─────┴─────────┴──────────┘
```

## 🎯 Manual Testing

### Basic Operation Tests

1. **Settings Screen Test**
   ```
   1. Access /settings
   2. Enter Stripe configuration
   3. Run connection test
   4. Run comprehensive test
   ```

2. **PDF Processing Test**
   ```
   1. Upload PDF on main screen
   2. Verify OCR processing
   3. Select Stripe
   4. Create payment link
   ```

### Boundary Value Tests

| Item | Min Value | Max Value | Expected Result |
|------|-----------|-----------|-----------------|
| Amount | $1 | $99,999,999 | Normal processing |
| Customer Name | 1 character | 500 characters | Normal processing |
| Description | Empty | 1000 characters | Normal processing |

### Error Scenario Tests

```bash
# Invalid API key test
export STRIPE_SECRET_KEY_TEST=sk_test_invalid
# → "Authentication error" should be displayed

# Network error test
# Create payment link with network disconnected
# → "Connection error" should be displayed

# Invalid input test
# Amount: -1000, Customer Name: <script>alert(1)</script>
# → Should be properly sanitized
```

## 🐛 Troubleshooting

### Common Issues

#### 1. Test Failure: "Stripe library not found"

**Cause**: Stripe library not installed

**Solution**:
```bash
pip install stripe==7.0.0
```

#### 2. Test Failure: "Invalid API key"

**Cause**: Environment variable configuration issue

**Solution**:
```bash
# Check .env file
cat .env | grep STRIPE

# Verify correct format
# STRIPE_SECRET_KEY_TEST=sk_test_xxxx
# STRIPE_PUBLISHABLE_KEY_TEST=pk_test_xxxx
```

#### 3. Performance Test Failure

**Cause**: Insufficient system resources

**Solution**:
```bash
# Run lightweight tests
pytest tests/test_performance.py -m "not slow"

# Adjust concurrency
# Reduce concurrent_count in test_performance.py
```

#### 4. Japanese Character Encoding Issues

**Cause**: Encoding configuration

**Solution**:
```bash
# Set environment variables
export LANG=ja_JP.UTF-8
export LC_ALL=ja_JP.UTF-8

# Verify Python encoding
python -c "import sys; print(sys.getdefaultencoding())"
```

### Log Checking Methods

```bash
# Application logs
tail -f logs/app.log

# Test execution logs
pytest tests/ -v --capture=no

# Run in debug mode
export DEBUG=True
python tests/test_runner.py --mode smoke
```

### Debug Execution

```bash
# Run tests with detailed output
pytest tests/test_stripe_integration.py -v -s --tb=long

# Debug specific test only
pytest tests/test_stripe_integration.py::TestStripeAPIConnection::test_valid_stripe_connection -v -s --pdb
```

## 📋 Checklist

### Pre-Release Checklist

- [ ] All automated tests pass (95% or higher success rate)
- [ ] All basic manual test scenarios pass
- [ ] Performance tests meet benchmarks
- [ ] All security tests pass
- [ ] Smoke tests pass in production environment
- [ ] No sensitive information in logs
- [ ] Error messages are properly sanitized

### Post-Deployment Checklist

- [ ] Monitor payment success rate
- [ ] Monitor response time
- [ ] Monitor error rate
- [ ] Verify webhook operation
- [ ] Verify log output

## 🚀 Continuous Integration

### GitHub Actions Configuration Example

```yaml
# .github/workflows/stripe-tests.yml
name: Stripe Integration Tests

on: [push, pull_request]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
    - uses: actions/checkout@v3
    - name: Set up Python
      uses: actions/setup-python@v4
      with:
        python-version: '3.9'
    - name: Install dependencies
      run: |
        pip install -r requirements.txt
        pip install -r requirements-test.txt
    - name: Run tests
      env:
        STRIPE_SECRET_KEY_TEST: ${{ secrets.STRIPE_SECRET_KEY_TEST }}
        STRIPE_PUBLISHABLE_KEY_TEST: ${{ secrets.STRIPE_PUBLISHABLE_KEY_TEST }}
      run: |
        python tests/test_runner.py --mode quick --no-coverage
```

### Continuous Execution Locally

```bash
# Automatically run tests on file changes
pip install pytest-watch
ptw tests/ -- --tb=short
```

## 📈 Test Quality Improvement

### Coverage Improvement

```bash
# Check current coverage
pytest tests/ --cov=. --cov-report=html
# View details at htmlcov/index.html

# Check uncovered lines
pytest tests/ --cov=. --cov-report=term-missing
```

### Adding Test Cases

When adding new features, add test cases from the following perspectives:

1. **Normal Flow**: Basic operation verification
2. **Abnormal Flow**: Error handling verification
3. **Boundary Values**: Operation verification at min/max values
4. **Security**: Verification of attack pattern responses
5. **Performance**: Verification of performance requirements

---

## 📞 Support

If you have questions about tests or encounter problems:

1. **Check Documentation**: This guide and comments
2. **Check Logs**: Detailed analysis of error logs
3. **Check Environment**: Dependencies and versions
4. **Reproduction Steps**: Create minimal reproduction steps

---

*This testing guide was created for quality assurance and stable operation of Stripe functionality. Regular updates and improvements are recommended.*

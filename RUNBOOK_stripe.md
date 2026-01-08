# Stripe Subscription Operations Manual

## Overview

This system processes Pro plan subscription payments using Stripe Subscriptions.

**Plan Details:**
- Product: `Pro`
- Monthly: USD 1,000 (with 30-day trial)
- Yearly: USD 10,000 (with 30-day trial)
- Features: AI OCR (Google/Azure)

## Prerequisites

- Python 3.8+
- Flask application
- SQLite database
- Stripe account

## 1. Initial Setup

### 1.1 Stripe Dashboard Configuration

1. **Create Product**
   ```
   Product Name: Pro
   Description: PDF OCR Processing - Professional Plan
   ```

2. **Set Prices**
   - Monthly Plan:
     - Amount: $1,000 USD
     - Billing Cycle: Monthly
     - Free Trial: 30 days
   - Yearly Plan:
     - Amount: $10,000 USD  
     - Billing Cycle: Yearly
     - Free Trial: 30 days

3. **Webhook Endpoint Configuration**
   ```
   Endpoint URL: https://yourdomain.com/api/stripe/webhook
   Monitor Events:
   - checkout.session.completed
   - customer.subscription.updated  
   - customer.subscription.deleted
   - invoice.paid
   - invoice.payment_failed
   ```

### 1.2 Environment Variable Configuration

Add the following to `.env` file:

```bash
# Stripe Settings
STRIPE_SECRET_KEY=sk_test_xxxxx  # Use sk_live_xxxxx in production
STRIPE_PUBLISHABLE_KEY=pk_test_xxxxx  # Use pk_live_xxxxx in production
STRIPE_WEBHOOK_SECRET=whsec_xxxxx
STRIPE_PRICE_MONTHLY=price_xxxxx
STRIPE_PRICE_YEARLY=price_xxxxx
STRIPE_PORTAL_RETURN_URL=https://yourdomain.com/settings
```

### 1.3 Database Migration

```bash
# Run migration SQL
sqlite3 data/pdf_paypal.db < migrations/add_stripe_subscription_tables.sql

# Or via Python
python -c "
from database import init_db
init_db()
"
```

### 1.4 Application Integration

Add the following to `app.py`:

```python
# Register Stripe Blueprint
from stripe_flask_integration import integrate_with_existing_app
integrate_with_existing_app(app)
```

## 2. Operations Procedures

### 2.1 Subscription Creation Flow

**User Operations:**
1. After login, go to plan selection screen
2. Select monthly/yearly plan
3. Create Checkout Session with `POST /api/stripe/checkout`
4. Enter payment information on Stripe Checkout screen
5. Redirect to `/payment_success?provider=stripe` on success

**System Processing:**
1. Create Checkout Session (with 30-day trial)
2. Receive `checkout.session.completed` Webhook
3. Record in `subscriptions` table
4. Grant default entitlements

### 2.2 Subscription Management

**Customer Portal:**
- URL: `GET /api/stripe/portal`
- Features: Change payment method, view invoices, cancel

**Administrator Operations:**
```python
from entitlements import get_user_subscription_status, has_active_subscription

# Check user subscription status
status = get_user_subscription_status(user_id)
print(f"Status: {status['status']}, Active: {status['is_active']}")

# Simple check if active
is_active = has_active_subscription(user_id)
```

### 2.3 Webhook Processing Flow

```mermaid
graph TD
    A[Stripe Webhook] --> B[Signature Verification]
    B --> C[Idempotency Check]
    C --> D[Event Processing]
    D --> E[DB Update]
    E --> F[Record Processing Result]
```

**Supported Events:**
- `checkout.session.completed`: New subscription creation
- `invoice.paid`: Billing success, period extension
- `invoice.payment_failed`: Payment failure, past_due status
- `customer.subscription.updated`: Status change
- `customer.subscription.deleted`: Subscription deletion

### 2.4 Entitlement Management

```python
from entitlements import has_feature_access, grant_default_entitlements

# Check feature access rights
can_use_google_ocr = has_feature_access(user_id, 'ocr_google')
can_use_azure_ocr = has_feature_access(user_id, 'ocr_azure')

# Grant default entitlements
grant_default_entitlements(user_id)
```

## 3. Local Development & Testing

### 3.1 Stripe CLI Setup

```bash
# Install Stripe CLI
# https://stripe.com/docs/stripe-cli

# Login
stripe login

# Start webhook forwarding
stripe listen --forward-to localhost:8080/api/stripe/webhook

# Set the displayed Webhook Secret in .env
# whsec_xxxxx
```

### 3.2 Testing Procedures

1. **Checkout Test**
   ```bash
   curl -X POST http://localhost:8080/api/stripe/checkout \
        -H "Content-Type: application/json" \
        -d '{"plan": "monthly"}' \
        --cookie "session=..."
   ```

2. **Webhook Test**
   ```bash
   # Send test events via Stripe CLI
   stripe trigger checkout.session.completed
   stripe trigger invoice.paid
   stripe trigger invoice.payment_failed
   ```

3. **Portal Test**
   ```bash
   curl http://localhost:8080/api/stripe/portal \
        --cookie "session=..."
   ```

### 3.3 Test Cards

```
Success: 4242 4242 4242 4242
Failure: 4000 0000 0000 0002
3D Secure: 4000 0000 0000 3220
```

## 4. Monitoring & Troubleshooting

### 4.1 Log Monitoring

```python
import logging
logger = logging.getLogger('stripe_utils')
logger.setLevel(logging.INFO)
```

**Important Logs:**
- Checkout Session Creation: `Checkout Session created successfully: session_id`
- Webhook Processing: `Webhook processing succeeded: event_type`
- Subscription Update: `Subscription updated successfully: subscription_id`

### 4.2 Common Issues

**1. Webhook Signature Error**
```
ERROR: Webhook signature verification: Signature mismatch
```
- Solution: Verify `STRIPE_WEBHOOK_SECRET` value
- Note: Changes dynamically when using Stripe CLI

**2. Price ID Not Set**
```
ERROR: monthly plan price ID is not set
```
- Solution: Set `STRIPE_PRICE_MONTHLY`, `STRIPE_PRICE_YEARLY`

**3. Customer Creation Failure**
```
ERROR: Stripe customer creation error
```
- Solution: Verify API key permissions, check network connection

### 4.3 Database Verification

```sql
-- Check active subscriptions
SELECT u.username, s.status, s.current_period_end 
FROM users u 
JOIN subscriptions s ON u.id = s.user_id 
WHERE s.status IN ('active', 'trialing');

-- Check entitlements
SELECT u.username, e.feature, e.limit_value 
FROM users u 
JOIN entitlements e ON u.id = e.user_id;

-- Webhook processing history
SELECT event_type, processing_result, processed_at 
FROM webhook_events 
ORDER BY processed_at DESC 
LIMIT 10;
```

## 5. Production Deployment

### 5.1 Pre-Deployment Checklist

- [ ] Switch to production Stripe keys
- [ ] Update Webhook URL to production environment
- [ ] Verify Customer Portal configuration
- [ ] Tax settings (if needed)
- [ ] SSL certificate configuration

### 5.2 Environment Variables (Production)

```bash
STRIPE_SECRET_KEY=sk_live_xxxxx
STRIPE_PUBLISHABLE_KEY=pk_live_xxxxx
STRIPE_WEBHOOK_SECRET=whsec_xxxxx  # For production webhook
STRIPE_PORTAL_RETURN_URL=https://yourdomain.com/settings
```

### 5.3 Post-Deployment Verification

1. Health Check: `GET /api/stripe/config`
2. Webhook Connectivity: Send test from Stripe dashboard
3. Actual Checkout Operation Verification (small amount test)

## 6. Billing & Payment Management

### 6.1 Trial Management

- New subscriptions automatically get 30-day trial
- No billing during trial period
- Billing starts after `trial_end`

### 6.2 Billing Cycle

- Monthly: Billed on same date each month
- Yearly: Billed on same date each year
- After 3 retries on failure, status becomes `past_due`

### 6.3 Cancellation & Refunds

**User Self-Cancellation:**
- Available from Customer Portal
- End-of-period cancellation with `cancel_at_period_end=true`

**Administrator Operations:**
```python
# Via Stripe Dashboard or CLI
stripe subscriptions cancel sub_xxxxx
```

## 7. Security

### 7.1 Webhook Security

- Signature verification required (`verify_webhook_signature`)
- Use idempotency key (`webhook_events` table)
- HTTPS required

### 7.2 API Security

- Login required endpoints
- CSRF token verification
- Rate limiting (if needed)

### 7.3 Data Protection

- Encrypt sensitive data
- Do not log payment information
- Regular access key updates

## 8. Reference Resources

- [Stripe Subscriptions API](https://stripe.com/docs/api/subscriptions)
- [Stripe Webhooks](https://stripe.com/docs/webhooks)
- [Stripe CLI](https://stripe.com/docs/stripe-cli)
- [Customer Portal](https://stripe.com/docs/billing/subscriptions/customer-portal)

---

**Update History:**
- 2025-07-28: Initial version created
- Update this manual when introducing the system

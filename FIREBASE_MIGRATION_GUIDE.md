# Firebase + Cloud Functions Migration Guide

## Overview
Guide for migrating PDF PayPal System to Firebase + Cloud Functions architecture.

## Architecture Changes

### Legacy System
- **Web Server**: Flask + Gunicorn
- **Database**: SQLite
- **Storage**: Local file system
- **Hosting**: Google Cloud Run

### New System
- **Web Server**: Cloud Functions (Python)
- **Database**: Cloud Firestore
- **Storage**: Cloud Storage
- **Hosting**: Firebase Hosting

## Cost Optimization

### Operation Within Free Tier
- **Firebase Hosting**: 10GB transfer/month (free)
- **Cloud Functions**: 2 million invocations/month (free)
- **Firestore**: 1GB storage, 50,000 reads/day (free)
- **Cloud Storage**: $0.20/month (10GB)

## Required Files

### 1. Firebase Configuration Files
- `firebase.json` - Firebase project configuration
- `firestore.rules` - Firestore security rules
- `firestore.indexes.json` - Firestore index configuration
- `storage.rules` - Cloud Storage security rules

### 2. Cloud Functions
- `functions/main.py` - Main processing
- `functions/requirements.txt` - Python dependencies
- `functions/firestore_adapter.py` - Firestore operation adapter
- `functions/storage_adapter.py` - Cloud Storage operation adapter

### 3. Frontend
- `public/index.html` - Web page for Firebase Hosting

## Setup Steps

### 1. Create Firebase Project
```bash
# Install Firebase CLI
npm install -g firebase-tools

# Login to Firebase
firebase login

# Initialize project
firebase init
```

### 2. Set Environment Variables
```bash
# Environment variables for Cloud Functions
firebase functions:config:set \
  paypal.mode="sandbox" \
  paypal.client_id="YOUR_PAYPAL_CLIENT_ID" \
  paypal.client_secret="YOUR_PAYPAL_CLIENT_SECRET" \
  stripe.secret_key="YOUR_STRIPE_SECRET_KEY" \
  stripe.publishable_key="YOUR_STRIPE_PUBLISHABLE_KEY" \
  app.default_currency="USD"
```

### 3. Deploy
```bash
# Deploy all
firebase deploy

# Functions only
firebase deploy --only functions

# Hosting only
firebase deploy --only hosting
```

## Data Migration

### SQLite → Firestore
```python
# Example script to migrate existing data to Firestore
import sqlite3
from firebase_admin import credentials, firestore, initialize_app

# Initialize Firebase
cred = credentials.Certificate('path/to/serviceAccountKey.json')
initialize_app(cred)
db = firestore.client()

# Read data from SQLite
conn = sqlite3.connect('data/pdf_paypal.db')
cursor = conn.cursor()

# Migrate user data
cursor.execute("SELECT * FROM users")
users = cursor.fetchall()
for user in users:
    user_doc = {
        'username': user[1],
        'email': user[2],
        'password_hash': user[3],
        'created_at': user[4],
        # Other fields...
    }
    db.collection('users').add(user_doc)

conn.close()
```

### File Migration
```python
# Migrate local files to Cloud Storage
from google.cloud import storage
import os

client = storage.Client()
bucket = client.bucket('your-bucket-name')

# Migrate uploads folder
for root, dirs, files in os.walk('uploads'):
    for file in files:
        local_path = os.path.join(root, file)
        blob_path = local_path.replace('\\', '/')
        
        blob = bucket.blob(blob_path)
        blob.upload_from_filename(local_path)
        print(f"Uploaded: {local_path} -> {blob_path}")
```

## API Endpoints

### Cloud Functions Endpoints
- `POST /api/create-payment-link` - Create payment link
- `POST /api/pdf-process` - PDF processing
- `POST /webhook/stripe` - Stripe Webhook
- `POST /webhook/paypal` - PayPal Webhook
- `GET /health` - Health check

### Authentication
Authentication system using Firebase Authentication:
```javascript
// Authentication in frontend
firebase.auth().onAuthStateChanged((user) => {
    if (user) {
        // Logged in
    } else {
        // Not logged in
    }
});
```

## Security

### Firestore Rules
```javascript
rules_version = '2';
service cloud.firestore {
  match /databases/{database}/documents {
    // User data accessible only by the user
    match /users/{userId} {
      allow read, write: if request.auth != null && request.auth.uid == userId;
    }
    
    // Payment data accessible only by the user
    match /payments/{paymentId} {
      allow read, write: if request.auth != null && 
        resource.data.user_id == request.auth.uid;
    }
  }
}
```

### Cloud Storage Rules
```javascript
rules_version = '2';
service firebase.storage {
  match /b/{bucket}/o {
    // User files accessible only by the user
    match /uploads/{userId}/{allPaths=**} {
      allow read, write: if request.auth != null && request.auth.uid == userId;
    }
  }
}
```

## Monitoring

### Firebase Console
- **Functions**: Execution logs, error monitoring
- **Firestore**: Database usage
- **Storage**: Storage usage
- **Hosting**: Access statistics

### Log Checking
```bash
# Cloud Functions logs
firebase functions:log

# Real-time logs
firebase functions:log --follow
```

## Troubleshooting

### Common Issues

1. **Functions Timeout**
   ```python
   # Adjust timeout duration
   @functions_framework.http
   def my_function(request):
       # Processing...
   ```

2. **Firestore Permission Error**
   - Check `firestore.rules`
   - Verify authentication state

3. **CORS Error**
   ```python
   from flask_cors import CORS
   CORS(app)
   ```

### Performance Optimization

1. **Firestore Query Optimization**
   ```python
   # Query using index
   query = db.collection('payments')\
     .where('user_id', '==', user_id)\
     .order_by('created_at', direction=firestore.Query.DESCENDING)\
     .limit(10)
   ```

2. **Cloud Storage Optimization**
   ```python
   # Temporary access with signed URL
   blob = bucket.blob(file_path)
   url = blob.generate_signed_url(expiration=datetime.now() + timedelta(hours=1))
   ```

## Future Extensions

### Multi-Tenant Support
- Per-user configuration separation
- Organization-level permission management

### Auto Scaling
- Utilize Cloud Functions auto scaling
- Firestore auto scaling

### Analytics & Reporting
- Introduce Firebase Analytics
- Data analysis with BigQuery integration

## Summary
Migration to Firebase + Cloud Functions provides the following benefits:
- **Cost Reduction**: Operation within free tier possible
- **Scalability**: Auto scaling
- **Reduced Maintenance**: Serverless operation
- **Enhanced Security**: Firebase integrated security

#!/bin/bash
# ====================================
# Google Cloud Secret Manager セットアップスクリプト
# ====================================

# プロジェクトIDを設定
PROJECT_ID="pdf-system-20250621"

echo "🔐 Setting up secrets in Google Cloud Secret Manager..."
echo "Project ID: $PROJECT_ID"

# Secret Managerが有効化されているかチェック
echo "📋 Enabling Secret Manager API..."
gcloud services enable secretmanager.googleapis.com --project=$PROJECT_ID

# 機密情報をSecret Managerに作成
echo "🔑 Creating secrets..."

# 1. SECRET_KEY
echo "Creating SECRET_KEY secret..."
echo -n "5b79ee7c922081eeee7b5b69d7e61014f4396ec953c258750028f95102ef83c4" | \
gcloud secrets create pdf-system-secret-key \
    --data-file=- \
    --project=$PROJECT_ID

# 2. GOOGLE_CLIENT_SECRET
echo "Creating GOOGLE_CLIENT_SECRET secret..."
echo -n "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" | \
gcloud secrets create google-client-secret \
    --data-file=- \
    --project=$PROJECT_ID

# 3. SMTP_PASS
echo "Creating SMTP_PASS secret..."
echo -n "gxvzvbevakfejwxx" | \
gcloud secrets create smtp-password \
    --data-file=- \
    --project=$PROJECT_ID

# 4. PAYPAL_CLIENT_SECRET (Sandbox)
echo "Creating PAYPAL_CLIENT_SECRET secret..."
echo -n "EGID49oXshdEimH39MiHu2HQQLjY6RFRt4XObT7aImsseLeku3RoI9fmWpaVHiDJ_kiSOqGVrTGz9uvD" | \
gcloud secrets create paypal-client-secret \
    --data-file=- \
    --project=$PROJECT_ID

# 5. PAYPAL_PROD_CLIENT_SECRET (Production)
echo "Creating PAYPAL_PROD_CLIENT_SECRET secret..."
echo -n "EFGJd8XpSN6lrXOUPrcBziUhYs7ltelLSiimUE7VFWFU8C5uWJl-k-UF6h3PUTVkDWquTHvrRfPJUJKF" | \
gcloud secrets create paypal-prod-client-secret \
    --data-file=- \
    --project=$PROJECT_ID

echo "✅ Secrets created successfully!"

# Cloud Runサービスアカウントに権限を付与
echo "🔓 Granting access to Cloud Run service account..."
SERVICE_ACCOUNT=$(gcloud run services describe pdf-paypal-system \
    --region=asia-northeast1 \
    --project=$PROJECT_ID \
    --format="value(spec.template.spec.serviceAccountName)" 2>/dev/null || echo "")

if [ -z "$SERVICE_ACCOUNT" ]; then
    # デフォルトのCompute Engine サービスアカウントを使用
    SERVICE_ACCOUNT="$PROJECT_ID-compute@developer.gserviceaccount.com"
    echo "Using default service account: $SERVICE_ACCOUNT"
fi

# 各シークレットに対してアクセス権限を付与
for SECRET in pdf-system-secret-key google-client-secret smtp-password paypal-client-secret paypal-prod-client-secret; do
    echo "Granting access to $SECRET..."
    gcloud secrets add-iam-policy-binding $SECRET \
        --member="serviceAccount:$SERVICE_ACCOUNT" \
        --role="roles/secretmanager.secretAccessor" \
        --project=$PROJECT_ID
done

echo "🎉 Secret Manager setup completed!"
echo ""
echo "📝 Next steps:"
echo "1. Update cloudbuild.yaml with your PROJECT_ID"
echo "2. Run: gcloud builds submit --config cloudbuild.yaml"
echo "3. Update Google OAuth redirect URIs in Google Cloud Console"
echo ""
echo "🔍 To verify secrets:"
echo "gcloud secrets list --project=$PROJECT_ID"
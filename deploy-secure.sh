#!/bin/bash
# ====================================
# セキュアなデプロイスクリプト
# ====================================

# 設定
PROJECT_ID="pdf-system-20250621"
REGION="asia-northeast1"
SERVICE_NAME="pdf-paypal-system"

echo "🚀 Starting secure deployment..."
echo "Project: $PROJECT_ID"
echo "Region: $REGION"
echo "Service: $SERVICE_NAME"

# プロジェクトを設定
gcloud config set project $PROJECT_ID

# 必要なAPIを有効化
echo "📋 Enabling required APIs..."
gcloud services enable run.googleapis.com
gcloud services enable cloudbuild.googleapis.com
gcloud services enable secretmanager.googleapis.com

# Secret Managerのセットアップを確認
echo "🔐 Checking Secret Manager setup..."
SECRETS_COUNT=$(gcloud secrets list --project=$PROJECT_ID --format="value(name)" | wc -l)
if [ $SECRETS_COUNT -lt 5 ]; then
    echo "⚠️  Warning: Not all secrets are set up. Run setup-secrets.sh first."
    read -p "Continue anyway? (y/N): " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        echo "❌ Deployment cancelled. Please run setup-secrets.sh first."
        exit 1
    fi
fi

# Cloud Buildでデプロイ
echo "🔨 Building and deploying with Cloud Build..."
gcloud builds submit --config cloudbuild.yaml --project=$PROJECT_ID

# デプロイ結果の確認
if [ $? -eq 0 ]; then
    echo "✅ Deployment successful!"
    
    # サービスURLを取得
    SERVICE_URL=$(gcloud run services describe $SERVICE_NAME \
        --region=$REGION \
        --project=$PROJECT_ID \
        --format="value(status.url)")
    
    echo "🌐 Service URL: $SERVICE_URL"
    echo ""
    echo "📝 Next steps:"
    echo "1. Update Google OAuth redirect URIs:"
    echo "   - Go to: https://console.cloud.google.com/apis/credentials"
    echo "   - Add: $SERVICE_URL/oauth/login/google/callback"
    echo ""
    echo "2. Test the application:"
    echo "   - Health check: $SERVICE_URL/health"
    echo "   - Main app: $SERVICE_URL"
    echo ""
    echo "3. Monitor logs:"
    echo "   - gcloud logs tail --project=$PROJECT_ID"
    
else
    echo "❌ Deployment failed!"
    echo "📋 Check build logs:"
    echo "   gcloud builds list --project=$PROJECT_ID --limit=1"
    exit 1
fi
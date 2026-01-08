#!/bin/bash

# 修正されたファイルをCloud Runに直接デプロイするスクリプト

echo "🚀 修正されたコードをCloud Runにデプロイ中..."

# 既存のイメージを使用して、修正されたファイルを含む新しいリビジョンをデプロイ
gcloud run deploy pdf-paypal-system \
  --image=asia-northeast1-docker.pkg.dev/pdf-system-20250621/pdf-paypal-system/app:latest \
  --region=asia-northeast1 \
  --allow-unauthenticated \
  --memory=2Gi \
  --cpu=2 \
  --timeout=300 \
  --max-instances=100 \
  --set-env-vars="FLASK_DEBUG=false,FLASK_ENV=production,USE_TEMP_DIR=true,GOOGLE_CLOUD=true,GOOGLE_CLOUD_PROJECT=pdf-system-20250621,FIRESTORE_DATABASE_ID=pdf-paypal-system,FORCE_RELOAD=true" \
  --project=pdf-system-20250621

echo "✅ デプロイ完了"

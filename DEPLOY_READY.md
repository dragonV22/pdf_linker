# 🚀 デプロイ準備完了 - pdf-system-20250621

## ✅ 設定完了済み

### **プロジェクト情報**
- **Project ID**: `pdf-system-20250621`
- **Region**: `asia-northeast1`
- **Service Name**: `pdf-paypal-system`
- **Production URL**: `https://pdf-paypal-system-asia-northeast1-pdf-system-20250621.run.app`

### **設定済みファイル**
- ✅ `setup-secrets.sh` - プロジェクトID設定済み
- ✅ `deploy-secure.sh` - プロジェクトID設定済み
- ✅ `cloudbuild.yaml` - 本番URL設定済み
- ✅ `.env.production.secure` - 本番設定完了
- ✅ `GOOGLE_OAUTH_SETUP.md` - OAuth URL更新済み

## 🔐 デプロイ手順

### **1. Google Cloud にログイン**
```bash
gcloud auth login
gcloud config set project pdf-system-20250621
```

### **2. Secret Manager の設定**
```bash
# 機密情報をSecret Managerに設定
./setup-secrets.sh
```

**実行内容**:
- SECRET_KEY → `pdf-system-secret-key`
- GOOGLE_CLIENT_SECRET → `google-client-secret`
- SMTP_PASS → `smtp-password`
- PAYPAL_CLIENT_SECRET → `paypal-client-secret`
- PAYPAL_PROD_CLIENT_SECRET → `paypal-prod-client-secret`

### **3. デプロイの実行**
```bash
# セキュアデプロイの実行
./deploy-secure.sh
```

**実行内容**:
- 必要なAPIの有効化
- Secret Managerの確認
- Cloud Buildでのデプロイ
- デプロイ結果の確認

### **4. Google OAuth設定の更新**

デプロイ完了後、[Google Cloud Console](https://console.cloud.google.com/apis/credentials) で以下を追加：

**OAuth 2.0 クライアントID**: `808669390736-ds3rj7go1ugr267im870uql4h11g48os.apps.googleusercontent.com`

**承認済みのリダイレクトURI**に追加:
```
https://pdf-paypal-system-asia-northeast1-pdf-system-20250621.run.app/oauth/login/google/callback
```

## 🔍 デプロイ前チェックリスト

- [ ] Google Cloud CLIがインストール済み
- [ ] プロジェクト `pdf-system-20250621` にアクセス権限がある
- [ ] Cloud Build APIが有効化されている
- [ ] Secret Manager APIが有効化されている
- [ ] 請求アカウントが設定されている

## 📋 デプロイ後の確認項目

### **1. ヘルスチェック**
```bash
curl https://pdf-paypal-system-asia-northeast1-pdf-system-20250621.run.app/health
```

### **2. メインページ**
```bash
https://pdf-paypal-system-asia-northeast1-pdf-system-20250621.run.app
```

### **3. Google認証**
- ログインページでGoogleボタンをクリック
- 認証フローが正常に動作することを確認

### **4. メール認証**
- 新規登録でメール認証を試行
- メール送信が正常に動作することを確認

## 🚨 エラー対応

### **Secret Manager エラー**
```bash
# シークレットの確認
gcloud secrets list --project=pdf-system-20250621

# 権限の確認
gcloud secrets get-iam-policy pdf-system-secret-key --project=pdf-system-20250621
```

### **OAuth エラー**
- リダイレクトURIがGoogle Cloud Consoleで正しく設定されているか確認
- `redirect_uri_mismatch` エラーが出る場合はURI設定を再確認

### **ログの確認**
```bash
# Cloud Runログの確認
gcloud logs tail --project=pdf-system-20250621

# ビルドログの確認
gcloud builds list --project=pdf-system-20250621 --limit=1
```

## ✅ 準備完了

以下のコマンドでデプロイを開始できます：

```bash
# 1. Secret Manager設定
./setup-secrets.sh

# 2. デプロイ実行
./deploy-secure.sh
```

**すべての設定が完了しています。デプロイを開始してください！** 🎉
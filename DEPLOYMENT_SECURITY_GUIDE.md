# 🔐 セキュアデプロイメントガイド

## 📋 概要

このガイドでは、PDF決済システムをGoogle Cloud Platformに安全にデプロイする手順を説明します。

## 🔑 セキュリティ改善点

### ✅ 実装済みの改善

1. **機密情報の分離**
   - `cloudbuild.yaml`から機密情報を削除
   - Google Cloud Secret Managerを使用

2. **環境別設定の分離**
   - 開発環境: `.env`
   - 本番環境: Secret Manager + 環境変数

3. **セキュアなセッション設定**
   - 本番環境でHTTPS必須
   - セキュアクッキー設定

4. **CSRF保護の強化**
   - 本番環境で必須化

## 🚀 デプロイ手順

### 1. 事前準備

```bash
# プロジェクトIDを設定
export PROJECT_ID="your-gcp-project-id"
gcloud config set project $PROJECT_ID
```

### 2. Secret Managerの設定

```bash
# スクリプトを実行
./setup-secrets.sh
```

または手動で設定：

```bash
# 必要なAPIを有効化
gcloud services enable secretmanager.googleapis.com

# 機密情報を作成
echo -n "5b79ee7c922081eeee7b5b69d7e61014f4396ec953c258750028f95102ef83c4" | \
gcloud secrets create pdf-system-secret-key --data-file=-

echo -n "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" | \
gcloud secrets create google-client-secret --data-file=-

echo -n "gxvzvbevakfejwxx" | \
gcloud secrets create smtp-password --data-file=-

echo -n "EGID49oXshdEimH39MiHu2HQQLjY6RFRt4XObT7aImsseLeku3RoI9fmWpaVHiDJ_kiSOqGVrTGz9uvD" | \
gcloud secrets create paypal-client-secret --data-file=-

echo -n "EFGJd8XpSN6lrXOUPrcBziUhYs7ltelLSiimUE7VFWFU8C5uWJl-k-UF6h3PUTVkDWquTHvrRfPJUJKF" | \
gcloud secrets create paypal-prod-client-secret --data-file=-
```

### 3. デプロイの実行

```bash
# セキュアデプロイスクリプトを実行
./deploy-secure.sh
```

または手動デプロイ：

```bash
# Cloud Buildでデプロイ
gcloud builds submit --config cloudbuild.yaml
```

### 4. Google OAuth設定の更新

デプロイ完了後、Google Cloud Consoleで以下を設定：

1. [Google Cloud Console](https://console.cloud.google.com/apis/credentials) にアクセス
2. OAuth 2.0 クライアントIDを選択
3. 承認済みのリダイレクトURIに追加：
   ```
   https://pdf-paypal-system-asia-northeast1-[PROJECT_ID].run.app/oauth/login/google/callback
   ```

## 🔍 セキュリティチェックリスト

### ✅ デプロイ前チェック

- [ ] Secret Managerに全ての機密情報が設定済み
- [ ] `cloudbuild.yaml`に機密情報がハードコードされていない
- [ ] プロジェクトIDが正しく設定されている
- [ ] 必要なAPIが有効化されている

### ✅ デプロイ後チェック

- [ ] Google OAuth リダイレクトURIが更新済み
- [ ] ヘルスチェックが正常に動作
- [ ] HTTPS接続が機能している
- [ ] セッションが正常に動作している

## 📁 ファイル構成

```
├── .env                     # 開発環境設定
├── .env.production.secure   # 本番環境設定（参考用）
├── cloudbuild.yaml         # セキュアなビルド設定
├── setup-secrets.sh        # Secret Manager設定スクリプト
├── deploy-secure.sh        # セキュアデプロイスクリプト
└── DEPLOYMENT_SECURITY_GUIDE.md  # このファイル
```

## 🔧 環境変数一覧

### 開発環境 (.env)
- ✅ 全設定完了済み
- HTTPでの動作許可

### 本番環境 (Secret Manager)
- `SECRET_KEY` → `pdf-system-secret-key`
- `GOOGLE_CLIENT_SECRET` → `google-client-secret`
- `SMTP_PASS` → `smtp-password`
- `PAYPAL_CLIENT_SECRET` → `paypal-client-secret`
- `PAYPAL_PROD_CLIENT_SECRET` → `paypal-prod-client-secret`

## 🚨 セキュリティ注意事項

1. **機密情報の管理**
   - GitHubなどに機密情報をコミットしない
   - Secret Managerを使用する
   - 定期的にキーをローテーションする

2. **HTTPS の強制**
   - 本番環境では必ずHTTPSを使用
   - セキュアクッキーを有効化

3. **アクセス制御**
   - IAMロールを適切に設定
   - 最小権限の原則を適用

## 📞 トラブルシューティング

### デプロイエラー

```bash
# ビルドログを確認
gcloud builds list --limit=1
gcloud builds log [BUILD_ID]

# サービスログを確認
gcloud logs tail
```

### OAuth エラー

1. リダイレクトURIを確認
2. Google Cloud Consoleで設定を確認
3. 環境変数が正しく設定されているか確認

### Secret Manager エラー

```bash
# シークレット一覧を確認
gcloud secrets list

# 権限を確認
gcloud secrets get-iam-policy [SECRET_NAME]
```

## ✅ 完了！

設定が完了すると、以下のURLでアクセス可能になります：

- **メインアプリ**: `https://your-service-url.run.app`
- **ヘルスチェック**: `https://your-service-url.run.app/health`

セキュアなデプロイが完了しました！🎉
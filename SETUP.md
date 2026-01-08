# 開発環境セットアップガイド

このドキュメントは、PDF決済システムの開発に参加するコラボレーターのためのセットアップ手順です。

## 前提条件

- Python 3.8以上
- Node.js 16以上（Firebase Emulator用）
- Google Cloud Platform アカウント（本番デプロイ用）

---

## 1. リポジトリのクローン

```bash
git clone https://github.com/Enterkey666/PDF_Linker.git
cd PDF_Linker
```

---

## 2. 必要なファイルの作成

以下のファイルは`.gitignore`で除外されているため、各自で作成する必要があります。

### 2.1 仮想環境の作成

```bash
python3 -m venv venv
source venv/bin/activate  # macOS/Linux
# または
venv\Scripts\activate  # Windows
```

### 2.2 依存パッケージのインストール

```bash
pip install -r requirements.txt
```

### 2.3 環境変数ファイル（`.env`）

プロジェクトルートに`.env`ファイルを作成：

```bash
# Firebase設定
GOOGLE_CLOUD_PROJECT=your-project-id
FIRESTORE_DATABASE_ID=your-firestore-db-id

# Flask設定
SECRET_KEY=your-secret-key-here
FLASK_ENV=development

# PayPal設定（オプション）
PAYPAL_CLIENT_ID=your-paypal-client-id
PAYPAL_CLIENT_SECRET=your-paypal-client-secret
PAYPAL_MODE=sandbox

# Stripe設定（オプション）
STRIPE_SECRET_KEY_TEST=sk_test_...
STRIPE_PUBLISHABLE_KEY_TEST=pk_test_...
STRIPE_SECRET_KEY_LIVE=sk_live_...
STRIPE_PUBLISHABLE_KEY_LIVE=pk_live_...
STRIPE_MODE=test

# Google Vision API設定（オプション）
GOOGLE_VISION_API_KEY=your-vision-api-key
```

### 2.4 設定ファイル（`config.json`）

プロジェクトルートに`config.json`を作成：

```json
{
  "paypal_mode": "sandbox",
  "paypal_client_id": "",
  "paypal_client_secret": "",
  "stripe_mode": "test",
  "stripe_secret_key_test": "",
  "stripe_publishable_key_test": "",
  "stripe_secret_key_live": "",
  "stripe_publishable_key_live": "",
  "google_vision_api_key": "",
  "receipt_company_name": "Your Company",
  "receipt_company_address": "Your Address",
  "receipt_company_phone": "000-0000-0000",
  "receipt_company_email": "info@example.com"
}
```

### 2.5 Firebase Service Account Key

Google Cloud Consoleから以下をダウンロードし、`service-account-key.json`として保存：

1. Google Cloud Console → IAM & Admin → Service Accounts
2. サービスアカウントを選択
3. Keys → Add Key → Create new key → JSON

### 2.6 必要なディレクトリ作成

```bash
mkdir -p uploads results exports history_data logs data
touch uploads/.keep results/.keep exports/.keep
```

---

## 3. ローカル開発環境の起動

### 3.1 Firestoreエミュレーターの起動

```bash
# Firebase CLI インストール（初回のみ）
npm install -g firebase-tools

# エミュレーター起動
firebase emulators:start --only firestore
```

エミュレーターUI: http://127.0.0.1:4000/firestore

### 3.2 Flaskアプリケーションの起動

新しいターミナルで：

```bash
export FIRESTORE_EMULATOR_HOST="localhost:8648"  # macOS/Linux
# または
set FIRESTORE_EMULATOR_HOST=localhost:8648  # Windows

python3 app.py
```

アプリケーション: http://127.0.0.1:8080

---

## 4. 開発時の注意事項

### コミット前のチェック

- **機密情報を含めない**: `.env`, `config.json`, `*.key`は絶対にコミットしない
- **ログファイルを除外**: `*.log`はコミットしない
- **ローカルDBを除外**: `*.db`はコミットしない

### ブランチ運用

```bash
# 新機能開発
git checkout -b feature/your-feature-name

# バグ修正
git checkout -b fix/bug-description

# 完了後
git push origin feature/your-feature-name
# プルリクエストを作成
```

---

## 5. トラブルシューティング

### ポートが既に使用されている

```bash
# プロセスを確認
lsof -i:8080  # macOS/Linux
netstat -ano | findstr :8080  # Windows

# プロセスを停止
kill -9 <PID>  # macOS/Linux
taskkill /PID <PID> /F  # Windows
```

### Firestore接続エラー

```bash
# エミュレーターが起動しているか確認
curl http://localhost:8648

# 環境変数を再設定
export FIRESTORE_EMULATOR_HOST="localhost:8648"
```

### 依存パッケージエラー

```bash
# キャッシュをクリアして再インストール
pip cache purge
pip install -r requirements.txt --no-cache-dir
```

---

## 6. 本番デプロイ（管理者のみ）

```bash
# Google Cloud Runにデプロイ
gcloud run deploy pdf-paypal-system \
  --source . \
  --region asia-northeast1 \
  --allow-unauthenticated \
  --memory 2Gi \
  --timeout 300 \
  --set-env-vars "GOOGLE_CLOUD_PROJECT=your-project-id,FIRESTORE_DATABASE_ID=your-db-id"
```

---

## 7. 開発に必要なスキル

- **Python/Flask**: Webアプリケーションフレームワーク
- **Firestore**: NoSQLデータベース
- **Stripe/PayPal API**: 決済処理
- **Google Vision API**: OCR処理（オプション）

---

## 8. 質問・サポート

- **Issue**: https://github.com/Enterkey666/PDF_Linker/issues
- **Pull Request**: https://github.com/Enterkey666/PDF_Linker/pulls

---

## 9. ライセンス

このプロジェクトのライセンスについては`LICENSE`ファイルを参照してください。

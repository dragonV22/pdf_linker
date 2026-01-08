# PDF一括OCR処理＆決済リンク生成アプリ

## 📋 概要

PDFファイルから顧客名と金額を自動抽出し、Stripe/PayPalの決済リンクを一括生成するWebアプリケーションです。**マルチテナント対応**で、複数ユーザーが同時に異なる設定で利用できます。

### 主な機能

- ✅ **PDFファイル一括処理**: 複数PDFから顧客情報・金額を自動抽出（OCR）
- ✅ **決済リンク自動生成**: Stripe/PayPal決済リンクを即座に生成
- ✅ **マルチテナント対応**: 複数ユーザーが独立した設定で同時利用可能
- ✅ **決済ステータス追跡**: 決済完了・未決済状態をリアルタイム管理
- ✅ **履歴管理**: 決済履歴をFirestoreに永続保存
- ✅ **テスト/本番モード切替**: Stripe/PayPalのサンドボックス・本番環境を簡単切替
- ✅ **手動決済リンク生成**: PDFなしで顧客名・金額入力のみで決済リンク生成可能

---

## 🚀 クイックスタート

### 1. 必要な環境

- Python 3.8以上
- Firestore（ローカル: エミュレーター、本番: Google Cloud Firestore）
- Stripe/PayPalアカウント（APIキー取得済み）

### 2. インストール

```bash
# リポジトリをクローン
git clone <your-repo-url>
cd pdf-paypal-system

# 依存パッケージをインストール
pip install -r requirements.txt
```

### 3. Firestoreエミュレーターの起動（ローカル開発時）

```bash
# Firebaseツールのインストール（初回のみ）
npm install -g firebase-tools

# Firestoreエミュレーター起動
firebase emulators:start --only firestore
```

### 4. アプリケーション起動

```bash
# Firestoreエミュレーター接続で起動
export FIRESTORE_EMULATOR_HOST="[::1]:8648"
python3 app.py

# アプリケーションURL
# http://127.0.0.1:8080

# Firestore Emulator UI
# http://127.0.0.1:4000/firestore
```

---

## 🎯 使い方

### Step 1: 初期設定

1. **アプリにアクセス**: ブラウザで `http://127.0.0.1:8080` を開く
2. **設定ページへ移動**: 画面右上の「設定」をクリック

### Step 2: 決済プロバイダー設定

#### Stripe設定の場合

1. **Stripeモード選択**:
   - テスト環境: `test`
   - 本番環境: `live`

2. **APIキー入力**:
   - Publishable Key: `pk_test_...` または `pk_live_...`
   - Secret Key: `sk_test_...` または `sk_live_...`

3. **接続テスト**: 「Stripe接続テスト」ボタンをクリック
4. **保存**: 「Stripe設定を保存」ボタンをクリック

#### PayPal設定の場合

1. **PayPalモード選択**:
   - サンドボックス: `sandbox`
   - 本番環境: `live`

2. **APIキー入力**:
   - Client ID: `Af54T_...`
   - Client Secret: `EM...`

3. **接続テスト**: 「PayPal接続テスト」ボタンをクリック
4. **保存**: 「PayPal設定を保存」ボタンをクリック

### Step 3: 決済リンク生成

#### 方法1: PDFファイルから自動生成

1. **ホーム画面でPDFアップロード**: ドラッグ&ドロップまたはファイル選択
2. **OCR処理実行**: アプリが自動的に顧客名・金額を抽出
3. **決済リンク生成**: 「決済リンク生成」ボタンをクリック
4. **結果確認**: 生成された決済リンクをコピー・共有

#### 方法2: 手動入力で生成

1. **ホーム画面の「手動で決済リンク生成」セクション**:
   - 顧客名: `田中太郎`
   - 金額: `5000`
   - プロバイダー: `stripe` または `paypal`

2. **決済リンク生成**: 「決済リンク生成」ボタンをクリック
3. **結果表示**: 決済リンクが即座に表示される

### Step 4: 履歴管理

1. **履歴ページへ移動**: 画面右上の「履歴」をクリック
2. **決済履歴確認**: すべての決済リンク生成履歴を表示
3. **ステータス確認**:
   - 🟢 決済済み
   - 🔴 未決済
   - 🟡 処理中

4. **詳細表示**: 各履歴の「詳細を見る」をクリック
5. **削除**: 不要な履歴を削除可能

---

## 🔐 マルチユーザー対応

### 仕組み

このアプリは**完全マルチテナント対応**です。各ユーザーは独立した設定を持ちます。

```
ユーザーA
├─ Stripe APIキー設定
├─ 決済リンク生成 → StripeのユーザーAアカウントで生成
└─ 履歴 → ユーザーA専用データのみ表示

ユーザーB
├─ PayPal APIキー設定
├─ 決済リンク生成 → PayPalのユーザーBアカウントで生成
└─ 履歴 → ユーザーB専用データのみ表示
```

### 重要な特徴

- ✅ **完全分離**: ユーザーAの設定がユーザーBに影響することは**絶対にない**
- ✅ **同時アクセス**: 何人が同時アクセスしても各自の設定が使われる
- ✅ **セッション管理**: ブラウザごとに自動的にユニークIDが割り当てられる
- ✅ **データ永続化**: Firestoreに保存されるため、ブラウザを閉じても設定が保持される

### テスト方法

1. **ブラウザA（Chrome）**: Stripe設定を保存 → 決済リンク生成
2. **ブラウザB（Safari）**: PayPal設定を保存 → 決済リンク生成
3. **結果**: それぞれのブラウザで異なるプロバイダーの決済リンクが生成される

---

## 📊 設定の優先順位

アプリは以下の順序で設定を読み込みます:

```
1. Firestore（ユーザー別設定）← 最優先
   ↓ なければ
2. ローカルファイル（config.json）← フォールバック
   ↓ なければ
3. 環境変数（Cloud Run共通設定）← 最終フォールバック
```

### Firestoreデータ構造

```
Firestore
└── settings/
    ├── abc123/  # ユーザーA専用
    │   ├── stripe_publishable_key_test: "pk_test_..."
    │   ├── stripe_secret_key_test: "sk_test_..."
    │   ├── paypal_client_id: ""
    │   └── timestamp: "2025-10-08T12:00:00"
    │
    └── xyz789/  # ユーザーB専用
        ├── paypal_client_id: "CLIENT_..."
        ├── paypal_client_secret: "SECRET_..."
        └── timestamp: "2025-10-08T12:05:00"
```

---

## 🌐 Cloud Runデプロイ

### 1. Firestoreセットアップ

```bash
# Google Cloud プロジェクトにFirestoreを有効化
gcloud firestore databases create --region=asia-northeast1
```

### 2. 環境変数設定

Cloud Runの環境変数に共通設定を指定:

```bash
SECRET_KEY=your-secret-key
PAYPAL_CLIENT_ID=default-paypal-client-id  # フォールバック用
STRIPE_SECRET_KEY_TEST=default-stripe-key  # フォールバック用
```

### 3. デプロイ

```bash
# Cloud Runにデプロイ
gcloud run deploy pdf-paypal-system \
  --source . \
  --region asia-northeast1 \
  --allow-unauthenticated \
  --memory 2Gi \
  --timeout 300 \
  --set-env-vars "GOOGLE_CLOUD_PROJECT=pdf-system-20250621,FIRESTORE_DATABASE_ID=pdf-paypal-system"
```

### 4. 自動スケーリング設定

Cloud Runは**デフォルトで自動スケーリング**が有効になっています。

#### 現在のスケーリング設定（デフォルト）

```
最小インスタンス数: 0（トラフィックがない時は完全に停止）
最大インスタンス数: 100
同時リクエスト処理: 1,000リクエスト/インスタンス
CPU: 2コア
メモリ: 2Gi
```

**理論上の最大処理能力**: 100,000同時リクエスト

#### 動作の仕組み

```
トラフィック状況          インスタンス数    コスト
─────────────────────────────────────────────
リクエストなし              0            $0
1-1,000リクエスト          1            課金開始
1,001-2,000リクエスト      2            増加
...
99,001-100,000リクエスト   100          最大
```

#### オプション: スケーリング設定のカスタマイズ

コールドスタート（初回起動の遅延）を避けたい場合:

```bash
# 最小インスタンス数を1に設定（常時1インスタンス稼働 = 即座にレスポンス）
gcloud run services update pdf-paypal-system \
  --region asia-northeast1 \
  --min-instances 1

# 最大インスタンス数を制限（コスト管理）
gcloud run services update pdf-paypal-system \
  --region asia-northeast1 \
  --max-instances 50
```

**推奨設定**:
- **開発/テスト環境**: min-instances=0（コスト最小化）
- **本番環境（即時レスポンス必須）**: min-instances=1（常時稼働）
- **高トラフィック環境**: max-instances=50-100

### 5. 動作確認

- 各ユーザーが設定ページで独自のAPIキーを設定
- Firestoreに各ユーザー専用設定が保存される
- 環境変数は共通デフォルトとして機能

### 6. デプロイ履歴管理

```bash
# 現在のデプロイ状況確認
gcloud run services describe pdf-paypal-system --region asia-northeast1

# リビジョン一覧確認
gcloud run revisions list --service pdf-paypal-system --region asia-northeast1

# 特定リビジョンにロールバック
gcloud run services update-traffic pdf-paypal-system \
  --region asia-northeast1 \
  --to-revisions REVISION_NAME=100
```

### 7. 最新デプロイ情報

**URL**: https://pdf-paypal-system-808669390736.asia-northeast1.run.app
**リージョン**: asia-northeast1
**最新リビジョン**: pdf-paypal-system-00040-zns
**デプロイ日時**: 2025-10-19

---

## 🔧 トラブルシューティング

### Q: 決済リンク生成時に500エラーが出る

**A**: 以下を確認してください:

1. **APIキーが正しいか**: 設定ページで接続テストを実行
2. **モード設定が正しいか**: テストキーならモードも`test`
3. **ログ確認**: ターミナルでエラーログを確認

### Q: 設定が保存されない

**A**: 以下を確認してください:

1. **Firestoreエミュレーターが起動しているか**:
   ```bash
   # 確認
   curl http://[::1]:8648
   ```

2. **環境変数が設定されているか**:
   ```bash
   echo $FIRESTORE_EMULATOR_HOST
   # 出力: [::1]:8648
   ```

### Q: 他のユーザーの設定が見える

**A**: これは**起こり得ません**。各ユーザーは独立したsession_idで分離されています。

- ブラウザを変えると別のsession_idが割り当てられる
- 同じブラウザでも異なるプロファイル/シークレットモードなら別ユーザー扱い

### Q: 決済ステータスが更新されない

**A**: 以下を確認してください:

1. **order_idが正しく保存されているか**: 履歴ページで確認
2. **決済が完了しているか**: Stripe/PayPalダッシュボードで確認
3. **ステータス更新APIを実行**: 履歴ページの「ステータス更新」ボタンをクリック

---

## 📁 プロジェクト構成

```
pdf-paypal-system/
├── app.py                    # メインアプリケーション
├── config_manager.py         # 設定管理（Firestore優先）
├── firestore_adapter.py      # Firestore接続・データ管理
├── payment_utils.py          # 決済リンク生成統一API
├── stripe_utils.py           # Stripe統合
├── paypal_helpers.py         # PayPal統合
├── config.json               # ローカル設定（フォールバック）
├── templates/
│   ├── index.html           # ホーム画面
│   ├── settings.html        # 設定ページ
│   └── history.html         # 履歴ページ
├── static/
│   ├── css/
│   └── js/
├── README.md                 # この説明書
└── CLAUDE.md                 # 開発履歴・技術詳細
```

---

## 🔑 APIキー取得方法

### Stripe

1. [Stripe Dashboard](https://dashboard.stripe.com/) にログイン
2. 「開発者」→「APIキー」へ移動
3. **テスト用キー**:
   - Publishable Key: `pk_test_...`
   - Secret Key: `sk_test_...`（「表示」をクリック）
4. **本番用キー**:
   - Publishable Key: `pk_live_...`
   - Secret Key: `sk_live_...`

### PayPal

1. [PayPal Developer](https://developer.paypal.com/) にログイン
2. 「Dashboard」→「My Apps & Credentials」へ移動
3. **Sandbox用**:
   - アプリを作成 → Client ID/Secretを取得
4. **Live用**:
   - 本番アプリを作成 → Client ID/Secretを取得

---

## 🎨 主な機能の詳細

### 1. PDF自動処理機能

- **対応フォーマット**: テキストベースPDF、画像ベースPDF
- **OCRエンジン**: pdfplumber、Tesseract OCR、Google Cloud Vision API
- **抽出項目**:
  - 顧客名: 「〜様」「御中」パターン自動検出
  - 金額: 「合計」「小計」「総額」などのキーワード検出
  - ファイル名からの自動補完機能

### 2. 決済リンク生成機能

#### Stripe決済リンク
- Payment Links API使用
- success_url/cancel_url自動設定
- カスタムorder_idで完全追跡
- テスト/本番モード自動切替

#### PayPal決済リンク
- Orders API v2使用
- ゲスト決済対応
- token抽出によるorder_id追跡
- サンドボックス/本番モード切替

### 3. 決済ステータス追跡

- **リアルタイム更新**: 決済完了後に自動ステータス更新
- **手動更新**: 履歴ページからステータス更新ボタン
- **Webhook対応**: Stripe/PayPal Webhookで自動通知

### 4. 履歴管理機能

- **Firestore保存**: すべての履歴をFirestoreに永続化
- **ローカルフォールバック**: Firestoreエラー時はローカルファイル保存
- **フィルタリング**: 決済ステータス、日付、顧客名で検索
- **エクスポート**: CSV/JSON形式でエクスポート可能

---

## 🛠️ 技術仕様

### バックエンド
- **フレームワーク**: Flask 2.0+
- **Python**: 3.8+
- **データベース**: Firestore (NoSQL)
- **キャッシュ**: メモリ内キャッシュ、Flask g.settingsキャッシュ

### フロントエンド
- **UI**: Bootstrap 5
- **JavaScript**: Vanilla JS
- **通知**: カスタムトースト通知システム

### PDF処理
- **pdfplumber**: テキスト抽出、表分析
- **PyPDF2**: 互換性向上
- **pdf2image + Tesseract OCR**: 画像ベースのPDF対応
- **pdfminer.six**: 複雑なエンコーディングのPDF対応

### 決済API
- **Stripe**: Payment Links API、Account API
- **PayPal**: Orders API v2、OAuth 2.0

### セキュリティ
- **APIキー暗号化**: Fernet暗号化
- **セッション管理**: Flask Session（署名付きCookie）
- **CSRF対策**: Flask-WTF

---

## 📝 開発履歴

### 2025-10-08 - Firestore最優先設定管理・マルチテナント対応完了 ✅

**実施した修正**:

1. **設定管理アーキテクチャ完全移行**:
   - 優先順位: Firestore（ユーザー別）→ ローカルファイル → 環境変数
   - `config_manager.py:159-186` - `get_config()`でFirestore最優先読み込み
   - `config_manager.py:135-174` - `save_config()`でFirestore + ローカル両方に保存
   - `app.py:474-499` - `@before_request`フックでg.settingsキャッシュ実装

2. **マルチテナント対応実装**:
   - `firestore_adapter.py:63-75` - ユニークsession_id自動生成
   - `firestore_adapter.py:238-293` - ユーザー別設定保存・取得
   - Firestoreコレクション構造: `settings/{session_id}/`

3. **完全動作確認**:
   - アプリ起動成功: Firestore設定読み込み・保存ログ確認
   - マルチユーザー同時アクセス対応
   - Cloud Run環境でも動作可能

### 2025-09-23 - Stripe決済500エラー完全解決 ✅

- 決済リンク生成機能の完全修正
- Order ID追跡システム実装
- 顧客名取得機能完全実装

### 2025-06-17 - 履歴削除機能強化 ✅

- PayPal API連携による注文情報削除
- UIナビゲーション改善
- 顧客名抽出ロジック改善

詳細は `CLAUDE.md` を参照してください。

---

## 🤝 サポート

問題が発生した場合:

1. **ログ確認**: ターミナルのエラーログを確認
2. **接続テスト**: 設定ページで各プロバイダーの接続テストを実行
3. **Firestore確認**: Firebaseコンソールでデータが正しく保存されているか確認

---

## 📄 ライセンス

このプロジェクトは内部利用向けです。

---

**最終更新**: 2025-10-08
**バージョン**: 2.0.0 (Firestore対応・マルチテナント版)

# Claude Code 作業履歴

## セキュリティ関連修正

### 🔒 APIキー露出対策（2025-10-17）
**修正内容**:
1. `/api/get_unmasked_value`に認証追加 (`app.py:7216-7230`)
   - `@session_required`デコレータ追加
   - 管理者権限チェック実装
   - 不正アクセス試行のログ記録
2. Vision APIキーログ出力軽減 (`ai_ocr.py:67, 128`)
   - 露出文字数削減: 24文字 → 12文字

**セキュリティ基準達成**:
- 全機密情報APIが認証必須
- 管理者のみアクセス可能
- APIキー露出最小化

**修正内容** (`app.py:1950-1999`, `stripe_utils.py:264-269`):
1. Session ID表示問題の修正
   - `order_id`の明示的初期化
   - metadataからのorder_id取得
   - フォールバック処理（安全な新規order_id生成）
2. 金額取得デバッグログ追加
3. Payment Link metadata設定（`order_id`, `customer_name`）

**デプロイ**: `pdf-paypal-system-00039-k8j`

---

## Firestore統合・データ管理

**修正内容** (`app.py:7701-7825, 2902-3116`):
1. 決済ステータス更新のFirestore対応
   - Firestore優先、ローカルファイルフォールバック
   - 複数パターンでorder_id検索
2. 履歴表示機能のFirestore対応
   - 環境に応じた自動切り替え

**デプロイ**: `pdf-paypal-system-00038-bsb`

**Firestore設定管理**:
- セッションIDベース（マルチテナント対応）
- TODO: 将来的にログイン機能実装時はuser_idベースに変更予定

### 履歴保存ロジック修正（2025-10-04）
**修正内容** (`app.py:4127-4179`):
- キー名統一（`customer_name`）
- Firestore + ローカルファイル両方に保存

---

## Vision API・OCR処理

**修正内容** (`ai_ocr.py:19-27, 111-213`, `app.py:3972, 4457`, `config_manager.py:202-208`):
1. Vision API利用可能フラグ修正（pdf2imageベース）
2. 設定パラメータ渡し修正
3. 詳細ログ追加（全処理ステップ追跡）
4. Firestore設定優先度修正
5. poppler依存関係インストール（25.10.0）

**動作確認**: `GOOGLE_VISION_AVAILABLE = True`

---

## Stripe決済システム

**修正内容** (`stripe_utils.py:15, 464, 257`, `payment_utils.py:93, 362`, `app.py:1850-1860, 6283-6339`):
1. importエラー修正（`config_manager`, `get_db_connection`）
2. Stripe API互換性修正（無効パラメーター削除）
3. Order ID追跡システム実装（`stripe_{uuid}`）
4. 顧客名取得機能（dict/object両対応）
5. 決済ステータス更新修正（metadata優先）

**動作確認**: 決済リンク生成→決済→ステータス更新完全動作

### Stripe設定保存機能修正（2025-09-23）
**修正内容** (`config_manager.py:280-281, 109-112`):
1. 環境変数更新時の自動保存無効化
2. プレースホルダー値検出・削除機能追加

**結果**: 設定永続化、アプリ再起動後も維持

---

## UI/UX・設定管理

**修正内容** (`app.py:2704-2791`, `templates/settings.html`):
1. プレースホルダー値検出関数追加
2. Stripe/PayPal判定ロジック修正
3. フロントエンドバッジ更新機能

**結果**: プレースホルダー値除外、正確なステータス表示

### UI通知機能修正（2025-09-21）
**修正内容** (`templates/settings.html`, `app.py:84-102, 273, 547-548, 581-582`):
1. Stripe接続テスト通知追加
2. PayPal設定保存ボタン追加
3. OCR処理500エラー修正（Flask-Login → セッションベース認証）

**結果**: 通知ポップアップ表示、セッションベース認証統一

---

## 認証・ルーティング

**修正内容** (複数ファイル):
1. `/app`ルート追加（メインアプリ画面）
2. 全認証フローのリダイレクト先を`main_app`に変更
3. セッションベース認証デコレータ実装
4. ローカル開発環境構築（`/local_login`）

**デプロイ**: `pdf-paypal-system-00027-ldm`

**ローカル開発**:
- 起動: `python app.py --port 8080 --debug`
- ログイン: http://127.0.0.1:8080/local_login
- Flask-Login依存排除、セッションベース認証統一

---

## 本番環境対応・UI修正（2025-10-20）

### 🔧 設定保存UI誤表示エラー修正
**問題**: Firestoreへの保存成功にも関わらず「設定保存中にエラーが発生しました」と表示
**原因**: JavaScriptが未定義の関数`testStripeConnection()`、`testPayPalConnection()`を呼び出し (`templates/settings.html:732, 563`)
**修正内容** (`templates/settings.html:576-673`):
1. 接続テスト関数を名前付き関数として定義
   ```javascript
   async function testPayPalConnection() { ... }
   async function testStripeConnection() { ... }
   ```
2. イベントリスナーを分離
**結果**: 設定保存時に正しいステータスメッセージ表示

---

### 🔐 Stripe本番環境Session取得修正
**問題**: 本番モード(`cs_live_*` Session ID)で領収書が「詳細情報取得失敗」エラー。テストモードは完全動作。
**原因**: Session IDの環境とAPIキーの環境が不一致
- 本番Session ID (`cs_live_*`) をテストAPIキー (`sk_test_*`) で取得しようとして失敗
- `configure_stripe()`が設定された環境モードのAPIキーを使用していた

**修正内容** (`stripe_utils.py:563-616`):
1. Session IDプレフィックスから環境を自動判定
   ```python
   is_live_session = session_id.startswith('cs_live_')
   is_test_session = session_id.startswith('cs_test_')
   ```
2. 判定結果に応じて適切なAPIキーを選択
   - `cs_live_*` → `stripe_secret_key_live`使用
   - `cs_test_*` → `stripe_secret_key_test`使用
3. 詳細ログ追加（環境判定、APIキー使用状況）

**結果**: 本番Session IDで正しく領収書表示（order_id、金額、顧客名取得成功）

**テスト方法**:
```python
# /tmp/test_stripe_mode_detection.py で環境判定ロジックを検証
cs_live_* → 本番APIキー使用
cs_test_* → テストAPIキー使用
```

---

### 🔍 Vision API郵便番号誤抽出防止
**問題**: OCRが住所の郵便番号（例: `123-4567`）を請求金額として抽出
**原因**: 金額抽出の正規表現が数値のコンテキストを考慮していなかった

**修正内容** (`ai_ocr.py:327-395`):
1. ハイフン付き数値をスキップ
   ```python
   if '-' in match.group(1):
       logger.debug(f"ハイフン付き数値をスキップ（郵便番号の可能性）: {match.group(1)}")
       continue
   ```
2. 郵便番号・住所コンテキストフィルタリング
   ```python
   postal_code_pattern = r'〒|郵便番号|住所|所在地|番地'
   if re.search(postal_code_pattern, context):
       logger.debug(f"郵便番号・住所コンテキストの数値をスキップ")
       continue
   ```
3. デバッグログ追加（スキップ理由を記録）

**結果**: 郵便番号を除外し、正しい請求金額のみ抽出

---

### 📂 履歴詳細ページFirestore対応
**問題**: 履歴ページの「詳細を見る」リンクが404エラー
**原因**: `history_detail()`関数がローカルファイルのみ対応、Firestoreに未対応

**修正内容** (`app.py:3197-3273`):
1. Firestore優先の二重検索ロジック実装
   ```python
   # まずFirestoreから取得
   doc = firestore_adapter.db.collection('payment_history').document(filename).get()
   if doc.exists:
       data = doc.to_dict()
       data_source = "Firestore"

   # Firestoreにない場合はローカルファイル
   if not results and not data_source:
       file_path = os.path.join(results_folder, filename)
       if os.path.exists(file_path):
           with open(file_path, 'r') as f:
               data = json.load(f)
           data_source = "ローカルファイル"
   ```
2. 複数データ形式に対応（`results`, `items`, 直接リスト）
3. 詳細ログ追加（データソース、件数）

**結果**: ローカル・Cloud Run両環境で履歴詳細表示成功

---

### 📊 Cloud Runデータフロー仕様確認
**読み取り**:
1. Firestore優先検索
2. ローカルファイルフォールバック（開発環境用）
3. メモリフォールバック（最終手段）

**保存**:
- **Cloud Run**: Firestoreのみ（ローカルファイルシステムは一時的）
- **ローカル開発**: Firestore + ローカルファイル両方

**重要な制約**:
- Cloud Runのファイルシステムは揮発性（コンテナ再起動で消失）
- 書き込み可能なのは`/tmp`のみ
- **⚠️ 潜在的リスク**: Firestore保存失敗時、Cloud Run上ではデータロスの可能性

**今後の改善案**:
- Firestore保存失敗時のCloud Storageフォールバック実装
- または失敗アラート機能の追加

---

## 環境情報・次回作業時の参考

### Cloud Run デプロイ
**最新リビジョン**: `pdf-paypal-system-00039-k8j`
**URL**: https://pdf-paypal-system-808669390736.asia-northeast1.run.app

**デプロイコマンド**:
```bash
gcloud run deploy pdf-paypal-system \
  --source . \
  --region asia-northeast1 \
  --allow-unauthenticated \
  --memory 2Gi \
  --timeout 300 \
  --set-env-vars "GOOGLE_CLOUD_PROJECT=pdf-system-20250621,FIRESTORE_DATABASE_ID=pdf-paypal-system"
```

### ローカル開発環境
**起動**: `python3 app.py` (ポート8080)
**Firestoreエミュレーター**: `export FIRESTORE_EMULATOR_HOST="localhost:8648"`
**設定ファイル**: `config.json` (Stripe/PayPal/Vision API設定)

### 主要機能
- ✅ セキュリティ: 全APIキーマスク処理、認証・権限チェック完備
- ✅ Firestore統合: セッションIDベース設定・履歴管理
- ✅ Stripe決済: Order ID追跡、決済ステータス更新完全動作
- ✅ Vision API: REST API方式、poppler依存関係完備
- ✅ 認証: セッションベース統一、Flask-Login依存排除
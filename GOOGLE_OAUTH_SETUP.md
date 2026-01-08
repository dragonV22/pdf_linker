# 🔐 Google OAuth設定ガイド

## 📋 現在の設定状況

### ✅ 既存の設定
- **Client ID**: `808669390736-ds3rj7go1ugr267im870uql4h11g48os.apps.googleusercontent.com`
- **Client Secret**: Secret Managerで管理済み

## 🔧 リダイレクトURI設定

### 1. Google Cloud Console にアクセス

[Google Cloud Console - APIs & Services - Credentials](https://console.cloud.google.com/apis/credentials)

### 2. OAuth 2.0 クライアントIDを選択

現在のClient ID `808669390736-ds3rj7go1ugr267im870uql4h11g48os.apps.googleusercontent.com` を選択

### 3. 承認済みのリダイレクトURIを更新

以下のURIを追加してください：

#### 開発環境用
```
http://localhost:8080/oauth/login/google/callback
```

#### 本番環境用（デプロイ後に追加）
```
https://pdf-paypal-system-asia-northeast1-pdf-system-20250621.run.app/oauth/login/google/callback
```

### 4. 設定例

```
承認済みのリダイレクトURI:
✅ http://localhost:8080/oauth/login/google/callback        (開発環境)
✅ https://pdf-paypal-system-asia-northeast1-pdf-system-20250621.run.app/oauth/login/google/callback  (本番環境)
```

## 🚀 デプロイ後の手順

### 1. デプロイ完了後のURL確認

```bash
# サービスURLを取得
gcloud run services describe pdf-paypal-system \
  --region=asia-northeast1 \
  --format="value(status.url)"
```

### 2. OAuth設定の更新

取得したURLに `/oauth/login/google/callback` を追加して、Google Cloud Consoleで設定

### 3. 動作確認

1. **ローカル環境**: `http://localhost:8080`
2. **本番環境**: デプロイされたURL

両方でGoogle認証が正常に動作することを確認

## 🔍 トラブルシューティング

### よくあるエラー

#### 1. `redirect_uri_mismatch`
```
Error: redirect_uri_mismatch
The redirect URI in the request does not match the ones authorized for the OAuth client.
```

**解決方法**:
- Google Cloud ConsoleでリダイレクトURIが正しく設定されているか確認
- URLの末尾のスラッシュなど、完全一致が必要

#### 2. `unauthorized_client`
```
Error: unauthorized_client
The client is not authorized to request a token using this method.
```

**解決方法**:
- OAuth 2.0クライアントが正しく設定されているか確認
- アプリケーションタイプが「ウェブアプリケーション」になっているか確認

#### 3. 開発環境での `insecure_transport` エラー
```
Error: InsecureTransportError
```

**解決方法**:
開発環境の `.env` に以下が設定されているか確認：
```bash
OAUTHLIB_INSECURE_TRANSPORT=1
```

## 📝 設定チェックリスト

### デプロイ前
- [ ] 開発環境のリダイレクトURIが設定済み
- [ ] ローカルでGoogle認証が動作する

### デプロイ後
- [ ] 本番環境のリダイレクトURIを追加
- [ ] 本番環境でGoogle認証が動作する
- [ ] メール認証も正常に動作する

## 🔗 関連リンク

- [Google Cloud Console - Credentials](https://console.cloud.google.com/apis/credentials)
- [Google OAuth 2.0 ドキュメント](https://developers.google.com/identity/protocols/oauth2)
- [Authlib ドキュメント](https://docs.authlib.org/en/latest/client/flask.html)

## ✅ 完了確認

両方の環境でGoogle認証が正常に動作すれば設定完了です！

1. **開発環境**: `http://localhost:8080` → Googleログイン → 成功
2. **本番環境**: デプロイURL → Googleログイン → 成功
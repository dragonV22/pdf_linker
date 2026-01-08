# ====================================
# Firestore データアダプター
# ====================================

import os
import json
import logging
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, List
from flask import session

logger = logging.getLogger(__name__)

try:
    from google.cloud import firestore
    from google.oauth2 import service_account
    FIRESTORE_AVAILABLE = True
except ImportError:
    FIRESTORE_AVAILABLE = False
    logger.warning("google-cloud-firestore or google-auth not available. Using fallback storage.")

# 履歴保存用のフォールバック設定
HISTORY_FALLBACK_DIR = os.path.join(os.path.dirname(__file__), 'history_data')

class FirestoreAdapter:
    """
    Firestoreを使用したデータ永続化アダプター
    セッションベースでマルチテナント対応
    """
    
    def __init__(self):
        self.db = None
        self.fallback_storage = {}  # Firestoreが利用できない場合のフォールバック
        
        if FIRESTORE_AVAILABLE:
            try:
                project_id = os.environ.get('GOOGLE_CLOUD_PROJECT', 'pdf-system-20250621')
                database_id = os.environ.get('FIRESTORE_DATABASE_ID', 'pdf-paypal-system')

                logger.info(f"FIRESTORE_EMULATOR_HOST: {os.environ.get('FIRESTORE_EMULATOR_HOST')}")
                # 1. Emulatorが設定されているか確認
                if os.environ.get('FIRESTORE_EMULATOR_HOST'):
                    # Emulatorに接続 (認証情報は不要)
                    self.db = firestore.Client(project=project_id, database=database_id)
                    logger.info(f"Firestore initialized in EMULATOR MODE for project: {project_id}")
                else:
                    # 2. サービスアカウントキーで接続
                    base_dir = os.path.dirname(os.path.abspath(__file__))
                    key_path = os.path.join(base_dir, 'service-account-key.json')

                    if os.path.exists(key_path):
                        credentials = service_account.Credentials.from_service_account_file(key_path)
                        self.db = firestore.Client(project=project_id, database=database_id, credentials=credentials)
                        logger.info(f"Firestore initialized with service account: {key_path}")
                    else:
                        # 3. デフォルト認証情報で接続
                        self.db = firestore.Client(project=project_id, database=database_id)
                        logger.info(f"Firestore initialized with default credentials")
            except Exception as e:
                logger.error(f"Firestore initialization failed: {e}")
                self.db = None
        
    def get_session_id(self) -> str:
        """セッションIDを取得または生成"""
        from flask import has_request_context, session
        
        if not has_request_context():
            logger.warning("get_session_id called outside of a request context. Returning 'system_init'.")
            return 'system_init' # または 'admin' など、システム設定用の固定ID

        if 'session_id' not in session:
            import uuid
            session['session_id'] = str(uuid.uuid4())
            session.permanent = True
        return session['session_id']
    
    def save_config(self, config_data: Dict[str, Any]) -> bool:
        """設定データを保存（settingsコレクションに）"""
        try:
            # save_settings()を使用して統一された設定保存
            return self.save_settings(config_data)
                
        except Exception as e:
            logger.error(f"Failed to save config: {e}")
            return False
    
    def load_config(self) -> Dict[str, Any]:
        """設定データを読み込み（settingsコレクションから）"""
        try:
            # get_settings()を使用して統一された設定を取得
            settings = self.get_settings()
            if settings:
                logger.info("Config loaded from settings collection")
                return settings
            else:
                logger.info("No settings found, returning default config")
                return self._get_default_config()
                    
        except Exception as e:
            logger.error(f"Failed to load config: {e}")
            return self._get_default_config()
    
    def save_payment_history(self, payment_data: Dict[str, Any]) -> bool:
        """決済履歴を保存"""
        try:
            session_id = self.get_session_id()
            
            # タイムスタンプを追加
            payment_data['timestamp'] = datetime.now().isoformat()
            payment_data['session_id'] = session_id
            
            if self.db:
                # Firestoreに保存
                collection_ref = self.db.collection('payment_history')
                doc_ref = collection_ref.add(payment_data)
                logger.info(f"Payment history saved to Firestore: {doc_ref[1].id}")
                return True
            else:
                # フォールバック: ローカルファイル保存
                try:
                    os.makedirs(HISTORY_FALLBACK_DIR, exist_ok=True)

                    # セッションIDを安全に取得
                    try:
                        session_id = self.get_session_id()
                    except:
                        session_id = 'default'

                    # セッションごとのファイル名
                    history_file = os.path.join(HISTORY_FALLBACK_DIR, f'payment_history_{session_id}.json')

                    # 既存の履歴を読み込み
                    history_list = []
                    if os.path.exists(history_file):
                        try:
                            with open(history_file, 'r', encoding='utf-8') as f:
                                history_list = json.load(f)
                        except Exception as e:
                            logger.warning(f"履歴ファイル読み込みエラー: {e}")
                            history_list = []

                    # 新しい履歴を追加
                    payment_data['id'] = f"local_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
                    payment_data['session_id'] = session_id
                    history_list.append(payment_data)

                    # ファイルに保存
                    with open(history_file, 'w', encoding='utf-8') as f:
                        json.dump(history_list, f, ensure_ascii=False, indent=2)

                    logger.info(f"Payment history saved to local file: {history_file}")
                    return True

                except Exception as fallback_error:
                    logger.error(f"Fallback storage error: {fallback_error}")
                    # 最終フォールバック：メモリ保存
                    if 'payment_history' not in self.fallback_storage:
                        self.fallback_storage['payment_history'] = []
                    self.fallback_storage['payment_history'].append(payment_data)
                    logger.info("Payment history saved to memory fallback")
                    return True
                
        except Exception as e:
            logger.error(f"Failed to save payment history: {e}")
            return False
    
    def load_payment_history(self, limit: int = 100) -> List[Dict[str, Any]]:
        """決済履歴を読み込み"""
        try:
            session_id = self.get_session_id()
            
            if self.db:
                # Firestoreから読み込み（インデックス不要の最も単純なクエリ）
                collection_ref = self.db.collection('payment_history')
                # session_idでのフィルタリングのみ（インデックス不要）
                try:
                    docs = collection_ref.where('session_id', '==', session_id).stream()
                    # session_idでフィルタ済みなのでそのまま処理
                    filter_by_session = False
                except Exception as firestore_error:
                    logger.error(f"Firestore クエリエラー: {firestore_error}")
                    # 完全にシンプルなクエリにフォールバック（全ドキュメント取得）
                    docs = collection_ref.stream()
                    # 手動でsession_idフィルタリングが必要
                    filter_by_session = True

                history = []
                doc_count = 0
                for doc in docs:
                    if doc_count >= limit:  # 手動でlimit適用
                        break
                    data = doc.to_dict()

                    # フォールバック時はsession_idでフィルタリング
                    if filter_by_session and data.get('session_id') != session_id:
                        continue

                    data['id'] = doc.id
                    history.append(data)
                    doc_count += 1

                # タイムスタンプでソート（新しい順）
                history.sort(key=lambda x: x.get('timestamp', ''), reverse=True)

                logger.info(f"Loaded {len(history)} payment history records from Firestore")
                return history
            else:
                # フォールバック: ローカルファイルから読み込み
                try:
                    history_file = os.path.join(HISTORY_FALLBACK_DIR, f'payment_history_{session_id}.json')

                    if os.path.exists(history_file):
                        with open(history_file, 'r', encoding='utf-8') as f:
                            history_list = json.load(f)

                        # タイムスタンプでソート（新しい順）
                        history_list.sort(key=lambda x: x.get('timestamp', ''), reverse=True)

                        logger.info(f"Loaded {len(history_list)} payment history records from local file: {history_file}")
                        return history_list[:limit]
                    else:
                        logger.info(f"No local history file found: {history_file}")

                except Exception as file_error:
                    logger.error(f"Local file fallback error: {file_error}")

                # 最終フォールバック: メモリから読み込み
                all_history = self.fallback_storage.get('payment_history', [])
                session_history = [h for h in all_history if h.get('session_id') == session_id]
                session_history.sort(key=lambda x: x.get('timestamp', ''), reverse=True)
                logger.info(f"Loaded {len(session_history)} payment history records from memory fallback")
                return session_history[:limit]
                
        except Exception as e:
            logger.error(f"Failed to load payment history: {e}")
            return []
    
    def save_settings(self, settings_data: Dict[str, Any]) -> bool:
        """設定データを保存（settingsコレクションに統一）"""
        try:
            # マルチテナント対応：各ユーザー固有のセッションIDを使用
            # TODO: 将来的にログイン機能実装時はuser_idベースに変更予定
            session_id = self.get_session_id()

            # タイムスタンプを追加
            settings_data['timestamp'] = datetime.now().isoformat()
            settings_data['session_id'] = session_id
            settings_data['updated_at'] = datetime.now().isoformat()

            if self.db:
                # Firestoreに保存（セッションIDをドキュメントIDとして使用）
                doc_ref = self.db.collection('settings').document(session_id)
                doc_ref.set(settings_data, merge=True)
                logger.info(f"Settings saved to Firestore for session: {session_id}")
                return True
            else:
                # フォールバック: メモリ保存
                if 'settings' not in self.fallback_storage:
                    self.fallback_storage['settings'] = {}
                self.fallback_storage['settings'][session_id] = settings_data
                logger.info("Settings saved to fallback storage")
                return True

        except Exception as e:
            logger.error(f"Failed to save settings: {e}")
            return False

    def get_settings(self) -> Dict[str, Any]:
        """設定データを取得（settingsコレクションから）"""
        try:
            # マルチテナント対応：各ユーザー固有のセッションIDを使用
            # TODO: 将来的にログイン機能実装時はuser_idベースに変更予定
            session_id = self.get_session_id()

            if self.db:
                # Firestoreから読み込み
                doc_ref = self.db.collection('settings').document(session_id)
                doc = doc_ref.get()

                if doc.exists:
                    settings = doc.to_dict()
                    logger.info(f"Settings loaded from Firestore for session: {session_id}")
                    return settings
                else:
                    logger.info(f"No settings found in Firestore for session: {session_id}")
                    return {}
            else:
                # フォールバック: メモリから読み込み
                settings = self.fallback_storage.get('settings', {}).get(session_id, {})
                logger.info(f"Settings loaded from fallback storage for session: {session_id}")
                return settings

        except Exception as e:
            logger.error(f"Failed to get settings: {e}")
            return {}

    def delete_payment_history(self, history_ids: List[str] = None) -> bool:
        """決済履歴を削除"""
        try:
            session_id = self.get_session_id()
            
            if self.db:
                # Firestoreから削除
                if history_ids:
                    # 特定のIDを削除
                    for history_id in history_ids:
                        doc_ref = self.db.collection('payment_history').document(history_id)
                        doc_ref.delete()
                else:
                    # セッションの全履歴を削除
                    collection_ref = self.db.collection('payment_history')
                    query = collection_ref.where('session_id', '==', session_id)
                    docs = query.stream()
                    
                    for doc in docs:
                        doc.reference.delete()
                
                logger.info("Payment history deleted from Firestore")
                return True
            else:
                # フォールバック: メモリから削除
                if 'payment_history' in self.fallback_storage:
                    if history_ids:
                        # 特定のIDを削除（フォールバックでは実装困難）
                        pass
                    else:
                        # セッションの全履歴を削除
                        self.fallback_storage['payment_history'] = [
                            h for h in self.fallback_storage['payment_history'] 
                            if h.get('session_id') != session_id
                        ]
                
                logger.info("Payment history deleted from fallback storage")
                return True
                
        except Exception as e:
            logger.error(f"Failed to delete payment history: {e}")
            return False
    
    def _get_default_config(self) -> Dict[str, Any]:
        """デフォルト設定を返す"""
        return {
            "paypal_mode": "sandbox",
            "stripe_mode": "test",
            "default_currency": "USD",
            "enable_customer_extraction": "1",
            "enable_amount_extraction": "1",
            "default_amount": 1000,
            "use_ai_ocr": True,
            "ocr_method": "tesseract",
            "admin_username": "admin",
            "admin_password": "admin",
            "secret_key": "your_random_secret_key_for_session_and_csrf",
            "enable_https": False,
            "default_payment_provider": "stripe",
            "enabled_payment_providers": ["paypal", "stripe"],
            "supported_currencies": ["USD"],
            "payment_link_expire_days": 45,
            "payment_link_auto_tax": False,
            "payment_link_allow_quantity_adjustment": False,
            "webhook_enable_signature_verification": True,
            "webhook_timeout_seconds": 30,
            "webhook_retry_attempts": 3,
            "encrypt_api_keys": True,
            "api_key_rotation_days": 90,
            "issuer_company_name": "なゆた",
            "issuer_name": "kensuke nagase",
            "issuer_address": "700-000 test株式会社",
            "issuer_phone": "080-1111-2222",
            "issuer_email": "test@gmail.com",
            "default_service_name": "test",
            "service_description_template": "",
            "receipt_thank_you_message": "この度はありがとうございました。",
            "customer_name_template": "{{name}}",
            "auto_extract_customer_name": True,
            "auto_generate_receipt": True
        }

def save_payment_history(history_data: Dict[str, Any]) -> bool:
    """
    決済履歴をFirestoreまたはローカルファイルに保存
    
    Args:
        history_data: 保存する履歴データ
        
    Returns:
        bool: 保存成功の場合True
    """
    try:
        session_id = session.get('session_id', 'default')
        
        if FIRESTORE_AVAILABLE and firestore_adapter.db:
            # Firestoreに保存
            doc_ref = firestore_adapter.db.collection('payment_history').document()
            history_data['id'] = doc_ref.id
            history_data['session_id'] = session_id
            doc_ref.set(history_data)
            logger.info(f"決済履歴をFirestoreに保存: {doc_ref.id}")
            return True
        else:
            # ローカルファイルに保存（フォールバック）
            os.makedirs(HISTORY_FALLBACK_DIR, exist_ok=True)
            
            # セッションごとのファイル名
            history_file = os.path.join(HISTORY_FALLBACK_DIR, f'payment_history_{session_id}.json')
            
            # 既存の履歴を読み込み
            history_list = []
            if os.path.exists(history_file):
                try:
                    with open(history_file, 'r', encoding='utf-8') as f:
                        history_list = json.load(f)
                except Exception as e:
                    logger.warning(f"履歴ファイル読み込みエラー: {e}")
                    history_list = []
            
            # 新しい履歴を追加
            history_data['id'] = f"local_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
            history_list.append(history_data)
            
            # ファイルに保存
            with open(history_file, 'w', encoding='utf-8') as f:
                json.dump(history_list, f, ensure_ascii=False, indent=2)
            
            logger.info(f"決済履歴をローカルファイルに保存: {history_file}")
            return True
            
    except Exception as e:
        logger.error(f"決済履歴保存エラー: {str(e)}")
        return False


def get_payment_history(session_id: str = None) -> List[Dict[str, Any]]:
    """
    決済履歴を取得
    
    Args:
        session_id: セッションID（指定しない場合は現在のセッション）。
                    'all' を指定すると全セッションの履歴を取得。
    
    Returns:
        List[Dict]: 決済履歴のリスト
    """
    try:
        fetch_all_sessions = session_id == 'all'

        if not session_id or session_id == 'all':
            try:
                session_id = firestore_adapter.get_session_id() if not fetch_all_sessions else None
            except Exception:
                session_id = session.get('session_id', 'default') if not fetch_all_sessions else None

        log_session = session_id if session_id else 'all'
        logger.info(f"決済履歴取得: session_scope={log_session}")
        
        if FIRESTORE_AVAILABLE and firestore_adapter.db:
            # Firestoreから取得（インデックスエラー対策付き）
            collection_ref = firestore_adapter.db.collection('payment_history')
            try:
                if fetch_all_sessions:
                    docs = collection_ref.stream()
                    filter_by_session = False
                else:
                    docs = collection_ref.where('session_id', '==', session_id).stream()
                    # session_idでフィルタ済みなのでそのまま処理
                    filter_by_session = False
            except Exception as firestore_error:
                logger.error(f"Firestore クエリエラー: {firestore_error}")
                # 完全にシンプルなクエリにフォールバック（全ドキュメント取得）
                docs = collection_ref.stream()
                # 手動でsession_idフィルタリングが必要
                filter_by_session = not fetch_all_sessions

            history_list = []
            for doc in docs:
                data = doc.to_dict()

                # フォールバック時はsession_idでフィルタリング
                if filter_by_session and data.get('session_id') != session_id:
                    continue

                data['id'] = doc.id
                history_list.append(data)

            # タイムスタンプでソート（新しい順）
            history_list.sort(key=lambda x: x.get('timestamp', ''), reverse=True)

            logger.info(f"Firestoreから決済履歴を取得: {len(history_list)}件")
            return history_list
        else:
            # ローカルファイルから取得
            history_list: List[Dict[str, Any]] = []

            if fetch_all_sessions:
                if os.path.isdir(HISTORY_FALLBACK_DIR):
                    for file_name in os.listdir(HISTORY_FALLBACK_DIR):
                        if not file_name.startswith('payment_history_') or not file_name.endswith('.json'):
                            continue
                        file_path = os.path.join(HISTORY_FALLBACK_DIR, file_name)
                        try:
                            with open(file_path, 'r', encoding='utf-8') as f:
                                history_list.extend(json.load(f))
                        except Exception as read_error:
                            logger.warning(f"ローカル履歴ファイル読み込みエラー ({file_path}): {read_error}")
                else:
                    logger.info(f"ローカル履歴ディレクトリが存在しません: {HISTORY_FALLBACK_DIR}")
            else:
                history_file = os.path.join(HISTORY_FALLBACK_DIR, f'payment_history_{session_id}.json')
                if os.path.exists(history_file):
                    with open(history_file, 'r', encoding='utf-8') as f:
                        history_list = json.load(f)
                else:
                    logger.info(f"ローカル履歴ファイルが存在しません: {history_file}")

            # タイムスタンプでソート（新しい順）
            history_list.sort(key=lambda x: x.get('timestamp', ''), reverse=True)
            logger.info(f"ローカルストレージから決済履歴を取得: {len(history_list)}件 (all_sessions={fetch_all_sessions})")
            return history_list
                
    except Exception as e:
        logger.error(f"決済履歴取得エラー: {str(e)}")
        return []


# グローバルインスタンス
firestore_adapter = FirestoreAdapter()

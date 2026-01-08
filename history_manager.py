# ====================================
# 履歴管理モジュール - Firestore対応版
# ====================================

import os
import json
import logging
from datetime import datetime
from typing import Dict, Any, List, Optional
from flask import session

logger = logging.getLogger(__name__)

# Firestoreアダプターをインポート
try:
    from firestore_adapter import firestore_adapter
    FIRESTORE_ENABLED = True
except ImportError:
    FIRESTORE_ENABLED = False
    logger.warning("Firestore adapter not available. Using local file storage.")

class HistoryManager:
    """
    決済履歴管理クラス - Firestore対応版
    セッションベースでマルチテナント対応
    """
    
    def __init__(self):
        self.local_history_file = "payment_history.json"
    
    def save_payment_result(self, result_data: Dict[str, Any]) -> bool:
        """
        決済結果を履歴に保存
        
        Args:
            result_data: 決済結果データ
            
        Returns:
            保存が成功したかどうか
        """
        try:
            if FIRESTORE_ENABLED:
                # Firestoreに保存
                return firestore_adapter.save_payment_history(result_data)
            else:
                # フォールバック: ローカルファイルに保存
                return self._save_to_local_file(result_data)
                
        except Exception as e:
            logger.error(f"Failed to save payment result: {e}")
            return False
    
    def load_payment_history(self, limit: int = 100) -> List[Dict[str, Any]]:
        """
        決済履歴を読み込み
        
        Args:
            limit: 取得する履歴の最大数
            
        Returns:
            決済履歴のリスト
        """
        try:
            if FIRESTORE_ENABLED:
                # Firestoreから読み込み
                return firestore_adapter.load_payment_history(limit)
            else:
                # フォールバック: ローカルファイルから読み込み
                return self._load_from_local_file(limit)
                
        except Exception as e:
            logger.error(f"Failed to load payment history: {e}")
            return []
    
    def delete_payment_history(self, history_ids: List[str] = None) -> bool:
        """
        決済履歴を削除
        
        Args:
            history_ids: 削除する履歴のIDリスト（Noneの場合は全削除）
            
        Returns:
            削除が成功したかどうか
        """
        try:
            if FIRESTORE_ENABLED:
                # Firestoreから削除
                return firestore_adapter.delete_payment_history(history_ids)
            else:
                # フォールバック: ローカルファイルから削除
                return self._delete_from_local_file(history_ids)
                
        except Exception as e:
            logger.error(f"Failed to delete payment history: {e}")
            return False
    
    def _save_to_local_file(self, result_data: Dict[str, Any]) -> bool:
        """ローカルファイルに保存（フォールバック）"""
        try:
            # 既存の履歴を読み込み
            history = []
            if os.path.exists(self.local_history_file):
                with open(self.local_history_file, 'r', encoding='utf-8') as f:
                    history = json.load(f)
            
            # 新しいデータを追加
            result_data['timestamp'] = datetime.now().isoformat()
            result_data['session_id'] = session.get('session_id', 'local')
            history.append(result_data)
            
            # ファイルに保存
            with open(self.local_history_file, 'w', encoding='utf-8') as f:
                json.dump(history, f, ensure_ascii=False, indent=2)
            
            logger.info("Payment result saved to local file")
            return True
            
        except Exception as e:
            logger.error(f"Failed to save to local file: {e}")
            return False
    
    def _load_from_local_file(self, limit: int) -> List[Dict[str, Any]]:
        """ローカルファイルから読み込み（フォールバック）"""
        try:
            if not os.path.exists(self.local_history_file):
                return []
            
            with open(self.local_history_file, 'r', encoding='utf-8') as f:
                history = json.load(f)
            
            # セッションでフィルタリング
            session_id = session.get('session_id', 'local')
            session_history = [h for h in history if h.get('session_id') == session_id]
            
            # 日時でソート（新しい順）
            session_history.sort(key=lambda x: x.get('timestamp', ''), reverse=True)
            
            logger.info(f"Loaded {len(session_history)} records from local file")
            return session_history[:limit]
            
        except Exception as e:
            logger.error(f"Failed to load from local file: {e}")
            return []
    
    def _delete_from_local_file(self, history_ids: List[str] = None) -> bool:
        """ローカルファイルから削除（フォールバック）"""
        try:
            if not os.path.exists(self.local_history_file):
                return True
            
            with open(self.local_history_file, 'r', encoding='utf-8') as f:
                history = json.load(f)
            
            session_id = session.get('session_id', 'local')
            
            if history_ids:
                # 特定のIDを削除（ローカルファイルでは実装困難）
                logger.warning("Specific ID deletion not supported in local file mode")
                return False
            else:
                # セッションの全履歴を削除
                history = [h for h in history if h.get('session_id') != session_id]
            
            # ファイルに保存
            with open(self.local_history_file, 'w', encoding='utf-8') as f:
                json.dump(history, f, ensure_ascii=False, indent=2)
            
            logger.info("Payment history deleted from local file")
            return True
            
        except Exception as e:
            logger.error(f"Failed to delete from local file: {e}")
            return False

# グローバルインスタンス
history_manager = HistoryManager()

# ヘルパー関数
def save_payment_result(result_data: Dict[str, Any]) -> bool:
    """決済結果を保存"""
    return history_manager.save_payment_result(result_data)

def load_payment_history(limit: int = 100) -> List[Dict[str, Any]]:
    """決済履歴を読み込み"""
    return history_manager.load_payment_history(limit)

def delete_payment_history(history_ids: List[str] = None) -> bool:
    """決済履歴を削除"""
    return history_manager.delete_payment_history(history_ids)

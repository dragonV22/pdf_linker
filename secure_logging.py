import os
import sys
import logging
import logging.handlers
import json
import traceback
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional

class SecurityLogFilter(logging.Filter):
    """機密情報をマスクするログフィルタ"""
    
    SENSITIVE_PATTERNS = [
        'password', 'secret', 'key', 'token', 'credential',
        'client_secret', 'api_key', 'stripe_secret_key'
    ]
    
    def filter(self, record):
        """ログレコードから機密情報をマスク"""
        if hasattr(record, 'msg') and isinstance(record.msg, str):
            record.msg = self.mask_sensitive_data(record.msg)
        
        if hasattr(record, 'args') and record.args:
            masked_args = []
            for arg in record.args:
                if isinstance(arg, str):
                    masked_args.append(self.mask_sensitive_data(arg))
                else:
                    masked_args.append(arg)
            record.args = tuple(masked_args)
        
        return True
    
    def mask_sensitive_data(self, text: str) -> str:
        """機密情報をマスク"""
        for pattern in self.SENSITIVE_PATTERNS:
            if pattern.lower() in text.lower():
                # パスワードやキーの値をマスク
                import re
                text = re.sub(
                    rf'({pattern}[\'\":\s=]+)[^\s\'"]+',
                    r'\1***MASKED***',
                    text,
                    flags=re.IGNORECASE
                )
        return text

class StructuredFormatter(logging.Formatter):
    """構造化ログフォーマッタ"""
    
    def format(self, record):
        """ログレコードを構造化された形式でフォーマット"""
        log_entry = {
            'timestamp': datetime.utcnow().isoformat(),
            'level': record.levelname,
            'logger': record.name,
            'message': record.getMessage(),
            'module': record.module,
            'function': record.funcName,
            'line': record.lineno,
        }
        
        # 例外情報があれば追加
        if record.exc_info:
            log_entry['exception'] = {
                'type': record.exc_info[0].__name__,
                'message': str(record.exc_info[1]),
                'traceback': traceback.format_exception(*record.exc_info)
            }
        
        # カスタム属性があれば追加
        extra_fields = {}
        for key, value in record.__dict__.items():
            if key not in ['name', 'msg', 'args', 'levelname', 'levelno', 'pathname',
                          'filename', 'module', 'lineno', 'funcName', 'created',
                          'msecs', 'relativeCreated', 'thread', 'threadName',
                          'processName', 'process', 'getMessage', 'exc_info',
                          'exc_text', 'stack_info']:
                extra_fields[key] = value
        
        if extra_fields:
            log_entry['extra'] = extra_fields
        
        return json.dumps(log_entry, ensure_ascii=False, default=str)

class SecurityLogger:
    """セキュリティ強化ログ管理クラス"""
    
    def __init__(self, app_name: str = "pdf_payment_system"):
        self.app_name = app_name
        self.log_dir = Path('logs')
        self.log_dir.mkdir(exist_ok=True)
        
        # ログ設定
        self.log_level = os.environ.get('LOG_LEVEL', 'INFO').upper()
        self.max_bytes = int(os.environ.get('LOG_MAX_BYTES', 10 * 1024 * 1024))  # 10MB
        self.backup_count = int(os.environ.get('LOG_BACKUP_COUNT', 5))
        self.enable_console_log = os.environ.get('LOG_TO_CONSOLE', 'true').lower() == 'true'
        self.enable_structured_log = os.environ.get('STRUCTURED_LOGGING', 'false').lower() == 'true'
        
        self._setup_loggers()
    
    def _setup_loggers(self):
        """ログ設定を初期化"""
        # ルートロガーの設定
        root_logger = logging.getLogger()
        root_logger.setLevel(getattr(logging, self.log_level, logging.INFO))
        
        # 既存のハンドラーをクリア
        root_logger.handlers.clear()
        
        # フォーマッターの設定
        if self.enable_structured_log:
            formatter = StructuredFormatter()
        else:
            formatter = logging.Formatter(
                '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
            )
        
        # セキュリティフィルターの設定
        security_filter = SecurityLogFilter()
        
        # ファイルハンドラーの設定
        self._setup_file_handlers(formatter, security_filter)
        
        # コンソールハンドラーの設定
        if self.enable_console_log:
            self._setup_console_handler(formatter, security_filter)
        
        # 特定ログレベル用ハンドラーの設定
        self._setup_error_handler(formatter, security_filter)
        self._setup_security_handler(formatter, security_filter)
    
    def _setup_file_handlers(self, formatter, security_filter):
        """アプリケーションログファイルハンドラーを設定"""
        app_log_file = self.log_dir / 'app.log'
        
        # 回転ファイルハンドラー
        file_handler = logging.handlers.RotatingFileHandler(
            app_log_file,
            maxBytes=self.max_bytes,
            backupCount=self.backup_count,
            encoding='utf-8'
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(formatter)
        file_handler.addFilter(security_filter)
        
        logging.getLogger().addHandler(file_handler)
    
    def _setup_console_handler(self, formatter, security_filter):
        """コンソールハンドラーを設定"""
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(getattr(logging, self.log_level, logging.INFO))
        console_handler.setFormatter(formatter)
        console_handler.addFilter(security_filter)
        
        logging.getLogger().addHandler(console_handler)
    
    def _setup_error_handler(self, formatter, security_filter):
        """エラー専用ログハンドラーを設定"""
        error_log_file = self.log_dir / 'error.log'
        
        error_handler = logging.handlers.RotatingFileHandler(
            error_log_file,
            maxBytes=self.max_bytes,
            backupCount=self.backup_count,
            encoding='utf-8'
        )
        error_handler.setLevel(logging.ERROR)
        error_handler.setFormatter(formatter)
        error_handler.addFilter(security_filter)
        
        logging.getLogger().addHandler(error_handler)
    
    def _setup_security_handler(self, formatter, security_filter):
        """セキュリティイベント専用ログハンドラーを設定"""
        security_log_file = self.log_dir / 'security.log'
        
        security_handler = logging.handlers.RotatingFileHandler(
            security_log_file,
            maxBytes=self.max_bytes,
            backupCount=self.backup_count,
            encoding='utf-8'
        )
        security_handler.setLevel(logging.INFO)
        security_handler.setFormatter(formatter)
        
        # セキュリティログ専用ロガー
        security_logger = logging.getLogger('security')
        security_logger.addHandler(security_handler)
        security_logger.setLevel(logging.INFO)
        security_logger.propagate = False
    
    def log_security_event(self, event_type: str, details: Dict[str, Any], 
                          user_id: Optional[str] = None, ip_address: Optional[str] = None):
        """セキュリティイベントをログ記録"""
        security_logger = logging.getLogger('security')
        
        security_event = {
            'event_type': event_type,
            'user_id': user_id,
            'ip_address': ip_address,
            'timestamp': datetime.utcnow().isoformat(),
            'details': details
        }
        
        security_logger.info(
            f"Security Event: {event_type}",
            extra={'security_event': security_event}
        )
    
    def log_login_attempt(self, username: str, success: bool, ip_address: str, 
                         failure_reason: Optional[str] = None):
        """ログイン試行をログ記録"""
        event_type = 'login_success' if success else 'login_failure'
        details = {
            'username': username,
            'success': success,
            'failure_reason': failure_reason
        }
        
        self.log_security_event(event_type, details, username, ip_address)
    
    def log_permission_denied(self, username: str, resource: str, ip_address: str):
        """権限拒否をログ記録"""
        details = {
            'username': username,
            'resource': resource,
            'action': 'access_denied'
        }
        
        self.log_security_event('permission_denied', details, username, ip_address)
    
    def log_suspicious_activity(self, activity_type: str, details: Dict[str, Any], 
                              user_id: Optional[str] = None, ip_address: Optional[str] = None):
        """疑わしいアクティビティをログ記録"""
        self.log_security_event('suspicious_activity', {
            'activity_type': activity_type,
            **details
        }, user_id, ip_address)

def setup_application_logging(app_name: str = "pdf_payment_system") -> SecurityLogger:
    """アプリケーション用ログ設定を初期化"""
    security_logger = SecurityLogger(app_name)
    
    # Flask固有のログ設定
    flask_logger = logging.getLogger('werkzeug')
    flask_logger.setLevel(logging.WARNING)  # Flaskの冗長なログを制限
    
    # SQLAlchemyログの設定
    sa_logger = logging.getLogger('sqlalchemy.engine')
    if os.environ.get('DEBUG_SQL', 'false').lower() == 'true':
        sa_logger.setLevel(logging.INFO)
    else:
        sa_logger.setLevel(logging.WARNING)
    
    logger = logging.getLogger(__name__)
    logger.info(f"Logging initialized for {app_name}")
    
    return security_logger

def get_security_logger() -> logging.Logger:
    """セキュリティロガーを取得"""
    return logging.getLogger('security')

# アプリケーション起動時の使用例
if __name__ == "__main__":
    # ログ設定の初期化
    security_logger = setup_application_logging()
    
    # テストログ
    logger = logging.getLogger(__name__)
    logger.info("Application started")
    
    # セキュリティイベントのテスト
    security_logger.log_login_attempt("test_user", True, "192.168.1.1")
    security_logger.log_permission_denied("test_user", "/admin", "192.168.1.1")
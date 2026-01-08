import os
import sys
import tempfile
import logging
import secrets
from datetime import timedelta
from dotenv import load_dotenv
from pathlib import Path

logger = logging.getLogger(__name__)

class SecurityConfig:
    """セキュリティ強化設定クラス"""
    
    # セキュアなデフォルト値
    DEFAULT_SESSION_TIMEOUT = 3600  # 1時間
    DEFAULT_CSRF_TIMEOUT = 3600     # 1時間
    MIN_SECRET_KEY_LENGTH = 32
    REQUIRED_ENV_VARS = ['SECRET_KEY']
    
    @staticmethod
    def generate_secure_key(length=32):
        """セキュアなランダムキーを生成"""
        return secrets.token_urlsafe(length)
    
    @staticmethod
    def mask_sensitive_value(value, mask_length=4):
        """機密情報をマスク"""
        if not value or len(value) <= mask_length:
            return "***"
        return value[:mask_length] + "*" * (len(value) - mask_length)

class Config:
    """アプリケーション設定管理クラス"""
    
    def __init__(self, env_file=None):
        self.env_file = env_file or '.env'
        self.config = {}
        self._load_environment()
        self._validate_configuration()
        self._setup_logging()
    
    def _load_environment(self):
        """環境変数を読み込み"""
        env_path = Path(__file__).parent / self.env_file
        
        if env_path.exists():
            load_dotenv(env_path)
            logger.info(f"Config: Environment loaded from {env_path}")
        else:
            logger.warning(f"Config: Environment file not found: {env_path}")
    
    def _get_env_bool(self, key, default=False):
        """環境変数をブール値として取得"""
        value = os.environ.get(key, str(default)).lower()
        return value in ('true', '1', 'yes', 'on')
    
    def _get_env_int(self, key, default=0):
        """環境変数を整数として取得"""
        try:
            return int(os.environ.get(key, default))
        except (ValueError, TypeError):
            return default
    
    def _get_env_list(self, key, default=None, separator=','):
        """環境変数をリストとして取得"""
        value = os.environ.get(key)
        if not value:
            return default or []
        return [item.strip() for item in value.split(separator)]
    
    def _validate_configuration(self):
        """設定を検証"""
        errors = []
        warnings = []
        
        # 必須環境変数のチェック
        for var in SecurityConfig.REQUIRED_ENV_VARS:
            if not os.environ.get(var):
                errors.append(f"Required environment variable {var} is not set")
        
        # SECRET_KEYの強度チェック
        secret_key = os.environ.get('SECRET_KEY', '')
        if len(secret_key) < SecurityConfig.MIN_SECRET_KEY_LENGTH:
            warnings.append(f"SECRET_KEY should be at least {SecurityConfig.MIN_SECRET_KEY_LENGTH} characters")
        
        # 本番環境での設定チェック
        if self.is_production():
            if self._get_env_bool('DEBUG', False):
                warnings.append("DEBUG should be False in production")
            
            if not self._get_env_bool('SESSION_COOKIE_SECURE', True):
                warnings.append("SESSION_COOKIE_SECURE should be True in production")
        
        if errors:
            logger.error("Configuration errors: " + "; ".join(errors))
            sys.exit(1)
        
        if warnings:
            for warning in warnings:
                logger.warning(f"Configuration warning: {warning}")
    
    def _setup_logging(self):
        """ログ設定を初期化"""
        log_level = os.environ.get('LOG_LEVEL', 'INFO').upper()
        
        # ログディレクトリの作成
        log_dir = Path('logs')
        log_dir.mkdir(exist_ok=True)
        
        # ログ設定
        logging.basicConfig(
            level=getattr(logging, log_level, logging.INFO),
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler(log_dir / 'app.log'),
                logging.StreamHandler(sys.stdout)
            ]
        )
    
    def get_app_config(self):
        """Flask アプリケーション設定を取得"""
        return {
            # 基本設定
            'SECRET_KEY': self._get_secret_key(),
            'DEBUG': self._get_env_bool('DEBUG', False),
            'TESTING': self._get_env_bool('TESTING', False),
            
            # セッション設定
            **self._get_session_config(),
            
            # CSRF設定
            **self._get_csrf_config(),
            
            # ファイルアップロード設定
            **self._get_upload_config(),
            
            # セキュリティ設定
            **self._get_security_config(),
        }
    
    def get_payment_config(self):
        """決済設定を取得"""
        return {
            # PayPal設定
            'paypal_mode': os.environ.get('PAYPAL_MODE', 'sandbox'),
            'paypal_client_id': os.environ.get('PAYPAL_CLIENT_ID', ''),
            'paypal_client_secret': os.environ.get('PAYPAL_CLIENT_SECRET', ''),
            
            # Stripe設定
            'stripe_mode': os.environ.get('STRIPE_MODE', 'test'),
            'stripe_publishable_key': os.environ.get('STRIPE_PUBLISHABLE_KEY', ''),
            'stripe_secret_key': os.environ.get('STRIPE_SECRET_KEY', ''),
            'stripe_webhook_secret': os.environ.get('STRIPE_WEBHOOK_SECRET', ''),
            
            # 決済プロバイダー
            'default_payment_provider': os.environ.get('DEFAULT_PAYMENT_PROVIDER', 'paypal'),
        }
    
    def get_database_config(self):
        """データベース設定を取得"""
        return {
            'database_url': os.environ.get('DATABASE_URL', 'sqlite:///data/pdf_paypal.db'),
            'pool_size': self._get_env_int('DB_POOL_SIZE', 10),
            'pool_timeout': self._get_env_int('DB_POOL_TIMEOUT', 30),
            'pool_recycle': self._get_env_int('DB_POOL_RECYCLE', 3600),
        }
    
    def _get_secret_key(self):
        """SECRET_KEYを取得または生成"""
        secret_key = os.environ.get('SECRET_KEY')
        if not secret_key:
            logger.warning("SECRET_KEY not set, generating temporary key")
            secret_key = SecurityConfig.generate_secure_key()
        return secret_key
    
    def _get_session_config(self):
        """セッション設定を取得"""
        session_dir = self._get_session_directory()
        
        return {
            'SESSION_TYPE': os.environ.get('SESSION_TYPE', 'filesystem'),
            'SESSION_PERMANENT': self._get_env_bool('SESSION_PERMANENT', True),
            'SESSION_USE_SIGNER': self._get_env_bool('SESSION_USE_SIGNER', True),
            'SESSION_FILE_THRESHOLD': self._get_env_int('SESSION_FILE_THRESHOLD', 500),
            'SESSION_FILE_DIR': session_dir,
            'SESSION_COOKIE_NAME': os.environ.get('SESSION_COOKIE_NAME', 'session'),
            'SESSION_COOKIE_DOMAIN': os.environ.get('SESSION_COOKIE_DOMAIN'),
            'SESSION_COOKIE_PATH': os.environ.get('SESSION_COOKIE_PATH', '/'),
            'SESSION_COOKIE_HTTPONLY': self._get_env_bool('SESSION_COOKIE_HTTPONLY', True),
            'SESSION_COOKIE_SECURE': self._get_env_bool('SESSION_COOKIE_SECURE', self.is_production()),
            'SESSION_COOKIE_SAMESITE': os.environ.get('SESSION_COOKIE_SAMESITE', 'Lax'),
            'PERMANENT_SESSION_LIFETIME': timedelta(
                seconds=self._get_env_int('PERMANENT_SESSION_LIFETIME', SecurityConfig.DEFAULT_SESSION_TIMEOUT)
            ),
        }
    
    def _get_csrf_config(self):
        """CSRF設定を取得"""
        return {
            'WTF_CSRF_ENABLED': self._get_env_bool('WTF_CSRF_ENABLED', True),
            'WTF_CSRF_TIME_LIMIT': self._get_env_int('WTF_CSRF_TIME_LIMIT', SecurityConfig.DEFAULT_CSRF_TIMEOUT),
            'WTF_CSRF_SECRET_KEY': os.environ.get('WTF_CSRF_SECRET_KEY') or self._get_secret_key(),
        }
    
    def _get_upload_config(self):
        """ファイルアップロード設定を取得"""
        upload_folder = self._get_upload_directory()
        
        return {
            'UPLOAD_FOLDER': upload_folder,
            'MAX_CONTENT_LENGTH': self._get_env_int('MAX_CONTENT_LENGTH', 16 * 1024 * 1024),  # 16MB
            'UPLOAD_EXTENSIONS': self._get_env_list('ALLOWED_EXTENSIONS', ['.pdf']),
        }
    
    def _get_security_config(self):
        """セキュリティ設定を取得"""
        return {
            'SEND_FILE_MAX_AGE_DEFAULT': timedelta(seconds=self._get_env_int('SEND_FILE_MAX_AGE', 43200)),  # 12時間
            'JSONIFY_PRETTYPRINT_REGULAR': self._get_env_bool('JSON_PRETTIFY', False),
        }
    
    def _get_session_directory(self):
        """セッション用ディレクトリを取得"""
        session_dir = os.environ.get('SESSION_FILE_DIR')
        
        if not session_dir:
            if self._is_cloud_environment():
                session_dir = '/tmp/flask_sessions'
            else:
                session_dir = os.path.join(tempfile.gettempdir(), 'flask_sessions')
        
        os.makedirs(session_dir, exist_ok=True)
        return session_dir
    
    def _get_upload_directory(self):
        """アップロード用ディレクトリを取得"""
        upload_folder = os.environ.get('UPLOAD_FOLDER')
        
        if not upload_folder:
            if self._get_env_bool('USE_TEMP_DIR') or self._is_cloud_environment():
                upload_folder = os.path.join(tempfile.gettempdir(), 'uploads')
            else:
                upload_folder = os.path.join(os.path.dirname(__file__), 'uploads')
        
        os.makedirs(upload_folder, exist_ok=True)
        return upload_folder
    
    def _is_cloud_environment(self):
        """クラウド環境かどうかを判定"""
        return any([
            os.environ.get('GOOGLE_CLOUD_PROJECT'),
            os.environ.get('GAE_APPLICATION'),
            os.environ.get('CLOUD_RUN_JOB'),
            os.environ.get('HEROKU_APP_NAME'),
            os.path.exists('/tmp')
        ])
    
    def is_production(self):
        """本番環境かどうかを判定"""
        app_env = os.environ.get('APP_ENV', 'development').lower()
        return app_env in ('production', 'prod')
    
    def is_development(self):
        """開発環境かどうかを判定"""
        app_env = os.environ.get('APP_ENV', 'development').lower()
        return app_env in ('development', 'dev')
    
    def log_configuration_summary(self):
        """設定のサマリーをログ出力"""
        logger.info("=== Configuration Summary ===")
        logger.info(f"Environment: {os.environ.get('APP_ENV', 'development')}")
        logger.info(f"Debug mode: {self._get_env_bool('DEBUG', False)}")
        logger.info(f"Session timeout: {self._get_env_int('PERMANENT_SESSION_LIFETIME', SecurityConfig.DEFAULT_SESSION_TIMEOUT)}s")
        
        # 決済設定
        payment_config = self.get_payment_config()
        logger.info(f"PayPal mode: {payment_config['paypal_mode']}")
        logger.info(f"PayPal client ID: {'configured' if payment_config['paypal_client_id'] else 'not configured'}")
        logger.info(f"Stripe mode: {payment_config['stripe_mode']}")
        logger.info(f"Stripe keys: {'configured' if payment_config['stripe_publishable_key'] else 'not configured'}")
        
        # セキュリティ設定
        logger.info(f"CSRF protection: {self._get_env_bool('WTF_CSRF_ENABLED', True)}")
        logger.info(f"Secure cookies: {self._get_env_bool('SESSION_COOKIE_SECURE', self.is_production())}")
        logger.info("==============================")

def get_config(env_file=None):
    """設定インスタンスを取得"""
    config = Config(env_file)
    config.log_configuration_summary()
    return config
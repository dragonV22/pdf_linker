import os
import secrets
import hashlib
from datetime import datetime, timedelta
from flask import session, request, current_app
from flask_session import Session
import logging

logger = logging.getLogger(__name__)

class SessionSecurityManager:
    """セッションセキュリティ管理クラス"""
    
    def __init__(self, app=None):
        self.app = app
        if app is not None:
            self.init_app(app)
    
    def init_app(self, app):
        """Flaskアプリケーションにセッションセキュリティを初期化"""
        self.app = app
        
        # セッション設定を適用
        self._configure_session_security(app)
        
        # セッション関連のフックを設定
        self._setup_session_hooks(app)
        
        # セッション管理の初期化
        Session(app)
        
        logger.info("Session security manager initialized")
    
    def _configure_session_security(self, app):
        """セッションセキュリティ設定を適用"""
        
        # セッションタイムアウト設定
        timeout_minutes = int(os.environ.get('SESSION_TIMEOUT_MINUTES', 30))
        app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(minutes=timeout_minutes)
        
        # クッキーセキュリティ設定
        app.config.update({
            'SESSION_COOKIE_SECURE': self._is_https_environment(),
            'SESSION_COOKIE_HTTPONLY': True,
            'SESSION_COOKIE_SAMESITE': 'Lax',
            'SESSION_COOKIE_NAME': 'secure_session',
        })
        
        # セッション再生成間隔
        self.regeneration_interval = timedelta(
            minutes=int(os.environ.get('SESSION_REGENERATION_MINUTES', 15))
        )
        
        # セッション無効化設定
        self.max_idle_time = timedelta(
            minutes=int(os.environ.get('MAX_IDLE_MINUTES', 60))
        )
        
        logger.info(f"Session security configured: timeout={timeout_minutes}min, "
                   f"secure_cookies={app.config['SESSION_COOKIE_SECURE']}")
    
    def _setup_session_hooks(self, app):
        """セッション関連のフックを設定"""
        
        @app.before_request
        def before_request():
            """リクエスト前の処理"""
            self._validate_session_security()
            self._check_session_timeout()
            self._update_activity_time()
        
        @app.after_request
        def after_request(response):
            """レスポンス後の処理"""
            self._add_security_headers(response)
            return response
    
    def _validate_session_security(self):
        """セッションのセキュリティを検証"""
        if 'user_id' not in session:
            return
        
        # セッション固定攻撃対策: 定期的なセッションID再生成
        if self._should_regenerate_session():
            self._regenerate_session_id()
        
        # IPアドレス検証
        if not self._validate_ip_address():
            logger.warning(f"Session IP mismatch detected for user {session.get('user_id')}")
            self._invalidate_session("IP address mismatch")
            return
        
        # User-Agent検証
        if not self._validate_user_agent():
            logger.warning(f"Session User-Agent mismatch for user {session.get('user_id')}")
            self._invalidate_session("User-Agent mismatch")
            return
        
        # セッション整合性チェック
        if not self._validate_session_integrity():
            logger.warning(f"Session integrity check failed for user {session.get('user_id')}")
            self._invalidate_session("Session integrity violation")
            return
    
    def _check_session_timeout(self):
        """セッションタイムアウトをチェック"""
        if 'user_id' not in session:
            return
        
        last_activity = session.get('last_activity')
        if not last_activity:
            session['last_activity'] = datetime.utcnow()
            return
        
        # 文字列から datetime に変換
        if isinstance(last_activity, str):
            try:
                last_activity = datetime.fromisoformat(last_activity)
            except:
                last_activity = datetime.utcnow()
        
        # アイドルタイムアウトチェック
        if datetime.utcnow() - last_activity > self.max_idle_time:
            logger.info(f"Session timeout for user {session.get('user_id')}")
            self._invalidate_session("Session timeout")
    
    def _update_activity_time(self):
        """最後のアクティビティ時間を更新"""
        if 'user_id' in session:
            session['last_activity'] = datetime.utcnow()
    
    def _should_regenerate_session(self):
        """セッションIDを再生成すべきかチェック"""
        last_regeneration = session.get('last_regeneration')
        if not last_regeneration:
            return True
        
        if isinstance(last_regeneration, str):
            try:
                last_regeneration = datetime.fromisoformat(last_regeneration)
            except:
                return True
        
        return datetime.utcnow() - last_regeneration > self.regeneration_interval
    
    def _regenerate_session_id(self):
        """セッションIDを再生成"""
        try:
            # セッションデータを保存
            session_data = dict(session)
            
            # セッションをクリア（セッションIDが変更される）
            session.clear()
            
            # データを復元
            session.update(session_data)
            session['last_regeneration'] = datetime.utcnow()
            session['session_token'] = self._generate_session_token()
            
            logger.debug(f"Session ID regenerated for user {session.get('user_id')}")
        except Exception as e:
            logger.error(f"Failed to regenerate session ID: {str(e)}")
    
    def _validate_ip_address(self):
        """IPアドレスの整合性を検証"""
        current_ip = self._get_client_ip()
        session_ip = session.get('session_ip')
        
        if not session_ip:
            session['session_ip'] = current_ip
            return True
        
        # 厳密なIPチェック（プロキシ環境を考慮する場合は緩和）
        strict_ip_check = os.environ.get('STRICT_IP_CHECK', 'false').lower() == 'true'
        
        if strict_ip_check:
            return current_ip == session_ip
        else:
            # サブネットでの比較（企業プロキシ対応）
            return self._same_subnet(current_ip, session_ip)
    
    def _validate_user_agent(self):
        """User-Agentの整合性を検証"""
        current_ua = request.headers.get('User-Agent', '')
        session_ua = session.get('session_user_agent')
        
        if not session_ua:
            session['session_user_agent'] = current_ua
            return True
        
        # User-Agentの主要部分が同じかチェック
        return self._normalize_user_agent(current_ua) == self._normalize_user_agent(session_ua)
    
    def _validate_session_integrity(self):
        """セッションの整合性を検証"""
        session_token = session.get('session_token')
        if not session_token:
            session['session_token'] = self._generate_session_token()
            return True
        
        # セッショントークンの検証
        expected_token = self._generate_session_token(
            session.get('user_id'),
            session.get('session_ip'),
            session.get('session_created')
        )
        
        return session_token == expected_token
    
    def _invalidate_session(self, reason):
        """セッションを無効化"""
        user_id = session.get('user_id')
        
        # セキュリティログを記録
        logger.warning(f"Session invalidated for user {user_id}: {reason}")
        
        # セッション情報をクリア
        session.clear()
        
        # セッション無効化をマーク
        session['invalidated'] = True
        session['invalidation_reason'] = reason
    
    def _generate_session_token(self, user_id=None, ip_address=None, created_time=None):
        """セッション整合性検証用トークンを生成"""
        user_id = user_id or session.get('user_id', '')
        ip_address = ip_address or session.get('session_ip', '')
        created_time = created_time or session.get('session_created', datetime.utcnow())
        
        if isinstance(created_time, str):
            created_time = datetime.fromisoformat(created_time)
        
        # セッション固有の情報からハッシュを生成
        data = f"{user_id}:{ip_address}:{created_time.isoformat()}:{current_app.secret_key}"
        return hashlib.sha256(data.encode()).hexdigest()
    
    def _get_client_ip(self):
        """クライアントIPアドレスを取得"""
        # プロキシ経由の場合の対応
        if request.headers.get('X-Forwarded-For'):
            return request.headers.get('X-Forwarded-For').split(',')[0].strip()
        elif request.headers.get('X-Real-IP'):
            return request.headers.get('X-Real-IP')
        else:
            return request.environ.get('REMOTE_ADDR', 'unknown')
    
    def _same_subnet(self, ip1, ip2, subnet_mask=24):
        """同一サブネットかチェック"""
        try:
            import ipaddress
            network1 = ipaddress.ip_network(f"{ip1}/{subnet_mask}", strict=False)
            network2 = ipaddress.ip_network(f"{ip2}/{subnet_mask}", strict=False)
            return network1 == network2
        except:
            return ip1 == ip2
    
    def _normalize_user_agent(self, user_agent):
        """User-Agentを正規化"""
        if not user_agent:
            return ""
        
        # ブラウザの主要部分のみを抽出（バージョン番号を除く）
        import re
        normalized = re.sub(r'\d+\.\d+[\.\d]*', '', user_agent)
        return normalized.strip()
    
    def _is_https_environment(self):
        """HTTPS環境かどうかを判定"""
        # 環境変数での明示的設定
        if os.environ.get('FORCE_HTTPS', '').lower() == 'true':
            return True
        
        # 本番環境では通常HTTPS
        if os.environ.get('APP_ENV', '').lower() == 'production':
            return True
        
        # プロキシヘッダーでの判定
        return request.headers.get('X-Forwarded-Proto') == 'https'
    
    def _add_security_headers(self, response):
        """セキュリティヘッダーを追加"""
        security_headers = {
            'X-Content-Type-Options': 'nosniff',
            'X-Frame-Options': 'DENY',
            'X-XSS-Protection': '1; mode=block',
            'Referrer-Policy': 'strict-origin-when-cross-origin',
            'Content-Security-Policy': "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'",
        }
        
        # HTTPS環境でのみSTSヘッダーを追加
        if self._is_https_environment():
            security_headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
        
        for header, value in security_headers.items():
            response.headers[header] = value
        
        return response
    
    def create_secure_session(self, user_id):
        """セキュアなセッションを作成"""
        # セッションを初期化
        session.clear()
        
        # ユーザー情報を設定
        session['user_id'] = user_id
        session['session_created'] = datetime.utcnow()
        session['session_ip'] = self._get_client_ip()
        session['session_user_agent'] = request.headers.get('User-Agent', '')
        session['last_activity'] = datetime.utcnow()
        session['last_regeneration'] = datetime.utcnow()
        session['session_token'] = self._generate_session_token()
        
        # セッションを永続化
        session.permanent = True
        
        logger.info(f"Secure session created for user {user_id}")
    
    def is_session_valid(self):
        """セッションが有効かチェック"""
        return 'user_id' in session and not session.get('invalidated', False)

# グローバルインスタンス
session_security = SessionSecurityManager()

def init_session_security(app):
    """セッションセキュリティを初期化"""
    session_security.init_app(app)
    return session_security
/**
 * エラーハンドリングとユーザーフレンドリーな表示機能
 */

class ErrorHandler {
    constructor() {
        this.initializeErrorDisplay();
        this.setupFormValidation();
        this.setupLoadingStates();
    }

    /**
     * エラー表示の初期化
     */
    initializeErrorDisplay() {
        // エラー詳細の切り替え機能
        document.addEventListener('click', (e) => {
            if (e.target.classList.contains('error-toggle')) {
                e.preventDefault();
                const details = e.target.nextElementSibling;
                if (details && details.classList.contains('error-details')) {
                    details.classList.toggle('show');
                    e.target.textContent = details.classList.contains('show') 
                        ? '詳細を非表示' 
                        : '詳細を表示';
                }
            }
        });

        // アラートの自動非表示
        this.setupAutoHideAlerts();
        
        // エラーアイコンの追加
        this.addErrorIcons();
    }

    /**
     * アラートに適切なアイコンを追加
     */
    addErrorIcons() {
        const alerts = document.querySelectorAll('.alert:not(.alert-with-icon)');
        alerts.forEach(alert => {
            const icon = this.createAlertIcon(alert);
            if (icon) {
                alert.classList.add('alert-with-icon');
                const content = alert.innerHTML;
                alert.innerHTML = `
                    <div class="alert-icon">${icon}</div>
                    <div class="alert-content">${content}</div>
                `;
            }
        });
    }

    /**
     * アラートタイプに応じたアイコンを作成
     */
    createAlertIcon(alert) {
        let iconSvg = '';
        
        if (alert.classList.contains('alert-danger')) {
            iconSvg = `
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <circle cx="12" cy="12" r="10"></circle>
                    <line x1="15" y1="9" x2="9" y2="15"></line>
                    <line x1="9" y1="9" x2="15" y2="15"></line>
                </svg>
            `;
        } else if (alert.classList.contains('alert-warning')) {
            iconSvg = `
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"></path>
                    <line x1="12" y1="9" x2="12" y2="13"></line>
                    <line x1="12" y1="17" x2="12.01" y2="17"></line>
                </svg>
            `;
        } else if (alert.classList.contains('alert-success')) {
            iconSvg = `
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"></path>
                    <polyline points="22,4 12,14.01 9,11.01"></polyline>
                </svg>
            `;
        } else if (alert.classList.contains('alert-info')) {
            iconSvg = `
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <circle cx="12" cy="12" r="10"></circle>
                    <line x1="12" y1="16" x2="12" y2="12"></line>
                    <line x1="12" y1="8" x2="12.01" y2="8"></line>
                </svg>
            `;
        }
        
        return iconSvg;
    }

    /**
     * アラートの自動非表示設定
     */
    setupAutoHideAlerts() {
        const successAlerts = document.querySelectorAll('.alert-success');
        const infoAlerts = document.querySelectorAll('.alert-info');
        
        // 成功メッセージは5秒後に自動非表示
        successAlerts.forEach(alert => {
            setTimeout(() => {
                this.fadeOutAlert(alert);
            }, 5000);
        });
        
        // 情報メッセージは7秒後に自動非表示
        infoAlerts.forEach(alert => {
            setTimeout(() => {
                this.fadeOutAlert(alert);
            }, 7000);
        });
    }

    /**
     * アラートをフェードアウトして削除
     */
    fadeOutAlert(alert) {
        alert.style.transition = 'opacity 0.5s ease-out';
        alert.style.opacity = '0';
        setTimeout(() => {
            if (alert.parentNode) {
                alert.parentNode.removeChild(alert);
            }
        }, 500);
    }

    /**
     * フォームバリデーションの設定
     */
    setupFormValidation() {
        const forms = document.querySelectorAll('form');
        forms.forEach(form => {
            // リアルタイムバリデーション
            const inputs = form.querySelectorAll('input[required], select[required], textarea[required]');
            inputs.forEach(input => {
                input.addEventListener('blur', () => this.validateField(input));
                input.addEventListener('input', () => this.clearFieldError(input));
            });

            // フォーム送信時のバリデーション
            form.addEventListener('submit', (e) => {
                if (!this.validateForm(form)) {
                    e.preventDefault();
                    this.showFormErrors(form);
                }
            });
        });
    }

    /**
     * 個別フィールドのバリデーション
     */
    validateField(field) {
        const value = field.value.trim();
        let isValid = true;
        let errorMessage = '';

        // 必須チェック
        if (field.hasAttribute('required') && !value) {
            isValid = false;
            errorMessage = 'この項目は必須です';
        }

        // メールアドレスの形式チェック
        if (field.type === 'email' && value) {
            const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
            if (!emailRegex.test(value)) {
                isValid = false;
                errorMessage = '正しいメールアドレスを入力してください';
            }
        }

        // パスワードの強度チェック
        if (field.type === 'password' && value) {
            if (value.length < 8) {
                isValid = false;
                errorMessage = 'パスワードは8文字以上で入力してください';
            }
        }

        // パスワード確認チェック
        if (field.name === 'confirm_password' && value) {
            const passwordField = document.querySelector('input[name="password"]');
            if (passwordField && value !== passwordField.value) {
                isValid = false;
                errorMessage = 'パスワードが一致しません';
            }
        }

        this.displayFieldError(field, isValid, errorMessage);
        return isValid;
    }

    /**
     * フィールドエラーの表示
     */
    displayFieldError(field, isValid, errorMessage) {
        // 既存のエラー表示をクリア
        this.clearFieldError(field);

        if (!isValid) {
            field.classList.add('is-invalid');
            
            // エラーメッセージを表示
            const errorElement = document.createElement('div');
            errorElement.className = 'invalid-feedback';
            errorElement.textContent = errorMessage;
            field.parentNode.appendChild(errorElement);
        }
    }

    /**
     * フィールドエラーのクリア
     */
    clearFieldError(field) {
        field.classList.remove('is-invalid');
        const existingError = field.parentNode.querySelector('.invalid-feedback');
        if (existingError) {
            existingError.remove();
        }
    }

    /**
     * フォーム全体のバリデーション
     */
    validateForm(form) {
        const requiredFields = form.querySelectorAll('input[required], select[required], textarea[required]');
        let isFormValid = true;

        requiredFields.forEach(field => {
            if (!this.validateField(field)) {
                isFormValid = false;
            }
        });

        return isFormValid;
    }

    /**
     * フォームエラーの表示
     */
    showFormErrors(form) {
        const firstInvalidField = form.querySelector('.is-invalid');
        if (firstInvalidField) {
            firstInvalidField.focus();
            firstInvalidField.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }

        // フォーム全体のエラーメッセージを表示
        this.showAlert('danger', '入力内容にエラーがあります。各項目をご確認ください。');
    }

    /**
     * ローディング状態の管理
     */
    setupLoadingStates() {
        // Google認証ボタンのローディング
        const googleLoginBtn = document.querySelector('a[href*="google_login"]');
        if (googleLoginBtn) {
            googleLoginBtn.addEventListener('click', () => {
                this.showLoading('Googleに接続中...');
            });
        }

        // フォーム送信時のローディング
        const forms = document.querySelectorAll('form');
        forms.forEach(form => {
            form.addEventListener('submit', (e) => {
                if (this.validateForm(form)) {
                    const submitBtn = form.querySelector('button[type="submit"], input[type="submit"]');
                    if (submitBtn) {
                        this.showButtonLoading(submitBtn);
                    }
                }
            });
        });
    }

    /**
     * ローディングオーバーレイの表示
     */
    showLoading(message = '処理中...') {
        const existingOverlay = document.querySelector('.loading-overlay');
        if (existingOverlay) {
            existingOverlay.remove();
        }

        const overlay = document.createElement('div');
        overlay.className = 'loading-overlay show';
        overlay.innerHTML = `
            <div class="loading-spinner">
                <div class="spinner-border" role="status">
                    <span class="visually-hidden">Loading...</span>
                </div>
                <div class="mt-2">${message}</div>
            </div>
        `;
        document.body.appendChild(overlay);

        // 10秒後に自動的に非表示
        setTimeout(() => {
            this.hideLoading();
        }, 10000);
    }

    /**
     * ローディングオーバーレイの非表示
     */
    hideLoading() {
        const overlay = document.querySelector('.loading-overlay');
        if (overlay) {
            overlay.remove();
        }
    }

    /**
     * ボタンのローディング状態
     */
    showButtonLoading(button) {
        const originalText = button.textContent;
        button.disabled = true;
        button.innerHTML = `
            <span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>
            処理中...
        `;

        // 元のテキストを復元する関数を追加
        button.originalText = originalText;
    }

    /**
     * ボタンのローディング状態を解除
     */
    hideButtonLoading(button) {
        if (button.originalText) {
            button.textContent = button.originalText;
            button.disabled = false;
        }
    }

    /**
     * アラートの動的表示
     */
    showAlert(type, message, details = null) {
        const alertContainer = document.querySelector('.alert-container') || document.body;
        
        const alert = document.createElement('div');
        alert.className = `alert alert-${type} alert-dismissible fade show`;
        
        let alertContent = `
            <div class="alert-icon">${this.createAlertIcon({ classList: { contains: (cls) => cls === `alert-${type}` } })}</div>
            <div class="alert-content">
                ${message}
                ${details ? `<button type="button" class="error-toggle">詳細を表示</button><div class="error-details">${details}</div>` : ''}
            </div>
            <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
        `;
        
        alert.innerHTML = alertContent;
        alert.classList.add('alert-with-icon');
        
        // コンテナの先頭に挿入
        if (alertContainer.firstChild) {
            alertContainer.insertBefore(alert, alertContainer.firstChild);
        } else {
            alertContainer.appendChild(alert);
        }

        // 自動非表示の設定
        if (type === 'success' || type === 'info') {
            setTimeout(() => {
                this.fadeOutAlert(alert);
            }, type === 'success' ? 5000 : 7000);
        }
    }

    /**
     * トースト通知の表示
     */
    showToast(type, title, message) {
        // トーストコンテナを作成（存在しない場合）
        let toastContainer = document.querySelector('.toast-container');
        if (!toastContainer) {
            toastContainer = document.createElement('div');
            toastContainer.className = 'toast-container';
            document.body.appendChild(toastContainer);
        }

        const toastId = 'toast-' + Date.now();
        const toast = document.createElement('div');
        toast.className = 'toast';
        toast.id = toastId;
        toast.innerHTML = `
            <div class="toast-header">
                <strong class="me-auto">${title}</strong>
                <button type="button" class="btn-close" data-bs-dismiss="toast"></button>
            </div>
            <div class="toast-body">
                ${message}
            </div>
        `;

        toastContainer.appendChild(toast);

        // Bootstrap のtoastを初期化
        const bsToast = new bootstrap.Toast(toast, {
            autohide: true,
            delay: 5000
        });
        bsToast.show();

        // トースト削除のクリーンアップ
        toast.addEventListener('hidden.bs.toast', () => {
            toast.remove();
        });
    }
}

// DOM読み込み完了後に初期化
document.addEventListener('DOMContentLoaded', () => {
    window.errorHandler = new ErrorHandler();
});

// ページ離脱前にローディングを非表示
window.addEventListener('beforeunload', () => {
    if (window.errorHandler) {
        window.errorHandler.hideLoading();
    }
});
# -*- coding: utf-8 -*-
"""
Receipt system - Route definitions
PDF processing history display and management functionality
"""

import os
import sqlite3
from datetime import datetime
from flask import Blueprint, render_template, request, jsonify, session, current_app
from functools import wraps
import logging

# Log configuration
logger = logging.getLogger(__name__)

# Create Blueprint
receipt_bp = Blueprint('receipts', __name__)

def login_required(f):
    """Login required decorator"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        from flask import current_app
        
        # Skip authentication in development environment
        if current_app.config.get('APP_ENV') == 'development':
            # Set dummy session for development environment
            if 'user_id' not in session:
                session['user_id'] = 'dev_user'
                session['username'] = 'developer'
                session['is_admin'] = True
            return f(*args, **kwargs)
        
        if 'user_id' not in session:
            # Return JSON response for API requests
            if request.path.startswith('/api/'):
                return jsonify({'error': 'Login required'}), 401
            # Redirect to local login for HTML pages
            else:
                from flask import redirect, url_for
                return redirect('/local_login')
        return f(*args, **kwargs)
    return decorated_function

def init_receipt_database():
    """Initialize receipt database"""
    try:
        conn = sqlite3.connect('receipts.db')
        cursor = conn.cursor()
        
        # Processing history table
        cursor.execute('''CREATE TABLE IF NOT EXISTS processing_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            filename TEXT NOT NULL,
            customer_name TEXT,
            amount TEXT,
            payment_provider TEXT DEFAULT 'paypal',
            payment_link TEXT,
            status TEXT DEFAULT 'processed',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            file_size INTEGER,
            file_path TEXT
        )''')
        
        # Payment history table
        cursor.execute('''CREATE TABLE IF NOT EXISTS payment_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            processing_id INTEGER,
            order_id TEXT,
            payment_status TEXT DEFAULT 'pending',
            payment_amount TEXT,
            payment_date TIMESTAMP,
            webhook_data TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (processing_id) REFERENCES processing_history (id)
        )''')
        
        conn.commit()
        conn.close()
        logger.info("Initialized receipt database")
        return True
    except Exception as e:
        logger.error(f"Database initialization error: {e}")
        return False

def save_processing_record(user_id, filename, customer_name=None, amount=None, 
                         payment_provider='paypal', payment_link=None, 
                         file_size=None, file_path=None):
    """Save processing record to database"""
    try:
        conn = sqlite3.connect('receipts.db')
        cursor = conn.cursor()
        
        cursor.execute('''INSERT INTO processing_history 
                         (user_id, filename, customer_name, amount, payment_provider, 
                          payment_link, file_size, file_path)
                         VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
                      (user_id, filename, customer_name, amount, payment_provider,
                       payment_link, file_size, file_path))
        
        record_id = cursor.lastrowid
        conn.commit()
        conn.close()
        
        logger.info(f"Saved processing record: ID={record_id}, file={filename}")
        return record_id
    except Exception as e:
        logger.error(f"Processing record save error: {e}")
        return None

def get_user_processing_history(user_id, limit=50):
    """Get user's processing history"""
    try:
        conn = sqlite3.connect('receipts.db')
        cursor = conn.cursor()
        
        cursor.execute('''SELECT id, filename, customer_name, amount, payment_provider,
                                payment_link, status, created_at, file_size
                         FROM processing_history 
                         WHERE user_id = ? 
                         ORDER BY created_at DESC 
                         LIMIT ?''', (user_id, limit))
        
        records = cursor.fetchall()
        conn.close()
        
        # Convert to dictionary format
        history = []
        for record in records:
            history.append({
                'id': record[0],
                'filename': record[1],
                'customer_name': record[2] or 'Not extracted',
                'amount': record[3] or 'Not extracted',
                'payment_provider': record[4],
                'payment_link': record[5],
                'status': record[6],
                'created_at': record[7],
                'file_size': record[8] or 0
            })
        
        return history
    except Exception as e:
        logger.error(f"History retrieval error: {e}")
        return []

@receipt_bp.route('/receipts')
@login_required
def receipts_list():
    """Receipt list page"""
    try:
        user_id = session.get('user_id')
        history = get_user_processing_history(user_id)
        
        return render_template('receipt_list.html', 
                             history=history,
                             user_id=user_id)
    except Exception as e:
        logger.error(f"Receipt list display error: {e}")
        return render_template('receipt_list.html', 
                             history=[],
                             error="Failed to retrieve history")

@receipt_bp.route('/api/receipts/history')
@login_required
def get_receipts_history():
    """API: Get processing history"""
    try:
        user_id = session.get('user_id')
        limit = request.args.get('limit', 50, type=int)
        
        history = get_user_processing_history(user_id, limit)
        
        return jsonify({
            'success': True,
            'history': history,
            'count': len(history)
        })
    except Exception as e:
        logger.error(f"History API retrieval error: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@receipt_bp.route('/api/receipts/save', methods=['POST'])
@login_required
def save_receipt_record():
    """API: 処理記録保存"""
    try:
        user_id = session.get('user_id')
        data = request.get_json()
        
        record_id = save_processing_record(
            user_id=user_id,
            filename=data.get('filename'),
            customer_name=data.get('customer_name'),
            amount=data.get('amount'),
            payment_provider=data.get('payment_provider', 'paypal'),
            payment_link=data.get('payment_link'),
            file_size=data.get('file_size'),
            file_path=data.get('file_path')
        )
        
        if record_id:
            return jsonify({
                'success': True,
                'record_id': record_id,
                'message': '処理記録を保存しました'
            })
        else:
            return jsonify({
                'success': False,
                'error': '処理記録の保存に失敗しました'
            }), 500
            
    except Exception as e:
        logger.error(f"処理記録保存APIエラー: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

# データベース初期化（モジュール読み込み時）
init_receipt_database()

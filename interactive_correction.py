#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Interactive correction functionality module
Provides interface for users to review and correct OCR extraction results
"""

import os
import json
import logging
import datetime
from flask import render_template, request, jsonify

# Logging configuration
logger = logging.getLogger(__name__)

class CorrectionHistory:
    """Correction history management class"""
    
    def __init__(self, history_dir):
        """
        Initialize
        
        Args:
            history_dir: History storage directory
        """
        self.history_dir = history_dir
        os.makedirs(history_dir, exist_ok=True)
        self.history_file = os.path.join(history_dir, "correction_history.json")
        self.history = self._load_history()
    
    def _load_history(self):
        """Load saved history"""
        history = []
        try:
            if os.path.exists(self.history_file):
                with open(self.history_file, 'r', encoding='utf-8') as f:
                    history = json.load(f)
        except Exception as e:
            logger.error(f"History loading error: {str(e)}")
        
        return history
    
    def _save_history(self):
        """Save history"""
        try:
            with open(self.history_file, 'w', encoding='utf-8') as f:
                json.dump(self.history, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"History save error: {str(e)}")
    
    def add_correction(self, original_data, corrected_data, filename):
        """
        Add correction history
        
        Args:
            original_data: Original data
            corrected_data: Corrected data
            filename: Target filename
        """
        try:
            timestamp = datetime.datetime.now().isoformat()
            
            correction = {
                "timestamp": timestamp,
                "filename": filename,
                "original": original_data,
                "corrected": corrected_data
            }
            
            self.history.append(correction)
            
            # Remove old entries if history is too long
            if len(self.history) > 1000:
                self.history = self.history[-1000:]
            
            self._save_history()
        except Exception as e:
            logger.error(f"Correction history addition error: {str(e)}")
    
    def get_history(self, limit=100):
        """
        Get correction history
        
        Args:
            limit: Maximum number of history entries to retrieve
        
        Returns:
            List of correction history
        """
        return self.history[-limit:]


class LearningData:
    """Learning data management class"""
    
    def __init__(self, data_dir):
        """
        Initialize
        
        Args:
            data_dir: Data storage directory
        """
        self.data_dir = data_dir
        os.makedirs(data_dir, exist_ok=True)
        self.data_file = os.path.join(data_dir, "learning_data.json")
        self.data = self._load_data()
    
    def _load_data(self):
        """Load saved data"""
        data = {
            "amount_patterns": [],
            "customer_patterns": [],
            "corrections": {}
        }
        try:
            if os.path.exists(self.data_file):
                with open(self.data_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
        except Exception as e:
            logger.error(f"Learning data loading error: {str(e)}")
        
        return data
    
    def _save_data(self):
        """Save data"""
        try:
            with open(self.data_file, 'w', encoding='utf-8') as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"Learning data save error: {str(e)}")
    
    def add_correction(self, field, original, corrected):
        """
        Add correction data
        
        Args:
            field: Field name ("amount" or "customer")
            original: Original value
            corrected: Corrected value
        """
        try:
            key = f"{field}:{original}"
            self.data["corrections"][key] = corrected
            
            # Learn patterns
            if field == "amount":
                self._learn_amount_pattern(original, corrected)
            elif field == "customer":
                self._learn_customer_pattern(original, corrected)
            
            self._save_data()
        except Exception as e:
            logger.error(f"Correction data addition error: {str(e)}")
    
    def _learn_amount_pattern(self, original, corrected):
        """
        Learn amount pattern
        
        Args:
            original: Original amount
            corrected: Corrected amount
        """
        # Check if similar to existing patterns
        for pattern in self.data["amount_patterns"]:
            if self._is_similar_pattern(original, pattern["pattern"]):
                # If similar pattern found, increase occurrence count
                pattern["count"] += 1
                return
        
        # Add new pattern
        self.data["amount_patterns"].append({
            "pattern": original,
            "correction": corrected,
            "count": 1
        })
    
    def _learn_customer_pattern(self, original, corrected):
        """
        Learn customer name pattern
        
        Args:
            original: Original customer name
            corrected: Corrected customer name
        """
        # Check if similar to existing patterns
        for pattern in self.data["customer_patterns"]:
            if self._is_similar_text(original, pattern["pattern"]):
                # If similar pattern found, increase occurrence count
                pattern["count"] += 1
                return
        
        # Add new pattern
        self.data["customer_patterns"].append({
            "pattern": original,
            "correction": corrected,
            "count": 1
        })
    
    def _is_similar_pattern(self, text1, text2):
        """
        Determine if two patterns are similar
        
        Args:
            text1: First text
            text2: Second text
        
        Returns:
            True if similar
        """
        # Simple similarity calculation
        # In actual applications, more advanced algorithms are used
        return text1 == text2
    
    def _is_similar_text(self, text1, text2):
        """
        Determine if two texts are similar
        
        Args:
            text1: First text
            text2: Second text
        
        Returns:
            True if similar
        """
        # Simple similarity calculation
        # In actual applications, more advanced algorithms are used
        return text1.lower() == text2.lower()
    
    def get_correction_suggestion(self, field, value):
        """
        Get correction suggestion
        
        Args:
            field: Field name ("amount" or "customer")
            value: Original value
        
        Returns:
            Correction suggestion
        """
        # If there's a direct matching correction
        key = f"{field}:{value}"
        if key in self.data["corrections"]:
            return self.data["corrections"][key]
        
        # Search for similar corrections using pattern matching
        patterns = self.data["amount_patterns"] if field == "amount" else self.data["customer_patterns"]
        
        for pattern in patterns:
            if self._is_similar_pattern(value, pattern["pattern"]):
                return pattern["correction"]
        
        return None
        
    def get_correction_suggestions(self, field, value):
        """
        Get multiple correction suggestions (alias for singular function for compatibility)
        
        Args:
            field: Field name ("amount" or "customer")
            value: Original value
        
        Returns:
            List of correction suggestions
        """
        suggestion = self.get_correction_suggestion(field, value)
        if suggestion:
            return [suggestion]
        return []


# Flask route functions
def setup_interactive_correction_routes(app, history_dir, data_dir):
    """
    Set up routes for interactive correction functionality
    
    Args:
        app: Flask application
        history_dir: History storage directory
        data_dir: Data storage directory
    """
    correction_history = CorrectionHistory(history_dir)
    learning_data = LearningData(data_dir)
    
    @app.route('/correction', methods=['GET'])
    def correction_page():
        """Display correction page"""
        return render_template('correction.html')
    
    @app.route('/api/correction/history', methods=['GET'])
    def get_correction_history():
        """Get correction history"""
        limit = request.args.get('limit', 100, type=int)
        history = correction_history.get_history(limit)
        return jsonify({"history": history})
    
    @app.route('/api/correction/save', methods=['POST'])
    def save_correction():
        """Save correction"""
        try:
            data = request.get_json()
            
            if not data:
                return jsonify({"error": "No data provided"}), 400
            
            original_data = data.get('original', {})
            corrected_data = data.get('corrected', {})
            filename = data.get('filename', '')
            
            # Add correction history
            correction_history.add_correction(original_data, corrected_data, filename)
            
            # Add to learning data
            for field in ['amount', 'customer']:
                if field in original_data and field in corrected_data:
                    if original_data[field] != corrected_data[field]:
                        learning_data.add_correction(field, original_data[field], corrected_data[field])
            
            return jsonify({"success": True})
        except Exception as e:
            logger.error(f"Correction save error: {str(e)}")
            return jsonify({"error": str(e)}), 500
    
    @app.route('/api/correction/suggest', methods=['POST'])
    def get_correction_suggestion():
        """Get correction suggestion"""
        try:
            data = request.get_json()
            
            if not data:
                return jsonify({"error": "No data provided"}), 400
            
            field = data.get('field', '')
            value = data.get('value', '')
            
            if not field or not value:
                return jsonify({"error": "Field or value not specified"}), 400
            
            suggestion = learning_data.get_correction_suggestion(field, value)
            
            return jsonify({
                "success": True,
                "suggestion": suggestion
            })
        except Exception as e:
            logger.error(f"Correction suggestion retrieval error: {str(e)}")
            return jsonify({"error": str(e)}), 500

import re
import unicodedata
from typing import Dict, Any, Optional

class TextNormalizer:
    """
    Class for normalizing Japanese PDF text
    Handles character encoding issues and encoding problem resolution
    """
    
    def __init__(self):
        # Full-width to half-width conversion mapping
        self.zen_han_map = {
            '０': '0', '１': '1', '２': '2', '３': '3', '４': '4',
            '５': '5', '６': '6', '７': '7', '８': '8', '９': '9',
            '　': ' ', '，': ',', '．': '.', '￥': '$', '：': ':',
            'ー': '-', '－': '-', '−': '-', '／': '/', '％': '%'
        }
        
        # Common character encoding issue patterns (common cases in PDFs)
        self.mojibake_patterns = {
            '�': '',  # 認識不能文字を削除
            '��': '',  # 連続した認識不能文字
            r'\u3000': ' ',  # 全角スペース
            r'\ufffd': '',  # Unicode REPLACEMENT CHARACTER
        }
    
    def normalize_spaces(self, text: str) -> str:
        """Normalize spaces (e.g., consolidate consecutive spaces)"""
        if not text:
            return ""
        
        # Consolidate consecutive spaces into one
        text = re.sub(r'\s+', ' ', text)
        # Remove leading and trailing spaces from lines
        text = re.sub(r'^\s+|\s+$', '', text, flags=re.MULTILINE)
        return text
    
    def normalize_zenkaku(self, text: str) -> str:
        """Convert full-width characters to half-width"""
        if not text:
            return ""
            
        for zen, han in self.zen_han_map.items():
            text = text.replace(zen, han)
        return text
    
    def remove_mojibake(self, text: str) -> str:
        """Remove and replace mojibake characters"""
        if not text:
            return ""
            
        # Replace common mojibake patterns
        for pattern, replacement in self.mojibake_patterns.items():
            text = text.replace(pattern, replacement)
        
        # 認識不能文字（�）を含む行の修復を試みる
        lines = text.split('\n')
        fixed_lines = []
        
        for line in lines:
            # 認識不能文字を含む行
            if '�' in line:
                # 数字のみの部分を抽出保存
                numbers = re.findall(r'[0-9,]+', line)
                # 認識可能な日本語文字を保持
                readable_chars = ''.join([c for c in line if c != '�' and (not unicodedata.category(c).startswith('C'))])
                
                if numbers or readable_chars:
                    # 認識可能な部分を組み合わせて復元
                    fixed_line = readable_chars
                    for num in numbers:
                        if num not in fixed_line:
                            fixed_line += f" {num}"
                    fixed_lines.append(fixed_line)
                else:
                    # 復元不可能な場合は行を除外
                    continue
            else:
                fixed_lines.append(line)
                
        return '\n'.join(fixed_lines)
    
    def normalize(self, text: str) -> str:
        """Comprehensive text normalization process"""
        if not text:
            return ""
            
        # 1. Mojibake handling
        text = self.remove_mojibake(text)
        
        # 2. Full-width to half-width conversion
        text = self.normalize_zenkaku(text)
        
        # 3. Space normalization
        text = self.normalize_spaces(text)
        
        return text
    
    def extract_readable_text(self, text: str) -> Dict[str, Any]:
        """
        Extract readable parts from mojibake text
        and return as structured information
        """
        if not text:
            return {"text": "", "lines": [], "numbers": [], "readable_ratio": 0}
            
        lines = text.split('\n')
        readable_lines = []
        all_numbers = []
        
        for line in lines:
            # 行の半分以上が読める文字であれば追加
            readable_chars = sum(1 for c in line if c != '�' and (not unicodedata.category(c).startswith('C')))
            if readable_chars > len(line) / 2:
                readable_lines.append(line)
                
            # 数値を抽出（金額として使える可能性あり）
            numbers = re.findall(r'[0-9,]+', line)
            if numbers:
                all_numbers.extend(numbers)
                
        # 読める文字の割合を計算
        total_chars = len(text) if text else 1
        readable_chars = sum(1 for c in text if c != '�' and (not unicodedata.category(c).startswith('C')))
        readable_ratio = readable_chars / total_chars
        
        return {
            "text": '\n'.join(readable_lines),
            "lines": readable_lines,
            "numbers": all_numbers,
            "readable_ratio": readable_ratio
        }

# Singleton instance
normalizer = TextNormalizer()

def normalize_text(text: str) -> str:
    """Utility function for text normalization"""
    return normalizer.normalize(text)

def extract_readable_content(text: str) -> Dict[str, Any]:
    """Utility function to extract readable parts from mojibake text"""
    return normalizer.extract_readable_text(text)

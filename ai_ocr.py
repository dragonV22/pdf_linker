"""
AI搭載OCR機能 - 請求書からの情報抽出精度向上モジュール
"""
import os
import io
import re
import json
import requests
import logging
from typing import Dict, List, Optional, Tuple, Any
from extractors import ExtractionResult
from PIL import Image
import pdfplumber
import numpy as np

# ロガーの設定
logger = logging.getLogger(__name__)

# Google Cloud Vision API (REST API方式 - requestsライブラリのみ必要)
# pdf2imageは別途チェック
try:
    from pdf2image import convert_from_path
    import base64
    GOOGLE_VISION_AVAILABLE = True
except ImportError:
    GOOGLE_VISION_AVAILABLE = False
    logger.warning("Google Cloud Vision API (REST)が利用できません。必要なライブラリをインストールしてください: pip install pdf2image")

try:
    from azure.ai.formrecognizer import DocumentAnalysisClient
    from azure.core.credentials import AzureKeyCredential
    AZURE_FORM_RECOGNIZER_AVAILABLE = True
except ImportError:
    AZURE_FORM_RECOGNIZER_AVAILABLE = False
    logger.warning("Azure Form Recognizerが利用できません。必要なライブラリをインストールしてください: pip install azure-ai-formrecognizer")

# Tesseractを使用する場合（ローカル実行、APIキー不要）
try:
    import pytesseract
    # Tesseractが実際にインストールされているか確認
    pytesseract.get_tesseract_version()
    TESSERACT_AVAILABLE = True
    logger.info(f"Tesseract OCRが利用可能です。バージョン: {pytesseract.get_tesseract_version()}")
except (ImportError, pytesseract.TesseractNotFoundError):
    TESSERACT_AVAILABLE = False
    logger.warning("Tesseract OCRが利用できません。従来の抽出方法を使用します。")


class AIOCR:
    """AI搭載OCR機能クラス"""
    
    def __init__(self, config: Dict = None):
        """
        初期化
        Args:
            config: 設定情報
        """
        self.config = config or {}
        self.ocr_method = self.config.get('ocr_method', 'tesseract')
        # Google Vision API用のキー取得（優先順位: google_vision_api_key > ocr_api_key）
        self.api_key = self.config.get('google_vision_api_key') or self.config.get('ocr_api_key', '')
        self.endpoint = self.config.get('ocr_endpoint', '')
        
        # OCRエンジンの初期化（Google Vision APIはREST方式のため初期化不要）
        if self.ocr_method == 'google_vision':
            if self.api_key:
                # APIキーの表示を最小限に（セキュリティ対策）
                masked_key = f"{self.api_key[:4]}...{self.api_key[-4:]}" if len(self.api_key) > 8 else "****"
                logger.info(f"Google Cloud Vision API: REST API方式で初期化（APIキー: {masked_key}）")
            else:
                logger.warning("Google Cloud Vision API: APIキーが設定されていません")
                self.ocr_method = 'tesseract'
                
        elif self.ocr_method == 'azure_form_recognizer' and AZURE_FORM_RECOGNIZER_AVAILABLE:
            try:
                if not self.api_key:
                    logger.warning("Azure Form RecognizerのAPIキーが設定されていません")
                    self.ocr_method = 'tesseract'
                    return
                    
                if not self.endpoint:
                    # エンドポイントが指定されていない場合、デフォルトのエンドポイントを使用
                    self.endpoint = "https://api.cognitive.microsofttranslator.com/"
                    logger.warning(f"Azure Form Recognizerのエンドポイントが指定されていないため、デフォルト値を使用します: {self.endpoint}")
                    
                self.client = DocumentAnalysisClient(
                    endpoint=self.endpoint, 
                    credential=AzureKeyCredential(self.api_key)
                )
                logger.info("Azure Form Recognizer: クライアントを初期化しました")
            except Exception as e:
                logger.error(f"Azure Form Recognizerの初期化エラー: {str(e)}")
                self.ocr_method = 'tesseract'
                
    def extract_from_pdf(self, pdf_path: str) -> ExtractionResult:
        """
        PDFから顧客名と金額を抽出
        Args:
            pdf_path: PDFファイルのパス
        Returns:
            (顧客名, 金額)のタプル
        """
        # OCR方式に応じて処理
        if self.ocr_method == 'google_vision' and GOOGLE_VISION_AVAILABLE:
            return self._extract_with_google_vision(pdf_path)
        elif self.ocr_method == 'azure_form_recognizer' and AZURE_FORM_RECOGNIZER_AVAILABLE:
            return self._extract_with_azure_form_recognizer(pdf_path)
        elif self.ocr_method == 'tesseract' and TESSERACT_AVAILABLE:
            return self._extract_with_tesseract(pdf_path)
        else:
            # デフォルトはpdfplumberを使用した既存の方式
            return self._extract_with_pdfplumber(pdf_path)
    
    def _extract_with_google_vision(self, pdf_path: str) -> ExtractionResult:
        """
        Google Cloud Vision APIを使用して抽出（REST API + APIキー方式）
        """
        try:
            from pdf2image import convert_from_path
            import base64

            logger.info(f"🔍 Google Cloud Vision APIでPDFを処理: {pdf_path}")

            # APIキーを取得
            api_key = self.api_key or self.config.get('google_vision_api_key', '')
            if not api_key:
                logger.error("❌ Google Vision API キーが設定されていません")
                return ExtractionResult(customer=None, amount=None)

            # PDFを画像に変換
            logger.info("📄 PDFから画像への変換を開始...")
            images = convert_from_path(pdf_path, dpi=300, first_page=1, last_page=1)

            if not images:
                logger.warning("❌ PDFから画像への変換に失敗しました")
                return ExtractionResult(customer=None, amount=None)

            logger.info(f"✅ 画像変換成功: {len(images)}ページ")

            # 最初のページを処理
            img = images[0]
            logger.info(f"📐 画像サイズ: {img.size}")

            img_byte_arr = io.BytesIO()
            img.save(img_byte_arr, format='PNG')
            content = img_byte_arr.getvalue()
            logger.info(f"💾 PNG変換完了: {len(content)} bytes")

            # Base64エンコード
            image_base64 = base64.b64encode(content).decode('utf-8')
            logger.info(f"🔐 Base64エンコード完了: {len(image_base64)} 文字")

            # Vision API REST リクエスト
            url = f"https://vision.googleapis.com/v1/images:annotate?key={api_key}"
            payload = {
                "requests": [{
                    "image": {"content": image_base64},
                    "features": [{"type": "DOCUMENT_TEXT_DETECTION"}]
                }]
            }

            logger.info(f"🌐 Vision API REST リクエスト開始: {url[:60]}...")

            try:
                response = requests.post(url, json=payload, timeout=30)
                logger.info(f"📡 Vision API レスポンス受信: ステータスコード={response.status_code}")

                if response.status_code != 200:
                    logger.error(f"❌ Vision API エラーレスポンス: {response.text[:500]}")

                response.raise_for_status()
                result = response.json()
                logger.info(f"📦 JSON解析完了: keys={list(result.keys())}")

                if 'responses' in result and len(result['responses']) > 0:
                    response_data = result['responses'][0]
                    logger.info(f"📋 Response data keys: {list(response_data.keys())}")

                    if 'error' in response_data:
                        logger.error(f"❌ Google Vision APIエラー: {response_data['error']}")
                        return ExtractionResult(customer=None, amount=None)

                    if 'fullTextAnnotation' in response_data:
                        full_text = response_data['fullTextAnnotation']['text']
                        logger.info(f"✅ Google Cloud Vision APIでテキスト抽出成功: {len(full_text)}文字")
                        logger.info(f"📄 抽出テキストを取得しました (length={len(full_text)})")

                        # 請求書解析AI処理
                        logger.info("🔍 請求書解析AI処理開始...")
                        amount = self._extract_amount_with_ai(full_text)
                        customer = self._extract_customer_with_ai(full_text)

                        logger.info("✅ Vision APIで顧客情報と金額の抽出に成功しました")
                        return ExtractionResult(customer=customer, amount=amount)
                    else:
                        logger.warning(f"⚠️ Google Cloud Vision APIからテキストを取得できませんでした - response_data: {response_data}")
                        return ExtractionResult(customer=None, amount=None)
                else:
                    logger.warning(f"⚠️ Google Cloud Vision APIのレスポンスが空です - result: {result}")
                    return ExtractionResult(customer=None, amount=None)

            except requests.exceptions.RequestException as e:
                logger.error(f"❌ Google Cloud Vision API呼び出しエラー: {str(e)}")
                logger.error(f"❌ エラー詳細: {type(e).__name__}")
                if hasattr(e, 'response') and e.response is not None:
                    logger.error(f"❌ レスポンスボディ: {e.response.text[:500]}")
                return ExtractionResult(customer=None, amount=None)

        except Exception as e:
            logger.error(f"❌ Google Cloud Vision API処理エラー: {str(e)}")
            logger.error(f"❌ エラータイプ: {type(e).__name__}")
            import traceback
            logger.error(f"❌ スタックトレース:\n{traceback.format_exc()}")
            return ExtractionResult(customer=None, amount=None)
    
    def _extract_with_azure_form_recognizer(self, pdf_path: str) -> ExtractionResult:
        """
        Azure Form Recognizerを使用して抽出
        """
        try:
            logger.info(f"Azure Form RecognizerでPDFを処理: {pdf_path}")
            
            if not self.api_key or not self.endpoint:
                logger.error("Azure Form RecognizerのAPIキーまたはエンドポイントが設定されていません")
                return ExtractionResult(customer=None, amount=None)
            
            # クライアントが初期化されていない場合は再初期化
            if not hasattr(self, 'client') or self.client is None:
                try:
                    self.client = DocumentAnalysisClient(
                        endpoint=self.endpoint, 
                        credential=AzureKeyCredential(self.api_key)
                    )
                    logger.info("Azure Form Recognizerクライアントを初期化しました")
                except Exception as e:
                    logger.error(f"Azure Form Recognizerクライアントの初期化エラー: {str(e)}")
                    return ExtractionResult(customer=None, amount=None)
            
            # PDFファイルを開いて解析
            try:
                with open(pdf_path, "rb") as f:
                    # 請求書分析を開始
                    poller = self.client.begin_analyze_document("prebuilt-invoice", f)
                    # 結果を取得（非同期処理）
                    invoices = poller.result()
                    
                    logger.info(f"Azure Form Recognizerの分析結果: {len(invoices.documents) if hasattr(invoices, 'documents') else 0}件の請求書を検出")
                    
                    if not hasattr(invoices, 'documents') or not invoices.documents:
                        logger.warning("Azure Form Recognizerは請求書を検出できませんでした")
                        return ExtractionResult(customer=None, amount=None)
                    
                    # 最初の請求書を処理
                    invoice = invoices.documents[0]
                    
                    # 請求額の抽出
                    amount = None
                    if invoice.fields.get("TotalAmount"):
                        amount_str = invoice.fields.get("TotalAmount").value
                        try:
                            # カンマや通貨記号を除去
                            amount_str = re.sub(r'[^\d.]', '', str(amount_str))
                            amount = int(float(amount_str))
                            logger.info(f"Azure Form Recognizerから金額を抽出: {amount}")
                        except (ValueError, TypeError) as e:
                            logger.warning(f"金額の変換エラー: {str(e)}")
                    
                    # 顧客名の抽出
                    customer = None
                    if invoice.fields.get("CustomerName"):
                        customer = invoice.fields.get("CustomerName").value
                        # 「様」が含まれていない場合は追加
                        if customer and "様" not in customer:
                            customer += "様"
                    logger.info("Azure Form Recognizerから顧客名を抽出しました（値は非表示）")
                    
                    logger.info("Azure Form Recognizerで顧客情報と金額の抽出に成功しました")
                    return ExtractionResult(customer=customer, amount=amount)
                    
            except Exception as e:
                logger.error(f"Azure Form Recognizerの文書分析エラー: {str(e)}")
                return ExtractionResult(customer=None, amount=None)
                
        except Exception as e:
            logger.error(f"Azure Form Recognizer処理エラー: {str(e)}")
            return ExtractionResult(customer=None, amount=None)
    
    def _extract_with_tesseract(self, pdf_path: str) -> ExtractionResult:
        """
        Tesseract OCRを使用して抽出
        """
        from pdf2image import convert_from_path
        
        # PDFを画像に変換
        images = convert_from_path(pdf_path, dpi=300, first_page=1, last_page=1)
        
        if not images:
            return None, None
        
        # 最初のページを処理
        img = images[0]
        
        # Tesseractで日本語OCR実行
        text = pytesseract.image_to_string(img, lang='jpn')
        
        # 請求書解析AI処理
        amount = self._extract_amount_with_ai(text)
        customer = self._extract_customer_with_ai(text)
        
        return ExtractionResult(customer=customer, amount=amount)
    
    def _extract_with_pdfplumber(self, pdf_path: str) -> ExtractionResult:
        """
        pdfplumberを使用して抽出（既存の方式）
        """
        from extractors import extract_amount_and_customer
        
        # PDFからテキスト抽出
        text = ""
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                text += page.extract_text() or ""
        
        # 既存の抽出関数を使用
        return extract_amount_and_customer(text)
    
    def _extract_amount_with_ai(self, text: str) -> Optional[int]:
        """
        AIを使用して金額を抽出
        """
        # 「ご請求額」パターンを優先的に検索
        amount_patterns = [
            r'ご\s*請\s*求\s*額[^\n]*?([0-9,.]+)(?:\s*円|\s*$)',
            r'ご\s*請\s*求\s*額[^\n]*?[$\u00a5]\s*([0-9,.]+)',
            r'請\s*求\s*額[^\n]*?([0-9,.]+)(?:\s*円|\s*$)',
            r'合\s*計\s*金\s*額[^\n]*?([0-9,.]+)(?:\s*円|\s*$)',
            # 改行を許容する「合計」パターン
            r'\b合\s*計\b[\s\S]*?([0-9,.]+)(?:\s*円|\s*$)',
            r'[$\u00a5]\s*([0-9,.]+)',
            r'([0-9,.]+)\s*円'
        ]

        # 郵便番号を除外するパターン
        postal_code_pattern = r'〒|郵便番号|住所|所在地|番地'

        # 配列にパターンマッチ結果を保存（優先度、金額、コンテキストなど）
        found_amounts: List[Dict[str, Any]] = []
        context_window = 120  # 住所や郵便番号のキーワードも拾えるよう少し広めに見る

        # テキスト全体を探索
        for priority, pattern in enumerate(amount_patterns):
            matches = re.finditer(pattern, text, re.MULTILINE)
            for match in matches:
                try:
                    raw_value = match.group(1)
                    digits_only = re.sub(r'\D', '', raw_value)
                    match_text = match.group(0)

                    # カンマや空白、通貨記号を除去して整数変換
                    amount_str = raw_value.replace(',', '').replace(' ', '').replace('$', '').replace('￥', '')

                    # ハイフンが含まれている場合は郵便番号の可能性が高いのでスキップ
                    if '-' in raw_value:
                        logger.debug(f"ハイフン付き数値をスキップ（郵便番号の可能性）: {raw_value}")
                        continue

                    amt = int(amount_str)

                    # 抽出箇所の前後を取得
                    start_idx = max(0, match.start() - context_window)
                    end_idx = min(len(text), match.end() + context_window)
                    context = text[start_idx:end_idx]

                    # 同一行のテキストも取得しておく
                    line_start = text.rfind('\n', 0, match.start())
                    line_start = 0 if line_start == -1 else line_start + 1
                    line_end = text.find('\n', match.end())
                    line_end = len(text) if line_end == -1 else line_end
                    line_text = text[line_start:line_end]

                    # 郵便番号のバリエーションをチェック（ハイフンなしでもマッチさせる）
                    if len(digits_only) == 7:
                        postal_variants = [
                            rf'〒\s*{digits_only[:3]}[-−－]?\s*{digits_only[3:]}',
                            rf'{digits_only[:3]}[-−－]\s*{digits_only[3:]}',
                        ]
                        if any(re.search(variant, context) for variant in postal_variants):
                            logger.debug(f"郵便番号パターンに一致した数値をスキップ: {raw_value} (line: {line_text.strip()[:50]}...)")
                            continue

                    # 郵便番号・住所コンテキストをチェック
                    if re.search(postal_code_pattern, context):
                        logger.debug(f"郵便番号・住所コンテキストの数値をスキップ: {raw_value} (context: {context[:50]}...)")
                        continue

                    # 金額の妥当性チェック
                    if not (1 <= amt < 10000000):
                        continue

                    has_currency_symbol = any(symbol in match_text for symbol in ('$', '￥'))
                    has_currency_word = '円' in match_text or '円' in context
                    has_amount_keyword = any(keyword in context for keyword in ('ご請求額', '請求額', '金額', '合計', '総額'))

                    # 少額（100円未満）の場合は通貨記号やキーワードがないと除外
                    if amt < 100 and not (has_currency_symbol or has_currency_word or has_amount_keyword):
                        logger.debug(f"少額かつ通貨コンテキストなしの数値をスキップ: {raw_value}")
                        continue

                    # 優先度を計算
                    weight = len(amount_patterns) - priority

                    if has_currency_symbol:
                        weight += 5
                    if has_currency_word:
                        weight += 3
                    if has_amount_keyword:
                        weight += 4
                    # 「ご請求額」を最優先
                    if 'ご請求額' in context:
                        weight += 6  # 既にhas_amount_keywordで +4 済み
                    elif '請求額' in context:
                        weight += 3
                    elif '合計' in context:
                        weight += 2

                    found_amounts.append({
                        'weight': weight,
                        'amount': amt,
                        'context': context,
                        'line': line_text.strip(),
                        'has_currency_symbol': has_currency_symbol,
                        'has_currency_word': has_currency_word,
                        'pattern_index': priority
                    })
                except ValueError:
                    continue

        if found_amounts:
            # 優先度でソート（降順）。重みが同じ場合は通貨マーカーを優先し、それでも同じなら金額の小さいものを優先。
            found_amounts.sort(key=lambda x: (-x['weight'],
                                              0 if x['has_currency_symbol'] or x['has_currency_word'] else 1,
                                              x['amount']))
            best = found_amounts[0]
            logger.info(f"✅ 金額抽出成功: {best['amount']}円 (優先度: {best['weight']})")
            return best['amount']

        logger.warning("⚠️ 金額を抽出できませんでした")
        return None
    
    def _extract_customer_with_ai(self, text: str) -> Optional[str]:
        """
        AIを使用して顧客名を抽出
        """
        # 「様」または「樣」を含む行を特別に記録
        sama_lines = []
        for i, line in enumerate(text.split('\n')[:30]):
            line = line.strip()
            if '様' in line or '樣' in line:
                sama_lines.append((i, line))

        # 「様」または「樣」を含む行から顧客名を優先的に抽出
        if sama_lines:
            for i, line in sama_lines:
                # 「様」または「樣」の前にある名前を抽出（スペースを許容）
                sama_pattern = r'([\u4e00-\u9fa5\u3040-\u309f\u30a0-\u30ff\s]{2,20}?)\s*[様樣]'
                match = re.search(sama_pattern, line)
                if match:
                    customer = match.group(1).strip()
                    # 「様」または「樣」が含まれていない場合は追加
                    if '様' not in customer and '樣' not in customer:
                        customer = f"{customer}様"
                    return customer

        # 顧客名抽出のより詳細なパターン
        name_patterns = [
            r'([\u4e00-\u9fa5\u3040-\u309f\u30a0-\u30ff\s]{2,20}?)\s*[様樣]',
            r'([\u4e00-\u9fa5\u3040-\u309f\u30a0-\u30ff]+\s*[\u4e00-\u9fa5\u3040-\u309f\u30a0-\u30ff]+)\s*(?:\(\s*[^\)]+\))?\s*[様樣]',
            r'(?:請求先|客様名|顧客名|氏名|名称|宛名|\b宛\b)[^\n:]*[:|：|\s]\s*([^\n\d]{2,30}?)(?:\s|$|様|樣)'
        ]
        
        # 全文検索（最初の500文字を優先）
        found_names = []
        
        for pattern in name_patterns:
            # 最初の500文字を優先的に検索
            priority_text = text[:500]
            matches = re.finditer(pattern, priority_text, re.MULTILINE)
            for match in matches:
                try:
                    name = match.group(1).strip().replace('\n', '').replace('\r', '')
                    if len(name) > 1 and any(c.isalpha() for c in name):
                        # context変数を必ず定義
                        context = priority_text[max(0, match.start() - 30):min(len(priority_text), match.end() + 30)]
                        weight = 5  # 最初の500文字は重要度高
                        
                        # 「様」が含まれている場合は重要度を大幅に上げる
                        if "様" in name or match.group(0).endswith("様"):
                            weight += 5
                        
                        found_names.append((name, weight, context))
                except IndexError:
                    # エラーが発生した場合はスキップ
                    continue
        
        if found_names:
            # 重要度に基づいて顧客名をソート
            found_names.sort(key=lambda x: -x[1])
            customer = found_names[0][0]
            
            # 「様」が含まれていない場合は追加
            if "様" not in customer:
                customer += "様"
                
            return customer
        
        return None


# 使用例
def process_pdf_with_ai_ocr(pdf_path: str, config: Dict = None) -> ExtractionResult:
    """
    AI OCRを使用してPDFを処理する便利関数
    様々なPDF形式に対応し、複数の抽出方法を試行
    Args:
        pdf_path: PDFファイルのパス
        config: 設定情報
    Returns:
        (顧客名, 金額)のタプル
    """
    logger.info(f"PDF処理開始: {pdf_path}")
    
    # 抽出結果を格納する変数
    amount = None
    customer = None
    extracted_text = ""
    all_extracted_texts = []  # 複数の方法で抽出したテキストを保存
    
    # 方法１: AI OCRを使用
    try:
        logger.info("AI OCRでの抽出を試行中...")
        ai_ocr = AIOCR(config)
        result = ai_ocr.extract_from_pdf(pdf_path)
        if result and result.amount is not None and result.customer is not None:
            logger.info("AI OCRで顧客情報と金額の抽出に成功しました")
            return result
    except Exception as e:
        logger.error(f"AI OCR処理エラー: {str(e)}")
        logger.error(f"エラータイプ: {type(e).__name__}")
        import traceback
        logger.error(f"スタックトレース:\n{traceback.format_exc()}")
    
    # 方法２: pdfplumberを使用
    pdfplumber_text = ""
    try:
        logger.info("pdfplumberでの抽出を試行中...")
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text() or ""
                pdfplumber_text += page_text
        
        if pdfplumber_text.strip():
            logger.info(f"pdfplumberでテキスト抽出成功: {len(pdfplumber_text)}文字")
            extracted_text = pdfplumber_text
            all_extracted_texts.append(pdfplumber_text)
    except Exception as e:
        logger.error(f"pdfplumber処理エラー: {str(e)}")
    
    # 方法３: PyPDF2を使用
    pypdf2_text = ""
    try:
        logger.info("PyPDF2での抽出を試行中...")
        import PyPDF2
        with open(pdf_path, 'rb') as file:
            reader = PyPDF2.PdfReader(file)
            for page_num in range(len(reader.pages)):
                page = reader.pages[page_num]
                page_text = page.extract_text() or ""
                pypdf2_text += page_text
        
        if pypdf2_text.strip():
            logger.info(f"PyPDF2でテキスト抽出成功: {len(pypdf2_text)}文字")
            if not extracted_text.strip():
                extracted_text = pypdf2_text
            all_extracted_texts.append(pypdf2_text)
    except Exception as e:
        logger.error(f"PyPDF2処理エラー: {str(e)}")
    
    # 方法４: pdf2image + pytesseractを使用
    tesseract_text = ""
    try:
        logger.info("pdf2image + pytesseractでの抽出を試行中...")
        if TESSERACT_AVAILABLE:
            from pdf2image import convert_from_path
            images = convert_from_path(pdf_path)
            for i, image in enumerate(images):
                page_text = pytesseract.image_to_string(image, lang='jpn')
                tesseract_text += page_text or ""
            
            if tesseract_text.strip():
                logger.info(f"pdf2image + pytesseractでテキスト抽出成功: {len(tesseract_text)}文字")
                if not extracted_text.strip():
                    extracted_text = tesseract_text
                all_extracted_texts.append(tesseract_text)
    except Exception as e:
        logger.error(f"pdf2image + pytesseract処理エラー: {str(e)}")
        
    # 方法５: pdfminer.sixを使用（文字化け対策）
    pdfminer_text = ""
    try:
        logger.info("pdfminer.sixでの抽出を試行中...")
        from pdfminer.high_level import extract_text as pdfminer_extract_text
        pdfminer_text = pdfminer_extract_text(pdf_path)
        
        if pdfminer_text.strip():
            logger.info(f"pdfminer.sixでテキスト抽出成功: {len(pdfminer_text)}文字")
            if not extracted_text.strip():
                extracted_text = pdfminer_text
            all_extracted_texts.append(pdfminer_text)
    except Exception as e:
        logger.error(f"pdfminer.six処理エラー: {str(e)}")
    
    # 抽出したテキストから金額と顧客名を抽出
    if extracted_text.strip():
        try:
            from extractors import extract_amount_and_customer, extract_amount_only, ExtractionResult
            
            # customer_extractorモジュールをグローバル変数としてインポート
            try:
                import customer_extractor
                logger.info("ai_ocr.py内でcustomer_extractorモジュールをインポートしました")
            except ImportError as e:
                logger.error(f"ai_ocr.py内でcustomer_extractorモジュールのインポートに失敗: {e}")
                # app.pyで定義されているダミーのcustomer_extractorを使用
                from app import customer_extractor
            
            # 最初に主要なテキストから抽出を試みる
            extraction_result = extract_amount_and_customer(extracted_text)
            customer = extraction_result.customer
            amount = extraction_result.amount
            
            # すべての抽出テキストを試す（金額または顧客名が見つからない場合）
            if amount is None or customer is None:
                logger.info("複数の抽出テキストから金額と顧客名を検索中...")
                for i, text in enumerate(all_extracted_texts):
                    if text != extracted_text:  # 既に処理したテキストはスキップ
                        logger.info(f"抽出テキスト {i+1} を処理中...")
                        if amount is None:
                            amount = extract_amount_only(text)
                            if amount is not None:
                                logger.info(f"追加テキストから金額を抽出: {amount}円")
                        
                        if customer is None:
                            # ファイル名も渡して顧客名を抽出
                            filename = os.path.basename(pdf_path) if pdf_path else None
                            customer = customer_extractor.extract_customer(text, filename)
                            if customer is not None:
                                logger.info("追加テキストから顧客名を抽出しました（値は非表示）")
                        
                        # 両方見つかったら終了
                        if amount is not None and customer is not None:
                            break
            
            logger.info("最終的な顧客情報と金額の抽出に成功しました")
            return ExtractionResult(customer=customer, amount=amount)
        except Exception as e:
            logger.error(f"金額と顧客名の抽出エラー: {str(e)}")
    
    logger.warning("PDFからテキストを抽出できませんでした")
    return ExtractionResult(customer=None, amount=None)

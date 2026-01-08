#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Template Matching Module
Register invoice templates and extract information from invoices with the same format
"""

import os
import json
import logging
import hashlib
import numpy as np
import cv2
from PIL import Image
import pytesseract
from pdf2image import convert_from_path
import tempfile

# Logging configuration
logger = logging.getLogger(__name__)

class TemplateManager:
    """Invoice template management class"""
    
    def __init__(self, templates_dir):
        """
        Initialize
        
        Args:
            templates_dir: Template storage directory
        """
        self.templates_dir = templates_dir
        os.makedirs(templates_dir, exist_ok=True)
        self.templates = self._load_templates()
    
    def _load_templates(self):
        """Load saved templates"""
        templates = {}
        try:
            index_path = os.path.join(self.templates_dir, "template_index.json")
            if os.path.exists(index_path):
                with open(index_path, 'r', encoding='utf-8') as f:
                    templates = json.load(f)
        except Exception as e:
            logger.error(f"Template loading error: {str(e)}")
        
        return templates
    
    def _save_templates(self):
        """Save templates"""
        try:
            index_path = os.path.join(self.templates_dir, "template_index.json")
            with open(index_path, 'w', encoding='utf-8') as f:
                json.dump(self.templates, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"Template save error: {str(e)}")
    
    def register_template(self, image_path, name, regions):
        """
        Register a new template
        
        Args:
            image_path: Path to template image
            name: Template name
            regions: Dictionary of regions to extract {
                "amount": {"x1": 100, "y1": 200, "x2": 300, "y2": 250},
                "customer": {"x1": 50, "y1": 100, "x2": 400, "y2": 150}
            }
        
        Returns:
            Template ID
        """
        try:
            # Load image
            image = cv2.imread(image_path)
            if image is None:
                logger.error(f"Could not load image: {image_path}")
                return None
            
            # Compute image hash
            image_hash = self._compute_image_hash(image)
            
            # Generate template ID
            template_id = hashlib.md5(f"{name}_{image_hash}".encode()).hexdigest()
            
            # Save template image
            template_image_path = os.path.join(self.templates_dir, f"{template_id}.png")
            cv2.imwrite(template_image_path, image)
            
            # Register template information
            self.templates[template_id] = {
                "name": name,
                "image_path": template_image_path,
                "regions": regions,
                "image_hash": image_hash
            }
            
            # Save templates
            self._save_templates()
            
            return template_id
        except Exception as e:
            logger.error(f"Template registration error: {str(e)}")
            return None
    
    def _compute_image_hash(self, image):
        """
        Compute image hash
        
        Args:
            image: OpenCV image
        
        Returns:
            Image hash value
        """
        # Convert image to grayscale
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        
        # Resize and extract features
        resized = cv2.resize(gray, (32, 32))
        
        # Compute average hash
        avg = resized.mean()
        hash_str = ''.join('1' if px > avg else '0' for px in resized.flatten())
        
        return hash_str
    
    def find_matching_template(self, image_path):
        """
        Search for template matching the image
        
        Args:
            image_path: Path to image to search
        
        Returns:
            Matching template ID, or None
        """
        try:
            # Load image
            image = cv2.imread(image_path)
            if image is None:
                logger.error(f"Could not load image: {image_path}")
                return None
            
            # Compute image hash
            image_hash = self._compute_image_hash(image)
            
            # Search for template with highest similarity
            best_match = None
            best_similarity = 0
            
            for template_id, template in self.templates.items():
                # Calculate hash similarity
                template_hash = template["image_hash"]
                similarity = self._calculate_hash_similarity(image_hash, template_hash)
                
                if similarity > best_similarity and similarity > 0.7:  # 70% or higher similarity
                    best_similarity = similarity
                    best_match = template_id
            
            return best_match
        except Exception as e:
            logger.error(f"Template matching error: {str(e)}")
            return None
    
    def _calculate_hash_similarity(self, hash1, hash2):
        """
        Calculate similarity between two hash values
        
        Args:
            hash1: First hash value
            hash2: Second hash value
        
        Returns:
            Similarity (0.0 to 1.0)
        """
        # If hash values have different lengths
        if len(hash1) != len(hash2):
            return 0.0
        
        # Count matching bits
        matching_bits = sum(1 for a, b in zip(hash1, hash2) if a == b)
        
        # Calculate similarity
        return matching_bits / len(hash1)
    
    def extract_from_template(self, image_path, template_id):
        """
        Extract information from image using template
        
        Args:
            image_path: Path to image to extract from
            template_id: Template ID to use
        
        Returns:
            Dictionary of extracted information
        """
        try:
            # Check if template exists
            if template_id not in self.templates:
                logger.error(f"Template not found: {template_id}")
                return {}
            
            # Load image
            image = cv2.imread(image_path)
            if image is None:
                logger.error(f"Could not load image: {image_path}")
                return {}
            
            # Get template information
            template = self.templates[template_id]
            regions = template["regions"]
            
            # Extract text from each region
            extracted_info = {}
            
            for field_name, region in regions.items():
                # Crop region
                x1, y1, x2, y2 = region["x1"], region["y1"], region["x2"], region["y2"]
                roi = image[y1:y2, x1:x2]
                
                # Save to temporary file
                with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as temp_file:
                    temp_path = temp_file.name
                    cv2.imwrite(temp_path, roi)
                    
                    # Extract text with OCR
                    text = pytesseract.image_to_string(Image.open(temp_path), lang='jpn+eng')
                    extracted_info[field_name] = text.strip()
                    
                    # Delete temporary file
                    os.unlink(temp_path)
            
            return extracted_info
        except Exception as e:
            logger.error(f"Template extraction error: {str(e)}")
            return {}


def process_pdf_with_template_matching(pdf_path, templates_dir):
    """
    Extract information from PDF using template matching
    
    Args:
        pdf_path: Path to PDF file
        templates_dir: Template storage directory
    
    Returns:
        Dictionary of extracted information
    """
    try:
        # Initialize template manager
        template_manager = TemplateManager(templates_dir)
        
        # Convert PDF to images
        images = convert_from_path(pdf_path, dpi=300)
        
        # Process only the first page
        if not images:
            logger.error(f"Could not extract images from PDF: {pdf_path}")
            return {}
        
        # Save to temporary file
        with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as temp_file:
            temp_path = temp_file.name
            images[0].save(temp_path, "PNG")
            
            # Search for template
            template_id = template_manager.find_matching_template(temp_path)
            
            if template_id:
                # Extract information using template
                extracted_info = template_manager.extract_from_template(temp_path, template_id)
                
                # Delete temporary file
                os.unlink(temp_path)
                
                return extracted_info
            else:
                logger.info(f"No matching template found: {pdf_path}")
                
                # Delete temporary file
                os.unlink(temp_path)
                
                return {}
    except Exception as e:
        logger.error(f"Template matching processing error: {str(e)}")
        return {}

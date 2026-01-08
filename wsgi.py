#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
WSGI entry point for the PDF PayPal System
Entry point for hosting services like Render
"""

import os
import sys

# Add current directory to PYTHONPATH (for deployment environment)
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

# Import application
from app import create_app

# Create WSGI application
application = create_app()

# app variable referenced by Gunicorn etc.
app = application

if __name__ == "__main__":
    # Start development server if run directly
    import argparse
    
    # Process command line arguments
    parser = argparse.ArgumentParser(description='PDF PayPal System')
    parser.add_argument('--port', type=int, default=int(os.environ.get('PORT', 8080)),
                        help='Port number (default: 8080 or PORT environment variable)')
    parser.add_argument('--host', type=str, default='0.0.0.0',
                        help='Host (default: 0.0.0.0)')
    parser.add_argument('--debug', action='store_true',
                        help='Enable debug mode')
    
    args = parser.parse_args()
    
    # Initialize and start application
    port = args.port
    host = args.host
    debug_mode = args.debug or os.environ.get('FLASK_DEBUG', 'false').lower() == 'true'
    
    print(f"Starting application: host={host}, port={port}, debug={debug_mode}")
    app.run(host=host, port=port, debug=debug_mode)

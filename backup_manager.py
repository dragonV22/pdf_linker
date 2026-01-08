#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Backup management system
Automatic backup of database, configuration files, and uploaded files
"""

import os
import sys
import subprocess
import shutil
import logging
import tarfile
import json
import schedule
import time
from datetime import datetime, timedelta
from pathlib import Path
import argparse

class BackupManager:
    """Backup management class"""
    
    def __init__(self, config_file="backup_config.json"):
        self.config_file = config_file
        self.config = self._load_config()
        self._setup_logging()
        
        # Create backup directory
        self.backup_root = Path(self.config.get('backup_directory', './backups'))
        self.backup_root.mkdir(parents=True, exist_ok=True)
        
        # Create subdirectories
        for subdir in ['database', 'files', 'configs', 'logs']:
            (self.backup_root / subdir).mkdir(exist_ok=True)
    
    def _load_config(self):
        """Load configuration file"""
        default_config = {
            "backup_directory": "./backups",
            "retention_days": 30,
            "database": {
                "enabled": True,
                "host": "localhost",
                "port": 5432,
                "database": "pdf_paypal_db",
                "username": "pdf_user",
                "password": os.getenv("POSTGRES_PASSWORD", ""),
                "docker_container": "pdf-paypal-postgres"
            },
            "files": {
                "enabled": True,
                "directories": ["uploads", "data"],
                "exclude_patterns": ["*.tmp", "*.log", "__pycache__"]
            },
            "configs": {
                "enabled": True,
                "files": [".env", "config.json", "security_config.py"],
                "exclude_sensitive": True
            },
            "compression": {
                "enabled": True,
                "algorithm": "gzip"
            },
            "notifications": {
                "enabled": False,
                "email": "",
                "slack_webhook": ""
            }
        }
        
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r') as f:
                    config = json.load(f)
                # Merge with default settings
                for key, value in default_config.items():
                    if key not in config:
                        config[key] = value
                return config
            except Exception as e:
                logging.error(f"Configuration file loading error: {e}")
                return default_config
        else:
            # Create default configuration file
            with open(self.config_file, 'w') as f:
                json.dump(default_config, f, indent=2)
            return default_config
    
    def _setup_logging(self):
        """Logging configuration"""
        log_dir = Path('logs')
        log_dir.mkdir(exist_ok=True)
        
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler(log_dir / 'backup.log'),
                logging.StreamHandler(sys.stdout)
            ]
        )
        self.logger = logging.getLogger(__name__)
    
    def backup_database(self):
        """Database backup"""
        if not self.config['database']['enabled']:
            self.logger.info("Database backup is disabled")
            return False
        
        try:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_file = self.backup_root / 'database' / f'db_backup_{timestamp}.sql'
            
            db_config = self.config['database']
            
            # If using Docker container
            if db_config.get('docker_container'):
                cmd = [
                    'docker', 'exec', '-t', db_config['docker_container'],
                    'pg_dump', '-U', db_config['username'], db_config['database']
                ]
                
                with open(backup_file, 'w') as f:
                    result = subprocess.run(cmd, stdout=f, stderr=subprocess.PIPE, text=True)
                
                if result.returncode != 0:
                    self.logger.error(f"Database backup error: {result.stderr}")
                    return False
            
            # Direct connection case
            else:
                cmd = [
                    'pg_dump',
                    '-h', db_config['host'],
                    '-p', str(db_config['port']),
                    '-U', db_config['username'],
                    '-d', db_config['database'],
                    '-f', str(backup_file)
                ]
                
                env = os.environ.copy()
                env['PGPASSWORD'] = db_config['password']
                
                result = subprocess.run(cmd, env=env, capture_output=True, text=True)
                
                if result.returncode != 0:
                    self.logger.error(f"Database backup error: {result.stderr}")
                    return False
            
            # Compression
            if self.config['compression']['enabled']:
                self._compress_file(backup_file)
            
            self.logger.info(f"Database backup completed: {backup_file}")
            return True
            
        except Exception as e:
            self.logger.error(f"Database backup exception: {e}")
            return False
    
    def backup_files(self):
        """File backup"""
        if not self.config['files']['enabled']:
            self.logger.info("File backup is disabled")
            return False
        
        try:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_dir = self.backup_root / 'files' / f'files_backup_{timestamp}'
            backup_dir.mkdir(exist_ok=True)
            
            files_config = self.config['files']
            
            for directory in files_config['directories']:
                if os.path.exists(directory):
                    dest_dir = backup_dir / Path(directory).name
                    
                    # Copy directory (considering exclude patterns)
                    shutil.copytree(
                        directory, 
                        dest_dir,
                        ignore=shutil.ignore_patterns(*files_config.get('exclude_patterns', []))
                    )
                    
                    self.logger.info(f"Directory backup completed: {directory} -> {dest_dir}")
            
            # Create archive
            archive_file = backup_dir.with_suffix('.tar.gz')
            with tarfile.open(archive_file, 'w:gz') as tar:
                tar.add(backup_dir, arcname=backup_dir.name)
            
            # Delete original directory
            shutil.rmtree(backup_dir)
            
            self.logger.info(f"File backup completed: {archive_file}")
            return True
            
        except Exception as e:
            self.logger.error(f"File backup exception: {e}")
            return False
    
    def backup_configs(self):
        """Configuration file backup"""
        if not self.config['configs']['enabled']:
            self.logger.info("Configuration file backup is disabled")
            return False
        
        try:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_dir = self.backup_root / 'configs' / f'configs_backup_{timestamp}'
            backup_dir.mkdir(exist_ok=True)
            
            configs_config = self.config['configs']
            
            for config_file in configs_config['files']:
                if os.path.exists(config_file):
                    dest_file = backup_dir / Path(config_file).name
                    
                    # Exclude sensitive information if needed
                    if configs_config.get('exclude_sensitive', True) and config_file == '.env':
                        self._backup_env_file(config_file, dest_file)
                    else:
                        shutil.copy2(config_file, dest_file)
                    
                    self.logger.info(f"Configuration file backup: {config_file}")
            
            # Create archive
            archive_file = backup_dir.with_suffix('.tar.gz')
            with tarfile.open(archive_file, 'w:gz') as tar:
                tar.add(backup_dir, arcname=backup_dir.name)
            
            # Delete original directory
            shutil.rmtree(backup_dir)
            
            self.logger.info(f"Configuration file backup completed: {archive_file}")
            return True
            
        except Exception as e:
            self.logger.error(f"Configuration file backup exception: {e}")
            return False
    
    def _backup_env_file(self, source_file, dest_file):
        """Backup environment variable file (mask sensitive information)"""
        sensitive_keys = [
            'SECRET_KEY', 'ENCRYPTION_KEY',
            'STRIPE_SECRET_KEY', 'STRIPE_WEBHOOK_SECRET',
            'PAYPAL_CLIENT_SECRET', 'POSTGRES_PASSWORD',
            'ADMIN_PASSWORD', 'MAIL_PASSWORD'
        ]
        
        with open(source_file, 'r') as src, open(dest_file, 'w') as dst:
            for line in src:
                # Mask sensitive information
                masked_line = line
                for key in sensitive_keys:
                    if line.startswith(f'{key}='):
                        masked_line = f'{key}=***MASKED***\n'
                        break
                dst.write(masked_line)
    
    def _compress_file(self, file_path):
        """File compression"""
        if self.config['compression']['algorithm'] == 'gzip':
            compressed_file = f"{file_path}.gz"
            with open(file_path, 'rb') as f_in:
                with tarfile.open(compressed_file, 'w:gz') as tar:
                    tarinfo = tarfile.TarInfo(name=file_path.name)
                    tarinfo.size = file_path.stat().st_size
                    tar.addfile(tarinfo, f_in)
            
            # Delete original file
            os.remove(file_path)
            self.logger.info(f"File compressed: {compressed_file}")
    
    def cleanup_old_backups(self):
        """Delete old backups"""
        try:
            retention_days = self.config.get('retention_days', 30)
            cutoff_date = datetime.now() - timedelta(days=retention_days)
            
            deleted_count = 0
            for backup_type in ['database', 'files', 'configs', 'logs']:
                backup_dir = self.backup_root / backup_type
                
                if backup_dir.exists():
                    for backup_file in backup_dir.iterdir():
                        if backup_file.is_file():
                            file_mtime = datetime.fromtimestamp(backup_file.stat().st_mtime)
                            if file_mtime < cutoff_date:
                                backup_file.unlink()
                                deleted_count += 1
                                self.logger.info(f"Deleted old backup: {backup_file}")
            
            self.logger.info(f"Cleanup completed: {deleted_count} files deleted")
            return True
            
        except Exception as e:
            self.logger.error(f"Cleanup error: {e}")
            return False
    
    def full_backup(self):
        """Full backup"""
        self.logger.info("Starting full backup")
        start_time = time.time()
        
        results = {
            'database': self.backup_database(),
            'files': self.backup_files(),
            'configs': self.backup_configs(),
            'cleanup': self.cleanup_old_backups()
        }
        
        end_time = time.time()
        duration = end_time - start_time
        
        success_count = sum(results.values())
        total_count = len(results)
        
        if success_count == total_count:
            self.logger.info(f"Full backup successful ({duration:.2f} seconds)")
            self._send_notification("Success", f"Full backup completed successfully (execution time: {duration:.2f} seconds)")
        else:
            self.logger.error(f"Full backup partially failed ({success_count}/{total_count})")
            self._send_notification("Partial Failure", f"Backup partially failed ({success_count}/{total_count})")
        
        return results
    
    def _send_notification(self, status, message):
        """Send notification"""
        if not self.config['notifications']['enabled']:
            return
        
        try:
            # Email notification
            email = self.config['notifications'].get('email')
            if email and shutil.which('mail'):
                subprocess.run([
                    'mail', '-s', f'[PDF-PayPal-Stripe] Backup {status}', email
                ], input=message, text=True)
            
            # Slack notification
            slack_webhook = self.config['notifications'].get('slack_webhook')
            if slack_webhook:
                import requests
                payload = {
                    'text': f'[PDF-PayPal-Stripe] Backup {status}: {message}'
                }
                requests.post(slack_webhook, json=payload)
                
        except Exception as e:
            self.logger.error(f"Notification sending error: {e}")
    
    def restore_database(self, backup_file):
        """Restore database"""
        try:
            if not os.path.exists(backup_file):
                self.logger.error(f"Backup file not found: {backup_file}")
                return False
            
            db_config = self.config['database']
            
            # If using Docker container
            if db_config.get('docker_container'):
                cmd = [
                    'docker', 'exec', '-i', db_config['docker_container'],
                    'psql', '-U', db_config['username'], '-d', db_config['database']
                ]
                
                with open(backup_file, 'r') as f:
                    result = subprocess.run(cmd, stdin=f, capture_output=True, text=True)
                
                if result.returncode != 0:
                    self.logger.error(f"Database restore error: {result.stderr}")
                    return False
            
            self.logger.info(f"Database restore completed: {backup_file}")
            return True
            
        except Exception as e:
            self.logger.error(f"Database restore exception: {e}")
            return False
    
    def list_backups(self):
        """List backups"""
        backups = {}
        
        for backup_type in ['database', 'files', 'configs']:
            backup_dir = self.backup_root / backup_type
            backups[backup_type] = []
            
            if backup_dir.exists():
                for backup_file in sorted(backup_dir.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
                    if backup_file.is_file():
                        file_info = {
                            'name': backup_file.name,
                            'path': str(backup_file),
                            'size': backup_file.stat().st_size,
                            'created': datetime.fromtimestamp(backup_file.stat().st_mtime).isoformat()
                        }
                        backups[backup_type].append(file_info)
        
        return backups


def main():
    """Main execution function"""
    parser = argparse.ArgumentParser(description='PDF-PayPal-Stripe Backup Management System')
    parser.add_argument('command', choices=['backup', 'cleanup', 'list', 'restore', 'schedule'],
                       help='Command to execute')
    parser.add_argument('--config', default='backup_config.json',
                       help='Configuration file path')
    parser.add_argument('--file', help='Backup file to restore (for restore command)')
    
    args = parser.parse_args()
    
    backup_manager = BackupManager(args.config)
    
    if args.command == 'backup':
        backup_manager.full_backup()
    
    elif args.command == 'cleanup':
        backup_manager.cleanup_old_backups()
    
    elif args.command == 'list':
        backups = backup_manager.list_backups()
        for backup_type, files in backups.items():
            print(f"\n{backup_type.upper()} Backups:")
            for file_info in files:
                print(f"  {file_info['name']} ({file_info['size']} bytes) - {file_info['created']}")
    
    elif args.command == 'restore':
        if not args.file:
            print("Please specify the file to restore with --file")
            return
        backup_manager.restore_database(args.file)
    
    elif args.command == 'schedule':
        # Scheduled execution
        schedule.every().day.at("02:00").do(backup_manager.full_backup)
        schedule.every().week.do(backup_manager.cleanup_old_backups)
        
        print("Backup scheduler started...")
        print("- Full backup daily at 02:00")
        print("- Weekly cleanup")
        
        while True:
            schedule.run_pending()
            time.sleep(60)


if __name__ == '__main__':
    main()
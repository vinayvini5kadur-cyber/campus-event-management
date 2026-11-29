import os
from dotenv import load_dotenv

# Load variables from .env if present
load_dotenv()

class Config:
    # Secret Key for session signing
    SECRET_KEY = os.getenv('SECRET_KEY', 'default-college-project-secret-key-change-in-production')
    
    # Environment & Port
    FLASK_ENV = os.getenv('FLASK_ENV', 'production')
    PORT = int(os.getenv('PORT', 5000))
    
    # Primary Production Database: PostgreSQL (Render, Neon, Supabase, etc.)
    DATABASE_URL = os.getenv('DATABASE_URL')
    if DATABASE_URL and DATABASE_URL.startswith('postgres://'):
        # Fix Render legacy postgres:// prefix for SQLAlchemy / psycopg2
        DATABASE_URL = DATABASE_URL.replace('postgres://', 'postgresql://', 1)

    # Secondary Database: MySQL Settings (Local XAMPP / WAMP / Remote MySQL)
    DB_HOST = os.getenv('DB_HOST', 'localhost')
    DB_PORT = int(os.getenv('DB_PORT', 3306))
    DB_USER = os.getenv('DB_USER', 'root')
    DB_PASSWORD = os.getenv('DB_PASSWORD', '')
    DB_NAME = os.getenv('DB_NAME', 'Campus_Event_DB')
    
    # Fallback to SQLite if neither PostgreSQL nor MySQL is configured
    USE_SQLITE_FALLBACK = os.getenv('USE_SQLITE_FALLBACK', 'True').lower() in ('true', '1', 'yes')
    SQLITE_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'campus_events.db')
    
    # Upload and static folders
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    QR_FOLDER = os.path.join(BASE_DIR, 'static', 'qr_codes')

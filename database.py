"""
Database connection and utility module for Campus Event Management System.
Seamlessly supports:
1. PostgreSQL (Render, Neon, Supabase, AWS RDS, Heroku) via DATABASE_URL
2. MySQL with InnoDB storage engine (Local XAMPP / WAMP / Remote MySQL)
3. SQLite intelligent fallback for local viva and development mode.
"""

import os
import re
import sqlite3
import datetime
from config import Config

# Global variable to track active DB engine: 'postgresql', 'mysql', or 'sqlite'
DB_ENGINE = "sqlite"
_CHECKED = False
_AVAILABLE_ENGINE = None
_DB_INITIALIZED = False

def _parse_sql_statements(sql_text):
    """Strip line comments (`-- ...`) and split an SQL script into executable statements."""
    cleaned_lines = []
    for line in sql_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith('--'):
            continue
        cleaned_lines.append(line)
    cleaned_sql = '\n'.join(cleaned_lines)
    return [stmt.strip() for stmt in cleaned_sql.split(';') if stmt.strip()]

def get_postgres_connection():
    """Establish and return a connection to PostgreSQL server."""
    import psycopg2
    import psycopg2.extras
    return psycopg2.connect(Config.DATABASE_URL, connect_timeout=10)

def get_mysql_connection():
    """Establish and return a connection to MySQL server."""
    import mysql.connector
    return mysql.connector.connect(
        host=Config.DB_HOST,
        port=Config.DB_PORT,
        user=Config.DB_USER,
        password=Config.DB_PASSWORD,
        database=Config.DB_NAME,
        connection_timeout=2,
        autocommit=False
    )

def get_sqlite_connection():
    """Establish and return a SQLite connection for fallback/offline mode."""
    conn = sqlite3.connect(Config.SQLITE_DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

def get_db():
    """
    Returns an active database connection.
    Priority order:
    1. PostgreSQL (strictly used whenever DATABASE_URL is configured)
    2. MySQL (if DB_HOST is reachable)
    3. SQLite (fallback file-based database for local development)
    Caches local MySQL/SQLite availability to avoid network timeouts on subsequent requests.
    """
    global DB_ENGINE, _CHECKED, _AVAILABLE_ENGINE

    # When DATABASE_URL is set (e.g. Render production), always connect to PostgreSQL
    if Config.DATABASE_URL:
        DB_ENGINE = "postgresql"
        _AVAILABLE_ENGINE = "postgresql"
        _CHECKED = True
        return get_postgres_connection()

    if not _CHECKED:
        _CHECKED = True

        # 2. Attempt MySQL if configured
        try:
            conn = get_mysql_connection()
            _AVAILABLE_ENGINE = "mysql"
            DB_ENGINE = "mysql"
            return conn
        except Exception:
            pass

        # 3. Fallback to SQLite
        if Config.USE_SQLITE_FALLBACK:
            _AVAILABLE_ENGINE = "sqlite"
            DB_ENGINE = "sqlite"
            return get_sqlite_connection()
        else:
            raise ConnectionError("No supported database server could be reached.")

    if _AVAILABLE_ENGINE == "mysql":
        try:
            DB_ENGINE = "mysql"
            return get_mysql_connection()
        except Exception as e:
            if Config.USE_SQLITE_FALLBACK:
                DB_ENGINE = "sqlite"
                return get_sqlite_connection()
            raise e

    else:
        DB_ENGINE = "sqlite"
        return get_sqlite_connection()

def adapt_query(query):
    """Adapts query syntax across SQLite, MySQL, and PostgreSQL."""
    if DB_ENGINE == "sqlite":
        return query.replace('%s', '?')
    if DB_ENGINE == "postgresql":
        # Make LIKE case-insensitive on PostgreSQL just like MySQL/SQLite
        return re.sub(r'\bLIKE\b', 'ILIKE', query)
    return query

def query_db(query, args=(), one=False):
    """
    Executes a SELECT query and returns results as a list of dictionaries (or a single dict).
    Uses parameterized queries across PostgreSQL, MySQL, and SQLite.
    """
    conn = get_db()
    try:
        adapted_sql = adapt_query(query)

        if DB_ENGINE == "postgresql":
            import psycopg2.extras
            cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            cursor.execute(adapted_sql, args)
            rows = cursor.fetchall()
            rv = [dict(row) for row in rows]
            cursor.close()

        elif DB_ENGINE == "mysql":
            cursor = conn.cursor(dictionary=True)
            cursor.execute(adapted_sql, args)
            rv = cursor.fetchall()
            cursor.close()

        else:
            cursor = conn.cursor()
            cursor.execute(adapted_sql, args)
            rows = cursor.fetchall()
            rv = [dict(row) for row in rows]
            cursor.close()

        conn.close()
        return (rv[0] if rv else None) if one else rv
    except Exception as e:
        try:
            conn.close()
        except Exception:
            pass
        raise e

def execute_db(query, args=(), commit=True):
    """
    Executes an INSERT, UPDATE, or DELETE query.
    Returns the lastrowid or affected primary key ID.
    Supports PostgreSQL RETURNING clause automatically.
    """
    conn = get_db()
    try:
        adapted_sql = adapt_query(query)
        last_id = None

        if DB_ENGINE == "postgresql":
            cursor = conn.cursor()
            q_clean = adapted_sql.strip().rstrip(';')

            # If inserting into known table without RETURNING, append RETURNING to capture ID
            is_insert = q_clean.upper().startswith("INSERT INTO")
            if is_insert and "RETURNING" not in q_clean.upper():
                match = re.search(r"INSERT\s+INTO\s+(\w+)", q_clean, re.IGNORECASE)
                if match:
                    tbl = match.group(1).upper()
                    pk_map = {
                        'USERS': 'user_id',
                        'EVENTS': 'event_id',
                        'REGISTRATIONS': 'registration_id',
                        'ATTENDANCE': 'attendance_id',
                        'ORGANIZER_REQUESTS': 'request_id'
                    }
                    pk = pk_map.get(tbl)
                    if pk:
                        q_clean = f"{q_clean} RETURNING {pk}"
                        cursor.execute(q_clean, args)
                        row = cursor.fetchone()
                        if row:
                            last_id = row[0]
                        if commit:
                            conn.commit()
                        cursor.close()
                        conn.close()
                        return last_id

            cursor.execute(q_clean, args)
            if commit:
                conn.commit()
            cursor.close()

        elif DB_ENGINE == "mysql":
            cursor = conn.cursor()
            cursor.execute(adapted_sql, args)
            if commit:
                conn.commit()
            last_id = cursor.lastrowid
            cursor.close()

        else:
            cursor = conn.cursor()
            cursor.execute(adapted_sql, args)
            if commit:
                conn.commit()
            last_id = cursor.lastrowid
            cursor.close()

        conn.close()
        return last_id
    except Exception as e:
        if commit:
            try:
                conn.rollback()
            except Exception:
                pass
        try:
            conn.close()
        except Exception:
            pass
        raise e

def ensure_db_initialized():
    """
    Safely ensures database schema is initialized before handling requests.
    Returns True if initialized (fast O(1) after first success), False otherwise.
    """
    global _DB_INITIALIZED
    if _DB_INITIALIZED:
        return True
    return init_db()

def init_db():
    """
    Initializes the database schema and seeds initial accounts/events safely (idempotent).
    Never drops, truncates, or overwrites existing tables or records.
    Can be run from CLI, on startup, or before handling requests.
    """
    global DB_ENGINE, _DB_INITIALIZED
    conn = get_db()
    base_dir = os.path.dirname(os.path.abspath(__file__))

    print(f"[*] Initializing Campus Event Management Database using engine: {DB_ENGINE.upper()}...")

    if DB_ENGINE == "postgresql":
        cursor = conn.cursor()
        lock_acquired = False
        try:
            # Advisory lock prevents race conditions when multiple Gunicorn workers boot together
            cursor.execute("SELECT pg_advisory_lock(748291);")
            lock_acquired = True

            schema_path = os.path.join(base_dir, 'schema_postgres.sql')
            with open(schema_path, 'r', encoding='utf-8') as f:
                schema_sql = f.read()

            statements = _parse_sql_statements(schema_sql)
            for stmt in statements:
                cursor.execute(stmt)
            conn.commit()

            # Seed default demo accounts only if USERS table is completely empty
            cursor.execute("SELECT COUNT(*) FROM USERS;")
            user_count = cursor.fetchone()[0]
            if user_count == 0:
                from werkzeug.security import generate_password_hash
                default_hash = generate_password_hash('password123')
                admin_hash = generate_password_hash('admin123')

                cursor.execute(
                    """INSERT INTO USERS (name, email, password_hash, role, department, is_approved)
                       VALUES (%s, %s, %s, %s, %s, %s)
                       ON CONFLICT (email) DO NOTHING""",
                    ('System Administrator', 'admin@campus.edu', admin_hash, 'Admin', 'Administration', True)
                )
                cursor.execute(
                    """INSERT INTO USERS (name, email, password_hash, role, department, is_approved)
                       VALUES (%s, %s, %s, %s, %s, %s)
                       ON CONFLICT (email) DO NOTHING""",
                    ('Dr. Ramesh Sharma', 'organizer@campus.edu', default_hash, 'Organizer', 'Computer Science', True)
                )
                cursor.execute(
                    """INSERT INTO USERS (name, email, password_hash, role, department, is_approved)
                       VALUES (%s, %s, %s, %s, %s, %s)
                       ON CONFLICT (email) DO NOTHING""",
                    ('Aarav Patel', 'student@campus.edu', default_hash, 'Student', 'Computer Science', True)
                )

                # Seed sample events only if EVENTS table is also empty
                cursor.execute("SELECT COUNT(*) FROM EVENTS;")
                event_count = cursor.fetchone()[0]
                if event_count == 0:
                    cursor.execute("SELECT user_id FROM USERS WHERE email = %s", ('organizer@campus.edu',))
                    org_row = cursor.fetchone()
                    if org_row:
                        organizer_id = org_row[0]
                        cursor.execute(
                            """INSERT INTO EVENTS (created_by, title, description, category, date, time, venue, capacity, status)
                               VALUES (%s, 'HackNova: 24-Hour National Hackathon',
                                       'Join the most awaited annual hackathon of the CSE department! Build innovative software and hardware prototypes with mentorship from top industry experts.',
                                       'Technical', CURRENT_DATE + INTERVAL '7 days', '09:00:00', 'APJ Abdul Kalam Auditorium', 120, 'Open')""",
                            (organizer_id,)
                        )
                        cursor.execute(
                            """INSERT INTO EVENTS (created_by, title, description, category, date, time, venue, capacity, status)
                               VALUES (%s, 'Workshop on AI & Generative Models',
                                       'A comprehensive hands-on workshop covering Large Language Models, PyTorch basics, and building practical GenAI applications for engineering projects.',
                                       'Workshop', CURRENT_DATE + INTERVAL '12 days', '14:00:00', 'Lab 3, CSE Block', 60, 'Open')""",
                            (organizer_id,)
                        )
                        cursor.execute(
                            """INSERT INTO EVENTS (created_by, title, description, category, date, time, venue, capacity, status)
                               VALUES (%s, 'TechnoFest 2026: Annual Tech Symposium',
                                       'Showcase your technical paper presentations, coding sprints, robotics arena, and gaming tournaments. Cash prizes worth Rs. 50,000 to be won!',
                                       'Cultural & Tech', CURRENT_DATE + INTERVAL '20 days', '10:00:00', 'Main Campus Ground', 300, 'Open')""",
                            (organizer_id,)
                        )
                conn.commit()

            _DB_INITIALIZED = True
            print("[+] PostgreSQL schema initialized successfully.")
            return True
        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            print(f"[-] PostgreSQL initialization error: {e}")
            return False
        finally:
            if lock_acquired:
                try:
                    cursor.execute("SELECT pg_advisory_unlock(748291);")
                except Exception:
                    pass
            try:
                cursor.close()
                conn.close()
            except Exception:
                pass

    elif DB_ENGINE == "mysql":
        try:
            schema_path = os.path.join(base_dir, 'schema.sql')
            cursor = conn.cursor()
            with open(schema_path, 'r', encoding='utf-8') as f:
                schema_sql = f.read()

            for stmt in _parse_sql_statements(schema_sql):
                try:
                    cursor.execute(stmt)
                except Exception as err:
                    if 'Duplicate entry' not in str(err):
                        pass
            conn.commit()
            cursor.close()
            conn.close()
            _DB_INITIALIZED = True
            print("[+] MySQL schema initialized successfully.")
            return True
        except Exception as e:
            print(f"[-] MySQL initialization error: {e}")
            conn.close()
            return False

    else:
        # SQLite fallback schema creation
        try:
            cursor = conn.cursor()
            cursor.execute('''
            CREATE TABLE IF NOT EXISTS USERS (
                user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT CHECK(role IN ('Student', 'Organizer', 'Admin')) NOT NULL DEFAULT 'Student',
                department TEXT DEFAULT 'Computer Science',
                phone TEXT DEFAULT NULL,
                is_approved INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            ''')
            cursor.execute('''
            CREATE TABLE IF NOT EXISTS EVENTS (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_by INTEGER NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                category TEXT DEFAULT 'Technical',
                date DATE NOT NULL,
                time TIME NOT NULL,
                venue TEXT NOT NULL,
                capacity INTEGER NOT NULL,
                status TEXT CHECK(status IN ('Open', 'Closed', 'Cancelled', 'Completed')) DEFAULT 'Open',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (created_by) REFERENCES USERS (user_id) ON DELETE CASCADE
            );
            ''')
            cursor.execute('''
            CREATE TABLE IF NOT EXISTS REGISTRATIONS (
                registration_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                event_id INTEGER NOT NULL,
                registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                status TEXT CHECK(status IN ('Confirmed', 'Cancelled')) DEFAULT 'Confirmed',
                qr_token TEXT NOT NULL UNIQUE,
                FOREIGN KEY (user_id) REFERENCES USERS (user_id) ON DELETE CASCADE,
                FOREIGN KEY (event_id) REFERENCES EVENTS (event_id) ON DELETE CASCADE,
                UNIQUE (user_id, event_id)
            );
            ''')
            cursor.execute('''
            CREATE TABLE IF NOT EXISTS ATTENDANCE (
                attendance_id INTEGER PRIMARY KEY AUTOINCREMENT,
                registration_id INTEGER NOT NULL UNIQUE,
                attendance_status TEXT CHECK(attendance_status IN ('Present', 'Absent')) DEFAULT 'Present',
                marked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                marked_by INTEGER NULL,
                FOREIGN KEY (registration_id) REFERENCES REGISTRATIONS (registration_id) ON DELETE CASCADE,
                FOREIGN KEY (marked_by) REFERENCES USERS (user_id) ON DELETE SET NULL
            );
            ''')
            cursor.execute('''
            CREATE TABLE IF NOT EXISTS ORGANIZER_REQUESTS (
                request_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                department TEXT DEFAULT 'Computer Science',
                status TEXT CHECK(status IN ('Pending', 'Approved', 'Rejected')) NOT NULL DEFAULT 'Pending',
                reviewed_by INTEGER NULL,
                reviewed_at TIMESTAMP DEFAULT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (reviewed_by) REFERENCES USERS (user_id) ON DELETE SET NULL
            );
            ''')

            # Seed sample users if empty
            cursor.execute("SELECT COUNT(*) as cnt FROM USERS;")
            if cursor.fetchone()[0] == 0:
                from werkzeug.security import generate_password_hash
                default_hash = generate_password_hash('password123')
                admin_hash = generate_password_hash('admin123')

                cursor.execute(
                    "INSERT INTO USERS (name, email, password_hash, role, department, is_approved) VALUES (?, ?, ?, ?, ?, ?)",
                    ('System Administrator', 'admin@campus.edu', admin_hash, 'Admin', 'Administration', 1)
                )
                cursor.execute(
                    "INSERT INTO USERS (name, email, password_hash, role, department, is_approved) VALUES (?, ?, ?, ?, ?, ?)",
                    ('Dr. Ramesh Sharma', 'organizer@campus.edu', default_hash, 'Organizer', 'Computer Science', 1)
                )
                cursor.execute(
                    "INSERT INTO USERS (name, email, password_hash, role, department, is_approved) VALUES (?, ?, ?, ?, ?, ?)",
                    ('Aarav Patel', 'student@campus.edu', default_hash, 'Student', 'Computer Science', 1)
                )

                cursor.execute(
                    """INSERT INTO EVENTS (created_by, title, description, category, date, time, venue, capacity, status)
                       VALUES (?, ?, ?, ?, DATE('now', '+7 days'), '09:00:00', ?, ?, ?)""",
                    (2, 'HackNova: 24-Hour National Hackathon', 
                     'Join the most awaited annual hackathon of the CSE department! Build innovative software and hardware prototypes with mentorship from top industry experts.', 
                     'Technical', 'APJ Abdul Kalam Auditorium', 120, 'Open')
                )
                cursor.execute(
                    """INSERT INTO EVENTS (created_by, title, description, category, date, time, venue, capacity, status)
                       VALUES (?, ?, ?, ?, DATE('now', '+12 days'), '14:00:00', ?, ?, ?)""",
                    (2, 'Workshop on AI & Generative Models', 
                     'A comprehensive hands-on workshop covering Large Language Models, PyTorch basics, and building practical GenAI applications for engineering projects.', 
                     'Workshop', 'Lab 3, CSE Block', 60, 'Open')
                )
                cursor.execute(
                    """INSERT INTO EVENTS (created_by, title, description, category, date, time, venue, capacity, status)
                       VALUES (?, ?, ?, ?, DATE('now', '+20 days'), '10:00:00', ?, ?, ?)""",
                    (2, 'TechnoFest 2026: Annual Tech Symposium', 
                     'Showcase your technical paper presentations, coding sprints, robotics arena, and gaming tournaments. Cash prizes worth Rs. 50,000 to be won!', 
                     'Cultural & Tech', 'Main Campus Ground', 300, 'Open')
                )

            conn.commit()
            cursor.close()
            conn.close()
            _DB_INITIALIZED = True
            print("[+] SQLite schema initialized successfully.")
            return True
        except Exception as e:
            print(f"[-] SQLite initialization error: {e}")
            conn.close()
            return False

if __name__ == '__main__':
    init_db()

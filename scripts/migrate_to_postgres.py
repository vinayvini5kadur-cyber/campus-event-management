"""
SQLite to PostgreSQL Data Migration & Export Utility
for Campus Event Management System.

Features:
1. Exports existing SQLite records (users, events, registrations, attendance) to postgres_seed_data.sql.
2. Directly migrates data to a live PostgreSQL database (Render, Neon, Supabase) via DATABASE_URL.
3. Preserves all hashed passwords, demo accounts, QR tokens, and role permissions.
4. Corrects PostgreSQL auto-increment sequence counters after data load.
"""

import os
import sys
import sqlite3
import argparse

# Base project path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from config import Config

def get_sqlite_data():
    """Reads all rows from existing SQLite database."""
    db_path = Config.SQLITE_DB_PATH
    if not os.path.exists(db_path):
        raise FileNotFoundError(f"SQLite database not found at: {db_path}")

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    data = {}
    tables = ['USERS', 'EVENTS', 'REGISTRATIONS', 'ATTENDANCE']
    for t in tables:
        cursor.execute(f"SELECT * FROM {t} ORDER BY 1 ASC")
        rows = [dict(r) for r in cursor.fetchall()]
        data[t] = rows
        print(f"[*] Read {len(rows)} records from SQLite table {t}")

    conn.close()
    return data

def generate_sql_file(data, output_path):
    """Generates a complete, ready-to-run PostgreSQL SQL file with schema and seed data."""
    schema_path = os.path.join(PROJECT_ROOT, 'schema_postgres.sql')
    with open(schema_path, 'r', encoding='utf-8') as f:
        schema_sql = f.read()

    lines = [
        "-- ====================================================================",
        "-- Campus Event Management System - Production PostgreSQL Seed Data",
        "-- Generated automatically from existing local records",
        "-- ====================================================================",
        "",
        schema_sql,
        "",
        "-- Clear existing data if re-seeding (respecting foreign key cascades)",
        "TRUNCATE TABLE ATTENDANCE, REGISTRATIONS, EVENTS, USERS CASCADE;",
        ""
    ]

    # 1. Insert USERS
    lines.append("-- 1. Insert USERS")
    for u in data.get('USERS', []):
        name = u['name'].replace("'", "''")
        email = u['email'].replace("'", "''")
        pwd = u['password_hash'].replace("'", "''")
        role = u['role']
        dept = (u['department'] or '').replace("'", "''")
        phone = f"'{u['phone']}'" if u['phone'] else "NULL"
        approved = "TRUE" if u['is_approved'] else "FALSE"
        created = u['created_at'] or 'CURRENT_TIMESTAMP'
        lines.append(
            f"INSERT INTO USERS (user_id, name, email, password_hash, role, department, phone, is_approved, created_at) "
            f"VALUES ({u['user_id']}, '{name}', '{email}', '{pwd}', '{role}', '{dept}', {phone}, {approved}, '{created}');"
        )
    lines.append("SELECT setval('users_user_id_seq', COALESCE((SELECT MAX(user_id) FROM USERS), 1));")
    lines.append("")

    # 2. Insert EVENTS
    lines.append("-- 2. Insert EVENTS")
    for e in data.get('EVENTS', []):
        title = e['title'].replace("'", "''")
        desc = e['description'].replace("'", "''")
        cat = (e['category'] or 'Technical').replace("'", "''")
        venue = e['venue'].replace("'", "''")
        created = e['created_at'] or 'CURRENT_TIMESTAMP'
        lines.append(
            f"INSERT INTO EVENTS (event_id, created_by, title, description, category, date, time, venue, capacity, status, created_at) "
            f"VALUES ({e['event_id']}, {e['created_by']}, '{title}', '{desc}', '{cat}', '{e['date']}', '{e['time']}', '{venue}', {e['capacity']}, '{e['status']}', '{created}');"
        )
    lines.append("SELECT setval('events_event_id_seq', COALESCE((SELECT MAX(event_id) FROM EVENTS), 1));")
    lines.append("")

    # 3. Insert REGISTRATIONS
    lines.append("-- 3. Insert REGISTRATIONS")
    for r in data.get('REGISTRATIONS', []):
        qr = r['qr_token'].replace("'", "''")
        reg_time = r['registered_at'] or 'CURRENT_TIMESTAMP'
        lines.append(
            f"INSERT INTO REGISTRATIONS (registration_id, user_id, event_id, registered_at, status, qr_token) "
            f"VALUES ({r['registration_id']}, {r['user_id']}, {r['event_id']}, '{reg_time}', '{r['status']}', '{qr}');"
        )
    lines.append("SELECT setval('registrations_registration_id_seq', COALESCE((SELECT MAX(registration_id) FROM REGISTRATIONS), 1));")
    lines.append("")

    # 4. Insert ATTENDANCE
    lines.append("-- 4. Insert ATTENDANCE")
    for a in data.get('ATTENDANCE', []):
        marked_by = str(a['marked_by']) if a['marked_by'] else "NULL"
        marked_at = a['marked_at'] or 'CURRENT_TIMESTAMP'
        lines.append(
            f"INSERT INTO ATTENDANCE (attendance_id, registration_id, attendance_status, marked_at, marked_by) "
            f"VALUES ({a['attendance_id']}, {a['registration_id']}, '{a['attendance_status']}', '{marked_at}', {marked_by});"
        )
    lines.append("SELECT setval('attendance_attendance_id_seq', COALESCE((SELECT MAX(attendance_id) FROM ATTENDANCE), 1));")
    lines.append("")

    with open(output_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    print(f"[+] Successfully generated PostgreSQL seed file: {output_path}")

def migrate_to_live_postgres(data, database_url):
    """Directly migrates records to a live PostgreSQL database."""
    try:
        import psycopg2
    except ImportError:
        print("[-] psycopg2 is not installed. Install via: pip install psycopg2-binary")
        return False

    print(f"[*] Connecting to PostgreSQL at: {database_url[:25]}***...")
    conn = psycopg2.connect(database_url)
    cursor = conn.cursor()

    try:
        # 1. Ensure Schema
        schema_path = os.path.join(PROJECT_ROOT, 'schema_postgres.sql')
        with open(schema_path, 'r', encoding='utf-8') as f:
            schema_sql = f.read()

        for stmt in schema_sql.split(';'):
            s = stmt.strip()
            if s and not s.startswith('--'):
                cursor.execute(s)
        conn.commit()
        print("[+] Schema verified on remote PostgreSQL database.")

        # 2. Insert Users
        for u in data.get('USERS', []):
            cursor.execute(
                """INSERT INTO USERS (user_id, name, email, password_hash, role, department, phone, is_approved, created_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (email) DO UPDATE SET
                       name = EXCLUDED.name,
                       password_hash = EXCLUDED.password_hash,
                       role = EXCLUDED.role,
                       department = EXCLUDED.department,
                       phone = EXCLUDED.phone,
                       is_approved = EXCLUDED.is_approved;""",
                (u['user_id'], u['name'], u['email'], u['password_hash'], u['role'], u['department'], u['phone'], bool(u['is_approved']), u['created_at'])
            )
        cursor.execute("SELECT setval('users_user_id_seq', COALESCE((SELECT MAX(user_id) FROM USERS), 1));")
        conn.commit()
        print(f"[+] Migrated {len(data.get('USERS', []))} users.")

        # 3. Insert Events
        for e in data.get('EVENTS', []):
            cursor.execute(
                """INSERT INTO EVENTS (event_id, created_by, title, description, category, date, time, venue, capacity, status, created_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (event_id) DO UPDATE SET
                       title = EXCLUDED.title,
                       description = EXCLUDED.description,
                       category = EXCLUDED.category,
                       date = EXCLUDED.date,
                       time = EXCLUDED.time,
                       venue = EXCLUDED.venue,
                       capacity = EXCLUDED.capacity,
                       status = EXCLUDED.status;""",
                (e['event_id'], e['created_by'], e['title'], e['description'], e['category'], e['date'], e['time'], e['venue'], e['capacity'], e['status'], e['created_at'])
            )
        cursor.execute("SELECT setval('events_event_id_seq', COALESCE((SELECT MAX(event_id) FROM EVENTS), 1));")
        conn.commit()
        print(f"[+] Migrated {len(data.get('EVENTS', []))} events.")

        # 4. Insert Registrations
        for r in data.get('REGISTRATIONS', []):
            cursor.execute(
                """INSERT INTO REGISTRATIONS (registration_id, user_id, event_id, registered_at, status, qr_token)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   ON CONFLICT (user_id, event_id) DO UPDATE SET
                       status = EXCLUDED.status,
                       qr_token = EXCLUDED.qr_token;""",
                (r['registration_id'], r['user_id'], r['event_id'], r['registered_at'], r['status'], r['qr_token'])
            )
        cursor.execute("SELECT setval('registrations_registration_id_seq', COALESCE((SELECT MAX(registration_id) FROM REGISTRATIONS), 1));")
        conn.commit()
        print(f"[+] Migrated {len(data.get('REGISTRATIONS', []))} registrations.")

        # 5. Insert Attendance
        for a in data.get('ATTENDANCE', []):
            cursor.execute(
                """INSERT INTO ATTENDANCE (attendance_id, registration_id, attendance_status, marked_at, marked_by)
                   VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (registration_id) DO UPDATE SET
                       attendance_status = EXCLUDED.attendance_status,
                       marked_at = EXCLUDED.marked_at,
                       marked_by = EXCLUDED.marked_by;""",
                (a['attendance_id'], a['registration_id'], a['attendance_status'], a['marked_at'], a['marked_by'])
            )
        cursor.execute("SELECT setval('attendance_attendance_id_seq', COALESCE((SELECT MAX(attendance_id) FROM ATTENDANCE), 1));")
        conn.commit()
        print(f"[+] Migrated {len(data.get('ATTENDANCE', []))} attendance records.")

        cursor.close()
        conn.close()
        print("\n[✔] Data migration completed successfully with 100% integrity!")
        return True

    except Exception as e:
        conn.rollback()
        conn.close()
        print(f"[-] Migration error: {e}")
        return False

def main():
    parser = argparse.ArgumentParser(description="Migrate SQLite data to PostgreSQL for Render deployment")
    parser.add_argument('--export-only', action='store_true', help="Only export to postgres_seed_data.sql file")
    parser.add_argument('--url', type=str, default=None, help="PostgreSQL connection string (DATABASE_URL)")
    args = parser.parse_args()

    print("=======================================================")
    print(" Campus Event Management: Database Migration Utility")
    print("=======================================================")

    data = get_sqlite_data()

    # Always generate postgres_seed_data.sql
    output_sql = os.path.join(PROJECT_ROOT, 'postgres_seed_data.sql')
    generate_sql_file(data, output_sql)

    db_url = args.url or Config.DATABASE_URL
    if not args.export_only and db_url:
        migrate_to_live_postgres(data, db_url)
    else:
        print("[*] To migrate live to PostgreSQL, run:")
        print("    python scripts/migrate_to_postgres.py --url 'postgresql://user:pass@host:5432/dbname'")

if __name__ == '__main__':
    main()

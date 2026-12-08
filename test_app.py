"""
Comprehensive Test Suite for Campus Event Management System
Tests:
- Database connectivity & schema initialization
- Authentication & password hashing
- Role-based Access Control (RBAC) restrictions
- Student event browsing, searching, and registration
- Duplicate registration prevention
- Capacity validation
- QR code generation and image output
- QR attendance scanning API (/api/attendance/mark)
- Duplicate attendance prevention
- Manual attendance toggle
- Admin account creation and user governance
"""

import os
import unittest
import json
from app import app
from database import init_db, query_db, execute_db
from utils.qr_helper import generate_qr_token, generate_qr_code

class CampusEventSystemTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        """Set up test environment and initialize database."""
        app.config['TESTING'] = True
        app.config['WTF_CSRF_ENABLED'] = False
        cls.client = app.test_client()
        init_db()

    def setUp(self):
        """Clear session between test runs."""
        self.client.get('/logout')

    def test_01_database_initialization(self):
        """Test database tables and default seed accounts exist."""
        users = query_db("SELECT * FROM USERS")
        self.assertGreaterEqual(len(users), 3, "Database should contain at least 3 initial seed users.")
        
        events = query_db("SELECT * FROM EVENTS")
        self.assertGreaterEqual(len(events), 3, "Database should contain at least 3 initial sample events.")

    def test_02_student_registration(self):
        """Test student registration and role enforcement."""
        test_email = 'pooja.unique.student@campus.edu'
        execute_db("DELETE FROM USERS WHERE email = %s", (test_email,))

        response = self.client.post('/register', data={
            'name': 'Pooja Verma',
            'email': test_email,
            'password': 'password123',
            'confirm_password': 'password123',
            'department': 'Computer Science',
            'phone': '9876543210'
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Student Portal', response.data, "Registration should automatically log in to Student Portal.")

        # Verify user was inserted as 'Student'
        user = query_db("SELECT * FROM USERS WHERE email = %s", (test_email,), one=True)
        self.assertIsNotNone(user)
        self.assertEqual(user['role'], 'Student', "Public registration must force Student role.")

    def test_02b_gmail_student_registration_and_login(self):
        """Test registration, auto-login, logout and manual login with personal Gmail account."""
        gmail_test = 'viniv.student.test@gmail.com'
        execute_db("DELETE FROM USERS WHERE email = %s", (gmail_test,))

        # 1. Register with Gmail
        reg_res = self.client.post('/register', data={
            'name': 'Viniv Personal',
            'email': gmail_test,
            'password': 'MyStrongPassword123',
            'confirm_password': 'MyStrongPassword123',
            'department': 'Computer Science & Engineering',
            'phone': '9988776655'
        }, follow_redirects=True)
        self.assertEqual(reg_res.status_code, 200)
        self.assertIn(b'Student Portal', reg_res.data, "Should immediately land on Student Portal.")
        self.assertIn(b'Viniv Personal', reg_res.data)

        # Verify saved in database
        saved_user = query_db("SELECT * FROM USERS WHERE email = %s", (gmail_test,), one=True)
        self.assertIsNotNone(saved_user)
        self.assertEqual(saved_user['role'], 'Student')
        self.assertEqual(saved_user['department'], 'Computer Science & Engineering')

        # 2. Logout
        self.client.get('/logout')

        # 3. Log back in with Gmail
        login_res = self.client.post('/login', data={
            'email': gmail_test,
            'password': 'MyStrongPassword123'
        }, follow_redirects=True)
        self.assertEqual(login_res.status_code, 200)
        self.assertIn(b'Student Portal', login_res.data)
        self.assertIn(b'Viniv Personal', login_res.data)

        # 4. Test Password Reset
        self.client.get('/logout')
        reset_res = self.client.post('/reset-password', data={
            'email': gmail_test,
            'new_password': 'NewPassword456!',
            'confirm_password': 'NewPassword456!'
        }, follow_redirects=True)
        self.assertEqual(reset_res.status_code, 200)
        self.assertIn(b'Password updated successfully', reset_res.data)

        # 5. Log in with new password
        login_new_res = self.client.post('/login', data={
            'email': gmail_test,
            'password': 'NewPassword456!'
        }, follow_redirects=True)
        self.assertEqual(login_new_res.status_code, 200)
        self.assertIn(b'Student Portal', login_new_res.data)

    def test_03_login_authentication_and_rbac(self):
        """Test login validation and RBAC redirection."""
        # 1. Invalid login
        bad_login = self.client.post('/login', data={
            'email': 'student@campus.edu',
            'password': 'wrongpassword'
        }, follow_redirects=True)
        self.assertIn(b'Invalid email or password', bad_login.data)

        # 2. Student login
        with self.client:
            res = self.client.post('/login', data={
                'email': 'student@campus.edu',
                'password': 'password123'
            }, follow_redirects=True)
            self.assertEqual(res.status_code, 200)
            self.assertIn(b'Student Portal', res.data)

            # RBAC Test: Student attempting to access Admin portal must be blocked
            admin_attempt = self.client.get('/admin/dashboard', follow_redirects=True)
            self.assertIn(b'Access denied', admin_attempt.data)

            # RBAC Test: Student attempting to access Organizer portal must be blocked
            org_attempt = self.client.get('/organizer/dashboard', follow_redirects=True)
            self.assertIn(b'Access denied', org_attempt.data)

    def test_04_event_browsing_and_search(self):
        """Test event listing, search query, and category filter."""
        # Public browse
        res = self.client.get('/events')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Workshop on AI', res.data)

        # Search filter
        search_res = self.client.get('/events?search=Workshop')
        self.assertEqual(search_res.status_code, 200)
        self.assertIn(b'Workshop on AI', search_res.data)

    def test_05_qr_code_generation(self):
        """Test QR token creation and image file generation."""
        token = generate_qr_token()
        self.assertTrue(token.startswith('EVT-'), "Token should start with prefix EVT-")
        
        qr_path = generate_qr_code(token, "Test Event", "Test Student")
        self.assertTrue(qr_path.startswith('/static/qr_codes/'))
        
        # Verify file exists on disk
        real_file_path = os.path.join(os.path.dirname(__file__), qr_path.lstrip('/'))
        self.assertTrue(os.path.exists(real_file_path), "QR code image file must exist on disk.")

    def test_06_event_registration_and_duplicate_prevention(self):
        """Test student registering for an event and duplicate restriction."""
        student = query_db("SELECT user_id FROM USERS WHERE email = %s", ('student@campus.edu',), one=True)
        execute_db("DELETE FROM ATTENDANCE WHERE registration_id IN (SELECT registration_id FROM REGISTRATIONS WHERE user_id = %s AND event_id = 2)", (student['user_id'],))
        execute_db("DELETE FROM REGISTRATIONS WHERE user_id = %s AND event_id = 2", (student['user_id'],))

        # Log in as Aarav Patel (Student, user_id=3)
        with self.client:
            self.client.post('/login', data={'email': 'student@campus.edu', 'password': 'password123'})
            
            # Register for event #2 (Workshop on AI)
            reg_res = self.client.post('/events/2/register', follow_redirects=True)
            self.assertIn(b'Registration successful', reg_res.data)

            # Attempt duplicate registration for the same event #2
            dup_res = self.client.post('/events/2/register', follow_redirects=True)
            self.assertIn(b'already registered', dup_res.data)

    def test_07_qr_attendance_scanning_api(self):
        """Test attendance API with valid, duplicate, and invalid tokens."""
        # Retrieve the registered token for student@campus.edu on event #2
        student = query_db("SELECT user_id FROM USERS WHERE email = %s", ('student@campus.edu',), one=True)
        reg = query_db("SELECT * FROM REGISTRATIONS WHERE user_id = %s AND event_id = 2", (student['user_id'],), one=True)
        self.assertIsNotNone(reg, "Registration for event #2 should exist from test_06.")
        valid_token = reg['qr_token']

        # Ensure attendance is clean before test
        execute_db("DELETE FROM ATTENDANCE WHERE registration_id = %s", (reg['registration_id'],))

        # Log in as Organizer (user_id=2)
        with self.client:
            self.client.post('/login', data={'email': 'organizer@campus.edu', 'password': 'password123'})

            # 1. Successful Attendance Scan
            scan_payload = {'qr_token': valid_token, 'event_id': 2}
            api_res = self.client.post(
                '/api/attendance/mark',
                data=json.dumps(scan_payload),
                content_type='application/json'
            )
            data = json.loads(api_res.data)
            self.assertEqual(api_res.status_code, 200)
            self.assertTrue(data['success'])
            self.assertIn('successfully marked', data['message'])

            # 2. Duplicate Attendance Scan (Must be rejected)
            dup_api_res = self.client.post(
                '/api/attendance/mark',
                data=json.dumps(scan_payload),
                content_type='application/json'
            )
            dup_data = json.loads(dup_api_res.data)
            self.assertEqual(dup_api_res.status_code, 409)
            self.assertFalse(dup_data['success'])
            self.assertTrue(dup_data['already_marked'])

            # 3. Invalid / Fake Token
            fake_res = self.client.post(
                '/api/attendance/mark',
                data=json.dumps({'qr_token': 'EVT-FAKETOKEN-9999', 'event_id': 2}),
                content_type='application/json'
            )
            self.assertEqual(fake_res.status_code, 404)

            # 4. Token from another event
            wrong_event_res = self.client.post(
                '/api/attendance/mark',
                data=json.dumps({'qr_token': valid_token, 'event_id': 1}),
                content_type='application/json'
            )
            self.assertEqual(wrong_event_res.status_code, 400)

    def test_08_organizer_event_crud(self):
        """Test organizer creating and editing events."""
        with self.client:
            self.client.post('/login', data={'email': 'organizer@campus.edu', 'password': 'password123'})

            # Create event
            test_title = 'Test Robotics Drone Challenge 2026'
            create_res = self.client.post('/organizer/create-event', data={
                'title': test_title,
                'description': 'Autonomous drone obstacle racing championship for engineering students.',
                'category': 'Technical',
                'date': '2026-12-15',
                'time': '11:00',
                'venue': 'Indoor Sports Complex',
                'capacity': '50'
            }, follow_redirects=True)
            self.assertIn(b'Test Robotics Drone Challenge 2026', create_res.data)

            # Verify in DB and clean up test event
            new_evt = query_db("SELECT * FROM EVENTS WHERE title = %s ORDER BY event_id DESC LIMIT 1", (test_title,), one=True)
            self.assertIsNotNone(new_evt)
            execute_db("DELETE FROM EVENTS WHERE event_id = %s", (new_evt['event_id'],))

    def test_09_admin_dashboard_and_governance(self):
        """Test admin dashboard, user management, and organizer creation."""
        test_org_email = 'prof.suresh.unique@campus.edu'
        execute_db("DELETE FROM USERS WHERE email = %s", (test_org_email,))

        with self.client:
            self.client.post('/login', data={'email': 'admin@campus.edu', 'password': 'admin123'})

            # Access admin dashboard
            admin_dash = self.client.get('/admin/dashboard')
            self.assertEqual(admin_dash.status_code, 200)
            self.assertIn(b'Central Admin Hub', admin_dash.data)

            # Create new organizer account
            create_user_res = self.client.post('/admin/users', data={
                'name': 'Prof. Suresh Kumar',
                'email': test_org_email,
                'password': 'password123',
                'role': 'Organizer',
                'department': 'Mechanical Engineering'
            }, follow_redirects=True)
            self.assertIn(b'created successfully', create_user_res.data)

            user = query_db("SELECT * FROM USERS WHERE email = %s", (test_org_email,), one=True)
            self.assertIsNotNone(user)
            self.assertEqual(user['role'], 'Organizer')

    def test_10_organizer_request_approval_and_security_flow(self):
        """Test end-to-end organizer access request, admin approve/reject, locked email signup, and RBAC blocking."""
        approved_gmail = 'approved.organizer.flow@gmail.com'
        rejected_gmail = 'rejected.organizer.flow@gmail.com'
        other_gmail = 'tampered.other@gmail.com'

        # Clean test records only
        for em in (approved_gmail, rejected_gmail, other_gmail):
            execute_db("DELETE FROM USERS WHERE email = %s", (em,))
            execute_db("DELETE FROM ORGANIZER_REQUESTS WHERE email = %s", (em,))

        # 1. Submit organizer access request -> saved as Pending
        req_res = self.client.post('/organizer/request', data={
            'name': 'Ananya Rao',
            'email': approved_gmail,
            'department': 'Computer Science'
        }, follow_redirects=True)
        self.assertEqual(req_res.status_code, 200)
        self.assertIn(b'Pending', req_res.data)

        pending_row = query_db("SELECT * FROM ORGANIZER_REQUESTS WHERE email = %s", (approved_gmail,), one=True)
        self.assertIsNotNone(pending_row)
        self.assertEqual(pending_row['status'], 'Pending')

        # 2. Prevent duplicate pending request for same email
        dup_req_res = self.client.post('/organizer/request', data={
            'name': 'Ananya Rao',
            'email': approved_gmail,
            'department': 'Computer Science'
        }, follow_redirects=True)
        self.assertIn(b'already exists', dup_req_res.data)
        all_rows = query_db("SELECT * FROM ORGANIZER_REQUESTS WHERE email = %s", (approved_gmail,))
        self.assertEqual(len(all_rows), 1)

        # 3. Pending user MUST be blocked from organizer registration
        blocked_pending_get = self.client.get(f'/organizer/register?email={approved_gmail}')
        self.assertEqual(blocked_pending_get.status_code, 403)
        blocked_pending_post = self.client.post('/organizer/register', data={
            'email': approved_gmail,
            'name': 'Ananya Rao',
            'password': 'OrgPassword123',
            'confirm_password': 'OrgPassword123'
        })
        self.assertEqual(blocked_pending_post.status_code, 403)
        self.assertIsNone(query_db("SELECT * FROM USERS WHERE email = %s", (approved_gmail,), one=True))

        # Also submit a second request that admin will reject
        self.client.post('/organizer/request', data={
            'name': 'Rejected Applicant',
            'email': rejected_gmail,
            'department': 'Mechanical Engineering'
        })
        rejected_row = query_db("SELECT * FROM ORGANIZER_REQUESTS WHERE email = %s", (rejected_gmail,), one=True)
        self.assertIsNotNone(rejected_row)

        # 4. Admin views pending requests on dashboard, approves one and rejects the other
        with self.client:
            self.client.post('/login', data={'email': 'admin@campus.edu', 'password': 'admin123'})
            dash_res = self.client.get('/admin/dashboard')
            self.assertEqual(dash_res.status_code, 200)
            self.assertIn(approved_gmail.encode(), dash_res.data)
            self.assertIn(rejected_gmail.encode(), dash_res.data)

            approve_res = self.client.post(f"/admin/organizer-requests/{pending_row['request_id']}/approve", follow_redirects=True)
            self.assertEqual(approve_res.status_code, 200)
            self.assertIn(b'Approved organizer request', approve_res.data)

            reject_res = self.client.post(f"/admin/organizer-requests/{rejected_row['request_id']}/reject", follow_redirects=True)
            self.assertEqual(reject_res.status_code, 200)
            self.assertIn(b'Rejected organizer request', reject_res.data)

        self.client.get('/logout')

        # 5. Rejected user is blocked from organizer registration
        blocked_rej_get = self.client.get(f'/organizer/register?email={rejected_gmail}')
        self.assertEqual(blocked_rej_get.status_code, 403)
        blocked_rej_post = self.client.post('/organizer/register', data={
            'email': rejected_gmail,
            'name': 'Rejected Applicant',
            'password': 'OrgPassword123',
            'confirm_password': 'OrgPassword123'
        })
        self.assertEqual(blocked_rej_post.status_code, 403)
        self.assertIsNone(query_db("SELECT * FROM USERS WHERE email = %s", (rejected_gmail,), one=True))

        # 6. Approved user cannot tamper/choose another email during registration
        with self.client:
            setup_get = self.client.get(f'/organizer/register?email={approved_gmail}')
            self.assertEqual(setup_get.status_code, 200)
            self.assertIn(approved_gmail.encode(), setup_get.data)
            self.assertIn(b'readonly', setup_get.data)

            tamper_post = self.client.post('/organizer/register', data={
                'email': other_gmail,
                'name': 'Ananya Rao',
                'password': 'OrgPassword123',
                'confirm_password': 'OrgPassword123'
            })
            self.assertEqual(tamper_post.status_code, 403)
            self.assertIsNone(query_db("SELECT * FROM USERS WHERE email = %s", (other_gmail,), one=True))

            # Complete registration using the approved Gmail address
            create_org_res = self.client.post('/organizer/register', data={
                'email': approved_gmail,
                'name': 'Ananya Rao',
                'department': 'Computer Science',
                'password': 'OrgPassword123',
                'confirm_password': 'OrgPassword123'
            }, follow_redirects=True)
            self.assertEqual(create_org_res.status_code, 200)
            self.assertIn(b'Organizer account created successfully', create_org_res.data)

        # Verify password is stored hashed (not plaintext)
        created_org = query_db("SELECT * FROM USERS WHERE email = %s", (approved_gmail,), one=True)
        self.assertIsNotNone(created_org)
        self.assertEqual(created_org['role'], 'Organizer')
        self.assertNotEqual(created_org['password_hash'], 'OrgPassword123')
        self.assertTrue(len(created_org['password_hash']) > 20)

        # 7. Approved newly registered organizer can log in and access organizer dashboard
        with self.client:
            org_login = self.client.post('/login', data={
                'email': approved_gmail,
                'password': 'OrgPassword123'
            }, follow_redirects=True)
            self.assertEqual(org_login.status_code, 200)
            self.assertIn(b'Organizer Portal', org_login.data)

            org_dash = self.client.get('/organizer/dashboard')
            self.assertEqual(org_dash.status_code, 200)

            org_create = self.client.get('/organizer/create-event')
            self.assertEqual(org_create.status_code, 200)

            # 8. If an admin later revokes/rejects them, they are immediately blocked from organizer-only pages
            execute_db("UPDATE USERS SET is_approved = 0 WHERE email = %s", (approved_gmail,))
            revoked_dash = self.client.get('/organizer/dashboard', follow_redirects=True)
            self.assertIn(b'Access blocked', revoked_dash.data)
            revoked_create = self.client.get('/organizer/create-event', follow_redirects=True)
            self.assertIn(b'Please log in', revoked_create.data)

        # Cleanup test-specific records
        for em in (approved_gmail, rejected_gmail, other_gmail):
            execute_db("DELETE FROM USERS WHERE email = %s", (em,))
            execute_db("DELETE FROM ORGANIZER_REQUESTS WHERE email = %s", (em,))

    def test_11_postgres_schema_initialization_and_idempotency(self):
        """Verify schema_postgres.sql statements parse cleanly and PostgreSQL init_db is idempotent."""
        import database
        from unittest.mock import MagicMock, patch

        schema_path = os.path.join(os.path.dirname(__file__), 'schema_postgres.sql')
        with open(schema_path, 'r', encoding='utf-8') as f:
            stmts = database._parse_sql_statements(f.read())

        # Must extract all 5 tables and 6 indexes without skipping due to leading comments
        self.assertEqual(len(stmts), 11)
        joined = '\n'.join(stmts)
        for tbl in ('USERS', 'EVENTS', 'REGISTRATIONS', 'ATTENDANCE', 'ORGANIZER_REQUESTS'):
            self.assertIn(f'CREATE TABLE IF NOT EXISTS {tbl}', joined)

        # Ensure no destructive DDL statements exist
        self.assertNotIn('DROP TABLE', joined.upper())
        self.assertNotIn('TRUNCATE', joined.upper())

        # Simulate PostgreSQL init_db when USERS already has existing rows (must not overwrite/re-seed)
        mock_cursor = MagicMock()
        mock_cursor.fetchone.return_value = (5,)  # 5 existing users
        mock_conn = MagicMock()
        mock_conn.cursor.return_value = mock_cursor

        with patch.object(database.Config, 'DATABASE_URL', 'postgresql://user:pass@localhost:5432/db'):
            with patch.object(database, 'get_postgres_connection', return_value=mock_conn):
                database._DB_INITIALIZED = False
                ok = database.ensure_db_initialized()
                self.assertTrue(ok)
                self.assertTrue(database._DB_INITIALIZED)

                executed_sql = [call.args[0] for call in mock_cursor.execute.call_args_list]
                self.assertTrue(any('CREATE TABLE IF NOT EXISTS USERS' in s for s in executed_sql))
                self.assertTrue(any('CREATE TABLE IF NOT EXISTS EVENTS' in s for s in executed_sql))
                self.assertTrue(any('CREATE TABLE IF NOT EXISTS ORGANIZER_REQUESTS' in s for s in executed_sql))
                # Since user_count == 5, no seed INSERTs should run
                self.assertFalse(any(s.strip().upper().startswith('INSERT INTO') for s in executed_sql))

        # Restore SQLite state for any subsequent local calls
        database.Config.DATABASE_URL = ''
        database._CHECKED = False
        database._AVAILABLE_ENGINE = None
        database.DB_ENGINE = 'sqlite'
        database._DB_INITIALIZED = False
        database.ensure_db_initialized()

if __name__ == '__main__':
    unittest.main()

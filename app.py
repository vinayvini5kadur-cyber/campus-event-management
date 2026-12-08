"""
Campus Event Management System - Main Flask Application
Developed for CSE Mini-Project.
Features:
- Student registration, event browsing, one-click registration, QR ticket generation.
- Organizer event publishing, participant management, camera QR scanner, attendance reports.
- Admin portal for user management, organizer approvals, system metrics.
- Complete Role-Based Access Control (RBAC), parameterized SQL queries.
"""

import os
import re
from functools import wraps
from datetime import datetime, date, time
from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, session, jsonify, abort
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix
from config import Config
from database import query_db, execute_db, init_db, ensure_db_initialized
from utils.qr_helper import generate_qr_token, generate_qr_code, generate_qr_base64

app = Flask(__name__)
app.config.from_object(Config)

# Enable ProxyFix for reverse-proxy deployments (Render, Nginx, Cloudflare)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

# Auto-initialize database on launch if reachable
try:
    ensure_db_initialized()
except Exception as e:
    print(f"[!] Database auto-init notice: {e}")

@app.before_request
def initialize_database_before_request():
    """Safely create any missing tables before handling incoming requests."""
    if request.endpoint == 'static':
        return
    ensure_db_initialized()

# ====================================================================
# Authentication & Role-Based Access Control (RBAC) Helpers
# ====================================================================

def get_organizer_request_by_email(email):
    """Retrieve the latest organizer access request for a given email address."""
    if not email:
        return None
    return query_db(
        "SELECT * FROM ORGANIZER_REQUESTS WHERE email = %s ORDER BY request_id DESC LIMIT 1",
        (email.strip().lower(),),
        one=True
    )

def is_organizer_authorized(user_row):
    """Ensure an Organizer account is approved and not blocked by a pending/rejected request."""
    if not user_row or user_row.get('role') != 'Organizer':
        return False
    if not user_row.get('is_approved'):
        return False
    org_req = get_organizer_request_by_email(user_row.get('email', ''))
    if org_req and org_req.get('status') != 'Approved':
        return False
    return True

def login_required(f):
    """Ensure user is logged in before accessing route."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in to access this page.', 'warning')
            return redirect(url_for('login', next=request.path))
        return f(*args, **kwargs)
    return decorated_function

def role_required(allowed_roles):
    """
    Ensure logged-in user belongs to one of the authorized roles.
    Strict backend check preventing privilege escalation and blocking unapproved organizers.
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_id' not in session:
                if request.path.startswith('/api/') or request.is_json:
                    return jsonify({'success': False, 'message': 'Authentication required.'}), 401
                flash('Please log in first.', 'warning')
                return redirect(url_for('login'))
            user_role = session.get('role')
            if user_role not in allowed_roles:
                if request.path.startswith('/api/') or request.is_json:
                    return jsonify({'success': False, 'message': f'Access denied: {user_role}s are not authorized.'}), 403
                flash(f'Access denied: {user_role}s are not authorized to view that page.', 'danger')
                # Redirect to appropriate dashboard based on their role
                if user_role == 'Admin':
                    return redirect(url_for('admin_dashboard'))
                elif user_role == 'Organizer':
                    return redirect(url_for('organizer_dashboard'))
                else:
                    return redirect(url_for('student_dashboard'))

            # Live check for Organizer accounts to block pending, rejected, or unapproved users
            if user_role == 'Organizer':
                db_user = query_db(
                    "SELECT user_id, email, role, is_approved FROM USERS WHERE user_id = %s",
                    (session['user_id'],),
                    one=True
                )
                if not is_organizer_authorized(db_user):
                    session.clear()
                    if request.path.startswith('/api/') or request.is_json:
                        return jsonify({'success': False, 'message': 'Organizer access is pending, rejected, or unapproved.'}), 403
                    flash('Access blocked: your organizer account is pending approval, rejected, or unapproved.', 'danger')
                    return redirect(url_for('login'))

            return f(*args, **kwargs)
        return decorated_function
    return decorator

# Context processor to inject user information into all templates
@app.context_processor
def inject_user():
    return {
        'current_user': {
            'id': session.get('user_id'),
            'name': session.get('name'),
            'email': session.get('email'),
            'role': session.get('role'),
            'department': session.get('department')
        } if 'user_id' in session else None,
        'current_year': datetime.now().year
    }

# ====================================================================
# Public & Landing Routes
# ====================================================================

@app.route('/')
def index():
    """Landing page featuring upcoming events and system highlights."""
    upcoming_events = query_db(
        """SELECT e.*, u.name AS organizer_name,
                  (SELECT COUNT(*) FROM REGISTRATIONS WHERE event_id = e.event_id AND status = 'Confirmed') AS reg_count
           FROM EVENTS e
           JOIN USERS u ON e.created_by = u.user_id
           WHERE e.status = 'Open' AND e.date >= CURRENT_DATE
           ORDER BY e.date ASC
           LIMIT 6"""
    )
    # Quick statistics for landing counters
    stats = {
        'total_events': query_db("SELECT COUNT(*) AS cnt FROM EVENTS", one=True)['cnt'] or 0,
        'total_students': query_db("SELECT COUNT(*) AS cnt FROM USERS WHERE role = 'Student'", one=True)['cnt'] or 0,
        'total_registrations': query_db("SELECT COUNT(*) AS cnt FROM REGISTRATIONS WHERE status = 'Confirmed'", one=True)['cnt'] or 0
    }
    return render_template('index.html', events=upcoming_events, stats=stats)

@app.route('/events')
def browse_events():
    """Event listing page with live search and category filtering."""
    search_query = request.args.get('search', '').strip()
    category = request.args.get('category', '').strip()
    date_filter = request.args.get('date', '').strip()

    sql = """
        SELECT e.*, u.name AS organizer_name,
               (SELECT COUNT(*) FROM REGISTRATIONS WHERE event_id = e.event_id AND status = 'Confirmed') AS reg_count
        FROM EVENTS e
        JOIN USERS u ON e.created_by = u.user_id
        WHERE 1=1
    """
    params = []

    if search_query:
        sql += " AND (e.title LIKE %s OR e.venue LIKE %s OR e.description LIKE %s)"
        pattern = f"%{search_query}%"
        params.extend([pattern, pattern, pattern])

    if category and category != 'All':
        sql += " AND e.category = %s"
        params.append(category)

    if date_filter:
        sql += " AND e.date = %s"
        params.append(date_filter)

    sql += " ORDER BY e.date ASC"
    events = query_db(sql, tuple(params))

    # Retrieve unique categories for filter dropdown
    categories = query_db("SELECT DISTINCT category FROM EVENTS WHERE category IS NOT NULL AND category != ''")

    # If student is logged in, fetch list of events they already registered for
    user_registered_ids = []
    if 'user_id' in session and session.get('role') == 'Student':
        regs = query_db("SELECT event_id FROM REGISTRATIONS WHERE user_id = %s AND status = 'Confirmed'", (session['user_id'],))
        user_registered_ids = [r['event_id'] for r in regs]

    return render_template(
        'events.html',
        events=events,
        categories=[c['category'] for c in categories],
        user_registered_ids=user_registered_ids,
        search_query=search_query,
        selected_category=category,
        selected_date=date_filter
    )

@app.route('/events/<int:event_id>')
def event_details(event_id):
    """Detailed view for a specific event."""
    event = query_db(
        """SELECT e.*, u.name AS organizer_name, u.email AS organizer_email, u.department AS organizer_dept,
                  (SELECT COUNT(*) FROM REGISTRATIONS WHERE event_id = e.event_id AND status = 'Confirmed') AS reg_count
           FROM EVENTS e
           JOIN USERS u ON e.created_by = u.user_id
           WHERE e.event_id = %s""",
        (event_id,),
        one=True
    )
    if not event:
        flash('The requested event was not found.', 'danger')
        return redirect(url_for('browse_events'))

    is_registered = False
    user_registration = None
    if 'user_id' in session and session.get('role') == 'Student':
        user_registration = query_db(
            """SELECT * FROM REGISTRATIONS WHERE user_id = %s AND event_id = %s AND status = 'Confirmed'""",
            (session['user_id'], event_id),
            one=True
        )
        is_registered = bool(user_registration)

    spots_left = max(0, event['capacity'] - event['reg_count'])

    return render_template(
        'event_details.html',
        event=event,
        is_registered=is_registered,
        user_registration=user_registration,
        spots_left=spots_left
    )

# ====================================================================
# Authentication Routes (Register, Login, Logout, Reset Password)
# ====================================================================

@app.route('/register', methods=['GET', 'POST'])
def register():
    """
    Public student registration.
    Strictly forces role to 'Student' to prevent unauthorized role escalation.
    Accepts any valid email (Gmail, college email, etc.) and auto-logs in upon registration.
    """
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')
        department = request.form.get('department', 'Computer Science & Engineering').strip()
        phone = request.form.get('phone', '').strip()

        # Validation
        if not name or not email or not password:
            flash('Please fill in all mandatory fields.', 'danger')
            return render_template('register.html', name=name, email=email, department=department, phone=phone)

        if len(password) < 6:
            flash('Password must be at least 6 characters long.', 'danger')
            return render_template('register.html', name=name, email=email, department=department, phone=phone)

        if password != confirm_password:
            flash('Passwords do not match.', 'danger')
            return render_template('register.html', name=name, email=email, department=department, phone=phone)

        # Check email uniqueness
        existing_user = query_db("SELECT user_id FROM USERS WHERE email = %s", (email,), one=True)
        if existing_user:
            flash('An account with this email address already exists. Please log in or use password reset.', 'warning')
            return redirect(url_for('login', email=email))

        # Secure password hashing using Werkzeug scrypt
        pwd_hash = generate_password_hash(password)

        try:
            new_user_id = execute_db(
                """INSERT INTO USERS (name, email, password_hash, role, department, phone, is_approved)
                   VALUES (%s, %s, %s, 'Student', %s, %s, TRUE)""",
                (name, email, pwd_hash, department, phone)
            )

            # Auto-login immediately into the newly registered Student account
            session.clear()
            session['user_id'] = new_user_id
            session['name'] = name
            session['email'] = email
            session['role'] = 'Student'
            session['department'] = department

            flash(f'Account created successfully! Welcome to your Student Portal, {name}.', 'success')
            return redirect(url_for('student_dashboard'))
        except Exception as e:
            flash(f'An error occurred during registration: {str(e)}', 'danger')

    return render_template('register.html')

@app.route('/organizer/request', methods=['GET', 'POST'])
def organizer_request():
    """
    Public form for submitting an organizer access request (Name + Gmail).
    Saves request with 'Pending' status and prevents duplicate pending requests.
    """
    if request.method == 'GET':
        check_email = request.args.get('check_email', '').strip().lower()
        if check_email:
            existing_user = query_db("SELECT user_id, role, is_approved FROM USERS WHERE email = %s", (check_email,), one=True)
            if existing_user:
                if existing_user['role'] == 'Organizer' and is_organizer_authorized(existing_user):
                    flash('Your organizer account is already created and active. Please sign in.', 'info')
                    return redirect(url_for('login', email=check_email))
                flash('An account with this email already exists. Please sign in.', 'warning')
                return render_template('organizer_request.html', checked_email=check_email)

            checked_req = get_organizer_request_by_email(check_email)
            if checked_req and checked_req['status'] == 'Approved':
                flash('Your organizer request is approved! Please set your password using your approved Gmail address.', 'success')
                return redirect(url_for('organizer_register', email=check_email))
            return render_template('organizer_request.html', checked_request=checked_req, checked_email=check_email)

        return render_template('organizer_request.html')

    name = request.form.get('name', '').strip()
    email = request.form.get('email', '').strip().lower()
    department = request.form.get('department', 'Computer Science').strip() or 'Computer Science'

    if not name or not email:
        flash('Please enter both your full name and Gmail address.', 'danger')
        return render_template('organizer_request.html', name=name, email=email, department=department)

    if not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', email):
        flash('Please enter a valid email address.', 'danger')
        return render_template('organizer_request.html', name=name, email=email, department=department)

    # Check if an account already exists in USERS
    existing_user = query_db("SELECT user_id, role, is_approved FROM USERS WHERE email = %s", (email,), one=True)
    if existing_user:
        if existing_user['role'] == 'Organizer' and is_organizer_authorized(existing_user):
            flash('An approved organizer account already exists for this email. Please sign in.', 'info')
            return redirect(url_for('login', email=email))
        flash('An account with this email address already exists. Please sign in or use a different Gmail address.', 'warning')
        return render_template('organizer_request.html', name=name, email=email, department=department)

    # Check existing organizer requests for this email
    existing_req = get_organizer_request_by_email(email)
    if existing_req:
        if existing_req['status'] == 'Pending':
            flash('A pending organizer access request already exists for this email. Duplicate pending requests are not permitted.', 'warning')
            return render_template('organizer_request.html', name=name, email=email, department=department, checked_request=existing_req, checked_email=email)
        elif existing_req['status'] == 'Approved':
            flash('Your organizer request for this email has already been approved! Complete your account setup below.', 'success')
            return redirect(url_for('organizer_register', email=email))
        elif existing_req['status'] == 'Rejected':
            flash('Your organizer access request for this email was rejected by the administrator.', 'danger')
            return render_template('organizer_request.html', name=name, email=email, department=department, checked_request=existing_req, checked_email=email)

    try:
        execute_db(
            """INSERT INTO ORGANIZER_REQUESTS (name, email, department, status)
               VALUES (%s, %s, %s, 'Pending')""",
            (name, email, department)
        )
        created_req = get_organizer_request_by_email(email)
        flash('Organizer access request submitted with Pending status. You can create your account once an admin approves it.', 'success')
        return render_template('organizer_request.html', checked_request=created_req, checked_email=email)
    except Exception as e:
        flash(f'Error submitting organizer request: {str(e)}', 'danger')
        return render_template('organizer_request.html', name=name, email=email, department=department)

@app.route('/organizer/register', methods=['GET', 'POST'])
def organizer_register():
    """
    Organizer account creation route.
    Strictly enforces admin approval in ORGANIZER_REQUESTS and locks account creation
    to the approved Gmail address. Blocks pending, rejected, and unapproved users.
    """
    if request.method == 'GET':
        email = request.args.get('email', '').strip().lower()
        if not email:
            session.pop('approved_organizer_email', None)
            return render_template('organizer_register.html', approved_request=None)

        existing_user = query_db("SELECT user_id FROM USERS WHERE email = %s", (email,), one=True)
        if existing_user:
            session.pop('approved_organizer_email', None)
            flash('An account with this email already exists. Please sign in.', 'info')
            return redirect(url_for('login', email=email))

        org_req = get_organizer_request_by_email(email)
        if not org_req:
            session.pop('approved_organizer_email', None)
            flash('No organizer access request found for this email. Please submit a request first.', 'danger')
            return render_template('organizer_register.html', approved_request=None, blocked_reason='NotFound', checked_email=email), 403

        if org_req['status'] == 'Pending':
            session.pop('approved_organizer_email', None)
            flash('Access blocked: your organizer request is still Pending administrator approval.', 'warning')
            return render_template('organizer_register.html', approved_request=None, blocked_reason='Pending', checked_email=email), 403

        if org_req['status'] == 'Rejected':
            session.pop('approved_organizer_email', None)
            flash('Access blocked: your organizer request was Rejected by the administrator.', 'danger')
            return render_template('organizer_register.html', approved_request=None, blocked_reason='Rejected', checked_email=email), 403

        if org_req['status'] != 'Approved':
            session.pop('approved_organizer_email', None)
            flash('Organizer registration is not authorized for this email.', 'danger')
            return render_template('organizer_register.html', approved_request=None, blocked_reason='Unapproved', checked_email=email), 403

        # Bind the approved Gmail address in server-side session so the user cannot swap it
        session['approved_organizer_email'] = org_req['email'].strip().lower()
        return render_template('organizer_register.html', approved_request=org_req, checked_email=org_req['email'])

    # POST: Complete Organizer Account Setup
    submitted_email = request.form.get('email', '').strip().lower()
    session_approved_email = session.get('approved_organizer_email')

    # Prevent choosing another email after opening the setup form
    if session_approved_email and submitted_email != session_approved_email:
        flash('You must create your account using your approved Gmail address. Choosing another email is not allowed.', 'danger')
        approved_req = get_organizer_request_by_email(session_approved_email)
        return render_template('organizer_register.html', approved_request=approved_req, checked_email=session_approved_email), 403

    if not submitted_email:
        flash('Approved Gmail address is required.', 'danger')
        return render_template('organizer_register.html', approved_request=None, blocked_reason='NotFound'), 403

    org_req = get_organizer_request_by_email(submitted_email)
    if not org_req:
        flash('Organizer registration blocked: no organizer access request found for this email.', 'danger')
        return render_template('organizer_register.html', approved_request=None, blocked_reason='NotFound', checked_email=submitted_email), 403

    if org_req['status'] == 'Pending':
        flash('Organizer registration blocked: your request is still Pending administrator approval.', 'warning')
        return render_template('organizer_register.html', approved_request=None, blocked_reason='Pending', checked_email=submitted_email), 403

    if org_req['status'] == 'Rejected':
        flash('Organizer registration blocked: your request was Rejected by the administrator.', 'danger')
        return render_template('organizer_register.html', approved_request=None, blocked_reason='Rejected', checked_email=submitted_email), 403

    if org_req['status'] != 'Approved':
        flash('Organizer registration blocked: request is not approved.', 'danger')
        return render_template('organizer_register.html', approved_request=None, blocked_reason='Unapproved', checked_email=submitted_email), 403

    existing_user = query_db("SELECT user_id FROM USERS WHERE email = %s", (submitted_email,), one=True)
    if existing_user:
        session.pop('approved_organizer_email', None)
        flash('An account with this email already exists. Please sign in.', 'warning')
        return redirect(url_for('login', email=submitted_email))

    name = request.form.get('name', '').strip() or org_req['name']
    department = request.form.get('department', '').strip() or org_req.get('department') or 'Computer Science'
    phone = request.form.get('phone', '').strip() or None
    password = request.form.get('password', '')
    confirm_password = request.form.get('confirm_password', '')

    if len(password) < 6:
        flash('Password must be at least 6 characters long.', 'danger')
        return render_template('organizer_register.html', approved_request=org_req, checked_email=submitted_email, name=name, department=department, phone=phone)

    if password != confirm_password:
        flash('Passwords do not match.', 'danger')
        return render_template('organizer_register.html', approved_request=org_req, checked_email=submitted_email, name=name, department=department, phone=phone)

    pwd_hash = generate_password_hash(password)
    try:
        execute_db(
            """INSERT INTO USERS (name, email, password_hash, role, department, phone, is_approved)
               VALUES (%s, %s, %s, 'Organizer', %s, %s, TRUE)""",
            (name, submitted_email, pwd_hash, department, phone)
        )
        session.pop('approved_organizer_email', None)
        flash('Organizer account created successfully! Please sign in with your approved Gmail and password.', 'success')
        return redirect(url_for('login', email=submitted_email))
    except Exception as e:
        flash(f'Error creating organizer account: {str(e)}', 'danger')
        return render_template('organizer_register.html', approved_request=org_req, checked_email=submitted_email, name=name, department=department, phone=phone)

@app.route('/login', methods=['GET', 'POST'])
def login():
    """User authentication with role-based routing."""
    prefill_email = request.args.get('email', '')

    if request.method == 'POST':
        # Clear any prior session when a new login form is submitted
        session.clear()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')

        if not email or not password:
            flash('Please provide both email and password.', 'warning')
            return render_template('login.html', entered_email=email)

        user = query_db("SELECT * FROM USERS WHERE email = %s", (email,), one=True)

        if not user:
            org_req = get_organizer_request_by_email(email)
            if org_req:
                if org_req['status'] == 'Pending':
                    flash('Your organizer access request is still Pending administrator approval. You cannot register or log in yet.', 'warning')
                    return render_template('login.html', entered_email=email)
                elif org_req['status'] == 'Rejected':
                    flash('Your organizer access request was Rejected by the administrator.', 'danger')
                    return render_template('login.html', entered_email=email)
                elif org_req['status'] == 'Approved':
                    flash('Your organizer request is Approved! Please create your password and account first.', 'info')
                    return redirect(url_for('organizer_register', email=email))

        # Check password with standard or stripped fallback
        if not user or not (check_password_hash(user['password_hash'], password) or check_password_hash(user['password_hash'], password.strip())):
            flash('Invalid email or password. Please try again or reset your password.', 'danger')
            return render_template('login.html', entered_email=email)

        # Verify if organizer account is approved and not rejected
        if user['role'] == 'Organizer' and not is_organizer_authorized(user):
            org_req = get_organizer_request_by_email(email)
            if org_req and org_req['status'] == 'Rejected':
                flash('Your organizer access request was Rejected by the Administrator.', 'danger')
            else:
                flash('Your organizer account is pending approval by the Administrator. Please check back later.', 'warning')
            return render_template('login.html', entered_email=email)

        # Establish session
        session['user_id'] = user['user_id']
        session['name'] = user['name']
        session['email'] = user['email']
        session['role'] = user['role']
        session['department'] = user.get('department', 'General')

        flash(f"Welcome back, {user['name']}!", 'success')

        # Redirect based on user role
        next_url = request.args.get('next')
        if next_url and next_url.startswith('/'):
            return redirect(next_url)

        if user['role'] == 'Admin':
            return redirect(url_for('admin_dashboard'))
        elif user['role'] == 'Organizer':
            return redirect(url_for('organizer_dashboard'))
        else:
            return redirect(url_for('student_dashboard'))

    return render_template('login.html', entered_email=prefill_email)

@app.route('/reset-password', methods=['GET', 'POST'])
def reset_password():
    """Simple self-service password reset for students (no SMTP setup required)."""
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        new_password = request.form.get('new_password', '')
        confirm_password = request.form.get('confirm_password', '')

        if not email or not new_password:
            flash('Please fill in all required fields.', 'danger')
            return render_template('reset_password.html', email=email)

        if len(new_password) < 6:
            flash('New password must be at least 6 characters long.', 'danger')
            return render_template('reset_password.html', email=email)

        if new_password != confirm_password:
            flash('Passwords do not match.', 'danger')
            return render_template('reset_password.html', email=email)

        user = query_db("SELECT user_id, name FROM USERS WHERE email = %s", (email,), one=True)
        if not user:
            flash('No account found with that email address. Please register first.', 'warning')
            return redirect(url_for('register'))

        new_pwd_hash = generate_password_hash(new_password)
        execute_db("UPDATE USERS SET password_hash = %s WHERE email = %s", (new_pwd_hash, email))

        flash('Password updated successfully! Please sign in with your new password.', 'success')
        return redirect(url_for('login', email=email))

    return render_template('reset_password.html', email=request.args.get('email', ''))

@app.route('/logout')
def logout():
    """Clear session data and redirect to homepage."""
    session.clear()
    flash('You have been logged out successfully.', 'info')
    return redirect(url_for('index'))

@app.route('/profile')
@login_required
def student_profile():
    """View and manage profile details."""
    user = query_db("SELECT * FROM USERS WHERE user_id = %s", (session['user_id'],), one=True)
    reg_count = query_db(
        "SELECT COUNT(*) AS cnt FROM REGISTRATIONS WHERE user_id = %s AND status = 'Confirmed'",
        (session['user_id'],),
        one=True
    )['cnt']
    attended_count = query_db(
        """SELECT COUNT(*) AS cnt FROM ATTENDANCE a
           JOIN REGISTRATIONS r ON a.registration_id = r.registration_id
           WHERE r.user_id = %s AND a.attendance_status = 'Present'""",
        (session['user_id'],),
        one=True
    )['cnt']
    return render_template('student_profile.html', user=user, reg_count=reg_count, attended_count=attended_count)

# ====================================================================
# Student Portal Routes
# ====================================================================

@app.route('/student/dashboard')
@role_required(['Student'])
def student_dashboard():
    """Student dashboard displaying registration statistics and upcoming events."""
    user_id = session['user_id']

    # Statistics
    stats = {
        'total_registered': query_db(
            "SELECT COUNT(*) AS cnt FROM REGISTRATIONS WHERE user_id = %s AND status = 'Confirmed'",
            (user_id,), one=True
        )['cnt'],
        'attended_events': query_db(
            """SELECT COUNT(*) AS cnt FROM ATTENDANCE a
               JOIN REGISTRATIONS r ON a.registration_id = r.registration_id
               WHERE r.user_id = %s AND a.attendance_status = 'Present'""",
            (user_id,), one=True
        )['cnt'],
        'upcoming_count': query_db(
            """SELECT COUNT(*) AS cnt FROM REGISTRATIONS r
               JOIN EVENTS e ON r.event_id = e.event_id
               WHERE r.user_id = %s AND r.status = 'Confirmed' AND e.date >= CURRENT_DATE""",
            (user_id,), one=True
        )['cnt']
    }

    # Student's active registrations with QR codes and attendance status
    my_registrations = query_db(
        """SELECT r.*, e.title, e.date, e.time, e.venue, e.category, e.status AS event_status,
                  u.name AS organizer_name,
                  a.attendance_status, a.marked_at
           FROM REGISTRATIONS r
           JOIN EVENTS e ON r.event_id = e.event_id
           JOIN USERS u ON e.created_by = u.user_id
           LEFT JOIN ATTENDANCE a ON r.registration_id = a.registration_id
           WHERE r.user_id = %s AND r.status = 'Confirmed'
           ORDER BY e.date ASC
           LIMIT 5""",
        (user_id,)
    )

    # Generate QR codes if not already generated
    for reg in my_registrations:
        reg['qr_image_url'] = generate_qr_code(reg['qr_token'], reg['title'], session['name'])

    # Recommended upcoming events to explore
    recommended_events = query_db(
        """SELECT e.*, u.name AS organizer_name,
                  (SELECT COUNT(*) FROM REGISTRATIONS WHERE event_id = e.event_id AND status = 'Confirmed') AS reg_count
           FROM EVENTS e
           JOIN USERS u ON e.created_by = u.user_id
           WHERE e.status = 'Open' AND e.date >= CURRENT_DATE
             AND e.event_id NOT IN (SELECT event_id FROM REGISTRATIONS WHERE user_id = %s AND status = 'Confirmed')
           ORDER BY e.date ASC
           LIMIT 3""",
        (user_id,)
    )

    return render_template(
        'student_dashboard.html',
        stats=stats,
        registrations=my_registrations,
        recommended_events=recommended_events
    )

@app.route('/student/my-events')
@role_required(['Student'])
def my_events():
    """All events registered by the student, complete with QR passes."""
    user_id = session['user_id']
    registrations = query_db(
        """SELECT r.*, e.title, e.description, e.date, e.time, e.venue, e.category, e.status AS event_status,
                  u.name AS organizer_name,
                  a.attendance_status, a.marked_at
           FROM REGISTRATIONS r
           JOIN EVENTS e ON r.event_id = e.event_id
           JOIN USERS u ON e.created_by = u.user_id
           LEFT JOIN ATTENDANCE a ON r.registration_id = a.registration_id
           WHERE r.user_id = %s
           ORDER BY e.date DESC""",
        (user_id,)
    )

    for reg in registrations:
        reg['qr_image_url'] = generate_qr_code(reg['qr_token'], reg['title'], session['name'])
        reg['qr_base64'] = generate_qr_base64(reg['qr_token'])

    return render_template('my_events.html', registrations=registrations)

@app.route('/events/<int:event_id>/register', methods=['POST'])
@role_required(['Student'])
def register_for_event(event_id):
    """
    Registers the logged-in student for an event.
    Enforces capacity limits and prevents duplicate registrations.
    """
    user_id = session['user_id']

    # Retrieve event details and current registration count
    event = query_db(
        """SELECT e.*, 
                  (SELECT COUNT(*) FROM REGISTRATIONS WHERE event_id = e.event_id AND status = 'Confirmed') AS reg_count
           FROM EVENTS e WHERE e.event_id = %s""",
        (event_id,),
        one=True
    )

    if not event:
        flash('Event not found.', 'danger')
        return redirect(url_for('browse_events'))

    if event['status'] != 'Open':
        flash(f"Registration is not open for this event (Status: {event['status']}).", 'warning')
        return redirect(url_for('event_details', event_id=event_id))

    # Check capacity
    if event['reg_count'] >= event['capacity']:
        flash('Sorry, this event has already reached its maximum capacity.', 'danger')
        return redirect(url_for('event_details', event_id=event_id))

    # Check if already registered
    existing_reg = query_db(
        "SELECT * FROM REGISTRATIONS WHERE user_id = %s AND event_id = %s",
        (user_id, event_id),
        one=True
    )
    if existing_reg:
        if existing_reg['status'] == 'Confirmed':
            flash('You are already registered for this event.', 'info')
            return redirect(url_for('event_details', event_id=event_id))
        else:
            # Re-activate previously cancelled registration
            qr_token = generate_qr_token()
            execute_db(
                "UPDATE REGISTRATIONS SET status = 'Confirmed', qr_token = %s, registered_at = CURRENT_TIMESTAMP WHERE registration_id = %s",
                (qr_token, existing_reg['registration_id'])
            )
            generate_qr_code(qr_token, event['title'], session['name'])
            flash('Your registration has been reactivated! Your QR Pass is ready.', 'success')
            return redirect(url_for('my_events'))

    # Generate cryptographic QR token and register
    qr_token = generate_qr_token()
    try:
        execute_db(
            "INSERT INTO REGISTRATIONS (user_id, event_id, status, qr_token) VALUES (%s, %s, 'Confirmed', %s)",
            (user_id, event_id, qr_token)
        )
        # Pre-generate QR code file
        generate_qr_code(qr_token, event['title'], session['name'])
        flash('Registration successful! Your digital QR ticket has been generated.', 'success')
        return redirect(url_for('my_events'))
    except Exception as e:
        flash(f'Registration could not be completed: {str(e)}', 'danger')
        return redirect(url_for('event_details', event_id=event_id))

@app.route('/registration/<int:registration_id>/cancel', methods=['POST'])
@role_required(['Student'])
def cancel_registration(registration_id):
    """Allows student to cancel their event registration before attendance is marked."""
    user_id = session['user_id']
    reg = query_db(
        """SELECT r.*, a.attendance_id 
           FROM REGISTRATIONS r 
           LEFT JOIN ATTENDANCE a ON r.registration_id = a.registration_id 
           WHERE r.registration_id = %s AND r.user_id = %s""",
        (registration_id, user_id),
        one=True
    )

    if not reg:
        flash('Registration not found.', 'danger')
        return redirect(url_for('my_events'))

    if reg.get('attendance_id'):
        flash('Cannot cancel registration: Attendance has already been marked for this event.', 'warning')
        return redirect(url_for('my_events'))

    execute_db(
        "UPDATE REGISTRATIONS SET status = 'Cancelled' WHERE registration_id = %s",
        (registration_id,)
    )
    flash('Your registration has been cancelled.', 'info')
    return redirect(url_for('my_events'))

@app.route('/ticket/<string:qr_token>')
@login_required
def view_ticket(qr_token):
    """View a standalone digital ticket / QR pass suitable for printing or mobile presentation."""
    ticket = query_db(
        """SELECT r.*, e.title, e.description, e.date, e.time, e.venue, e.category,
                  u.name AS student_name, u.email AS student_email, u.department AS student_dept,
                  org.name AS organizer_name,
                  a.attendance_status, a.marked_at
           FROM REGISTRATIONS r
           JOIN EVENTS e ON r.event_id = e.event_id
           JOIN USERS u ON r.user_id = u.user_id
           JOIN USERS org ON e.created_by = org.user_id
           LEFT JOIN ATTENDANCE a ON r.registration_id = a.registration_id
           WHERE r.qr_token = %s""",
        (qr_token,),
        one=True
    )

    if not ticket:
        flash('Invalid or non-existent ticket token.', 'danger')
        return redirect(url_for('index'))

    # Permission check: Student owner, event organizer, or Admin
    if session.get('role') == 'Student' and ticket['user_id'] != session.get('user_id'):
        flash('Unauthorized to view this ticket.', 'danger')
        return redirect(url_for('student_dashboard'))

    qr_image = generate_qr_code(qr_token, ticket['title'], ticket['student_name'])
    return render_template('ticket.html', ticket=ticket, qr_image=qr_image)

# ====================================================================
# Organizer Portal Routes
# ====================================================================

@app.route('/organizer/dashboard')
@role_required(['Organizer', 'Admin'])
def organizer_dashboard():
    """Dashboard for organizers displaying their events, registrations, and attendance metrics."""
    user_id = session['user_id']
    is_admin = session.get('role') == 'Admin'

    # Filter events: Admin sees all events; Organizer sees their own
    if is_admin:
        events = query_db(
            """SELECT e.*, u.name AS organizer_name,
                      (SELECT COUNT(*) FROM REGISTRATIONS WHERE event_id = e.event_id AND status = 'Confirmed') AS reg_count,
                      (SELECT COUNT(*) FROM ATTENDANCE a JOIN REGISTRATIONS r ON a.registration_id = r.registration_id WHERE r.event_id = e.event_id AND a.attendance_status = 'Present') AS attended_count
               FROM EVENTS e
               JOIN USERS u ON e.created_by = u.user_id
               ORDER BY e.date DESC"""
        )
    else:
        events = query_db(
            """SELECT e.*, u.name AS organizer_name,
                      (SELECT COUNT(*) FROM REGISTRATIONS WHERE event_id = e.event_id AND status = 'Confirmed') AS reg_count,
                      (SELECT COUNT(*) FROM ATTENDANCE a JOIN REGISTRATIONS r ON a.registration_id = r.registration_id WHERE r.event_id = e.event_id AND a.attendance_status = 'Present') AS attended_count
               FROM EVENTS e
               JOIN USERS u ON e.created_by = u.user_id
               WHERE e.created_by = %s
               ORDER BY e.date DESC""",
            (user_id,)
        )

    # Compute high-level stats
    total_events = len(events)
    total_registrations = sum(e['reg_count'] for e in events)
    total_attended = sum(e['attended_count'] for e in events)
    turnout_pct = round((total_attended / total_registrations * 100), 1) if total_registrations > 0 else 0

    stats = {
        'total_events': total_events,
        'total_registrations': total_registrations,
        'total_attended': total_attended,
        'turnout_pct': turnout_pct
    }

    return render_template('organizer_dashboard.html', events=events, stats=stats)

@app.route('/organizer/create-event', methods=['GET', 'POST'])
@role_required(['Organizer', 'Admin'])
def create_event():
    """Form and action to create a new campus event."""
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        description = request.form.get('description', '').strip()
        category = request.form.get('category', 'Technical').strip()
        event_date = request.form.get('date', '').strip()
        event_time = request.form.get('time', '').strip()
        venue = request.form.get('venue', '').strip()
        capacity = request.form.get('capacity', '100').strip()

        if not title or not description or not event_date or not event_time or not venue:
            flash('All event fields are required.', 'danger')
            return render_template('create_event.html')

        try:
            capacity_num = int(capacity)
            if capacity_num <= 0:
                raise ValueError()
        except ValueError:
            flash('Capacity must be a positive number greater than 0.', 'danger')
            return render_template('create_event.html')

        try:
            execute_db(
                """INSERT INTO EVENTS (created_by, title, description, category, date, time, venue, capacity, status)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'Open')""",
                (session['user_id'], title, description, category, event_date, event_time, venue, capacity_num)
            )
            flash(f"Event '{title}' created successfully!", 'success')
            return redirect(url_for('organizer_dashboard'))
        except Exception as e:
            flash(f'Error creating event: {str(e)}', 'danger')

    return render_template('create_event.html')

@app.route('/organizer/event/<int:event_id>/edit', methods=['GET', 'POST'])
@role_required(['Organizer', 'Admin'])
def edit_event(event_id):
    """Edit existing event details with authorization check."""
    event = query_db("SELECT * FROM EVENTS WHERE event_id = %s", (event_id,), one=True)
    if not event:
        flash('Event not found.', 'danger')
        return redirect(url_for('organizer_dashboard'))

    # Ensure only the organizer who created it (or Admin) can edit
    if session.get('role') != 'Admin' and event['created_by'] != session.get('user_id'):
        flash('You are not authorized to edit this event.', 'danger')
        return redirect(url_for('organizer_dashboard'))

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        description = request.form.get('description', '').strip()
        category = request.form.get('category', 'Technical').strip()
        event_date = request.form.get('date', '').strip()
        event_time = request.form.get('time', '').strip()
        venue = request.form.get('venue', '').strip()
        capacity = request.form.get('capacity', '100').strip()
        status = request.form.get('status', 'Open').strip()

        try:
            capacity_num = int(capacity)
            execute_db(
                """UPDATE EVENTS 
                   SET title = %s, description = %s, category = %s, date = %s, time = %s,
                       venue = %s, capacity = %s, status = %s
                   WHERE event_id = %s""",
                (title, description, category, event_date, event_time, venue, capacity_num, status, event_id)
            )
            flash('Event updated successfully!', 'success')
            return redirect(url_for('organizer_dashboard'))
        except Exception as e:
            flash(f'Failed to update event: {str(e)}', 'danger')

    return render_template('edit_event.html', event=event)

@app.route('/organizer/event/<int:event_id>/delete', methods=['POST'])
@role_required(['Organizer', 'Admin'])
def delete_event(event_id):
    """Delete event and cascade associations."""
    event = query_db("SELECT * FROM EVENTS WHERE event_id = %s", (event_id,), one=True)
    if not event:
        flash('Event not found.', 'danger')
        return redirect(url_for('organizer_dashboard'))

    if session.get('role') != 'Admin' and event['created_by'] != session.get('user_id'):
        flash('You are not authorized to delete this event.', 'danger')
        return redirect(url_for('organizer_dashboard'))

    try:
        execute_db("DELETE FROM EVENTS WHERE event_id = %s", (event_id,))
        flash('Event removed successfully.', 'success')
    except Exception as e:
        flash(f'Error deleting event: {str(e)}', 'danger')

    return redirect(url_for('organizer_dashboard'))

@app.route('/organizer/event/<int:event_id>/participants')
@role_required(['Organizer', 'Admin'])
def view_participants(event_id):
    """View all registered students for an event, with manual attendance toggle."""
    event = query_db("SELECT * FROM EVENTS WHERE event_id = %s", (event_id,), one=True)
    if not event:
        flash('Event not found.', 'danger')
        return redirect(url_for('organizer_dashboard'))

    if session.get('role') != 'Admin' and event['created_by'] != session.get('user_id'):
        flash('Access unauthorized for this event roster.', 'danger')
        return redirect(url_for('organizer_dashboard'))

    participants = query_db(
        """SELECT r.registration_id, r.registered_at, r.status, r.qr_token,
                  u.user_id, u.name, u.email, u.department, u.phone,
                  a.attendance_id, a.attendance_status, a.marked_at,
                  marker.name AS marked_by_name
           FROM REGISTRATIONS r
           JOIN USERS u ON r.user_id = u.user_id
           LEFT JOIN ATTENDANCE a ON r.registration_id = a.registration_id
           LEFT JOIN USERS marker ON a.marked_by = marker.user_id
           WHERE r.event_id = %s
           ORDER BY r.registered_at ASC""",
        (event_id,)
    )

    attended_count = sum(1 for p in participants if p.get('attendance_status') == 'Present')

    return render_template(
        'participants.html',
        event=event,
        participants=participants,
        attended_count=attended_count,
        total_participants=len(participants)
    )

@app.route('/organizer/event/<int:event_id>/scan')
@role_required(['Organizer', 'Admin'])
def scan_attendance(event_id):
    """Real-time QR code camera scanner and manual token entry page."""
    event = query_db("SELECT * FROM EVENTS WHERE event_id = %s", (event_id,), one=True)
    if not event:
        flash('Event not found.', 'danger')
        return redirect(url_for('organizer_dashboard'))

    if session.get('role') != 'Admin' and event['created_by'] != session.get('user_id'):
        flash('Unauthorized to manage attendance for this event.', 'danger')
        return redirect(url_for('organizer_dashboard'))

    # Recent attendance scans for live feedback
    recent_scans = query_db(
        """SELECT a.marked_at, a.attendance_status, u.name AS student_name, u.email, u.department
           FROM ATTENDANCE a
           JOIN REGISTRATIONS r ON a.registration_id = r.registration_id
           JOIN USERS u ON r.user_id = u.user_id
           WHERE r.event_id = %s
           ORDER BY a.marked_at DESC
           LIMIT 10""",
        (event_id,)
    )

    total_registered = query_db(
        "SELECT COUNT(*) AS cnt FROM REGISTRATIONS WHERE event_id = %s AND status = 'Confirmed'",
        (event_id,),
        one=True
    )['cnt']

    total_present = query_db(
        """SELECT COUNT(*) AS cnt FROM ATTENDANCE a
           JOIN REGISTRATIONS r ON a.registration_id = r.registration_id
           WHERE r.event_id = %s AND a.attendance_status = 'Present'""",
        (event_id,),
        one=True
    )['cnt']

    return render_template(
        'scan_attendance.html',
        event=event,
        recent_scans=recent_scans,
        total_registered=total_registered,
        total_present=total_present
    )

@app.route('/api/attendance/mark', methods=['POST'])
@role_required(['Organizer', 'Admin'])
def mark_attendance_api():
    """
    API endpoint for marking attendance via scanned QR token or manual entry.
    Validates token, verifies registration matches event, prevents duplicates.
    """
    data = request.get_json() or {}
    qr_token = data.get('qr_token', '').strip().upper()
    event_id = data.get('event_id')

    if not qr_token or not event_id:
        return jsonify({'success': False, 'message': 'Missing QR token or event ID.'}), 400

    try:
        event_id = int(event_id)
    except ValueError:
        return jsonify({'success': False, 'message': 'Invalid event ID.'}), 400

    # Retrieve registration details
    registration = query_db(
        """SELECT r.*, u.name AS student_name, u.email, u.department, e.title AS event_title
           FROM REGISTRATIONS r
           JOIN USERS u ON r.user_id = u.user_id
           JOIN EVENTS e ON r.event_id = e.event_id
           WHERE r.qr_token = %s""",
        (qr_token,),
        one=True
    )

    if not registration:
        return jsonify({'success': False, 'message': 'Invalid QR Token: No registration found.'}), 404

    if registration['event_id'] != event_id:
        return jsonify({
            'success': False,
            'message': f"Token belongs to another event ('{registration['event_title']}'), not this event!"
        }), 400

    if registration['status'] != 'Confirmed':
        return jsonify({'success': False, 'message': 'This registration was cancelled.'}), 400

    # Check if attendance already marked
    existing_attendance = query_db(
        "SELECT * FROM ATTENDANCE WHERE registration_id = %s",
        (registration['registration_id'],),
        one=True
    )

    if existing_attendance:
        marked_time = str(existing_attendance['marked_at'])
        return jsonify({
            'success': False,
            'already_marked': True,
            'message': f"Attendance ALREADY marked for {registration['student_name']} on {marked_time}.",
            'student_name': registration['student_name'],
            'email': registration['email'],
            'department': registration['department'],
            'marked_at': marked_time
        }), 409

    # Record attendance
    try:
        execute_db(
            """INSERT INTO ATTENDANCE (registration_id, attendance_status, marked_by)
               VALUES (%s, 'Present', %s)""",
            (registration['registration_id'], session['user_id'])
        )
        return jsonify({
            'success': True,
            'message': f"Attendance successfully marked for {registration['student_name']}!",
            'student_name': registration['student_name'],
            'email': registration['email'],
            'department': registration['department'],
            'marked_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }), 200
    except Exception as e:
        return jsonify({'success': False, 'message': f"Database error: {str(e)}"}), 500

@app.route('/organizer/event/<int:event_id>/manual-attendance', methods=['POST'])
@role_required(['Organizer', 'Admin'])
def manual_attendance_toggle(event_id):
    """Allows organizer to manually mark or unmark attendance from the participant table."""
    registration_id = request.form.get('registration_id')
    action = request.form.get('action')  # 'mark_present' or 'mark_absent'

    if not registration_id:
        flash('Invalid registration.', 'danger')
        return redirect(url_for('view_participants', event_id=event_id))

    if action == 'mark_present':
        existing = query_db("SELECT * FROM ATTENDANCE WHERE registration_id = %s", (registration_id,), one=True)
        if not existing:
            execute_db(
                "INSERT INTO ATTENDANCE (registration_id, attendance_status, marked_by) VALUES (%s, 'Present', %s)",
                (registration_id, session['user_id'])
            )
            flash('Participant marked as Present.', 'success')
    elif action == 'mark_absent':
        execute_db("DELETE FROM ATTENDANCE WHERE registration_id = %s", (registration_id,))
        flash('Participant attendance cleared (Marked Absent).', 'info')

    return redirect(url_for('view_participants', event_id=event_id))

@app.route('/organizer/event/<int:event_id>/report')
@role_required(['Organizer', 'Admin'])
def attendance_report(event_id):
    """Generates detailed attendance report and analytics for an event."""
    event = query_db(
        """SELECT e.*, u.name AS organizer_name, u.email AS organizer_email, u.department AS organizer_dept
           FROM EVENTS e
           JOIN USERS u ON e.created_by = u.user_id
           WHERE e.event_id = %s""",
        (event_id,),
        one=True
    )
    if not event:
        flash('Event not found.', 'danger')
        return redirect(url_for('organizer_dashboard'))

    attendees = query_db(
        """SELECT r.registration_id, r.registered_at, r.qr_token,
                  u.name, u.email, u.department, u.phone,
                  COALESCE(a.attendance_status, 'Absent') AS status,
                  a.marked_at
           FROM REGISTRATIONS r
           JOIN USERS u ON r.user_id = u.user_id
           LEFT JOIN ATTENDANCE a ON r.registration_id = a.registration_id
           WHERE r.event_id = %s AND r.status = 'Confirmed'
           ORDER BY status DESC, u.name ASC""",
        (event_id,)
    )

    total_registered = len(attendees)
    total_present = sum(1 for a in attendees if a['status'] == 'Present')
    total_absent = total_registered - total_present
    turnout_pct = round((total_present / total_registered * 100), 1) if total_registered > 0 else 0

    stats = {
        'total_registered': total_registered,
        'total_present': total_present,
        'total_absent': total_absent,
        'turnout_pct': turnout_pct,
        'capacity': event['capacity']
    }

    return render_template('attendance_report.html', event=event, attendees=attendees, stats=stats)

# ====================================================================
# Administrator Portal Routes
# ====================================================================

@app.route('/admin/dashboard')
@role_required(['Admin'])
def admin_dashboard():
    """Central administrative hub with global statistics and recent system actions."""
    pending_requests = query_db(
        "SELECT * FROM ORGANIZER_REQUESTS WHERE status = 'Pending' ORDER BY created_at ASC"
    )
    reviewed_requests = query_db(
        """SELECT r.*, u.name AS reviewer_name
           FROM ORGANIZER_REQUESTS r
           LEFT JOIN USERS u ON r.reviewed_by = u.user_id
           WHERE r.status != 'Pending'
           ORDER BY r.reviewed_at DESC, r.created_at DESC
           LIMIT 8"""
    )
    pending_approvals = query_db(
        "SELECT * FROM USERS WHERE role = 'Organizer' AND is_approved = FALSE ORDER BY created_at ASC"
    )

    stats = {
        'total_users': query_db("SELECT COUNT(*) AS cnt FROM USERS", one=True)['cnt'],
        'total_students': query_db("SELECT COUNT(*) AS cnt FROM USERS WHERE role = 'Student'", one=True)['cnt'],
        'total_organizers': query_db("SELECT COUNT(*) AS cnt FROM USERS WHERE role = 'Organizer'", one=True)['cnt'],
        'pending_organizers': len(pending_requests) + len(pending_approvals),
        'total_events': query_db("SELECT COUNT(*) AS cnt FROM EVENTS", one=True)['cnt'],
        'total_registrations': query_db("SELECT COUNT(*) AS cnt FROM REGISTRATIONS WHERE status = 'Confirmed'", one=True)['cnt'],
        'total_attendance': query_db("SELECT COUNT(*) AS cnt FROM ATTENDANCE WHERE attendance_status = 'Present'", one=True)['cnt']
    }

    recent_events = query_db(
        """SELECT e.*, u.name AS organizer_name,
                  (SELECT COUNT(*) FROM REGISTRATIONS WHERE event_id = e.event_id AND status = 'Confirmed') AS reg_count
           FROM EVENTS e
           JOIN USERS u ON e.created_by = u.user_id
           ORDER BY e.created_at DESC
           LIMIT 5"""
    )

    recent_registrations = query_db(
        """SELECT r.registered_at, u.name AS student_name, u.email, e.title AS event_title
           FROM REGISTRATIONS r
           JOIN USERS u ON r.user_id = u.user_id
           JOIN EVENTS e ON r.event_id = e.event_id
           ORDER BY r.registered_at DESC
           LIMIT 5"""
    )

    return render_template(
        'admin_dashboard.html',
        stats=stats,
        recent_events=recent_events,
        recent_registrations=recent_registrations,
        pending_approvals=pending_approvals,
        pending_requests=pending_requests,
        reviewed_requests=reviewed_requests
    )

@app.route('/admin/users', methods=['GET', 'POST'])
@role_required(['Admin'])
def manage_users():
    """User management: list users, approve organizers, create organizers/admins, delete users."""
    if request.method == 'POST':
        # Admin creates new user (Organizer or Admin)
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        role = request.form.get('role', 'Organizer')
        department = request.form.get('department', 'Computer Science').strip()

        if not name or not email or not password:
            flash('All user fields are required.', 'danger')
        else:
            existing = query_db("SELECT user_id FROM USERS WHERE email = %s", (email,), one=True)
            if existing:
                flash('A user with that email already exists.', 'warning')
            else:
                pwd_hash = generate_password_hash(password)
                execute_db(
                    """INSERT INTO USERS (name, email, password_hash, role, department, is_approved)
                       VALUES (%s, %s, %s, %s, %s, TRUE)""",
                    (name, email, pwd_hash, role, department)
                )
                flash(f"User '{name}' with role '{role}' created successfully!", 'success')

    filter_role = request.args.get('role', 'All')
    if filter_role and filter_role != 'All':
        users = query_db("SELECT * FROM USERS WHERE role = %s ORDER BY created_at DESC", (filter_role,))
    else:
        users = query_db("SELECT * FROM USERS ORDER BY created_at DESC")

    return render_template('manage_users.html', users=users, filter_role=filter_role)

@app.route('/admin/organizer-requests/<int:request_id>/approve', methods=['POST'])
@role_required(['Admin'])
def approve_organizer_request(request_id):
    """Approve an organizer access request so the user can create their account."""
    org_req = query_db("SELECT * FROM ORGANIZER_REQUESTS WHERE request_id = %s", (request_id,), one=True)
    if not org_req:
        flash('Organizer request not found.', 'danger')
        return redirect(url_for('admin_dashboard'))

    execute_db(
        """UPDATE ORGANIZER_REQUESTS
           SET status = 'Approved', reviewed_by = %s, reviewed_at = CURRENT_TIMESTAMP
           WHERE request_id = %s""",
        (session['user_id'], request_id)
    )
    # If an existing organizer account already exists for this email, mark it approved too
    execute_db(
        "UPDATE USERS SET is_approved = TRUE WHERE email = %s AND role = 'Organizer'",
        (org_req['email'].strip().lower(),)
    )
    flash(f"Approved organizer request for {org_req['name']} ({org_req['email']}). They can now create their organizer account.", 'success')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/organizer-requests/<int:request_id>/reject', methods=['POST'])
@role_required(['Admin'])
def reject_organizer_request(request_id):
    """Reject an organizer access request and block organizer registration/access."""
    org_req = query_db("SELECT * FROM ORGANIZER_REQUESTS WHERE request_id = %s", (request_id,), one=True)
    if not org_req:
        flash('Organizer request not found.', 'danger')
        return redirect(url_for('admin_dashboard'))

    execute_db(
        """UPDATE ORGANIZER_REQUESTS
           SET status = 'Rejected', reviewed_by = %s, reviewed_at = CURRENT_TIMESTAMP
           WHERE request_id = %s""",
        (session['user_id'], request_id)
    )
    # Also revoke approval if an organizer account exists for this email
    execute_db(
        "UPDATE USERS SET is_approved = FALSE WHERE email = %s AND role = 'Organizer'",
        (org_req['email'].strip().lower(),)
    )
    flash(f"Rejected organizer request for {org_req['name']} ({org_req['email']}).", 'warning')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/users/<int:user_id>/approve', methods=['POST'])
@role_required(['Admin'])
def approve_organizer(user_id):
    """Approve pending organizer account."""
    execute_db("UPDATE USERS SET is_approved = TRUE WHERE user_id = %s", (user_id,))
    flash('Organizer account approved successfully.', 'success')
    return redirect(url_for('manage_users'))

@app.route('/admin/users/<int:user_id>/reject', methods=['POST'])
@role_required(['Admin'])
def reject_organizer(user_id):
    """Reject / revoke an organizer account's approval."""
    if user_id == session.get('user_id'):
        flash('You cannot revoke your own account.', 'danger')
        return redirect(url_for('admin_dashboard'))
    execute_db("UPDATE USERS SET is_approved = FALSE WHERE user_id = %s AND role = 'Organizer'", (user_id,))
    flash('Organizer account approval revoked.', 'warning')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/users/<int:user_id>/delete', methods=['POST'])
@role_required(['Admin'])
def delete_user(user_id):
    """Delete user account (cannot delete oneself)."""
    if user_id == session.get('user_id'):
        flash('You cannot delete your own active administrator account.', 'danger')
        return redirect(url_for('manage_users'))

    execute_db("DELETE FROM USERS WHERE user_id = %s", (user_id,))
    flash('User deleted successfully.', 'info')
    return redirect(url_for('manage_users'))

@app.route('/admin/events')
@role_required(['Admin'])
def manage_events():
    """Global event management for administrators."""
    events = query_db(
        """SELECT e.*, u.name AS organizer_name,
                  (SELECT COUNT(*) FROM REGISTRATIONS WHERE event_id = e.event_id AND status = 'Confirmed') AS reg_count,
                  (SELECT COUNT(*) FROM ATTENDANCE a JOIN REGISTRATIONS r ON a.registration_id = r.registration_id WHERE r.event_id = e.event_id AND a.attendance_status = 'Present') AS attended_count
           FROM EVENTS e
           JOIN USERS u ON e.created_by = u.user_id
           ORDER BY e.created_at DESC"""
    )
    return render_template('manage_events.html', events=events)

# ====================================================================
# Error Handlers
# ====================================================================

@app.errorhandler(404)
def page_not_found(e):
    return render_template('error.html', error_code=404, message="The page or event you are looking for does not exist."), 404

@app.errorhandler(500)
def internal_server_error(e):
    return render_template('error.html', error_code=500, message="An internal server error occurred. Please contact the administrator."), 500

@app.errorhandler(403)
def forbidden(e):
    return render_template('error.html', error_code=403, message="Access forbidden: You do not have permission to view this resource."), 403

if __name__ == '__main__':
    # Launch application server
    port = int(os.environ.get('PORT', Config.PORT))
    debug_mode = os.environ.get('FLASK_DEBUG', 'False').lower() in ('true', '1')
    print(f"\n=======================================================")
    print(f" CAMPUS EVENT MANAGEMENT SYSTEM IS RUNNING")
    print(f" Access URL: http://localhost:{port}")
    print(f"=======================================================\n")
    app.run(host='0.0.0.0', port=port, debug=debug_mode)

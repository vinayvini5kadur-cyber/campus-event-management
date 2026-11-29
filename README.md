# Campus Event Management System

A full-stack, responsive web application designed for college campus event coordination, digital QR ticketing, and automated attendance management. Developed as a **Computer Science & Engineering (CSE) Engineering Mini-Project**.

---

## 1. Project Overview

Campus Event Management System streamlines college events by replacing paper registration sheets and manual roll-calls with a modern web portal.

### Key Features:
- **Student Portal**: Browse events with live search/filters, one-click registration, automated digital QR passes, and real-time attendance history.
- **Organizer Portal**: Create and manage campus events, monitor participant capacities, launch live browser-camera QR scanner, and export official attendance reports.
- **Administrator Hub**: Global oversight of events, users, student records, and approval of faculty/organizer accounts.
- **QR Code Attendance Verification**: Every registration receives an unpredictable, cryptographically generated token. Organizers scan student QR passes using any phone or laptop camera with instant duplicate-scan rejection and audio feedback.
- **Role-Based Access Control (RBAC)**: Backend verification on every protected route prevents privilege escalation between Students, Organizers, and Admins.
- **Relational Integrity**: MySQL with InnoDB storage engine enforcing primary keys, foreign keys (`ON DELETE CASCADE`), and unique constraints (`UNIQUE(user_id, event_id)`).

---

## 2. Technology Stack

- **Frontend**: HTML5, CSS3, Bootstrap 5.3, Lucide Icons, JavaScript (Fetch API, HTML5-QRCode, Web Audio API, Chart.js).
- **Backend**: Python 3.10+, Flask framework, Jinja2 template engine, Werkzeug security, Gunicorn (production WSGI).
- **Database**: 
  - **Production**: PostgreSQL (Render, Neon, Supabase) via `psycopg2-binary`.
  - **Local / Self-hosted**: MySQL Server (InnoDB storage engine) via `mysql-connector-python`.
  - **Offline / Viva Mode**: Intelligent SQLite fallback (`campus_events.db`).
- **QR Engine**: Python `qrcode` library with Pillow (PIL) for image and Base64 data-URL generation.
- **Deployment**: Render Blueprint (`render.yaml`), Gunicorn, ProxyFix. See [DEPLOYMENT.md](DEPLOYMENT.md).

---

## 3. Project Directory Structure

```
Campus_Event_Management/
│
├── app.py                      # Main Flask application & route controllers
├── config.py                   # Configuration & environment variable loader
├── database.py                 # MySQL / InnoDB connection & query helpers
├── requirements.txt            # Python dependencies list
├── schema.sql                  # MySQL database creation & seed data script
├── test_app.py                 # Automated unit and integration test suite
├── .env.example                # Template for environment credentials
├── README.md                   # Complete documentation & viva guide
│
├── templates/                  # Jinja2 HTML Templates
│   ├── base.html               # Shared layout, navbar, flash messages, footer
│   ├── index.html              # Landing page with hero, statistics & about
│   ├── login.html              # Role-based sign in page
│   ├── register.html           # Public student registration
│   ├── student_dashboard.html  # Student home with passes & stats
│   ├── events.html             # Event catalog with live search & filters
│   ├── event_details.html      # Event description & registration button
│   ├── my_events.html          # Student's registered passes & status
│   ├── student_profile.html    # Student profile details
│   ├── ticket.html             # Printable digital QR pass card
│   ├── organizer_dashboard.html# Organizer management hub & metrics
│   ├── create_event.html       # Event creation form
│   ├── edit_event.html         # Event editing & deletion form
│   ├── participants.html       # Student roster with manual attendance toggle
│   ├── scan_attendance.html    # Live camera QR scanner & manual input
│   ├── attendance_report.html  # Printable official college attendance ledger
│   ├── admin_dashboard.html    # Administrator hub with system analytics
│   ├── manage_users.html       # User directory & organizer approvals
│   ├── manage_events.html      # Admin event moderation
│   └── error.html              # Custom error pages (404, 500, 403)
│
├── static/
│   ├── css/
│   │   └── style.css           # Custom college portal styling & animations
│   ├── js/
│   │   └── script.js           # Live search, audio chimes & QR scanning logic
│   └── qr_codes/               # Generated PNG QR codes for registrations
│
└── utils/
    ├── __init__.py
    └── qr_helper.py            # Token generation & QR image rendering
```

---

## 4. Database Schema (MySQL InnoDB)

The database name is `Campus_Event_DB`. The relational schema includes 4 core tables:

### 1. `USERS`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `user_id` | INT | PK, AUTO_INCREMENT | Unique user identifier |
| `name` | VARCHAR(100) | NOT NULL | User's full name |
| `email` | VARCHAR(150) | NOT NULL, UNIQUE | College email address |
| `password_hash`| VARCHAR(255) | NOT NULL | Werkzeug-hashed password |
| `role` | ENUM | 'Student', 'Organizer', 'Admin' | Access role |
| `department` | VARCHAR(100) | DEFAULT 'Computer Science' | Academic department |
| `phone` | VARCHAR(20) | NULL | Contact number |
| `is_approved` | BOOLEAN | DEFAULT TRUE | Approval flag for organizers |
| `created_at` | TIMESTAMP | DEFAULT CURRENT_TIMESTAMP | Account creation date |

### 2. `EVENTS`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `event_id` | INT | PK, AUTO_INCREMENT | Unique event identifier |
| `created_by` | INT | FK -> `USERS(user_id)` | Organizer who created event |
| `title` | VARCHAR(200) | NOT NULL | Title of event |
| `description` | TEXT | NOT NULL | Complete event information |
| `category` | VARCHAR(50) | DEFAULT 'Technical' | Workshop, Cultural, etc. |
| `date` | DATE | NOT NULL | Date of event |
| `time` | TIME | NOT NULL | Start time |
| `venue` | VARCHAR(150) | NOT NULL | Location/Auditorium/Lab |
| `capacity` | INT | NOT NULL | Maximum seat capacity |
| `status` | ENUM | 'Open', 'Closed', 'Cancelled', 'Completed' | Current status |
| `created_at` | TIMESTAMP | DEFAULT CURRENT_TIMESTAMP | Creation timestamp |

### 3. `REGISTRATIONS`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `registration_id` | INT | PK, AUTO_INCREMENT | Unique registration ID |
| `user_id` | INT | FK -> `USERS(user_id)` | Student who registered |
| `event_id` | INT | FK -> `EVENTS(event_id)`| Event registered for |
| `registered_at` | TIMESTAMP | DEFAULT CURRENT_TIMESTAMP | Registration timestamp |
| `status` | ENUM | 'Confirmed', 'Cancelled' | Registration status |
| `qr_token` | VARCHAR(64) | NOT NULL, UNIQUE | Secure cryptographic token |
| **Constraint** | UNIQUE | `(user_id, event_id)` | Prevents duplicate student registrations |

### 4. `ATTENDANCE`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `attendance_id` | INT | PK, AUTO_INCREMENT | Unique attendance ID |
| `registration_id`| INT | FK -> `REGISTRATIONS`, UNIQUE | Registration marked present |
| `attendance_status` | ENUM | 'Present', 'Absent' | Attendance state |
| `marked_at` | TIMESTAMP | DEFAULT CURRENT_TIMESTAMP | Scan timestamp |
| `marked_by` | INT | FK -> `USERS(user_id)` | Organizer who scanned pass |

---

## 5. Setup & Installation Guide

### Prerequisites:
1. **Python 3.10 or higher** installed.
2. **MySQL Server** (via MySQL Community Server, XAMPP, or WAMP) OR Python's built-in SQLite (works automatically out of the box).
3. **VS Code** (recommended editor).

### Step 1: Open the Project in VS Code
Open VS Code, click **File > Open Folder...**, and select the project directory.

### Step 2: Configure Environment Variables
Copy `.env.example` to create `.env`:
```bash
cp .env.example .env
```
Open `.env` and set your MySQL credentials:
```env
SECRET_KEY=campus_event_mgmt_super_secret_key_2026

# MySQL Database Settings
DB_HOST=localhost
DB_PORT=3306
DB_USER=root
DB_PASSWORD=your_mysql_password
DB_NAME=Campus_Event_DB

# Set to True if MySQL is not running on your machine (enables zero-config SQLite mode)
USE_SQLITE_FALLBACK=True
```

### Step 3: Install Dependencies
Open the VS Code Terminal (`Ctrl + ~`) and run:
```bash
pip install -r requirements.txt
```

### Step 4: Initialize the Database (MySQL)
If using MySQL:
1. Start MySQL in XAMPP or Windows Services.
2. Run the SQL schema:
```bash
mysql -u root -p < schema.sql
```
*(Alternatively, simply start `app.py` or run `python database.py` — it automatically connects, creates the schema, and seeds sample data).*

### Step 5: Run the Web Application
```bash
python app.py
```
Open your browser and navigate to:
**http://localhost:5000**

---

## 6. Pre-Configured Demo Accounts (College Viva)

Use these accounts to demonstrate role-based access during your viva evaluation:

| Role | Email Address | Password | Permissions |
|---|---|---|---|
| **Administrator** | `admin@campus.edu` | `admin123` | Full system access, approve organizers, manage all events/users |
| **Organizer** | `organizer@campus.edu` | `password123` | Create events, camera QR scanner, view roster, attendance reports |
| **Student** | `student@campus.edu` | `password123` | Browse events, one-click register, view QR passes, cancel registration |

---

## 7. How QR Code Attendance Works

1. **Student Registration**: When a student clicks "Register" on an event, backend executes:
   - Capacity check: `reg_count < capacity`.
   - Duplicate check: verifies student has not already registered.
   - Generates a cryptographic token (e.g. `EVT-4B8F12C9-7E3D8A10`).
   - Generates and stores a high-contrast QR image in `static/qr_codes/`.
2. **Presentation**: The student opens their pass in **My Registered Events** on their phone or prints it.
3. **Scanner Gate**: The organizer opens the **Scan Attendance** page for the event.
   - Point the camera at the student's screen or paper ticket.
   - The scanner decodes the token and sends a POST request to `/api/attendance/mark`.
   - The backend validates that the token belongs to that specific event and is active.
   - Attendance is inserted into the `ATTENDANCE` table.
   - Audio chime plays and attendee details appear on screen.
   - If the same token is scanned a second time, the system flags it as **ALREADY MARKED** and displays the exact time it was marked.
4. **Manual Fallback**: If a camera is unavailable or broken, organizers can type the token directly into the manual entry box or toggle attendance inside the participant roster table.

---

## 8. College Viva Questions & Answers

**Q1: How do you prevent SQL Injection in your project?**  
**A:** All database queries use parameterized SQL statements (`%s` with tuple arguments). The query structure and user input are sent separately to the MySQL driver, ensuring malicious inputs are treated as literal strings and cannot alter SQL command logic.

**Q2: How are user passwords secured?**  
**A:** Passwords are never stored in plaintext. We use Werkzeug's `generate_password_hash()` which employs a salted, secure hashing algorithm (`scrypt`), making brute-force and rainbow table attacks computationally infeasible.

**Q3: How do you enforce Role-Based Access Control?**  
**A:** We use Python function decorators (`@role_required(['Organizer', 'Admin'])`). Whenever a route is accessed, the decorator inspects the session's `role` on the server side. If unauthorized, the user is redirected to their own dashboard with a warning message. Hiding buttons on the frontend is never relied upon for security.

**Q4: How is duplicate registration prevented?**  
**A:** At the database level, a compound unique constraint `UNIQUE KEY (user_id, event_id)` in the `REGISTRATIONS` table prevents duplicate rows. At the application level, a verification query runs prior to insertion.

**Q5: What happens when an event reaches maximum capacity?**  
**A:** The registration endpoint queries the current count of confirmed registrations (`COUNT(*) WHERE event_id = e.event_id AND status = 'Confirmed'`). If the count meets or exceeds the event's `capacity`, the registration button is disabled and registration requests are rejected with an error notification.

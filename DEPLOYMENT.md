# Public Deployment Guide: Campus Event Management System (Render)

This guide walks you through deploying your **Campus Event Management System** publicly to [Render](https://render.com) so that students, faculty organizers, and administrators can access the portal from any device (smartphones, laptops, tablets) via a public HTTPS URL.

---

## 1. What Has Been Prepared In Your Project

Your project is now fully configured for production:
- **Production WSGI Server**: Configured for **Gunicorn** (`gunicorn app:app`) with worker threads and reverse-proxy header handling via Werkzeug `ProxyFix`.
- **Dynamic Port Binding**: Listens dynamically on `$PORT` provided by Render (defaulting to 5000 locally).
- **Persistent Cloud Database (PostgreSQL)**: Added native PostgreSQL support with `psycopg2-binary`. The application automatically connects to PostgreSQL when `DATABASE_URL` is set, with seamless fallback to SQLite or MySQL for local development.
- **Render Blueprint (`render.yaml`)**: Automatically provisions both the Web Service and a Managed PostgreSQL database in one click.
- **Data Migration & Seed Utility**:
  - `scripts/migrate_to_postgres.py`: Migrates all existing SQLite data (users, events, tickets, attendance, and hashed passwords) directly into your live PostgreSQL database.
  - `postgres_seed_data.sql`: A pre-generated SQL script containing all current database records and sequence configurations.
- **Dependency Manifest**: `requirements.txt` updated with `gunicorn>=21.2.0` and `psycopg2-binary>=2.9.9`.

---

## 2. Step-by-Step Deployment Instructions

### Prerequisites
1. A free account on [GitHub](https://github.com).
2. A free account on [Render](https://render.com).
3. Push your project to a GitHub repository:
   ```bash
   git init
   git add .
   git commit -m "Prepare Campus Event Management System for Render deployment"
   git branch -M main
   git remote add origin https://github.com/<your-username>/<your-repo-name>.git
   git push -u origin main
   ```

---

### Option A: 1-Click Blueprint Deployment (Recommended)

Render Blueprints use the included `render.yaml` to spin up both the Web Service and the PostgreSQL database simultaneously.

1. Log in to your [Render Dashboard](https://dashboard.render.com).
2. Click **New +** in the top right corner and select **Blueprint**.
3. Connect your GitHub repository.
4. Render will read `render.yaml` and display the planned resources:
   - **Web Service**: `campus-event-management` (Python 3.12, Gunicorn)
   - **Database**: `campus-events-db` (PostgreSQL Free Tier)
5. Click **Apply**.
6. Render will build and deploy the web service and automatically link the PostgreSQL database via `DATABASE_URL`.

---

### Option B: Manual Web Service & PostgreSQL Setup

If you prefer to configure the services manually on Render:

#### Step 1: Create the PostgreSQL Database
1. In Render Dashboard, click **New +** -> **PostgreSQL**.
2. Set:
   - **Name**: `campus-events-db`
   - **Database**: `campus_events`
   - **User**: `campus_admin`
   - **Region**: Select closest to your audience (e.g., Singapore, Frankfurt, Oregon)
   - **Plan**: **Free**
3. Click **Create Database**.
4. Once created, copy the **Internal Database URL** (e.g., `postgres://campus_admin:...@dpg-...:5432/campus_events`).

#### Step 2: Create the Web Service
1. In Render Dashboard, click **New +** -> **Web Service**.
2. Connect your GitHub repository.
3. Configure the settings:
   - **Name**: `campus-event-platform`
   - **Runtime**: `Python 3`
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `gunicorn --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 120 app:app`
   - **Plan**: **Free**
4. Under **Environment Variables**, add:
   - `PYTHON_VERSION`: `3.12.0`
   - `SECRET_KEY`: `<Generate a random secure string>`
   - `FLASK_ENV`: `production`
   - `DATABASE_URL`: `<Paste your Internal Database URL from Step 1>`
5. Click **Create Web Service**.

---

## 3. How to Migrate Your Existing Data to PostgreSQL

Your existing accounts (including your registered student accounts, demo accounts, and published events) are stored in `campus_events.db`. To copy them to your new Render PostgreSQL database:

### Method 1: Using the Migration Script (Easiest)
From your local terminal, run the included migration script with your Render **External Database URL**:
```bash
python scripts/migrate_to_postgres.py --url "postgresql://campus_admin:<password>@<external-host>.render.com/campus_events"
```
*(Get the **External Database URL** from the database dashboard on Render).*

The script will automatically:
1. Verify the schema.
2. Transfer all existing users with their exact hashed passwords.
3. Transfer all events, registrations, and attendance records.
4. Correct all PostgreSQL auto-increment sequences.

### Method 2: Using the Render Web Shell (PSQL)
1. In Render Dashboard, open your PostgreSQL database and click the **Connect** button -> **Web Shell**.
2. Open `postgres_seed_data.sql` on your computer, copy its contents, paste it into the Web Shell, and hit Enter.

---

## 4. Testing & Verifying Your Public Deployment

Once Render displays **Deploy live** (usually within 2-3 minutes), visit your public URL (e.g., `https://campus-event-platform.onrender.com`):

1. **Test Demo Login**:
   - Admin: `admin@campus.edu` / `admin123`
   - Faculty Organizer: `organizer@campus.edu` / `password123`
   - Student: `student@campus.edu` / `password123`
2. **Test Real Student Registration**:
   - Register a new account with your personal Gmail.
   - Verify that you are logged into the Student Dashboard immediately.
3. **Test QR Ticket Generation**:
   - Register for an open event.
   - Go to **My Events** -> **View Ticket Pass**.
   - Verify the modern Apple Wallet / Luma style pass with its unique cryptographic QR code.
4. **Test Mobile Attendance Scanning**:
   - Open the website on an organizer or admin phone.
   - Navigate to **Manage Events** -> **Scan Attendance**.
   - Point the camera at a student's QR pass and confirm the real-time audio chime and attendance check-in.

---

## 5. Summary of Environment Variables

| Variable | Description | Example / Default |
| :--- | :--- | :--- |
| `SECRET_KEY` | Secret key for cryptographic session cookies | `random-secure-string` |
| `DATABASE_URL` | PostgreSQL connection string | `postgresql://user:pass@host:5432/dbname` |
| `PORT` | Web port injected automatically by Render | `10000` (Render default) |
| `FLASK_ENV` | Application environment mode | `production` |
| `USE_SQLITE_FALLBACK` | Fallback to SQLite if no DB is reachable | `True` (for local development) |

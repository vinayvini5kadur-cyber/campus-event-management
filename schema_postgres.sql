-- ====================================================================
-- PostgreSQL Schema for Campus Event Management System (Render / Production)
-- ====================================================================

-- 1. USERS Table
CREATE TABLE IF NOT EXISTS USERS (
    user_id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    email VARCHAR(150) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(20) CHECK (role IN ('Student', 'Organizer', 'Admin')) NOT NULL DEFAULT 'Student',
    department VARCHAR(100) DEFAULT 'Computer Science',
    phone VARCHAR(20) DEFAULT NULL,
    is_approved BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 2. EVENTS Table
CREATE TABLE IF NOT EXISTS EVENTS (
    event_id SERIAL PRIMARY KEY,
    created_by INTEGER NOT NULL REFERENCES USERS(user_id) ON DELETE CASCADE,
    title VARCHAR(200) NOT NULL,
    description TEXT NOT NULL,
    category VARCHAR(50) DEFAULT 'Technical',
    date DATE NOT NULL,
    time TIME NOT NULL,
    venue VARCHAR(150) NOT NULL,
    capacity INTEGER NOT NULL,
    status VARCHAR(20) CHECK (status IN ('Open', 'Closed', 'Cancelled', 'Completed')) DEFAULT 'Open',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 3. REGISTRATIONS Table
CREATE TABLE IF NOT EXISTS REGISTRATIONS (
    registration_id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES USERS(user_id) ON DELETE CASCADE,
    event_id INTEGER NOT NULL REFERENCES EVENTS(event_id) ON DELETE CASCADE,
    registered_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    status VARCHAR(20) CHECK (status IN ('Confirmed', 'Cancelled')) DEFAULT 'Confirmed',
    qr_token VARCHAR(64) NOT NULL UNIQUE,
    CONSTRAINT unique_user_event_reg UNIQUE (user_id, event_id)
);

-- 4. ATTENDANCE Table
CREATE TABLE IF NOT EXISTS ATTENDANCE (
    attendance_id SERIAL PRIMARY KEY,
    registration_id INTEGER NOT NULL UNIQUE REFERENCES REGISTRATIONS(registration_id) ON DELETE CASCADE,
    attendance_status VARCHAR(20) CHECK (attendance_status IN ('Present', 'Absent')) DEFAULT 'Present',
    marked_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    marked_by INTEGER REFERENCES USERS(user_id) ON DELETE SET NULL
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_users_email ON USERS(email);
CREATE INDEX IF NOT EXISTS idx_events_date ON EVENTS(date);
CREATE INDEX IF NOT EXISTS idx_events_category ON EVENTS(category);
CREATE INDEX IF NOT EXISTS idx_reg_qr ON REGISTRATIONS(qr_token);

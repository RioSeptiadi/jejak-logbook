import os
import sqlite3
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "sentra.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    role TEXT, level TEXT, domain TEXT, stream TEXT,
    password TEXT, initials TEXT, color TEXT,
    is_admin INTEGER DEFAULT 0, photo TEXT
);
CREATE TABLE IF NOT EXISTS activity_types (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS groups (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, domain TEXT,
    archived INTEGER DEFAULT 0, position INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY, no INTEGER, name TEXT NOT NULL,
    group_id INTEGER REFERENCES groups(id), pic_id INTEGER REFERENCES users(id),
    priority TEXT, risk TEXT, start_date TEXT, due_date TEXT,
    qty_done INTEGER DEFAULT 0, qty_total INTEGER DEFAULT 0, qty_unit TEXT,
    status TEXT DEFAULT 'in_progress', note TEXT, archived INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS project_members (
    id INTEGER PRIMARY KEY, project_id INTEGER REFERENCES projects(id),
    user_id INTEGER REFERENCES users(id), role TEXT
);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY, code TEXT NOT NULL, description TEXT,
    activity_type_id INTEGER REFERENCES activity_types(id),
    project_id INTEGER REFERENCES projects(id),
    status TEXT DEFAULT 'in_progress', created_at TEXT
);
CREATE TABLE IF NOT EXISTS task_assignments (
    id INTEGER PRIMARY KEY, task_id INTEGER REFERENCES tasks(id),
    user_id INTEGER REFERENCES users(id), status TEXT DEFAULT 'in_progress',
    started_at TEXT, stopped_at TEXT, notes TEXT DEFAULT '',
    resolution TEXT DEFAULT '', shift INTEGER
);
CREATE TABLE IF NOT EXISTS hostnames (
    id INTEGER PRIMARY KEY, task_id INTEGER REFERENCES tasks(id), name TEXT
);
CREATE TABLE IF NOT EXISTS attachments (
    id INTEGER PRIMARY KEY, task_id INTEGER REFERENCES tasks(id),
    filename TEXT, stored TEXT, size INTEGER, uploaded_at TEXT
);
CREATE TABLE IF NOT EXISTS logbook (
    id INTEGER PRIMARY KEY, code TEXT, task_id INTEGER,
    user_id INTEGER REFERENCES users(id), date TEXT, hostname TEXT,
    activity_type_id INTEGER REFERENCES activity_types(id),
    request_start TEXT, response TEXT, request_end TEXT,
    description TEXT, duration_sec INTEGER, shift INTEGER
);
CREATE TABLE IF NOT EXISTS schedules (
    id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id),
    date TEXT, shift INTEGER
);
CREATE TABLE IF NOT EXISTS preferences (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    theme TEXT DEFAULT 'dark', sidebar TEXT DEFAULT 'expanded',
    motion TEXT DEFAULT 'system', density TEXT DEFAULT 'comfortable',
    projects_view TEXT DEFAULT 'timeline'
);
"""

ACTIVITY_TYPES = [
    "Incident Response (ext)", "Maintenance", "Administration", "Monitoring",
    "Supporting", "Configuration", "Troubleshoot", "Assessment",
    "Development", "Meeting",
]

USERS = [
    ("Rio Septiadi", "rio.septiadi@jejak.id", "Engineer", "L1", "OSPLA", "OS & Hypervisor", "#e8a33d"),
    ("Tegar Mukti Pratama", "tegar.pratama@jejak.id", "Engineer", "L2", "OSPLA", "OS & Hypervisor", "#e8a33d"),
    ("Dzuhri Andika Putra Susanto", "dzuhri.susanto@jejak.id", "Engineer", "L2", "OSPLA", "OS & Hypervisor", "#22c55e"),
    ("Ardi Saputra", "ardi.saputra@jejak.id", "Engineer", "L1", "OSPLA", "OS & Hypervisor", "#8b5cf6"),
    ("Devana Putra Nur Ardanu", "devana.ardanu@jejak.id", "Engineer", "L1", "OSPLA", "OS & Hypervisor", "#ec4899"),
    ("Rariq Sofyan Zul Hilmi", "rariq.hilmi@jejak.id", "Engineer", "L1", "OSPLA", "OS & Hypervisor", "#3b82f6"),
    ("Syawal Priambodho", "syawal.priambodho@jejak.id", "Engineer", "L2", "OSPLA", "OS & Hypervisor", "#22c55e"),
    ("Kriis Sopian", "kriis.sopian@jejak.id", "Engineer", "L2", "OSPLA", "OS & Hypervisor", "#8b5cf6"),
]

ADMIN = ("Admin JEJAK", "admin@jejak.id", "Admin", "—", "OSPLA",
         "All Streams", "admin123", "AS", "#8b5cf6")


def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def shift_of(dt):
    if 6 <= dt.hour < 14:
        return 1
    if 14 <= dt.hour < 22:
        return 2
    return 3


def seed():
    """Database kosong: hanya master data (user, admin, activity type, preferences)."""
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    conn = connect()
    conn.executescript(SCHEMA)
    for name, email, role, level, domain, stream, color in USERS:
        initials = "".join(p[0] for p in name.split()[:2]).upper()
        conn.execute(
            "INSERT INTO users(name,email,role,level,domain,stream,password,initials,color) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (name, email, role, level, domain, stream, "skripsi123", initials, color))
    conn.execute(
        "INSERT INTO users(name,email,role,level,domain,stream,password,initials,color,is_admin) "
        "VALUES(?,?,?,?,?,?,?,?,?,1)", ADMIN)
    for i, name in enumerate(ACTIVITY_TYPES, 1):
        conn.execute("INSERT INTO activity_types(id,name) VALUES(?,?)", (i, name))
    for r in conn.execute("SELECT id FROM users"):
        conn.execute("INSERT INTO preferences(user_id) VALUES(?)", (r["id"],))
    conn.commit()
    conn.close()


def migrate():
    conn = connect()
    if not conn.execute("SELECT name FROM sqlite_master WHERE name='users'").fetchone():
        conn.close()
        seed()
        return
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(users)")]
    if "is_admin" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN is_admin INTEGER DEFAULT 0")
    if "photo" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN photo TEXT")
    if not conn.execute("SELECT 1 FROM users WHERE is_admin=1").fetchone():
        conn.execute(
            "INSERT INTO users(name,email,role,level,domain,stream,password,initials,color,is_admin) "
            "VALUES(?,?,?,?,?,?,?,?,?,1)", ADMIN)
    for r in conn.execute("SELECT id FROM users"):
        if not conn.execute("SELECT 1 FROM preferences WHERE user_id=?",
                            (r["id"],)).fetchone():
            conn.execute("INSERT INTO preferences(user_id) VALUES(?)", (r["id"],))
    conn.commit()
    conn.close()


if __name__ == "__main__":
    seed()
    print("database seeded (kosong):", DB_PATH)

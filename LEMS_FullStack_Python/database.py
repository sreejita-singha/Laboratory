import sqlite3
from werkzeug.security import generate_password_hash
from datetime import datetime, timedelta

DB_NAME = "lems.db"

def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()

    # D1: users
    c.execute("""
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY AUTOINCREMENT,
        full_name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('STUDENT', 'FACULTY', 'LAB_ASSISTANT', 'ADMIN')),
        department TEXT,
        is_active INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)

    # D2: equipment
    c.execute("""
    CREATE TABLE IF NOT EXISTS equipment (
        equipment_id INTEGER PRIMARY KEY AUTOINCREMENT,
        asset_code TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        category TEXT NOT NULL,
        lab_name TEXT,
        quantity_total INTEGER NOT NULL,
        quantity_available INTEGER NOT NULL,
        condition_status TEXT DEFAULT 'GOOD' CHECK(condition_status IN ('GOOD', 'DAMAGED', 'UNDER_REPAIR', 'RETIRED')),
        fault_notes TEXT,
        last_service_date DATE,
        next_service_due DATE
    );
    """)

    # D3: transactions
    c.execute("""
    CREATE TABLE IF NOT EXISTS transactions (
        transaction_id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        equipment_id INTEGER NOT NULL,
        approved_by INTEGER,
        quantity INTEGER NOT NULL DEFAULT 1,
        request_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        issue_date DATE,
        due_date DATE,
        return_date DATE,
        status TEXT DEFAULT 'PENDING' CHECK(status IN ('PENDING', 'ISSUED', 'RETURNED', 'REJECTED', 'OVERDUE')),
        return_condition TEXT,
        fine_amount REAL DEFAULT 0,
        FOREIGN KEY (user_id) REFERENCES users(user_id),
        FOREIGN KEY (equipment_id) REFERENCES equipment(equipment_id),
        FOREIGN KEY (approved_by) REFERENCES users(user_id)
    );
    """)

    # D4: purchases
    c.execute("""
    CREATE TABLE IF NOT EXISTS purchases (
        purchase_id INTEGER PRIMARY KEY AUTOINCREMENT,
        equipment_id INTEGER NOT NULL,
        supplier_name TEXT NOT NULL,
        quantity INTEGER NOT NULL,
        unit_cost REAL NOT NULL,
        order_date DATE DEFAULT CURRENT_DATE,
        delivery_date DATE,
        invoice_no TEXT,
        approved_by INTEGER,
        status TEXT DEFAULT 'REQUESTED' CHECK(status IN ('REQUESTED', 'APPROVED', 'ORDERED', 'DELIVERED')),
        FOREIGN KEY (equipment_id) REFERENCES equipment(equipment_id),
        FOREIGN KEY (approved_by) REFERENCES users(user_id)
    );
    """)

    # Audit Logs (SRS 3.3.7 / TC-NF-13)
    c.execute("""
    CREATE TABLE IF NOT EXISTS audit_logs (
        log_id INTEGER PRIMARY KEY AUTOINCREMENT,
        actor_name TEXT NOT NULL,
        actor_role TEXT NOT NULL,
        action TEXT NOT NULL,
        details TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)

    # Seed initial data if empty
    c.execute("SELECT COUNT(*) FROM users")
    if c.fetchone()[0] == 0:
        users_seed = [
            ("Sreejita Singha Roy", "sreejita.admin@tmsl.edu.in", generate_password_hash("admin123"), "ADMIN", "Computer Science & Engg.", 1),
            ("Arnab Chatterjee", "arnab.tech@tmsl.edu.in", generate_password_hash("tech123"), "LAB_ASSISTANT", "Electronics & Instrumentation", 1),
            ("Dr. Poulami Dutta", "poulami.faculty@tmsl.edu.in", generate_password_hash("faculty123"), "FACULTY", "Computer Science & Engg.", 1),
            ("Rohan Sen", "rohan.student@tmsl.edu.in", generate_password_hash("student123"), "STUDENT", "Computer Science & Engg.", 1),
            ("Ananya Bose", "ananya.student@tmsl.edu.in", generate_password_hash("student123"), "STUDENT", "Electronics & Comm.", 1)
        ]
        c.executemany(
            "INSERT INTO users (full_name, email, password_hash, role, department, is_active) VALUES (?, ?, ?, ?, ?, ?)",
            users_seed
        )

        today = datetime.now().date()
        equipment_seed = [
            ("LAB-OSC-001", "Keysight DSOX1204G Oscilloscope", "Electronics", "Embedded & IoT Lab (Room 302)", 10, 8, "GOOD", None, str(today - timedelta(days=60)), str(today + timedelta(days=120))),
            ("LAB-MIC-002", "Olympus CX23 Binocular Microscope", "Optics & Biology", "Bio-Instrumentation Lab (Room 105)", 12, 10, "GOOD", None, str(today - timedelta(days=90)), str(today + timedelta(days=5))),
            ("LAB-PWR-003", "Rigol DP832 Triple Output DC Supply", "Electronics", "Circuit Design Lab (Room 304)", 8, 6, "GOOD", None, str(today - timedelta(days=45)), str(today + timedelta(days=135))),
            ("LAB-CEN-004", "Eppendorf 5424R Refrigerated Centrifuge", "Chemistry & Bio", "Analytical Chemistry Lab (Room 201)", 4, 2, "UNDER_REPAIR", "Rotor imbalance sensor fault reported during practical", str(today - timedelta(days=150)), str(today - timedelta(days=2))),
            ("LAB-FGN-005", "Tektronix AFG1022 Function Generator", "Electronics", "Communication Lab (Room 306)", 6, 5, "GOOD", None, str(today - timedelta(days=30)), str(today + timedelta(days=150))),
            ("LAB-BAL-006", "Mettler Toledo Analytical Balance", "Chemistry & Bio", "Analytical Chemistry Lab (Room 201)", 5, 4, "DAMAGED", "Draft shield glass cracked; calibration pending", str(today - timedelta(days=110)), str(today + timedelta(days=3))),
            ("LAB-RBT-007", "NVIDIA Jetson AGX Orin Dev Kit", "Computing & AI", "AI & Robotics Lab (Room 401)", 5, 2, "GOOD", None, str(today - timedelta(days=20)), str(today + timedelta(days=160)))
        ]
        c.executemany(
            """INSERT INTO equipment
               (asset_code, name, category, lab_name, quantity_total, quantity_available, condition_status, fault_notes, last_service_date, next_service_due)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            equipment_seed
        )

        # Seed Transactions (total 50 assets, 37 available -> 13 allocated/in-service, plus active/pending/overdue loans matching prototype)
        tx_seed = [
            (4, 1, 2, 1, str(today - timedelta(days=6)), str(today - timedelta(days=5)), str(today - timedelta(days=2)), None, "OVERDUE", None, 150.0),
            (3, 7, 2, 1, str(today - timedelta(days=2)), str(today - timedelta(days=1)), str(today + timedelta(days=4)), None, "ISSUED", None, 0.0),
            (5, 2, None, 1, str(today), None, str(today + timedelta(days=5)), None, "PENDING", None, 0.0),
            (4, 5, None, 1, str(today), None, str(today + timedelta(days=3)), None, "PENDING", None, 0.0),
            (5, 3, 2, 1, str(today - timedelta(days=10)), str(today - timedelta(days=9)), str(today - timedelta(days=4)), str(today - timedelta(days=4)), "RETURNED", "GOOD - Verified by technician", 0.0)
        ]
        c.executemany(
            """INSERT INTO transactions
               (user_id, equipment_id, approved_by, quantity, request_date, issue_date, due_date, return_date, status, return_condition, fine_amount)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            tx_seed
        )

        # Seed Purchases
        purchase_seed = [
            (1, "Keysight Technologies India", 4, 68500.0, str(today - timedelta(days=14)), str(today - timedelta(days=3)), "INV-KT-2026-884", 1, "DELIVERED"),
            (7, "NVIDIA Academic Enterprise", 3, 145000.0, str(today - timedelta(days=4)), None, "PO-NV-2026-119", 1, "ORDERED"),
            (6, "Mettler-Toledo Scientific", 2, 52000.0, str(today - timedelta(days=1)), None, None, None, "REQUESTED")
        ]
        c.executemany(
            """INSERT INTO purchases
               (equipment_id, supplier_name, quantity, unit_cost, order_date, delivery_date, invoice_no, approved_by, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            purchase_seed
        )

        # Seed Audit Logs
        logs_seed = [
            ("Sreejita Singha Roy", "ADMIN", "SYSTEM_INIT", "LEMS v1.0 database initialized with 7 equipment models (50 total units)."),
            ("Arnab Chatterjee", "LAB_ASSISTANT", "FAULT_LOGGED", "Marked LAB-CEN-004 (Eppendorf Centrifuge) as UNDER_REPAIR."),
            ("Rohan Sen", "STUDENT", "BORROW_OVERDUE", "Loan #1 (LAB-OSC-001) flagged OVERDUE; fine accrued at Rs. 50/day."),
            ("Sreejita Singha Roy", "ADMIN", "PO_APPROVED", "Approved Purchase Order PO-NV-2026-119 for 3x NVIDIA Jetson AGX Orin.")
        ]
        c.executemany(
            "INSERT INTO audit_logs (actor_name, actor_role, action, details) VALUES (?, ?, ?, ?)",
            logs_seed
        )

    conn.commit()
    conn.close()

from flask import Flask, render_template, request, jsonify, session, Response
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, date
import csv
import io
from database import get_db, init_db

app = Flask(__name__)
app.secret_key = "lems-tmsl-secure-secret-key-2026"

# Initialize SQLite database on startup
init_db()

FINE_PER_DAY = 50.0  # Rs. 50 per overdue day

def log_audit(conn, actor_name, actor_role, action, details):
    conn.execute(
        "INSERT INTO audit_logs (actor_name, actor_role, action, details) VALUES (?, ?, ?, ?)",
        (actor_name, actor_role, action, details)
    )

def get_current_user(conn):
    uid = session.get("user_id")
    if uid:
        u = conn.execute("SELECT * FROM users WHERE user_id = ? AND is_active = 1", (uid,)).fetchone()
        if u:
            return dict(u)
    # Default active session user matching the prototype screenshot (Sreejita Singha Roy - ADMIN)
    u = conn.execute("SELECT * FROM users WHERE role = 'ADMIN' LIMIT 1").fetchone()
    if u:
        session["user_id"] = u["user_id"]
        return dict(u)
    return None

def sync_overdue_transactions(conn):
    today_str = str(date.today())
    rows = conn.execute(
        "SELECT transaction_id, due_date FROM transactions WHERE status = 'ISSUED' AND due_date < ?",
        (today_str,)
    ).fetchall()
    for r in rows:
        due = datetime.strptime(r["due_date"], "%Y-%m-%d").date()
        days_late = max(1, (date.today() - due).days)
        fine = round(days_late * FINE_PER_DAY, 2)
        conn.execute(
            "UPDATE transactions SET status = 'OVERDUE', fine_amount = ? WHERE transaction_id = ?",
            (fine, r["transaction_id"])
        )

@app.route("/")
def index():
    return render_template("index.html")

# ---------------- AUTH & ROLE SWITCHING ----------------
@app.route("/api/session", methods=["GET"])
def api_session():
    conn = get_db()
    sync_overdue_transactions(conn)
    conn.commit()
    user = get_current_user(conn)
    all_users = [dict(r) for r in conn.execute("SELECT user_id, full_name, email, role, department, is_active FROM users").fetchall()]
    conn.close()
    if user:
        user.pop("password_hash", None)
    return jsonify({"current_user": user, "users": all_users})

@app.route("/api/switch-role", methods=["POST"])
def api_switch_role():
    data = request.get_json() or {}
    role = data.get("role")
    user_id = data.get("user_id")
    conn = get_db()
    if user_id:
        u = conn.execute("SELECT * FROM users WHERE user_id = ? AND is_active = 1", (user_id,)).fetchone()
    else:
        u = conn.execute("SELECT * FROM users WHERE role = ? AND is_active = 1 LIMIT 1", (role,)).fetchone()
    if not u:
        conn.close()
        return jsonify({"error": "No active user found for this role"}), 404
    session["user_id"] = u["user_id"]
    log_audit(conn, u["full_name"], u["role"], "ROLE_SESSION", f"Active portal session switched to {u['full_name']} ({u['role']})")
    conn.commit()
    res = dict(u)
    res.pop("password_hash", None)
    conn.close()
    return jsonify({"user": res})

@app.route("/api/login", methods=["POST"])
def api_login():
    data = request.get_json() or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    conn = get_db()
    u = conn.execute("SELECT * FROM users WHERE LOWER(email) = ?", (email,)).fetchone()
    if not u or not check_password_hash(u["password_hash"], password):
        conn.close()
        return jsonify({"error": "Invalid email or password"}), 401
    if u["is_active"] == 0:
        conn.close()
        return jsonify({"error": "Account is deactivated. Contact Lab Administrator."}), 403
    session["user_id"] = u["user_id"]
    log_audit(conn, u["full_name"], u["role"], "LOGIN", f"User logged in via credentials ({email})")
    conn.commit()
    res = dict(u)
    res.pop("password_hash", None)
    conn.close()
    return jsonify({"message": "Login successful", "user": res})

@app.route("/api/register", methods=["POST"])
def api_register():
    data = request.get_json() or {}
    full_name = (data.get("full_name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    role = data.get("role") or "STUDENT"
    department = (data.get("department") or "Computer Science & Engg.").strip()

    if not full_name or not email or not password:
        return jsonify({"error": "Full name, institutional email, and password are required."}), 400
    if role not in ("STUDENT", "FACULTY", "LAB_ASSISTANT", "ADMIN"):
        return jsonify({"error": "Invalid role selected."}), 400

    conn = get_db()
    existing = conn.execute("SELECT user_id FROM users WHERE LOWER(email) = ?", (email,)).fetchone()
    if existing:
        conn.close()
        return jsonify({"error": "An account with this institutional email already exists."}), 409

    pw_hash = generate_password_hash(password)
    cur = conn.execute(
        "INSERT INTO users (full_name, email, password_hash, role, department, is_active) VALUES (?, ?, ?, ?, ?, 1)",
        (full_name, email, pw_hash, role, department)
    )
    new_id = cur.lastrowid
    session["user_id"] = new_id
    log_audit(conn, full_name, role, "USER_REGISTER", f"Registered new account ({email}) with role {role}")
    conn.commit()
    u = dict(conn.execute("SELECT user_id, full_name, email, role, department, is_active FROM users WHERE user_id = ?", (new_id,)).fetchone())
    conn.close()
    return jsonify({"message": "Registration successful", "user": u}), 201

# ---------------- DASHBOARD OVERVIEW ----------------
@app.route("/api/dashboard", methods=["GET"])
def api_dashboard():
    conn = get_db()
    sync_overdue_transactions(conn)
    conn.commit()

    eq_stats = conn.execute("""
        SELECT
            COALESCE(SUM(quantity_total), 0) AS total_assets,
            COALESCE(SUM(quantity_available), 0) AS available_units,
            COUNT(*) AS active_models,
            SUM(CASE WHEN condition_status IN ('UNDER_REPAIR', 'DAMAGED') OR next_service_due <= date('now', '+7 days') THEN 1 ELSE 0 END) AS alerts_count
        FROM equipment WHERE condition_status != 'RETIRED'
    """).fetchone()

    tx_stats = conn.execute("""
        SELECT
            SUM(CASE WHEN status IN ('ISSUED', 'OVERDUE') THEN 1 ELSE 0 END) AS active_loans,
            SUM(CASE WHEN status = 'OVERDUE' THEN 1 ELSE 0 END) AS overdue_loans,
            SUM(CASE WHEN status = 'PENDING' THEN 1 ELSE 0 END) AS pending_requests
        FROM transactions
    """).fetchone()

    alerts = [dict(r) for r in conn.execute("""
        SELECT equipment_id, asset_code, name, lab_name, condition_status, fault_notes, next_service_due
        FROM equipment
        WHERE condition_status IN ('UNDER_REPAIR', 'DAMAGED')
           OR (condition_status != 'RETIRED' AND next_service_due <= date('now', '+7 days'))
        ORDER BY next_service_due ASC
    """).fetchall()]

    overdue_items = [dict(r) for r in conn.execute("""
        SELECT t.transaction_id, u.full_name AS borrower_name, e.asset_code, e.name AS equipment_name, t.due_date, t.fine_amount
        FROM transactions t
        JOIN users u ON t.user_id = u.user_id
        JOIN equipment e ON t.equipment_id = e.equipment_id
        WHERE t.status = 'OVERDUE'
    """).fetchall()]

    logs = [dict(r) for r in conn.execute("SELECT * FROM audit_logs ORDER BY log_id DESC LIMIT 12").fetchall()]
    conn.close()

    total_assets = eq_stats["total_assets"] or 0
    available_units = eq_stats["available_units"] or 0
    avail_pct = round((available_units / total_assets) * 100) if total_assets > 0 else 0

    return jsonify({
        "kpis": {
            "total_assets": total_assets,
            "active_models": eq_stats["active_models"] or 0,
            "available_units": available_units,
            "availability_pct": avail_pct,
            "active_loans": tx_stats["active_loans"] or 0,
            "overdue_loans": tx_stats["overdue_loans"] or 0,
            "pending_requests": tx_stats["pending_requests"] or 0,
            "repair_cal_due": eq_stats["alerts_count"] or 0
        },
        "alerts": alerts,
        "overdue_items": overdue_items,
        "audit_logs": logs
    })

# ---------------- EQUIPMENT CATALOG & INVENTORY (SRS 3.2.1 & 3.2.4) ----------------
@app.route("/api/equipment", methods=["GET"])
def api_get_equipment():
    q = (request.args.get("q") or "").strip().lower()
    category = (request.args.get("category") or "").strip()
    status = (request.args.get("status") or "").strip()

    conn = get_db()
    sql = "SELECT * FROM equipment WHERE 1=1"
    params = []
    if q:
        sql += " AND (LOWER(name) LIKE ? OR LOWER(asset_code) LIKE ? OR LOWER(lab_name) LIKE ?)"
        params.extend([f"%{q}%", f"%{q}%", f"%{q}%"])
    if category and category != "ALL":
        sql += " AND category = ?"
        params.append(category)
    if status and status != "ALL":
        sql += " AND condition_status = ?"
        params.append(status)
    sql += " ORDER BY equipment_id ASC"
    items = [dict(r) for r in conn.execute(sql, params).fetchall()]
    conn.close()
    return jsonify({"equipment": items})

@app.route("/api/equipment", methods=["POST"])
def api_add_equipment():
    conn = get_db()
    user = get_current_user(conn)
    if not user or user["role"] not in ("ADMIN", "LAB_ASSISTANT"):
        conn.close()
        return jsonify({"error": "Access Denied: Only Admin or Lab Assistant can register equipment."}), 403

    data = request.get_json() or {}
    asset_code = (data.get("asset_code") or "").strip().upper()
    name = (data.get("name") or "").strip()
    category = (data.get("category") or "").strip()
    lab_name = (data.get("lab_name") or "").strip()
    qty_total = int(data.get("quantity_total") or 1)
    next_service_due = data.get("next_service_due") or str(date.today())

    if not asset_code or not name or not category or qty_total < 1:
        conn.close()
        return jsonify({"error": "Asset code, name, category, and valid quantity (>=1) are required."}), 400

    dup = conn.execute("SELECT equipment_id FROM equipment WHERE asset_code = ?", (asset_code,)).fetchone()
    if dup:
        conn.close()
        return jsonify({"error": f"Duplicate Asset ID '{asset_code}'. Every instrument must have a unique tag."}), 409

    conn.execute(
        """INSERT INTO equipment (asset_code, name, category, lab_name, quantity_total, quantity_available, condition_status, last_service_date, next_service_due)
           VALUES (?, ?, ?, ?, ?, ?, 'GOOD', ?, ?)""",
        (asset_code, name, category, lab_name, qty_total, qty_total, str(date.today()), next_service_due)
    )
    log_audit(conn, user["full_name"], user["role"], "EQUIPMENT_ADDED", f"Added {qty_total}x {name} ({asset_code}) to {lab_name}")
    conn.commit()
    conn.close()
    return jsonify({"message": "Equipment registered successfully"}), 201

@app.route("/api/equipment/<int:eq_id>", methods=["PUT"])
def api_update_equipment(eq_id):
    conn = get_db()
    user = get_current_user(conn)
    if not user or user["role"] not in ("ADMIN", "LAB_ASSISTANT"):
        conn.close()
        return jsonify({"error": "Access Denied: Admin or Lab Assistant privileges required."}), 403

    data = request.get_json() or {}
    eq = conn.execute("SELECT * FROM equipment WHERE equipment_id = ?", (eq_id,)).fetchone()
    if not eq:
        conn.close()
        return jsonify({"error": "Equipment not found"}), 404

    name = data.get("name", eq["name"])
    category = data.get("category", eq["category"])
    lab_name = data.get("lab_name", eq["lab_name"])
    qty_total = int(data.get("quantity_total", eq["quantity_total"]))
    diff = qty_total - eq["quantity_total"]
    qty_avail = max(0, eq["quantity_available"] + diff)
    condition_status = data.get("condition_status", eq["condition_status"])
    fault_notes = data.get("fault_notes", eq["fault_notes"])
    next_service_due = data.get("next_service_due", eq["next_service_due"])
    last_service_date = data.get("last_service_date", eq["last_service_date"])

    if condition_status == "RETIRED":
        active_loan = conn.execute(
            "SELECT COUNT(*) FROM transactions WHERE equipment_id = ? AND status IN ('PENDING', 'ISSUED', 'OVERDUE')",
            (eq_id,)
        ).fetchone()[0]
        if active_loan > 0:
            conn.close()
            return jsonify({"error": "Cannot retire equipment with active or pending loans."}), 400
        qty_avail = 0

    conn.execute(
        """UPDATE equipment
           SET name = ?, category = ?, lab_name = ?, quantity_total = ?, quantity_available = ?,
               condition_status = ?, fault_notes = ?, last_service_date = ?, next_service_due = ?
           WHERE equipment_id = ?""",
        (name, category, lab_name, qty_total, qty_avail, condition_status, fault_notes, last_service_date, next_service_due, eq_id)
    )
    log_audit(conn, user["full_name"], user["role"], "EQUIPMENT_UPDATED", f"Updated {eq['asset_code']} ({name}) -> status: {condition_status}")
    conn.commit()
    conn.close()
    return jsonify({"message": "Equipment record updated"})

# ---------------- ISSUE, RETURN & FINES (SRS 3.2.2) ----------------
@app.route("/api/transactions", methods=["GET"])
def api_get_transactions():
    conn = get_db()
    sync_overdue_transactions(conn)
    conn.commit()
    user = get_current_user(conn)
    sql = """
        SELECT t.*, u.full_name AS borrower_name, u.email AS borrower_email, u.role AS borrower_role,
               e.asset_code, e.name AS equipment_name, e.lab_name,
               a.full_name AS approver_name
        FROM transactions t
        JOIN users u ON t.user_id = u.user_id
        JOIN equipment e ON t.equipment_id = e.equipment_id
        LEFT JOIN users a ON t.approved_by = a.user_id
    """
    params = []
    if user and user["role"] in ("STUDENT", "FACULTY"):
        sql += " WHERE t.user_id = ?"
        params.append(user["user_id"])
    sql += " ORDER BY t.transaction_id DESC"
    rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    conn.close()
    return jsonify({"transactions": rows})

@app.route("/api/transactions/request", methods=["POST"])
def api_request_borrow():
    conn = get_db()
    user = get_current_user(conn)
    if not user:
        conn.close()
        return jsonify({"error": "Authentication required"}), 401

    data = request.get_json() or {}
    eq_id = int(data.get("equipment_id") or 0)
    quantity = int(data.get("quantity") or 1)
    due_date = (data.get("due_date") or "").strip()

    if not eq_id or quantity < 1 or not due_date:
        conn.close()
        return jsonify({"error": "Equipment, valid quantity, and due date are required."}), 400
    if due_date < str(date.today()):
        conn.close()
        return jsonify({"error": "Due date cannot be in the past."}), 400

    eq = conn.execute("SELECT * FROM equipment WHERE equipment_id = ?", (eq_id,)).fetchone()
    if not eq:
        conn.close()
        return jsonify({"error": "Selected equipment not found."}), 404
    if eq["condition_status"] != "GOOD":
        conn.close()
        return jsonify({"error": f"Instrument is currently {eq['condition_status']} and cannot be reserved."}), 400
    if eq["quantity_available"] < quantity:
        conn.close()
        return jsonify({"error": f"Insufficient available units ({eq['quantity_available']} available)."}), 400

    conn.execute(
        "INSERT INTO transactions (user_id, equipment_id, quantity, due_date, status) VALUES (?, ?, ?, ?, 'PENDING')",
        (user["user_id"], eq_id, quantity, due_date)
    )
    log_audit(conn, user["full_name"], user["role"], "BORROW_REQUEST", f"Requested {quantity}x {eq['asset_code']} ({eq['name']}) until {due_date}")
    conn.commit()
    conn.close()
    return jsonify({"message": "Borrow request submitted for technician approval"}), 201

@app.route("/api/transactions/<int:tx_id>/approve", methods=["POST"])
def api_approve_tx(tx_id):
    conn = get_db()
    user = get_current_user(conn)
    if not user or user["role"] not in ("ADMIN", "LAB_ASSISTANT"):
        conn.close()
        return jsonify({"error": "Access Denied: Only Lab Assistant or Admin can approve requests."}), 403

    tx = conn.execute("SELECT * FROM transactions WHERE transaction_id = ?", (tx_id,)).fetchone()
    if not tx or tx["status"] != "PENDING":
        conn.close()
        return jsonify({"error": "Transaction not found or not in PENDING state."}), 400

    eq = conn.execute("SELECT * FROM equipment WHERE equipment_id = ?", (tx["equipment_id"],)).fetchone()
    if eq["condition_status"] != "GOOD" or eq["quantity_available"] < tx["quantity"]:
        conn.close()
        return jsonify({"error": "Insufficient stock or instrument under maintenance. Cannot approve."}), 409

    conn.execute(
        "UPDATE equipment SET quantity_available = quantity_available - ? WHERE equipment_id = ?",
        (tx["quantity"], eq["equipment_id"])
    )
    conn.execute(
        "UPDATE transactions SET status = 'ISSUED', approved_by = ?, issue_date = ? WHERE transaction_id = ?",
        (user["user_id"], str(date.today()), tx_id)
    )
    log_audit(conn, user["full_name"], user["role"], "ISSUE_APPROVED", f"Approved & issued loan #{tx_id} ({eq['asset_code']})")
    conn.commit()
    conn.close()
    return jsonify({"message": "Equipment approved and issued"})

@app.route("/api/transactions/<int:tx_id>/reject", methods=["POST"])
def api_reject_tx(tx_id):
    conn = get_db()
    user = get_current_user(conn)
    if not user or user["role"] not in ("ADMIN", "LAB_ASSISTANT"):
        conn.close()
        return jsonify({"error": "Access Denied"}), 403

    tx = conn.execute("SELECT * FROM transactions WHERE transaction_id = ?", (tx_id,)).fetchone()
    if not tx or tx["status"] != "PENDING":
        conn.close()
        return jsonify({"error": "Only PENDING requests can be rejected."}), 400

    conn.execute(
        "UPDATE transactions SET status = 'REJECTED', approved_by = ? WHERE transaction_id = ?",
        (user["user_id"], tx_id)
    )
    log_audit(conn, user["full_name"], user["role"], "ISSUE_REJECTED", f"Rejected borrow request #{tx_id}")
    conn.commit()
    conn.close()
    return jsonify({"message": "Borrow request rejected"})

@app.route("/api/transactions/<int:tx_id>/return", methods=["POST"])
def api_return_tx(tx_id):
    conn = get_db()
    user = get_current_user(conn)
    if not user or user["role"] not in ("ADMIN", "LAB_ASSISTANT"):
        conn.close()
        return jsonify({"error": "Access Denied: Technician sign-off required for returns."}), 403

    data = request.get_json() or {}
    return_condition = (data.get("return_condition") or "").strip()
    is_damaged = bool(data.get("is_damaged", False))
    damage_fine = float(data.get("damage_fine") or 0.0)

    if not return_condition:
        conn.close()
        return jsonify({"error": "Mandatory condition check note is required upon return (SRS 2.4 / TC-IR-09)."}), 400

    tx = conn.execute("SELECT * FROM transactions WHERE transaction_id = ?", (tx_id,)).fetchone()
    if not tx or tx["status"] not in ("ISSUED", "OVERDUE"):
        conn.close()
        return jsonify({"error": "Transaction is not currently active."}), 400

    today_d = date.today()
    due_d = datetime.strptime(tx["due_date"], "%Y-%m-%d").date()
    late_days = max(0, (today_d - due_d).days)
    late_fine = late_days * FINE_PER_DAY
    total_fine = round(late_fine + (damage_fine if is_damaged else 0.0), 2)

    conn.execute(
        """UPDATE transactions
           SET status = 'RETURNED', return_date = ?, return_condition = ?, fine_amount = ?
           WHERE transaction_id = ?""",
        (str(today_d), return_condition, total_fine, tx_id)
    )

    if is_damaged:
        conn.execute(
            """UPDATE equipment
               SET quantity_available = quantity_available + ?, condition_status = 'DAMAGED', fault_notes = ?
               WHERE equipment_id = ?""",
            (tx["quantity"], f"Returned damaged on {today_d}: {return_condition}", tx["equipment_id"])
        )
    else:
        conn.execute(
            "UPDATE equipment SET quantity_available = quantity_available + ? WHERE equipment_id = ?",
            (tx["quantity"], tx["equipment_id"])
        )

    log_audit(conn, user["full_name"], user["role"], "EQUIPMENT_RETURNED", f"Processed return for loan #{tx_id} | Fine: Rs. {total_fine}")
    conn.commit()
    conn.close()
    return jsonify({"message": "Return recorded successfully", "fine_amount": total_fine})

# ---------------- MAINTENANCE & CALIBRATION (SRS 3.2.3) ----------------
@app.route("/api/maintenance/<int:eq_id>", methods=["POST"])
def api_maintenance_action(eq_id):
    conn = get_db()
    user = get_current_user(conn)
    if not user or user["role"] not in ("ADMIN", "LAB_ASSISTANT"):
        conn.close()
        return jsonify({"error": "Access Denied: Technician or Admin privileges required."}), 403

    data = request.get_json() or {}
    action = data.get("action")  # 'REPORT_FAULT', 'COMPLETE_SERVICE', 'SCHEDULE_CAL'
    fault_notes = (data.get("fault_notes") or "").strip()
    next_service_due = (data.get("next_service_due") or "").strip()

    eq = conn.execute("SELECT * FROM equipment WHERE equipment_id = ?", (eq_id,)).fetchone()
    if not eq:
        conn.close()
        return jsonify({"error": "Equipment not found"}), 404

    if action == "REPORT_FAULT":
        conn.execute(
            "UPDATE equipment SET condition_status = 'UNDER_REPAIR', fault_notes = ? WHERE equipment_id = ?",
            (fault_notes or "Marked under preventive/corrective repair", eq_id)
        )
        log_audit(conn, user["full_name"], user["role"], "MAINT_FAULT", f"Marked {eq['asset_code']} UNDER_REPAIR: {fault_notes}")
    elif action == "COMPLETE_SERVICE":
        next_due = next_service_due or eq["next_service_due"]
        conn.execute(
            """UPDATE equipment
               SET condition_status = 'GOOD', fault_notes = NULL, last_service_date = ?, next_service_due = ?
               WHERE equipment_id = ?""",
            (str(date.today()), next_due, eq_id)
        )
        log_audit(conn, user["full_name"], user["role"], "MAINT_COMPLETED", f"Completed calibration/repair for {eq['asset_code']}; restored to GOOD")
    elif action == "SCHEDULE_CAL":
        if not next_service_due:
            conn.close()
            return jsonify({"error": "Next calibration due date is required."}), 400
        if eq["last_service_date"] and next_service_due < eq["last_service_date"]:
            conn.close()
            return jsonify({"error": "Next due date cannot be earlier than last service date (TC-MC-06)."}), 400
        conn.execute(
            "UPDATE equipment SET next_service_due = ? WHERE equipment_id = ?",
            (next_service_due, eq_id)
        )
        log_audit(conn, user["full_name"], user["role"], "CAL_SCHEDULED", f"Scheduled next calibration for {eq['asset_code']} on {next_service_due}")
    else:
        conn.close()
        return jsonify({"error": "Invalid maintenance action"}), 400

    conn.commit()
    conn.close()
    return jsonify({"message": "Maintenance & calibration record updated"})

# ---------------- PROCUREMENT & ORDERS (DFD Process 5.0 / D4) ----------------
@app.route("/api/purchases", methods=["GET"])
def api_get_purchases():
    conn = get_db()
    rows = [dict(r) for r in conn.execute("""
        SELECT p.*, e.asset_code, e.name AS equipment_name, u.full_name AS approver_name
        FROM purchases p
        JOIN equipment e ON p.equipment_id = e.equipment_id
        LEFT JOIN users u ON p.approved_by = u.user_id
        ORDER BY p.purchase_id DESC
    """).fetchall()]
    conn.close()
    return jsonify({"purchases": rows})

@app.route("/api/purchases", methods=["POST"])
def api_create_purchase():
    conn = get_db()
    user = get_current_user(conn)
    if not user or user["role"] not in ("ADMIN", "LAB_ASSISTANT"):
        conn.close()
        return jsonify({"error": "Access Denied"}), 403

    data = request.get_json() or {}
    eq_id = int(data.get("equipment_id") or 0)
    supplier_name = (data.get("supplier_name") or "").strip()
    quantity = int(data.get("quantity") or 1)
    unit_cost = float(data.get("unit_cost") or 0.0)
    invoice_no = (data.get("invoice_no") or "").strip() or None

    if not eq_id or not supplier_name or quantity < 1 or unit_cost <= 0:
        conn.close()
        return jsonify({"error": "Equipment, supplier name, quantity, and unit cost are required."}), 400

    status = "APPROVED" if user["role"] == "ADMIN" else "REQUESTED"
    approved_by = user["user_id"] if user["role"] == "ADMIN" else None

    conn.execute(
        """INSERT INTO purchases (equipment_id, supplier_name, quantity, unit_cost, invoice_no, approved_by, status)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (eq_id, supplier_name, quantity, unit_cost, invoice_no, approved_by, status)
    )
    log_audit(conn, user["full_name"], user["role"], "PO_CREATED", f"Created purchase order for {quantity} units from {supplier_name} ({status})")
    conn.commit()
    conn.close()
    return jsonify({"message": "Purchase order recorded"}), 201

@app.route("/api/purchases/<int:po_id>/deliver", methods=["POST"])
def api_deliver_purchase(po_id):
    conn = get_db()
    user = get_current_user(conn)
    if not user or user["role"] != "ADMIN":
        conn.close()
        return jsonify({"error": "Only Admin can confirm stock delivery & update master inventory."}), 403

    po = conn.execute("SELECT * FROM purchases WHERE purchase_id = ?", (po_id,)).fetchone()
    if not po or po["status"] == "DELIVERED":
        conn.close()
        return jsonify({"error": "Purchase order not found or already delivered."}), 400

    conn.execute(
        "UPDATE purchases SET status = 'DELIVERED', delivery_date = ?, approved_by = ? WHERE purchase_id = ?",
        (str(date.today()), user["user_id"], po_id)
    )
    conn.execute(
        """UPDATE equipment
           SET quantity_total = quantity_total + ?, quantity_available = quantity_available + ?
           WHERE equipment_id = ?""",
        (po["quantity"], po["quantity"], po["equipment_id"])
    )
    log_audit(conn, user["full_name"], user["role"], "PO_DELIVERED", f"PO #{po_id} delivered; added +{po['quantity']} units to inventory")
    conn.commit()
    conn.close()
    return jsonify({"message": "Stock received and inventory updated"})

# ---------------- USER & ROLE CONTROL (TC-UM-01 to TC-UM-05) ----------------
@app.route("/api/users", methods=["GET"])
def api_get_users():
    conn = get_db()
    users = [dict(r) for r in conn.execute("SELECT user_id, full_name, email, role, department, is_active, created_at FROM users ORDER BY user_id ASC").fetchall()]
    conn.close()
    return jsonify({"users": users})

@app.route("/api/users/<int:uid>", methods=["PUT"])
def api_update_user(uid):
    conn = get_db()
    user = get_current_user(conn)
    if not user or user["role"] != "ADMIN":
        conn.close()
        return jsonify({"error": "Access Denied: Administrator role required."}), 403

    data = request.get_json() or {}
    target = conn.execute("SELECT * FROM users WHERE user_id = ?", (uid,)).fetchone()
    if not target:
        conn.close()
        return jsonify({"error": "User not found"}), 404

    new_role = data.get("role", target["role"])
    new_active = int(data.get("is_active", target["is_active"]))

    if new_active == 0:
        active_loans = conn.execute(
            "SELECT COUNT(*) FROM transactions WHERE user_id = ? AND status IN ('ISSUED', 'OVERDUE')",
            (uid,)
        ).fetchone()[0]
        if active_loans > 0:
            conn.close()
            return jsonify({"error": "Cannot deactivate user with active or overdue equipment loans (TC-UM-03)."}), 400

    conn.execute("UPDATE users SET role = ?, is_active = ? WHERE user_id = ?", (new_role, new_active, uid))
    log_audit(conn, user["full_name"], user["role"], "USER_UPDATED", f"Updated {target['full_name']} -> role={new_role}, active={new_active}")
    conn.commit()
    conn.close()
    return jsonify({"message": "User permissions updated"})

# ---------------- USAGE & AUDIT REPORTS + CSV EXPORT (SRS 3.2.5 / 4.3) ----------------
@app.route("/api/reports/export.csv", methods=["GET"])
def api_export_csv():
    report_type = request.args.get("type", "inventory")
    conn = get_db()
    output = io.StringIO()
    writer = csv.writer(output)

    if report_type == "transactions":
        writer.writerow(["Transaction ID", "Borrower", "Role", "Asset Code", "Equipment", "Qty", "Issue Date", "Due Date", "Return Date", "Status", "Fine (INR)"])
        rows = conn.execute("""
            SELECT t.transaction_id, u.full_name, u.role, e.asset_code, e.name, t.quantity, t.issue_date, t.due_date, t.return_date, t.status, t.fine_amount
            FROM transactions t JOIN users u ON t.user_id = u.user_id JOIN equipment e ON t.equipment_id = e.equipment_id
        """).fetchall()
        for r in rows:
            writer.writerow(list(r))
        filename = "LEMS_Issue_Return_Audit_Report.csv"
    else:
        writer.writerow(["Equipment ID", "Asset Code", "Name", "Category", "Lab Location", "Total Units", "Available Units", "Condition", "Last Service", "Next Calibration Due"])
        rows = conn.execute("""
            SELECT equipment_id, asset_code, name, category, lab_name, quantity_total, quantity_available, condition_status, last_service_date, next_service_due
            FROM equipment
        """).fetchall()
        for r in rows:
            writer.writerow(list(r))
        filename = "LEMS_Inventory_Calibration_Report.csv"

    conn.close()
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)

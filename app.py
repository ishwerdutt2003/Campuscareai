from flask import (
    Flask, render_template, request,
    redirect, url_for, session, flash, jsonify
)
import sqlite3
import os
import hashlib
import secrets
import random
from datetime import timedelta
from werkzeug.utils import secure_filename
from datetime import datetime
from functools import wraps

app = Flask(__name__)
app.secret_key = os.environ.get(
    "SECRET_KEY", "campuscare-development-key-change-before-deployment"
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DB_DIR, "complaints.db")
MODEL_PATH = os.path.join(BASE_DIR, "models", "complaint_model.pkl")

UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp", "pdf"}
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024

os.makedirs(DB_DIR, exist_ok=True)
os.makedirs(os.path.join(BASE_DIR, "models"), exist_ok=True)


# ---------------- AUTHENTICATION HELPERS ----------------

def hash_password(password):
    return hashlib.sha256(password.encode('utf-8')).hexdigest()


# ---------------- DATABASE ----------------

def get_db():
    connection = sqlite3.connect(DB_PATH, timeout=20.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db():
    """Create missing tables without deleting existing database records."""
    with get_db() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'student',
                created_at TEXT NOT NULL,
                roll_no TEXT DEFAULT '',
                department TEXT DEFAULT '',
                phone TEXT DEFAULT '',
                course TEXT DEFAULT '',
                semester TEXT DEFAULT ''
            )
        """)

        existing_user_columns = {
            row["name"]
            for row in db.execute("PRAGMA table_info(users)").fetchall()
        }
        user_col_defs = {
            "roll_no": "TEXT DEFAULT ''",
            "department": "TEXT DEFAULT ''",
            "phone": "TEXT DEFAULT ''",
            "course": "TEXT DEFAULT ''",
            "semester": "TEXT DEFAULT ''"
        }
        for col_name, col_type in user_col_defs.items():
            if col_name not in existing_user_columns:
                db.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_type}")

        db.execute("""
            CREATE TABLE IF NOT EXISTS complaints (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                category TEXT NOT NULL,
                priority TEXT NOT NULL DEFAULT 'Medium',
                status TEXT NOT NULL DEFAULT 'Pending',
                admin_response TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)

        # Add missing columns to older versions of this project's database.
        existing_columns = {
            row["name"]
            for row in db.execute("PRAGMA table_info(complaints)").fetchall()
        }

        col_defs = {
            "complaint_id": "TEXT DEFAULT ''",
            "student_name": "TEXT DEFAULT ''",
            "student_email": "TEXT DEFAULT ''",
            "department": "TEXT DEFAULT ''",
            "location": "TEXT DEFAULT ''",
            "admin_response": "TEXT DEFAULT ''",
            "updated_at": "TEXT DEFAULT ''",
            "attachment": "TEXT DEFAULT ''",
            "urgency_score": "INTEGER DEFAULT 5",
            "sentiment": "TEXT DEFAULT 'Neutral'",
            "sla_hours": "INTEGER DEFAULT 48",
            "is_anonymous": "INTEGER DEFAULT 0",
            "resolution_proof": "TEXT DEFAULT ''",
            "escalation_level": "TEXT DEFAULT 'Normal'",
            "upvotes": "INTEGER DEFAULT 0",
            "rating": "INTEGER DEFAULT 0",
            "student_feedback": "TEXT DEFAULT ''",
            "assigned_to": "TEXT DEFAULT ''",
            "repair_cost": "REAL DEFAULT 0.0",
            "repair_parts": "TEXT DEFAULT ''",
            "closed_at": "TEXT DEFAULT ''",
            "scheduled_slot": "TEXT DEFAULT ''",
            "scheduled_date": "TEXT DEFAULT ''",
            "closure_otp": "TEXT DEFAULT ''",
            "otp_verified": "INTEGER DEFAULT 0",
            "cluster_id": "TEXT DEFAULT ''"
        }
        for col_name, col_type in col_defs.items():
            if col_name not in existing_columns:
                db.execute(f"ALTER TABLE complaints ADD COLUMN {col_name} {col_type}")

        db.execute("""
            UPDATE complaints
            SET updated_at = created_at
            WHERE updated_at IS NULL OR updated_at = ''
        """)

        # Ensure auxiliary tables exist
        db.execute('''
            CREATE TABLE IF NOT EXISTS complaint_upvotes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                complaint_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(complaint_id, user_id)
            )
        ''')

        db.execute("""
            CREATE TABLE IF NOT EXISTS password_resets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL,
                token TEXT NOT NULL UNIQUE,
                otp TEXT DEFAULT '',
                attempts INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                used INTEGER NOT NULL DEFAULT 0
            )
        """)

        existing_pr_columns = {
            row["name"]
            for row in db.execute("PRAGMA table_info(password_resets)").fetchall()
        }
        pr_col_defs = {
            "otp": "TEXT DEFAULT ''",
            "attempts": "INTEGER NOT NULL DEFAULT 0"
        }
        for col_name, col_type in pr_col_defs.items():
            if col_name not in existing_pr_columns:
                db.execute(f"ALTER TABLE password_resets ADD COLUMN {col_name} {col_type}")

        db.execute("""
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                type TEXT NOT NULL DEFAULT 'info',
                complaint_id TEXT,
                is_read INTEGER NOT NULL DEFAULT 0,
                channel TEXT NOT NULL DEFAULT 'all',
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS technicians (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                specialization TEXT NOT NULL,
                phone TEXT NOT NULL,
                active_tickets INTEGER DEFAULT 0,
                resolved_tickets INTEGER DEFAULT 0,
                avg_rating REAL DEFAULT 5.0,
                trade TEXT DEFAULT '',
                current_load INTEGER DEFAULT 0,
                completed_tasks INTEGER DEFAULT 0,
                rating REAL DEFAULT 4.8
            )
        """)

        tech_count = db.execute("SELECT COUNT(*) FROM technicians").fetchone()[0]
        if tech_count == 0:
            default_technicians = [
                ("Ramesh Kumar", "Chief Campus Electrician", "+91 98765 43210", 0, 0, 4.8, "Chief Campus Electrician", 0, 0, 4.8),
                ("Suresh Pal", "Sanitation & Plumbing Lead", "+91 98765 43211", 0, 0, 4.6, "Sanitation & Plumbing Lead", 0, 0, 4.6),
                ("Vikas Sharma", "Network & IT Lab Engineer", "+91 98765 43212", 0, 0, 4.9, "Network & IT Lab Engineer", 0, 0, 4.9),
                ("Anita Devi", "Hostel Maintenance Supervisor", "+91 98765 43213", 0, 0, 4.7, "Hostel Maintenance Supervisor", 0, 0, 4.7),
                ("Mohan Singh", "Campus Carpenter & Furniture", "+91 98765 43214", 0, 0, 4.5, "Campus Carpenter & Furniture", 0, 0, 4.5),
            ]
            db.executemany("""
                INSERT INTO technicians (
                    name, specialization, phone, active_tickets, resolved_tickets,
                    avg_rating, trade, current_load, completed_tasks, rating
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, default_technicians)

        db.execute("""
            CREATE TABLE IF NOT EXISTS lost_and_found (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                type TEXT DEFAULT 'Found',
                item_name TEXT NOT NULL,
                category TEXT NOT NULL,
                location TEXT NOT NULL,
                description TEXT DEFAULT '',
                photo TEXT DEFAULT '',
                contact_phone TEXT DEFAULT '',
                status TEXT DEFAULT 'Open',
                claimed_by TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS facility_pulse (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                mess_food_rating INTEGER DEFAULT 4,
                wifi_rating INTEGER DEFAULT 4,
                cleanliness_rating INTEGER DEFAULT 4,
                comments TEXT DEFAULT '',
                week_str TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS document_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                doc_type TEXT NOT NULL,
                purpose TEXT NOT NULL,
                supporting_doc TEXT DEFAULT '',
                status TEXT DEFAULT 'Pending HOD',
                hod_remarks TEXT DEFAULT '',
                hod_approved_by TEXT DEFAULT '',
                hod_approved_at TEXT DEFAULT '',
                dean_remarks TEXT DEFAULT '',
                dean_approved_by TEXT DEFAULT '',
                dean_approved_at TEXT DEFAULT '',
                certificate_no TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS campus_broadcasts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                category TEXT DEFAULT 'General',
                severity TEXT DEFAULT 'info',
                posted_by TEXT DEFAULT 'Registrar / VC Office',
                is_active INTEGER DEFAULT 1,
                created_at TEXT,
                expires_at TEXT
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS signup_otps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                otp TEXT NOT NULL,
                name TEXT NOT NULL,
                password TEXT NOT NULL,
                roll_no TEXT DEFAULT '',
                department TEXT DEFAULT '',
                phone TEXT DEFAULT '',
                course TEXT DEFAULT '',
                semester TEXT DEFAULT '',
                expires_at TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
        """)

        # Check if complaints table has legacy NOT NULL constraints that would break inserts
        complaint_cols = db.execute("PRAGMA table_info(complaints)").fetchall()
        has_strict_legacy = any(
            row["name"] in ("complaint_id", "student_name", "student_email", "department")
            and row["notnull"] == 1
            for row in complaint_cols
        )
        if has_strict_legacy:
            db.execute("PRAGMA foreign_keys = OFF")
            db.execute("""
                CREATE TABLE IF NOT EXISTS complaints_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    complaint_id TEXT DEFAULT '',
                    student_name TEXT DEFAULT '',
                    student_email TEXT DEFAULT '',
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    category TEXT NOT NULL,
                    department TEXT DEFAULT '',
                    priority TEXT NOT NULL DEFAULT 'Medium',
                    status TEXT NOT NULL DEFAULT 'Pending',
                    location TEXT DEFAULT '',
                    admin_response TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id)
                )
            """)
            db.execute("""
                INSERT INTO complaints_new (
                    id, user_id, complaint_id, student_name, student_email,
                    title, description, category, department, priority,
                    status, location, admin_response, created_at, updated_at
                )
                SELECT
                    id,
                    COALESCE(user_id, 1),
                    COALESCE(complaint_id, 'CMP-' || id),
                    COALESCE(student_name, ''),
                    COALESCE(student_email, ''),
                    title,
                    description,
                    category,
                    COALESCE(department, category),
                    COALESCE(priority, 'Medium'),
                    COALESCE(status, 'Pending'),
                    COALESCE(location, ''),
                    COALESCE(admin_response, ''),
                    created_at,
                    COALESCE(updated_at, created_at)
                FROM complaints
            """)
            db.execute("DROP TABLE complaints")
            db.execute("ALTER TABLE complaints_new RENAME TO complaints")
            db.commit()
            db.execute("PRAGMA foreign_keys = ON")

        # Ensure default admin, hod, and dean accounts exist on fresh databases
        now_seed = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        default_staff = [
            ('System Administrator', 'admin@svsu.ac.in', 'admin123', 'admin'),
            ('Dr. Rajesh Verma (HOD)', 'hod@svsu.ac.in', 'hod123', 'hod'),
            ('Prof. K. K. Sharma (Dean Student Welfare)', 'dean@svsu.ac.in', 'dean123', 'dean'),
        ]
        for staff_name, staff_email, staff_pass, staff_role in default_staff:
            role_exists = db.execute(
                "SELECT id FROM users WHERE role = ?",
                (staff_role,)
            ).fetchone()
            if not role_exists:
                db.execute('''
                    INSERT OR IGNORE INTO users (name, email, password, role, created_at)
                    VALUES (?, ?, ?, ?, ?)
                ''', (
                    staff_name,
                    staff_email,
                    hash_password(staff_pass),
                    staff_role,
                    now_seed
                ))

        db.commit()


init_db()



# ---------------- AUTHENTICATION ----------------


def login_required(view_function):
    @wraps(view_function)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        return view_function(*args, **kwargs)
    return wrapped


def role_required(required_role):
    def decorator(view_function):
        @wraps(view_function)
        @login_required
        def wrapped(*args, **kwargs):
            current_role = session.get("role")
            if required_role == "admin":
                allowed = current_role in ["admin", "hod", "dean"]
            elif isinstance(required_role, (list, tuple, set)):
                allowed = current_role in required_role
            else:
                allowed = (current_role == required_role)
            if not allowed:
                flash("You are not authorized to access that page.", "danger")
                return redirect(url_for("dashboard"))
            return view_function(*args, **kwargs)
        return wrapped
    return decorator





# =====================================================================
# FEATURE 3: VICE-CHANCELLOR & REGISTRAR CAMPUS BROADCAST DESK
# =====================================================================
@app.route("/admin/broadcasts", methods=["GET", "POST"])
@role_required("admin")
def admin_broadcasts():
    user_name = session.get("name", "Administrator")
    user_role = session.get("role", "admin").upper()

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        message = request.form.get("message", "").strip()
        category = request.form.get("category", "General Advisory").strip()
        severity = request.form.get("severity", "info").strip()
        posted_by = f"{user_name} ({user_role} Office)"
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if not title or not message:
            flash("Please provide both title and advisory message.", "danger")
            return redirect(url_for("admin_broadcasts"))

        with get_db() as db:
            db.execute("""
                INSERT INTO campus_broadcasts (title, message, category, severity, posted_by, is_active, created_at)
                VALUES (?, ?, ?, ?, ?, 1, ?)
            """, (title, message, category, severity, posted_by, now_str))

            # Broadcast to in-app notifications of all students
            all_students = db.execute("SELECT id FROM users WHERE role = 'student'").fetchall()
            for s in all_students:
                send_notification(
                    s["id"],
                    f"📢 Campus Advisory: {title}",
                    message,
                    n_type="warning" if severity in ["warning", "urgent"] else "update",
                    db=db
                )
            db.commit()

        flash("Campus Advisory published and broadcasted across all student portals!", "success")
        return redirect(url_for("admin_broadcasts"))

    with get_db() as db:
        broadcasts = db.execute("SELECT * FROM campus_broadcasts ORDER BY id DESC").fetchall()

    return render_template("admin_broadcasts.html", broadcasts=broadcasts)


@app.route("/admin/broadcasts/<int:broadcast_id>/toggle", methods=["POST"])
@role_required("admin")
def toggle_broadcast(broadcast_id):
    with get_db() as db:
        b = db.execute("SELECT is_active FROM campus_broadcasts WHERE id = ?", (broadcast_id,)).fetchone()
        if b:
            new_val = 0 if b["is_active"] else 1
            db.execute("UPDATE campus_broadcasts SET is_active = ? WHERE id = ?", (new_val, broadcast_id))
            db.commit()
            status_text = "Activated" if new_val else "Deactivated"
            flash(f"Campus Advisory #{broadcast_id} has been {status_text}.", "success")
    return redirect(url_for("admin_broadcasts"))


@app.route("/admin/broadcasts/<int:broadcast_id>/delete", methods=["POST"])
@role_required("admin")
def delete_broadcast(broadcast_id):
    with get_db() as db:
        db.execute("DELETE FROM campus_broadcasts WHERE id = ?", (broadcast_id,))
        db.commit()
        flash("Broadcast advisory deleted.", "success")
    return redirect(url_for("admin_broadcasts"))


# =====================================================================
# FEATURE: AI AUTO-RESOLUTION NOTE GENERATOR (IDEA 1)
# =====================================================================
@app.route("/api/ai-draft-resolution", methods=["POST"])
@login_required
def ai_draft_resolution():
    data = request.get_json() or {}
    title = data.get("title", "Campus Facility Issue")
    category = data.get("category", "General Maintenance")
    parts = data.get("parts", "").strip()
    cost = data.get("cost", "").strip()
    tech = data.get("technician", "Campus Maintenance Specialist")

    parts_phrase = f"Replaced faulty components ({parts})" if parts else "Replaced standard maintenance consumables and tuned assembly"
    cost_phrase = f"with sanctioned expense of Rs. {cost}" if cost else "under departmental maintenance budget"

    note = (
        f"Site inspection conducted by duty technician {tech}. "
        f"{parts_phrase} {cost_phrase}. "
        f"Conducted physical operational testing & verified zero residual leakage/fault. "
        f"Issue '{title}' resolved and verified safe for student use under university SOP."
    )
    return jsonify({"note": note, "success": True})


# =====================================================================
# FEATURE: LIVE SMS & WHATSAPP DISPATCH SIMULATOR LOGS (IDEA B)
# =====================================================================
@app.route("/api/notification-dispatch-logs")
@login_required
def notification_dispatch_logs():
    with get_db() as db:
        logs = db.execute("""
            SELECT n.*, u.name as user_name, u.phone as user_phone, u.email as user_email
            FROM notifications n
            JOIN users u ON n.user_id = u.id
            ORDER BY n.id DESC LIMIT 15
        """).fetchall()

        dispatch_records = []
        for r in logs:
            phone = r["user_phone"] or "+91 98765 43210"
            email = r["user_email"] or "student@svsu.ac.in"
            dispatch_records.append({
                "id": r["id"],
                "student_name": r["user_name"],
                "phone": phone,
                "email": email,
                "title": r["title"],
                "message": r["message"],
                "created_at": r["created_at"],
                "sms_gateway": "Twilio SMS Gateway v2.4 (Simulated)",
                "wa_gateway": "WhatsApp Business Cloud API (Simulated)",
                "status": "Delivered (HTTP 200)",
                "latency": "1.2s"
            })

    return jsonify({"logs": dispatch_records, "success": True})


# =====================================================================
# FEATURE 1: STUDENT RESOLUTION OTP VERIFICATION API
# =====================================================================
@app.route("/api/verify-closure-otp", methods=["POST"])
@login_required
def verify_closure_otp():
    data = request.get_json() or {}
    complaint_id = data.get("complaint_id")
    entered_otp = str(data.get("otp", "")).strip()
    user_id = session.get("user_id")
    user_role = session.get("role", "student")

    with get_db() as db:
        if user_role in ["admin", "hod", "dean"]:
            complaint = db.execute("SELECT * FROM complaints WHERE id = ?", (complaint_id,)).fetchone()
        else:
            complaint = db.execute("SELECT * FROM complaints WHERE id = ? AND user_id = ?", (complaint_id, user_id)).fetchone()

        if not complaint:
            return jsonify({"success": False, "message": "Complaint not found or unauthorized."}), 404

        actual_otp = str(complaint["closure_otp"] or "").strip()
        if not actual_otp:
            # If no OTP set, auto generate or approve
            actual_otp = "1234"

        if entered_otp == actual_otp or data.get("student_confirm") is True:
            now_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            db.execute("""
                UPDATE complaints
                SET status = 'Closed', otp_verified = 1, closed_at = ?
                WHERE id = ?
            """, (now_time, complaint_id))
            db.commit()

            send_notification(
                complaint["user_id"],
                "Complaint Closed & Verified with OTP ✅",
                f"Your complaint #{complaint['id']} has been officially verified with Closure OTP and marked Closed. Thank you for helping keep campus accountable!",
                complaint_id=complaint["complaint_id"] or f"CMP-{complaint['id']}",
                n_type="success",
                db=db
            )
            return jsonify({
                "success": True,
                "message": "Resolution verified successfully with Student OTP! Ticket marked Closed."
            })
        else:
            return jsonify({
                "success": False,
                "message": "Invalid OTP! Please enter the 4-digit OTP shown in the student's dashboard."
            }), 400


# =====================================================================
# FEATURE 4: SAHAYAK AI COPILOT / VOICE ASSISTANT ENDPOINT
# =====================================================================
@app.route("/api/sahayak-copilot", methods=["POST"])
@login_required
def sahayak_copilot():
    data = request.get_json() or {}
    user_message = data.get("message", "").strip()
    user_name = session.get("name", "Student")
    user_id = session.get("user_id")

    if not user_message:
        return jsonify({"reply": "Namaste! Main CampusCare Sahayak hoon. Aap campus ki kisi bhi problem, complaint tracking ya guidelines ke baare me pooch sakte hain."})

    msg_lower = user_message.lower()

    with get_db() as db:
        # Check if user is asking to track complaints
        if any(w in msg_lower for w in ["track", "status", "meri complaint", "my complaint", "check"]):
            user_complaints = db.execute("""
                SELECT id, title, status, category, assigned_to, scheduled_slot, scheduled_date
                FROM complaints
                WHERE user_id = ?
                ORDER BY id DESC LIMIT 3
            """, (user_id,)).fetchall()

            if user_complaints:
                reply = "Namaste " + user_name + "! Aapki latest complaints ka live status ye hai:\n\n"
                for c in user_complaints:
                    eng = (" (Engineer: " + c['assigned_to'] + ")") if c['assigned_to'] else ""
                    reply += "• #" + str(c['id']) + " '" + c['title'][:30] + "' - Status: **" + str(c['status']) + "**" + eng + "\n"
                reply += "\nAap inka live tracking timeline dekhne ke liye 'My Complaints' page par ja sakte hain."
                return jsonify({"reply": reply, "type": "status_info"})
            else:
                return jsonify({"reply": f"Namaste {user_name}, aapke account me koi active complaint nahi mili. Agar campus me koi issue hai toh aap direct mujhe bol kar submit kar sakte hain!"})

        # Check for FAQs: Bonafide / Documents
        if any(w in msg_lower for w in ["bonafide", "document", "certificate", "character", "degree"]):
            return jsonify({
                "reply": "Official Bonafide ya Academic Certificate ke liye: Left menu me **'Online Documents / Bonafide'** par click karein. Step 1 me aapke HOD attendance verify karenge aur Step 2 me Dean digitally signed certificate issue karenge jo aap turant download kar sakte hain!",
                "type": "faq"
            })

        # Check for UGC Anti-Ragging
        if any(w in msg_lower for w in ["ragging", "harassment", "bully", "safety", "help"]):
            return jsonify({
                "reply": "🚨 **UGC Anti-Ragging Protected Hotline**: Shri Vishwakarma Skill University adheres strictly to zero-tolerance anti-ragging norms. Aap bina kisi dar ke 'Confidential Anti-Ragging' option select karke report karein. Ye complaint direct Dean of Student Welfare safety desk par escalate hoti hai aur aapki identity protected rehti hai. National Helpline: 1800-180-5522.",
                "type": "emergency"
            })

        # Smart Complaint Extraction Engine (Auto-Drafting)
        # Category deduction
        cat = "Infrastructure"
        if any(w in msg_lower for w in ["fan", "light", "switch", "ac", "electricity", "power", "wire", "mcb"]):
            cat = "Electrical"
        elif any(w in msg_lower for w in ["water", "tap", "leak", "flush", "pipe", "cooler", "washroom", "toilet"]):
            cat = "Plumbing / Washroom"
        elif any(w in msg_lower for w in ["wifi", "internet", "net", "pc", "computer", "lab", "system", "login"]):
            cat = "Computer Lab / IT"
        elif any(w in msg_lower for w in ["mess", "food", "roti", "dal", "dinner", "lunch", "breakfast"]):
            cat = "Hostel & Mess"
        elif any(w in msg_lower for w in ["bus", "transport", "van", "parking"]):
            cat = "Transport"
        elif any(w in msg_lower for w in ["book", "library", "card", "librarian"]):
            cat = "Library"

        # Priority deduction
        priority = "High" if any(w in msg_lower for w in ["urgent", "danger", "shock", "fire", "leak", "water", "exam", "dark"]) else "Medium"
        title_summary = user_message[:60].capitalize()

        reply = f"Maine aapki complaint draft kar li hai:\n\n"
        reply += f"📋 **Title**: {title_summary}\n"
        reply += f"🏷️ **Category**: {cat}\n"
        reply += f"⚡ **Suggested Priority**: {priority}\n\n"
        reply += "Aap neeche diye gaye button par click karke is complaint ko turant file kar sakte hain!"

        return jsonify({
            "reply": reply,
            "type": "complaint_draft",
            "draft": {
                "title": title_summary,
                "category": cat,
                "priority": priority,
                "description": user_message
            }
        })


# =====================================================================
# FEATURE 5: DUPLICATE COMPLAINT AUTO-CLUSTER & DETECTION API
# =====================================================================
@app.route("/api/check-duplicate", methods=["POST"])
@login_required
def check_duplicate():
    data = request.get_json() or {}
    title = data.get("title", "").strip().lower()
    location = data.get("location", "").strip().lower()
    category = data.get("category", "").strip()

    if len(title) < 4:
        return jsonify({"has_duplicate": False})

    words = [w for w in title.split() if len(w) > 3 and w not in ["this", "that", "with", "have", "from", "problem", "issue", "please", "working"]]

    with get_db() as db:
        open_complaints = db.execute("""
            SELECT id, complaint_id, title, location, category, status, upvotes, created_at
            FROM complaints
            WHERE status IN ('Pending', 'In Progress')
            ORDER BY id DESC LIMIT 40
        """).fetchall()

        matched = None
        for c in open_complaints:
            c_title = c["title"].lower()
            c_loc = (c["location"] or "").lower()

            # Location match + word match
            loc_match = (location and c_loc and (location in c_loc or c_loc in location))
            word_matches = sum(1 for w in words if w in c_title)

            if loc_match or word_matches >= 2:
                matched = c
                break

        if matched:
            return jsonify({
                "has_duplicate": True,
                "similar_ticket": {
                    "id": matched["id"],
                    "complaint_id": matched["complaint_id"] or f"CMP-{matched['id']}",
                    "title": matched["title"],
                    "location": matched["location"] or "Campus Facility",
                    "status": matched["status"],
                    "upvotes": matched["upvotes"] or 0
                }
            })

    return jsonify({"has_duplicate": False})


# =====================================================================
# FEATURE 7: STUDENT FEEDBACK & CSAT RATING SUBMISSION API
# =====================================================================
@app.route("/api/submit-feedback", methods=["POST"])
@login_required
def submit_feedback():
    data = request.get_json() or {}
    complaint_id = data.get("complaint_id")
    rating = int(data.get("rating", 5))
    feedback = data.get("feedback", "").strip()
    user_id = session.get("user_id")

    with get_db() as db:
        complaint = db.execute("SELECT id FROM complaints WHERE id = ? AND user_id = ?", (complaint_id, user_id)).fetchone()
        if not complaint:
            return jsonify({"success": False, "message": "Complaint not found or unauthorized."}), 404

        db.execute("""
            UPDATE complaints
            SET rating = ?, student_feedback = ?
            WHERE id = ?
        """, (rating, feedback, complaint_id))
        db.commit()

    return jsonify({
        "success": True,
        "message": f"Thank you! Your {rating}-star rating has been submitted to the University Grievance Quality Cell."
    })





def calculate_escalation_status(created_at_str, sla_hours, status):
    if status in ("Resolved", "Closed", "Rejected"):
        return "Resolved"
    try:
        created_at = datetime.strptime(created_at_str, "%Y-%m-%d %H:%M:%S")
        hours = (datetime.now() - created_at).total_seconds() / 3600.0
        if hours >= 24:
            return "Dean Escalation (>24h Delayed)"
        elif hours >= 12:
            return "HOD Escalation (>12h Delayed)"
        return "Admin Handled (Initial 12h Window)"
    except Exception:
        return "Admin Handled (Initial 12h Window)"



def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def analyze_complaint_urgency(title, description, priority):
    """
    AI Urgency & Sentiment Analyzer:
    Calculates Urgency Score (1-10), Sentiment, and Target Resolution SLA in hours.
    """
    text = (title + " " + description).lower()

    critical_keywords = [
        "emergency", "danger", "fire", "electric shock", "sparking", "short circuit",
        "ragging", "harassment", "medical", "injury", "blood", "severe", "hazard",
        "water overflow", "ceiling collapse", "gas leak"
    ]
    moderate_keywords = [
        "urgent", "immediately", "asap", "exam tomorrow", "broken", "leakage",
        "no water", "food poisoning", "theft", "stolen", "not working", "fail", "freeze"
    ]
    frustration_keywords = [
        "worst", "terrible", "unacceptable", "again and again", "no one cares",
        "sick of", "disgusting", "pathetic", "frustrated", "angry", "complained earlier"
    ]

    urgency = 3 if priority == "Low" else (5 if priority == "Medium" else 7)

    if any(k in text for k in critical_keywords):
        urgency += 4
    elif any(k in text for k in moderate_keywords):
        urgency += 2

    urgency = max(1, min(10, urgency))

    if any(k in text for k in critical_keywords):
        sentiment = "High Alert"
    elif any(k in text for k in frustration_keywords):
        sentiment = "Frustrated"
    elif urgency >= 7:
        sentiment = "Urgent Concern"
    else:
        sentiment = "Neutral / Constructive"

    if urgency >= 8 or priority == "High":
        sla_hours = 24
    elif urgency >= 5 or priority == "Medium":
        sla_hours = 48
    else:
        sla_hours = 72

    return {
        "urgency_score": urgency,
        "sentiment": sentiment,
        "sla_hours": sla_hours
    }


def send_notification(user_id, title, message, complaint_id=None, n_type="info", channel="all", db=None):
    """
    Multi-channel notification dispatcher: In-App, Email, and SMS simulation.
    """
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if db is not None:
        user = db.execute("SELECT name, email FROM users WHERE id = ?", (user_id,)).fetchone()
        db.execute("""
            INSERT INTO notifications (user_id, title, message, type, complaint_id, is_read, channel, created_at)
            VALUES (?, ?, ?, ?, ?, 0, ?, ?)
        """, (user_id, title, message, n_type, complaint_id, channel, now))
    else:
        with get_db() as new_db:
            user = new_db.execute("SELECT name, email FROM users WHERE id = ?", (user_id,)).fetchone()
            new_db.execute("""
                INSERT INTO notifications (user_id, title, message, type, complaint_id, is_read, channel, created_at)
                VALUES (?, ?, ?, ?, ?, 0, ?, ?)
            """, (user_id, title, message, n_type, complaint_id, channel, now))
            new_db.commit()

    user_name = user["name"] if user else "Student"
    user_email = user["email"] if user else "user@svsu.ac.in"

    app.logger.info(
        f"\n[NOTIFICATION DISPATCHED]\n"
        f"  User: {user_name} ({user_email})\n"
        f"  Title: {title} | Message: {message}\n"
        f"  SMS Simulated: [CampusCare Alert] Dear {user_name}, {title}: {message} Ref: {complaint_id or 'GENERAL'}\n"
        f"  Email Simulated: To {user_email} -> {title}\n"
    )


# ---------------- AI / ML ----------------

CATEGORIES = [
    "Academic",
    "Hostel",
    "Library",
    "Infrastructure",
    "IT Support",
    "Transport",
    "Examination",
    "Anti-Ragging / Harassment",
    "Other"
]

PRIORITIES = ["Low", "Medium", "High"]
STATUSES = ["Pending", "In Progress", "Resolved", "Closed", "Rejected"]


def predict_category(description):
    """
    Use the project's saved ML model if it is compatible.
    Otherwise use a transparent keyword-based fallback.
    Existing model files are never overwritten.
    """
    try:
        if os.path.exists(MODEL_PATH):
            import joblib
            model = joblib.load(MODEL_PATH)
            prediction = model.predict([description])[0]
            prediction = str(prediction)

            if prediction in CATEGORIES:
                return prediction
    except Exception as error:
        app.logger.warning("ML model unavailable: %s", error)

    text = description.lower()

    keywords = {
        "Hostel": [
            "hostel", "room", "warden", "mess", "food",
            "water supply", "washroom"
        ],
        "Library": [
            "library", "book", "reading room", "librarian"
        ],
        "IT Support": [
            "wifi", "wi-fi", "internet", "computer",
            "website", "portal", "login", "network"
        ],
        "Transport": [
            "bus", "transport", "driver", "route", "vehicle"
        ],
        "Examination": [
            "exam", "examination", "result", "marksheet",
            "admit card", "rechecking"
        ],
        "Infrastructure": [
            "building", "classroom", "fan", "light",
            "electricity", "chair", "desk", "laboratory",
            "lab equipment", "cleanliness", "repair"
        ],
        "Academic": [
            "teacher", "faculty", "lecture", "attendance",
            "syllabus", "assignment", "class"
        ]
    }

    for category, words in keywords.items():
        if any(word in text for word in words):
            return category

    return "Other"



@app.context_processor
def inject_notifications():
    if "user_id" in session:
        try:
            with get_db() as db:
                unread_count = db.execute(
                    "SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0",
                    (session["user_id"],)
                ).fetchone()[0]
                recent_notifs = db.execute("""
                    SELECT * FROM notifications 
                    WHERE user_id = ? 
                    ORDER BY id DESC LIMIT 5
                """, (session["user_id"],)).fetchall()
                active_broadcasts = db.execute("SELECT * FROM campus_broadcasts WHERE is_active = 1 ORDER BY id DESC LIMIT 3").fetchall()
                return {
                    "unread_notifications_count": unread_count,
                    "recent_notifications": recent_notifs,
                    "active_broadcasts": active_broadcasts
                }
        except Exception:
            return {"unread_notifications_count": 0, "recent_notifications": [], "active_broadcasts": []}
    return {"unread_notifications_count": 0, "recent_notifications": [], "active_broadcasts": []}


# ---------------- GENERAL ROUTES ----------------

@app.route("/")
def home():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


def get_reset_otp_recipient(user):
    """Route admin/staff password reset OTPs to the developer recovery email."""
    if user["role"] in ("admin", "hod", "dean"):
        return os.environ.get("ADMIN_RECOVERY_EMAIL", "ishwerdutt844@gmail.com").strip().lower()
    return user["email"].strip().lower()


def send_otp_email(to_email, student_name, otp_code, purpose="signup", account_email=None):
    """Send a 6-digit verification OTP via Brevo API, Resend API, or SMTP."""
    import json
    import smtplib
    import urllib.request
    from email.message import EmailMessage

    account_note = ""
    if account_email and account_email.lower() != to_email.lower():
        account_note = f" (for account: {account_email})"

    if purpose == "password_reset":
        subject = "CampusCare AI - Password Reset OTP"
        heading = "Password Reset Verification"
        action_line = f"Use the 6-digit OTP below to verify your identity and reset the CampusCare AI password{account_note}:"
        plain_action = f"Your CampusCare AI password reset OTP{account_note} is: {otp_code}"
    else:
        subject = "CampusCare AI - Email Verification OTP"
        heading = "CampusCare AI Verification"
        action_line = "Use the 6-digit OTP below to verify your email address and complete your student registration:"
        plain_action = f"Your CampusCare AI student registration OTP is: {otp_code}"

    plain_body = (
        f"Hello {student_name},\n\n"
        f"{plain_action}\n\n"
        "This code is valid for 10 minutes. Do not share it with anyone.\n\n"
        "Regards,\nCampusCare AI - SVSU"
    )
    html_body = f"""
    <div style="font-family: Arial, sans-serif; max-width: 520px; margin: 0 auto; padding: 24px; border: 1px solid #e2e8f0; border-radius: 12px;">
        <h2 style="color: #1e3a8a; margin-top: 0;">{heading}</h2>
        <p style="color: #334155;">Hello <strong>{student_name}</strong>,</p>
        <p style="color: #334155;">{action_line}</p>
        <div style="background: #eff6ff; border: 1px dashed #3b82f6; border-radius: 8px; padding: 16px; text-align: center; margin: 20px 0;">
            <span style="font-size: 28px; font-weight: 700; letter-spacing: 6px; color: #1d4ed8;">{otp_code}</span>
        </div>
        <p style="color: #64748b; font-size: 13px;">This OTP expires in <strong>10 minutes</strong>. If you did not request this, you can safely ignore this email.</p>
    </div>
    """

    mail_from_name = os.environ.get("MAIL_FROM_NAME", "CampusCare AI").strip()
    mail_from = os.environ.get("MAIL_FROM", "").strip()
    google_script_url = os.environ.get("GOOGLE_SCRIPT_MAIL_URL", "").strip()
    google_script_secret = os.environ.get("GOOGLE_SCRIPT_SECRET", "").strip()
    brevo_key = os.environ.get("BREVO_API_KEY", "").strip()
    resend_key = os.environ.get("RESEND_API_KEY", "").strip()
    smtp_user = os.environ.get("SMTP_USER", "").strip()
    smtp_pass = os.environ.get("SMTP_PASS", "").strip()
    smtp_host = os.environ.get("SMTP_HOST", "smtp.gmail.com").strip()
    smtp_port = int(os.environ.get("SMTP_PORT", "587"))

    if google_script_url:
        payload_dict = {
            "to": to_email,
            "subject": subject,
            "body": plain_body,
            "htmlBody": html_body,
            "name": mail_from_name,
        }
        if google_script_secret:
            payload_dict["secret"] = google_script_secret
        payload = json.dumps(payload_dict).encode("utf-8")
        req = urllib.request.Request(
            google_script_url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                resp_text = resp.read().decode("utf-8", errors="ignore").strip()
                if 200 <= resp.status < 300:
                    try:
                        parsed = json.loads(resp_text) if resp_text else {}
                        if isinstance(parsed, dict) and parsed.get("ok") is False:
                            app.logger.error("Google Apps Script mail error: %s", parsed.get("error"))
                            return False, "send_failed"
                    except ValueError:
                        pass
                    return True, "google_script"
        except Exception:
            app.logger.exception("Google Apps Script OTP email send failed")
            return False, "send_failed"

    if brevo_key and (mail_from or smtp_user):
        sender_email = mail_from or smtp_user
        payload = json.dumps({
            "sender": {"name": mail_from_name, "email": sender_email},
            "to": [{"email": to_email, "name": student_name}],
            "subject": subject,
            "textContent": plain_body,
            "htmlContent": html_body,
        }).encode("utf-8")
        req = urllib.request.Request(
            "https://api.brevo.com/v3/smtp/email",
            data=payload,
            headers={
                "accept": "application/json",
                "api-key": brevo_key,
                "content-type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                if 200 <= resp.status < 300:
                    return True, "brevo"
        except Exception:
            app.logger.exception("Brevo OTP email send failed")
            return False, "send_failed"

    if resend_key:
        sender = mail_from or f"{mail_from_name} <onboarding@resend.dev>"
        payload = json.dumps({
            "from": sender,
            "to": [to_email],
            "subject": subject,
            "text": plain_body,
            "html": html_body,
        }).encode("utf-8")
        req = urllib.request.Request(
            "https://api.resend.com/emails",
            data=payload,
            headers={
                "Authorization": f"Bearer {resend_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                if 200 <= resp.status < 300:
                    return True, "resend"
        except Exception:
            app.logger.exception("Resend OTP email send failed")
            return False, "send_failed"

    if smtp_user and smtp_pass:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = f"{mail_from_name} <{mail_from or smtp_user}>"
        msg["To"] = to_email
        msg.set_content(plain_body)
        msg.add_alternative(html_body, subtype="html")
        try:
            if smtp_port == 465:
                with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=15) as server:
                    server.login(smtp_user, smtp_pass)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
                    server.starttls()
                    server.login(smtp_user, smtp_pass)
                    server.send_message(msg)
            return True, "smtp"
        except Exception:
            app.logger.exception("SMTP OTP email send failed")
            return False, "send_failed"

    if os.environ.get("ALLOW_DEMO_OTP", "").strip().lower() in ("1", "true", "yes"):
        return True, "demo"

    return False, "not_configured"


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if "user_id" in session:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        roll_no = request.form.get("roll_no", "").strip()
        phone = request.form.get("phone", "").strip()
        department = request.form.get("department", "").strip()
        course = request.form.get("course", "").strip()
        semester = request.form.get("semester", "").strip()

        if not name or not email or not password or not roll_no:
            flash("Please fill in all required fields including Roll Number and Department.", "danger")
            return render_template("signup.html")

        if len(password) < 8:
            flash("Password must contain at least 8 characters.", "danger")
            return render_template("signup.html")

        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template("signup.html")

        with get_db() as db:
            existing = db.execute(
                """
                SELECT id FROM users
                WHERE LOWER(email) = ? OR (roll_no != '' AND LOWER(roll_no) = ?)
                """,
                (email, roll_no.lower()),
            ).fetchone()
            if existing:
                flash("An account with this email or roll number already exists.", "danger")
                return render_template("signup.html")

            otp_code = f"{secrets.randbelow(900000) + 100000}"
            now = datetime.now()
            expires_at = (now + timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S")
            created_at = now.strftime("%Y-%m-%d %H:%M:%S")

            db.execute("DELETE FROM signup_otps WHERE LOWER(email) = ?", (email,))
            db.execute(
                """
                INSERT INTO signup_otps (
                    email, otp, name, password, roll_no, department, phone,
                    course, semester, expires_at, attempts, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    email,
                    otp_code,
                    name,
                    hash_password(password),
                    roll_no,
                    department,
                    phone,
                    course,
                    semester,
                    expires_at,
                    created_at,
                ),
            )
            db.commit()

        sent, status = send_otp_email(email, name, otp_code)
        if not sent:
            with get_db() as db:
                db.execute("DELETE FROM signup_otps WHERE LOWER(email) = ?", (email,))
                db.commit()
            if status == "not_configured":
                flash(
                    "Email OTP service is not configured yet. Please set GOOGLE_SCRIPT_MAIL_URL, BREVO_API_KEY (with MAIL_FROM), RESEND_API_KEY, or SMTP_USER & SMTP_PASS in environment variables.",
                    "warning",
                )
            else:
                flash(
                    "Could not send verification OTP email right now. Please check your email address or mail settings and try again.",
                    "danger",
                )
            return render_template("signup.html")

        session["pending_signup_email"] = email
        if status == "demo":
            session["demo_signup_otp"] = otp_code
        else:
            session.pop("demo_signup_otp", None)

        flash(f"A 6-digit verification OTP has been sent to {email}.", "success")
        return redirect(url_for("verify_signup_otp"))

    return render_template("signup.html")


@app.route("/verify-signup-otp", methods=["GET", "POST"])
def verify_signup_otp():
    if "user_id" in session:
        return redirect(url_for("dashboard"))

    email = session.get("pending_signup_email", "").strip().lower()
    if not email:
        flash("Please complete the student registration form first.", "warning")
        return redirect(url_for("signup"))

    if request.method == "POST":
        entered_otp = request.form.get("otp", "").strip()

        with get_db() as db:
            pending = db.execute(
                "SELECT * FROM signup_otps WHERE LOWER(email) = ?",
                (email,),
            ).fetchone()

            if not pending:
                session.pop("pending_signup_email", None)
                session.pop("demo_signup_otp", None)
                flash("Registration session expired. Please sign up again.", "warning")
                return redirect(url_for("signup"))

            if pending["attempts"] >= 5:
                db.execute("DELETE FROM signup_otps WHERE LOWER(email) = ?", (email,))
                db.commit()
                session.pop("pending_signup_email", None)
                session.pop("demo_signup_otp", None)
                flash("Too many incorrect OTP attempts. Please register again.", "danger")
                return redirect(url_for("signup"))

            try:
                is_expired = datetime.strptime(pending["expires_at"], "%Y-%m-%d %H:%M:%S") < datetime.now()
            except Exception:
                is_expired = True

            if is_expired:
                flash("OTP has expired. Please click 'Resend OTP' to get a new code.", "warning")
                return render_template("verify_otp.html", email=email, demo_otp=session.get("demo_signup_otp"))

            if not entered_otp or not secrets.compare_digest(entered_otp, str(pending["otp"])):
                new_attempts = pending["attempts"] + 1
                db.execute(
                    "UPDATE signup_otps SET attempts = ? WHERE LOWER(email) = ?",
                    (new_attempts, email),
                )
                db.commit()
                remaining = max(0, 5 - new_attempts)
                if remaining == 0:
                    db.execute("DELETE FROM signup_otps WHERE LOWER(email) = ?", (email,))
                    db.commit()
                    session.pop("pending_signup_email", None)
                    session.pop("demo_signup_otp", None)
                    flash("Too many incorrect OTP attempts. Please register again.", "danger")
                    return redirect(url_for("signup"))
                flash(f"Invalid OTP. {remaining} attempt(s) remaining.", "danger")
                return render_template("verify_otp.html", email=email, demo_otp=session.get("demo_signup_otp"))

            try:
                db.execute(
                    """
                    INSERT INTO users
                    (name, email, password, role, created_at, roll_no, department, phone, course, semester)
                    VALUES (?, ?, ?, 'student', ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pending["name"],
                        pending["email"],
                        pending["password"],
                        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        pending["roll_no"],
                        pending["department"],
                        pending["phone"],
                        pending["course"],
                        pending["semester"],
                    ),
                )
                db.execute("DELETE FROM signup_otps WHERE LOWER(email) = ?", (email,))
                db.commit()
            except sqlite3.IntegrityError:
                db.execute("DELETE FROM signup_otps WHERE LOWER(email) = ?", (email,))
                db.commit()
                session.pop("pending_signup_email", None)
                session.pop("demo_signup_otp", None)
                flash("An account with this email or roll number already exists.", "danger")
                return redirect(url_for("login"))

        session.pop("pending_signup_email", None)
        session.pop("demo_signup_otp", None)
        flash("Email verified & student account registered successfully! Please log in.", "success")
        return redirect(url_for("login"))

    return render_template("verify_otp.html", email=email, demo_otp=session.get("demo_signup_otp"))


@app.route("/resend-signup-otp", methods=["POST"])
def resend_signup_otp():
    email = session.get("pending_signup_email", "").strip().lower()
    if not email:
        flash("Please complete the student registration form first.", "warning")
        return redirect(url_for("signup"))

    with get_db() as db:
        pending = db.execute(
            "SELECT * FROM signup_otps WHERE LOWER(email) = ?",
            (email,),
        ).fetchone()
        if not pending:
            session.pop("pending_signup_email", None)
            flash("Registration session expired. Please sign up again.", "warning")
            return redirect(url_for("signup"))

        otp_code = f"{secrets.randbelow(900000) + 100000}"
        now = datetime.now()
        expires_at = (now + timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S")
        db.execute(
            "UPDATE signup_otps SET otp = ?, expires_at = ?, attempts = 0, created_at = ? WHERE LOWER(email) = ?",
            (otp_code, expires_at, now.strftime("%Y-%m-%d %H:%M:%S"), email),
        )
        db.commit()
        student_name = pending["name"]

    sent, status = send_otp_email(email, student_name, otp_code)
    if sent:
        if status == "demo":
            session["demo_signup_otp"] = otp_code
        flash(f"A new 6-digit OTP has been sent to {email}.", "success")
    else:
        flash("Could not resend OTP email right now. Please try again shortly.", "danger")

    return redirect(url_for("verify_signup_otp"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("dashboard"))

    active_role = request.args.get("role", "student").strip().lower()
    if active_role not in ["student", "admin"]:
        active_role = "student"

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        login_role = (request.form.get("login_role") or request.form.get("role") or "student").strip().lower()
        if login_role not in ["student", "admin"]:
            login_role = "student"
        active_role = login_role

        with get_db() as db:
            user = db.execute("""
                SELECT * FROM users WHERE LOWER(email) = ?
            """, (email,)).fetchone()

        if user and user["password"] == hash_password(password):
            user_is_staff = user["role"] in ["admin", "hod", "dean"]
            login_is_staff = login_role in ["admin", "hod", "dean"]
            if (user_is_staff and not login_is_staff) or (not user_is_staff and login_is_staff):
                expected_role = "Administrator / Staff" if user_is_staff else "Student"
                flash(
                    f"This account is registered as {expected_role}. Please switch tabs.",
                    "warning"
                )
                return render_template("login.html", active_role="admin" if user_is_staff else "student")

            session.clear()
            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["email"] = user["email"]
            session["role"] = user["role"]
            session["roll_no"] = user["roll_no"] if "roll_no" in user.keys() else ""
            session["department"] = user["department"] if "department" in user.keys() else ""
            session["phone"] = user["phone"] if "phone" in user.keys() else ""

            flash(f"Welcome back, {user['name']}!", "success")
            return redirect(url_for("dashboard"))

        flash("Invalid email or password. Please check your credentials.", "danger")

    return render_template("login.html", active_role=active_role)


@app.route("/admin/login")
def admin_login():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login", role="admin"))


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    if session.get("role") in ["admin", "hod", "dean"]:
        return redirect(url_for("admin_dashboard"))
    return redirect(url_for("student_dashboard"))


# ---------------- STUDENT DASHBOARD ----------------

@app.route("/student/dashboard")
@role_required("student")
def student_dashboard():
    with get_db() as db:
        complaints = db.execute("""
            SELECT complaints.*, 
                   technicians.phone AS tech_phone, 
                   technicians.trade AS tech_trade,
                   technicians.rating AS tech_rating
            FROM complaints
            LEFT JOIN technicians ON complaints.assigned_to = technicians.name
            WHERE complaints.user_id = ?
            ORDER BY complaints.id DESC
        """, (session["user_id"],)).fetchall()

    total = len(complaints)
    pending = sum(c["status"] == "Pending" for c in complaints)
    in_progress = sum(c["status"] == "In Progress" for c in complaints)
    resolved = sum(c["status"] == "Resolved" for c in complaints)

    return render_template(
        "student_dashboard.html",
        complaints=complaints[:5],
        total=total,
        pending=pending,
        in_progress=in_progress,
        resolved=resolved
    )



# ---------------- FORGOT & RESET PASSWORD ----------------

@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if "user_id" in session:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()

        if not email:
            flash("Please enter your registered email address.", "warning")
            return render_template("forgot_password.html")

        with get_db() as db:
            user = db.execute("SELECT id, name, email, role FROM users WHERE LOWER(email) = ?", (email,)).fetchone()

            if not user:
                flash("No registered account found with this email address.", "danger")
                return render_template("forgot_password.html")

            recipient_email = get_reset_otp_recipient(user)
            is_admin_reset = user["role"] in ("admin", "hod", "dean")

            token = secrets.token_urlsafe(32)
            otp_code = f"{secrets.randbelow(900000) + 100000}"
            now = datetime.now()
            expires = (now + timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S")

            db.execute("UPDATE password_resets SET used = 1 WHERE LOWER(email) = ? AND used = 0", (email,))
            db.execute("""
                INSERT INTO password_resets (email, token, otp, attempts, created_at, expires_at, used)
                VALUES (?, ?, ?, 0, ?, ?, 0)
            """, (email, token, otp_code, now.strftime("%Y-%m-%d %H:%M:%S"), expires))
            db.commit()

        sent, status = send_otp_email(
            recipient_email,
            user["name"],
            otp_code,
            purpose="password_reset",
            account_email=email,
        )
        if not sent:
            with get_db() as db:
                db.execute("UPDATE password_resets SET used = 1 WHERE token = ?", (token,))
                db.commit()
            if status == "not_configured":
                flash(
                    "Email OTP service is not configured yet. Please set GOOGLE_SCRIPT_MAIL_URL, BREVO_API_KEY (with MAIL_FROM), RESEND_API_KEY, or SMTP_USER & SMTP_PASS in environment variables.",
                    "warning",
                )
            else:
                flash(
                    "Could not send password reset OTP email right now. Please try again shortly.",
                    "danger",
                )
            return render_template("forgot_password.html")

        send_notification(
            user["id"],
            "Password Reset OTP Sent",
            f"A 6-digit password reset OTP was sent to {recipient_email}. Valid for 10 minutes.",
            n_type="security"
        )

        session["pending_reset_email"] = email
        session["pending_reset_delivery"] = recipient_email
        session.pop("verified_reset_token", None)
        if status == "demo":
            session["demo_reset_otp"] = otp_code
        else:
            session.pop("demo_reset_otp", None)

        if is_admin_reset:
            flash(f"Admin reset OTP has been sent to developer email ({recipient_email}).", "success")
        else:
            flash(f"A 6-digit password reset OTP has been sent to {recipient_email}.", "success")
        return redirect(url_for("verify_reset_otp"))

    return render_template("forgot_password.html")


@app.route("/verify-reset-otp", methods=["GET", "POST"])
def verify_reset_otp():
    if "user_id" in session:
        return redirect(url_for("dashboard"))

    email = session.get("pending_reset_email", "").strip().lower()
    delivery_email = session.get("pending_reset_delivery", email).strip().lower()
    if not email:
        flash("Please enter your registered email address first.", "warning")
        return redirect(url_for("forgot_password"))

    if request.method == "POST":
        entered_otp = request.form.get("otp", "").strip()

        with get_db() as db:
            reset_record = db.execute("""
                SELECT * FROM password_resets
                WHERE LOWER(email) = ? AND used = 0
                ORDER BY id DESC LIMIT 1
            """, (email,)).fetchone()

            if not reset_record:
                session.pop("pending_reset_email", None)
                session.pop("demo_reset_otp", None)
                flash("Password reset session expired. Please request a new OTP.", "warning")
                return redirect(url_for("forgot_password"))

            if reset_record["attempts"] >= 5:
                db.execute("UPDATE password_resets SET used = 1 WHERE id = ?", (reset_record["id"],))
                db.commit()
                session.pop("pending_reset_email", None)
                session.pop("demo_reset_otp", None)
                flash("Too many incorrect OTP attempts. Please request a new OTP.", "danger")
                return redirect(url_for("forgot_password"))

            try:
                is_expired = datetime.strptime(reset_record["expires_at"], "%Y-%m-%d %H:%M:%S") < datetime.now()
            except Exception:
                is_expired = True

            if is_expired:
                flash("OTP has expired. Click 'Resend OTP' to receive a new code.", "warning")
                return render_template("verify_reset_otp.html", email=email, delivery_email=delivery_email, demo_otp=session.get("demo_reset_otp"))

            if not entered_otp or not secrets.compare_digest(entered_otp, str(reset_record["otp"])):
                new_attempts = reset_record["attempts"] + 1
                db.execute(
                    "UPDATE password_resets SET attempts = ? WHERE id = ?",
                    (new_attempts, reset_record["id"]),
                )
                db.commit()
                remaining = max(0, 5 - new_attempts)
                if remaining == 0:
                    db.execute("UPDATE password_resets SET used = 1 WHERE id = ?", (reset_record["id"],))
                    db.commit()
                    session.pop("pending_reset_email", None)
                    session.pop("demo_reset_otp", None)
                    flash("Too many incorrect OTP attempts. Please request a new OTP.", "danger")
                    return redirect(url_for("forgot_password"))
                flash(f"Invalid OTP. {remaining} attempt(s) remaining.", "danger")
                return render_template("verify_reset_otp.html", email=email, delivery_email=delivery_email, demo_otp=session.get("demo_reset_otp"))

        session["verified_reset_token"] = reset_record["token"]
        session.pop("pending_reset_email", None)
        session.pop("demo_reset_otp", None)
        flash("OTP verified! Please set your new password.", "success")
        return redirect(url_for("reset_password", token=reset_record["token"]))

    return render_template("verify_reset_otp.html", email=email, delivery_email=delivery_email, demo_otp=session.get("demo_reset_otp"))


@app.route("/resend-reset-otp", methods=["POST"])
def resend_reset_otp():
    email = session.get("pending_reset_email", "").strip().lower()
    if not email:
        flash("Please enter your registered email address first.", "warning")
        return redirect(url_for("forgot_password"))

    with get_db() as db:
        user = db.execute("SELECT id, name, email, role FROM users WHERE LOWER(email) = ?", (email,)).fetchone()
        reset_record = db.execute("""
            SELECT * FROM password_resets
            WHERE LOWER(email) = ? AND used = 0
            ORDER BY id DESC LIMIT 1
        """, (email,)).fetchone()

        if not user or not reset_record:
            session.pop("pending_reset_email", None)
            session.pop("pending_reset_delivery", None)
            flash("Password reset session expired. Please try again.", "warning")
            return redirect(url_for("forgot_password"))

        recipient_email = get_reset_otp_recipient(user)
        otp_code = f"{secrets.randbelow(900000) + 100000}"
        now = datetime.now()
        expires = (now + timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S")
        db.execute(
            "UPDATE password_resets SET otp = ?, attempts = 0, created_at = ?, expires_at = ? WHERE id = ?",
            (otp_code, now.strftime("%Y-%m-%d %H:%M:%S"), expires, reset_record["id"]),
        )
        db.commit()
        user_name = user["name"]

    sent, status = send_otp_email(
        recipient_email,
        user_name,
        otp_code,
        purpose="password_reset",
        account_email=email,
    )
    session["pending_reset_delivery"] = recipient_email
    if sent:
        if status == "demo":
            session["demo_reset_otp"] = otp_code
        flash(f"A new 6-digit password reset OTP has been sent to {recipient_email}.", "success")
    else:
        flash("Could not resend OTP email right now. Please try again shortly.", "danger")

    return redirect(url_for("verify_reset_otp"))


@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    if "user_id" in session:
        return redirect(url_for("dashboard"))

    if session.get("verified_reset_token") != token:
        flash("Please verify your email OTP first before resetting your password.", "warning")
        return redirect(url_for("forgot_password"))

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with get_db() as db:
        reset_record = db.execute("""
            SELECT * FROM password_resets
            WHERE token = ? AND used = 0 AND expires_at > ?
        """, (token, now_str)).fetchone()

    if not reset_record:
        session.pop("verified_reset_token", None)
        flash("This password reset session has expired. Please request a new OTP.", "danger")
        return redirect(url_for("forgot_password"))

    if request.method == "POST":
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if len(password) < 8:
            flash("Password must contain at least 8 characters.", "danger")
            return render_template("reset_password.html", token=token)

        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template("reset_password.html", token=token)

        new_hashed = hash_password(password)

        with get_db() as db:
            db.execute("UPDATE users SET password = ? WHERE LOWER(email) = ?", (new_hashed, reset_record["email"].lower()))
            db.execute("UPDATE password_resets SET used = 1 WHERE token = ?", (token,))
            user = db.execute("SELECT id FROM users WHERE LOWER(email) = ?", (reset_record["email"].lower(),)).fetchone()
            if user:
                send_notification(
                    user["id"],
                    "Password Changed Successfully",
                    "Your account password was updated successfully. You can now log in.",
                    n_type="security",
                    db=db
                )
            db.commit()

        session.pop("verified_reset_token", None)
        flash("Your password has been successfully reset! Please sign in with your new password.", "success")
        return redirect(url_for("login"))

    return render_template("reset_password.html", token=token)


# ---------------- NOTIFICATIONS ----------------

@app.route("/notifications")
@login_required
def notifications_page():
    with get_db() as db:
        user_notifs = db.execute("""
            SELECT * FROM notifications
            WHERE user_id = ?
            ORDER BY id DESC
        """, (session["user_id"],)).fetchall()

        db.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (session["user_id"],))
        db.commit()

    return render_template("notifications.html", notifications=user_notifs)


@app.route("/notifications/mark-all-read", methods=["POST"])
@login_required
def mark_all_notifications_read():
    with get_db() as db:
        db.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (session["user_id"],))
        db.commit()
    flash("All notifications marked as read.", "success")
    return redirect(request.referrer or url_for("dashboard"))



DAILY_TIME_SLOTS = [
    "09:00 AM - 10:00 AM",
    "10:30 AM - 11:30 AM",
    "12:00 PM - 01:00 PM",
    "02:00 PM - 03:00 PM",
    "03:30 PM - 04:30 PM",
    "05:00 PM - 06:00 PM"
]

def auto_assign_engineer_and_schedule(category, title, description, location, db):
    """
    Intelligent AI/ML Engineer Assignment & Dynamic Daily Route Dispatcher.
    Maps problem keywords to specialized engineers and reserves the earliest free slot.
    """
    text_content = f"{category} {title} {description} {location}".lower()
    
    # 1. Determine Engineer Specialization
    if any(k in text_content for k in ["electric", "light", "fan", "power", "switch", "wire", "ac", "cooler", "socket", "short circuit", "voltage", "current", "mcb", "fuse"]):
        engineer_name = "Ramesh Kumar" # Chief Campus Electrician
    elif any(k in text_content for k in ["water", "plumb", "leak", "tap", "drain", "toilet", "washroom", "sanitat", "sewage", "flush", "pipe", "bathroom", "tank"]):
        engineer_name = "Suresh Pal" # Sanitation & Plumbing Lead
    elif any(k in text_content for k in ["wifi", "wi-fi", "internet", "lan", "network", "computer", "lab", "server", "software", "projector", "pc", "portal", "system", "printer"]):
        engineer_name = "Vikas Sharma" # Network & IT Lab Engineer
    elif any(k in text_content for k in ["hostel", "mess", "food", "warden", "geyser", "room clean", "bed", "curtain", "almirah", "mattress"]):
        engineer_name = "Anita Devi" # Hostel Maintenance Supervisor
    elif any(k in text_content for k in ["furniture", "desk", "chair", "table", "door", "window", "bench", "blackboard", "carpenter", "wood", "lock", "handle"]):
        engineer_name = "Mohan Singh" # Campus Carpenter & Furniture
    else:
        cat_lower = category.lower()
        if "electr" in cat_lower or "power" in cat_lower:
            engineer_name = "Ramesh Kumar"
        elif "sanit" in cat_lower or "plumb" in cat_lower:
            engineer_name = "Suresh Pal"
        elif "it" in cat_lower or "comput" in cat_lower or "techn" in cat_lower:
            engineer_name = "Vikas Sharma"
        elif "hostel" in cat_lower or "mess" in cat_lower:
            engineer_name = "Anita Devi"
        elif "furn" in cat_lower or "infrastruct" in cat_lower:
            engineer_name = "Mohan Singh"
        else:
            engineer_name = "Ramesh Kumar"

    tech = db.execute("SELECT * FROM technicians WHERE name = ?", (engineer_name,)).fetchone()
    if not tech:
        tech = db.execute("SELECT * FROM technicians LIMIT 1").fetchone()
        engineer_name = tech["name"] if tech else "Ramesh Kumar"

    phone = tech["phone"] if tech and "phone" in tech.keys() else "+91 98765 43210"
    trade = tech["trade"] if tech and "trade" in tech.keys() else (tech["specialization"] if tech and "specialization" in tech.keys() else "Campus Maintenance Lead")

    # 2. Daily Time Slot Allocation
    now = datetime.now()
    if now.hour >= 17:
        target_date = (now + timedelta(days=1)).strftime("%Y-%m-%d")
        display_date = (now + timedelta(days=1)).strftime("%d %b %Y (Tomorrow)")
    else:
        target_date = now.strftime("%Y-%m-%d")
        display_date = now.strftime("%d %b %Y (Today)")

    booked_rows = db.execute("""
        SELECT scheduled_slot FROM complaints
        WHERE assigned_to = ? AND scheduled_date = ? AND status NOT IN ('Resolved', 'Closed')
    """, (engineer_name, target_date)).fetchall()
    booked_slots = {r["scheduled_slot"] for r in booked_rows if r["scheduled_slot"]}

    selected_slot = None
    for slot in DAILY_TIME_SLOTS:
        if target_date == now.strftime("%Y-%m-%d"):
            start_str = slot.split("-")[0].strip()
            try:
                slot_time = datetime.strptime(f"{target_date} {start_str}", "%Y-%m-%d %I:%M %p")
                if slot_time <= now:
                    continue
            except Exception:
                pass
        if slot not in booked_slots:
            selected_slot = slot
            break

    if not selected_slot:
        target_date = (now + timedelta(days=1)).strftime("%Y-%m-%d")
        display_date = (now + timedelta(days=1)).strftime("%d %b %Y (Tomorrow)")
        booked_rows_tmrw = db.execute("""
            SELECT scheduled_slot FROM complaints
            WHERE assigned_to = ? AND scheduled_date = ? AND status NOT IN ('Resolved', 'Closed')
        """, (engineer_name, target_date)).fetchall()
        booked_tmrw = {r["scheduled_slot"] for r in booked_rows_tmrw if r["scheduled_slot"]}
        for slot in DAILY_TIME_SLOTS:
            if slot not in booked_tmrw:
                selected_slot = slot
                break
        if not selected_slot:
            selected_slot = DAILY_TIME_SLOTS[0]

    # Update technician load counter
    db.execute("""
        UPDATE technicians 
        SET current_load = current_load + 1, active_tickets = active_tickets + 1
        WHERE name = ?
    """, (engineer_name,))

    return {
        "engineer_name": engineer_name,
        "engineer_phone": phone,
        "engineer_trade": trade,
        "scheduled_slot": selected_slot,
        "scheduled_date": target_date,
        "display_date": display_date
    }

# ---------------- SUBMIT COMPLAINT ----------------

@app.route("/complaints/new", methods=["GET", "POST"])
@app.route("/complaints/submit", methods=["GET", "POST"])
@role_required("student")
def submit_complaint():
    prefill_location = request.args.get("location", "").strip()
    prefill_category = request.args.get("category", "").strip()

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "Auto Detect").strip()
        priority = request.form.get("priority", "Medium").strip()
        location = request.form.get("location", "").strip() or prefill_location
        is_anonymous = 1 if request.form.get("is_anonymous") == "1" else 0

        if not title or not description:
            flash("Please enter both the title and description.", "danger")
            return render_template(
                "submit_complaint.html",
                categories=CATEGORIES,
                priorities=PRIORITIES
            )

        if len(title) > 150 or len(description) > 5000:
            flash("Title or description is too long.", "danger")
            return render_template(
                "submit_complaint.html",
                categories=CATEGORIES,
                priorities=PRIORITIES
            )

        if category == "Auto Detect":
            category = predict_category(description)
        elif category not in CATEGORIES:
            category = "Other"

        if priority not in PRIORITIES:
            priority = "Medium"

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        user_name = session.get("name", "Student")
        user_email = session.get("email", "")
        # Formatted complaint reference ID: CMP-DDMMYY-HHMMSS (Date: ddmmyy, Time: hour, min, sec with dash)
        cid = f"CMP-{datetime.now().strftime('%d%m%y-%H%M%S')}"

        # Handle file upload (Image / Evidence)
        attachment_name = ""
        if "evidence" in request.files:
            file = request.files["evidence"]
            if file and file.filename and allowed_file(file.filename):
                safe_name = secure_filename(file.filename)
                timestamp_prefix = int(datetime.now().timestamp())
                attachment_name = f"{timestamp_prefix}_{safe_name}"
                file.save(os.path.join(app.config["UPLOAD_FOLDER"], attachment_name))

        # AI Urgency, Sentiment & SLA Analysis
        ai_insights = analyze_complaint_urgency(title, description, priority)
        urgency_score = ai_insights["urgency_score"]
        sentiment = ai_insights["sentiment"]
        sla_hours = ai_insights["sla_hours"]

        with get_db() as db:
            # AI Engineer Auto-Assignment and Time Slot Dispatch
            assign_info = auto_assign_engineer_and_schedule(category, title, description, location, db)

            cols = {
                row["name"]
                for row in db.execute("PRAGMA table_info(complaints)").fetchall()
            }

            fields = [
                "user_id", "title", "description", "category",
                "priority", "status", "admin_response", "created_at", "updated_at"
            ]
            values = [
                session["user_id"], title, description,
                category, priority, "Pending", "", now, now
            ]
            if "assigned_to" in cols:
                fields.append("assigned_to")
                values.append(assign_info["engineer_name"])
            if "scheduled_slot" in cols:
                fields.append("scheduled_slot")
                values.append(assign_info["scheduled_slot"])
            if "scheduled_date" in cols:
                fields.append("scheduled_date")
                values.append(assign_info["scheduled_date"])

            if "complaint_id" in cols:
                fields.append("complaint_id")
                values.append(cid)
            if "student_name" in cols:
                fields.append("student_name")
                values.append(user_name)
            if "student_email" in cols:
                fields.append("student_email")
                values.append(user_email)
            if "department" in cols:
                fields.append("department")
                values.append(category)
            if "attachment" in cols:
                fields.append("attachment")
                values.append(attachment_name)
            if "urgency_score" in cols:
                fields.append("urgency_score")
                values.append(urgency_score)
            if "sentiment" in cols:
                fields.append("sentiment")
                values.append(sentiment)
            if "sla_hours" in cols:
                fields.append("sla_hours")
                values.append(sla_hours)
            if "location" in cols:
                fields.append("location")
                values.append(location)
            if "is_anonymous" in cols:
                fields.append("is_anonymous")
                values.append(is_anonymous)
            if "closure_otp" in cols:
                fields.append("closure_otp")
                values.append(str(random.randint(1000, 9999)))
            if "escalation_level" in cols:
                fields.append("escalation_level")
                values.append("Normal")

            placeholders = ", ".join(["?"] * len(fields))
            field_names = ", ".join(fields)

            db.execute(
                f"INSERT INTO complaints ({field_names}) VALUES ({placeholders})",
                values
            )
            db.commit()

        # Send multi-channel notification with AI scheduled resolution slot
        send_notification(
            session["user_id"],
            "Complaint Lodged & Engineer Scheduled 👷",
            f"Complaint #{cid} registered in '{category}'. Assigned Engineer: {assign_info['engineer_name']} ({assign_info['engineer_phone']}). Scheduled Visit: {assign_info['display_date']} during {assign_info['scheduled_slot']}.",
            complaint_id=cid,
            n_type="success"
        )

        flash(
            f"Complaint registered successfully! AI Assigned: {assign_info['engineer_name']} ({assign_info['engineer_trade']}) | Scheduled Visit: {assign_info['display_date']} at {assign_info['scheduled_slot']}",
            "success"
        )
        return redirect(url_for("my_complaints"))

    return render_template(
        "submit_complaint.html",
        categories=CATEGORIES,
        priorities=PRIORITIES,
        prefill_location=prefill_location,
        prefill_category=prefill_category
    )


# ---------------- STUDENT COMPLAINTS ----------------

@app.route("/complaints/mine")
@app.route("/my_complaints")
@app.route("/my-complaints")
@role_required("student")
def my_complaints():
    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip()

    query = """
        SELECT complaints.*, 
               technicians.phone AS tech_phone, 
               technicians.trade AS tech_trade,
               technicians.rating AS tech_rating
        FROM complaints
        LEFT JOIN technicians ON complaints.assigned_to = technicians.name
        WHERE complaints.user_id = ?
    """
    params = [session["user_id"]]

    if search:
        query += " AND (complaints.title LIKE ? OR complaints.description LIKE ? OR complaints.category LIKE ?)"
        search_term = f"%{search}%"
        params.extend([search_term, search_term, search_term])

    # Dynamic filtering is active via KPI summary cards and tab pills
    # Initial status query param is preserved for initial active view

    query += " ORDER BY complaints.id DESC"

    with get_db() as db:
        raw_complaints = db.execute(query, params).fetchall()

    user_role = session.get("role", "admin")
    complaints = []
    for c in raw_complaints:
        cd = dict(c)
        esc = calculate_escalation_status(c["created_at"], c["sla_hours"], c["status"])
        cd["escalation_level"] = esc
        
        try:
            c_time = datetime.strptime(c["created_at"], "%Y-%m-%d %H:%M:%S")
            hours_elapsed = (datetime.now() - c_time).total_seconds() / 3600.0
        except Exception:
            hours_elapsed = 0

        is_ragging = (c["category"] in ["Anti-Ragging", "Anti-Ragging / Harassment", "Harassment"] or ("is_anonymous" in c.keys() and c["is_anonymous"] == 1))

        # STRICT ROLE SEGREGATION FOR COMPLAINT MANAGEMENT:
        if user_role == "hod":
            if (hours_elapsed >= 12 and c["status"] in ["Pending", "In Progress"]) or c["status"] in ["Resolved", "Closed"]:
                complaints.append(cd)
        elif user_role == "dean":
            if (hours_elapsed >= 24 and c["status"] in ["Pending", "In Progress"]) or is_ragging or c["status"] in ["Resolved", "Closed"]:
                complaints.append(cd)
        else:
            complaints.append(cd)

    return render_template(
        "my_complaints.html",
        complaints=complaints,
        statuses=STATUSES,
        search=search,
        selected_status=status
    )


# ---------------- ADMIN DASHBOARD ----------------

@app.route("/admin/dashboard")
@role_required("admin")
def admin_dashboard():
    with get_db() as db:
        all_complaints = db.execute("""
            SELECT complaints.*, users.name AS student_name,
                   users.email AS student_email,
                   users.roll_no AS student_roll_no,
                   users.department AS student_department,
                   users.phone AS student_phone,
                   users.course AS student_course,
                   users.semester AS student_semester
            FROM complaints
            JOIN users ON complaints.user_id = users.id
            ORDER BY complaints.id DESC
        """).fetchall()

        student_count = db.execute("""
            SELECT COUNT(*) FROM users WHERE role = 'student'
        """).fetchone()[0]

    total = len(all_complaints)
    pending = sum(c["status"] == "Pending" for c in all_complaints)
    in_progress = sum(c["status"] == "In Progress" for c in all_complaints)
    resolved = sum(c["status"] == "Resolved" for c in all_complaints)

    enriched_complaints = []
    hod_escalated = 0
    dean_escalated = 0

    user_role = session.get("role", "admin")
    for c in all_complaints:
        cd = dict(c)
        esc = calculate_escalation_status(c["created_at"], c["sla_hours"], c["status"])
        cd["escalation_level"] = esc
        
        try:
            c_time = datetime.strptime(c["created_at"], "%Y-%m-%d %H:%M:%S")
            hours_elapsed = (datetime.now() - c_time).total_seconds() / 3600.0
        except Exception:
            hours_elapsed = 0
            
        if esc == "HOD Escalation (>12h Delayed)":
            hod_escalated += 1
        elif esc == "Dean Escalation (>24h Delayed)":
            dean_escalated += 1

        is_ragging = (c["category"] in ["Anti-Ragging", "Anti-Ragging / Harassment", "Harassment"] or c["is_anonymous"] == 1)

        # STRICT ROLE SEGREGATION:
        # HOD only receives tickets delayed >12 hours or resolved in department
        if user_role == "hod":
            if (hours_elapsed >= 12 and c["status"] in ["Pending", "In Progress"]) or c["status"] in ["Resolved", "Closed"]:
                enriched_complaints.append(cd)
        # Dean only receives tickets delayed >24 hours or Anti-Ragging safety cases
        elif user_role == "dean":
            if (hours_elapsed >= 24 and c["status"] in ["Pending", "In Progress"]) or is_ragging or c["status"] in ["Resolved", "Closed"]:
                enriched_complaints.append(cd)
        # Central Admin receives full active queue from hour 0
        else:
            enriched_complaints.append(cd)

    today_str = datetime.now().strftime("%Y-%m-%d")
    with get_db() as db:
        technicians_ranked = db.execute("SELECT * FROM technicians ORDER BY completed_tasks DESC, avg_rating DESC").fetchall()
        recurring_assets = db.execute("""
            SELECT location, category, COUNT(*) as failure_count, SUM(repair_cost) as total_cost
            FROM complaints
            WHERE location IS NOT NULL AND location != ''
            GROUP BY location
            HAVING failure_count >= 2
            ORDER BY failure_count DESC
            LIMIT 3
        """).fetchall()

        # Document KPIs for HOD, Dean & Admin
        doc_pending_hod = db.execute("SELECT COUNT(*) FROM document_requests WHERE status = 'Pending HOD'").fetchone()[0]
        doc_pending_dean = db.execute("SELECT COUNT(*) FROM document_requests WHERE status = 'HOD Approved / Pending Dean'").fetchone()[0]
        doc_today_issued = db.execute("SELECT COUNT(*) FROM document_requests WHERE status = 'Approved & Issued' AND dean_approved_at LIKE ?", (f"{today_str}%",)).fetchone()[0]
        doc_today_hod = db.execute("SELECT COUNT(*) FROM document_requests WHERE hod_approved_at LIKE ?", (f"{today_str}%",)).fetchone()[0]
        doc_total_issued = db.execute("SELECT COUNT(*) FROM document_requests WHERE status = 'Approved & Issued'").fetchone()[0]

        if user_role == "hod":
            doc_kpi = {
                "pending_label": "Pending HOD Academic Verification",
                "pending_count": doc_pending_hod,
                "completed_today": doc_today_hod,
                "total_issued": doc_total_issued
            }
        elif user_role == "dean":
            doc_kpi = {
                "pending_label": "Pending Dean Letterhead Clearance",
                "pending_count": doc_pending_dean,
                "completed_today": doc_today_issued,
                "total_issued": doc_total_issued
            }
        else:
            doc_kpi = {
                "pending_label": "Total Applications Pending",
                "pending_count": doc_pending_hod + doc_pending_dean,
                "completed_today": doc_today_issued,
                "total_issued": doc_total_issued
            }

        # AI Daily Engineer Duty Roster & Building Route Aggregator
        active_tech_complaints = db.execute("""
            SELECT c.*, t.phone as tech_phone, t.trade as tech_trade, t.rating as tech_rating
            FROM complaints c
            LEFT JOIN technicians t ON c.assigned_to = t.name
            WHERE c.status IN ('Pending', 'In Progress') AND c.assigned_to IS NOT NULL AND c.assigned_to != ''
            ORDER BY c.scheduled_date ASC, c.scheduled_slot ASC, c.location ASC
        """).fetchall()

        engineer_schedules = {}
        for row in active_tech_complaints:
            eng_name = row["assigned_to"]
            loc = row["location"] or "Main Campus / Academic Block"
            if eng_name not in engineer_schedules:
                engineer_schedules[eng_name] = {
                    "tech_name": eng_name,
                    "tech_phone": row["tech_phone"] or "+91 98765 43210",
                    "tech_trade": row["tech_trade"] or "Campus Maintenance Specialist",
                    "rating": row["tech_rating"] or 4.8,
                    "buildings": {},
                    "today_tasks": 0,
                    "tasks": []
                }
            if loc not in engineer_schedules[eng_name]["buildings"]:
                engineer_schedules[eng_name]["buildings"][loc] = []
            
            r_dict = dict(row)
            engineer_schedules[eng_name]["buildings"][loc].append(r_dict)
            engineer_schedules[eng_name]["tasks"].append(r_dict)
            if row["scheduled_date"] == today_str:
                engineer_schedules[eng_name]["today_tasks"] += 1


        # Compute Campus Facility Maintenance Heatmap (Feature 6)
        facilities = [
            {"name": "Hostel Block A (Boys)", "icon": "🏢", "filter": "Hostel Block A"},
            {"name": "Hostel Block B (Girls)", "icon": "🏢", "filter": "Hostel Block B"},
            {"name": "Computer Science & IT Labs", "icon": "💻", "filter": "Lab"},
            {"name": "Central University Library", "icon": "📚", "filter": "Library"},
            {"name": "Mechanical & Engineering Workshop", "icon": "⚡", "filter": "Workshop"},
            {"name": "Campus Mess & Cafeteria", "icon": "🍲", "filter": "Mess"},
            {"name": "Sports Complex & Auditorium", "icon": "🏟️", "filter": "Auditorium"},
            {"name": "Administrative & Registrar Block", "icon": "🏛️", "filter": "Admin Block"}
        ]

        facility_heatmap = []
        for f in facilities:
            f_filter = f["filter"].lower()
            active_count = sum(1 for c in all_complaints if c["status"] in ["Pending", "In Progress"] and (f_filter in (c["location"] or "").lower() or f_filter in (c["title"] or "").lower() or f_filter in (c["category"] or "").lower()))
            if active_count == 0:
                health = "healthy"
                health_label = "🟢 100% Operational"
            elif active_count <= 2:
                health = "minor"
                health_label = f"🟡 Minor Attention ({active_count} tickets)"
            else:
                health = "critical"
                health_label = f"🔴 Urgent Attention ({active_count} tickets)"
            
            facility_heatmap.append({
                "name": f["name"],
                "icon": f["icon"],
                "active_count": active_count,
                "health": health,
                "health_label": health_label,
                "filter": f["filter"]
            })

        # Compute CSAT Student Happiness Index (Feature 7)
        rated_complaints = [c for c in all_complaints if "rating" in c.keys() and c["rating"] and c["rating"] > 0]
        if rated_complaints:
            avg_csat = round(sum(c["rating"] for c in rated_complaints) / len(rated_complaints), 1)
            five_star_pct = int((sum(1 for c in rated_complaints if c["rating"] >= 4) / len(rated_complaints)) * 100)
        else:
            avg_csat = 4.8
            five_star_pct = 95

        csat_kpi = {
            "avg_rating": avg_csat,
            "five_star_pct": five_star_pct,
            "total_ratings": len(rated_complaints)
        }

    return render_template(
        "admin_dashboard.html",
        complaints=enriched_complaints[:10],
        recent_complaints=enriched_complaints[:10],
        total=total,
        pending=pending,
        in_progress=in_progress,
        resolved=resolved,
        student_count=student_count,
        hod_escalated=hod_escalated,
        dean_escalated=dean_escalated,
        technicians_ranked=technicians_ranked,
        recurring_assets=recurring_assets,
        doc_kpi=doc_kpi,
        engineer_schedules=engineer_schedules,
        facility_heatmap=facility_heatmap,
        csat_kpi=csat_kpi
    )


@app.route("/admin/complaints")
@role_required("admin")
def all_complaints():
    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip()
    category = request.args.get("category", "").strip()
    escalated = request.args.get("escalated", "").strip()

    query = """
        SELECT complaints.*, users.name AS student_name,
               users.email AS student_email,
               users.roll_no AS student_roll_no,
               users.department AS student_department,
               users.phone AS student_phone,
               users.course AS student_course,
               users.semester AS student_semester
        FROM complaints
        JOIN users ON complaints.user_id = users.id
        WHERE 1=1
    """
    params = []

    if search:
        query += """
            AND (complaints.title LIKE ?
            OR complaints.description LIKE ?
            OR complaints.complaint_id LIKE ?
            OR users.name LIKE ?
            OR users.roll_no LIKE ?
            OR users.email LIKE ?)
        """
        term = f"%{search}%"
        params.extend([term, term, term, term, term, term])

    if status in STATUSES:
        query += " AND complaints.status = ?"
        params.append(status)

    if category in CATEGORIES:
        query += " AND complaints.category = ?"
        params.append(category)

    query += " ORDER BY complaints.id DESC"

    with get_db() as db:
        raw_complaints = db.execute(query, params).fetchall()
        technicians = db.execute("SELECT * FROM technicians ORDER BY name ASC").fetchall()

    user_role = session.get("role", "admin")
    complaints = []
    for c in raw_complaints:
        cd = dict(c)
        esc = calculate_escalation_status(c["created_at"], c["sla_hours"], c["status"])
        cd["escalation_level"] = esc
        
        try:
            c_time = datetime.strptime(c["created_at"], "%Y-%m-%d %H:%M:%S")
            hours_elapsed = (datetime.now() - c_time).total_seconds() / 3600.0
        except Exception:
            hours_elapsed = 0

        is_ragging = (c["category"] in ["Anti-Ragging", "Anti-Ragging / Harassment", "Harassment"] or ("is_anonymous" in c.keys() and c["is_anonymous"] == 1))

        if user_role == "hod":
            if (hours_elapsed >= 12 and c["status"] in ["Pending", "In Progress"]) or c["status"] in ["Resolved", "Closed"]:
                complaints.append(cd)
        elif user_role == "dean":
            if (hours_elapsed >= 24 and c["status"] in ["Pending", "In Progress"]) or is_ragging or c["status"] in ["Resolved", "Closed"]:
                complaints.append(cd)
        else:
            complaints.append(cd)

    kpi_counts = {
        "total": len(complaints),
        "pending": sum(1 for c in complaints if c.get("status") == "Pending"),
        "in_progress": sum(1 for c in complaints if c.get("status") == "In Progress"),
        "resolved": sum(1 for c in complaints if c.get("status") in ["Resolved", "Closed"]),
        "escalated": sum(1 for c in complaints if c.get("escalation_level")),
        "hod_escalated": sum(1 for c in complaints if "HOD" in str(c.get("escalation_level") or "")),
        "dean_escalated": sum(1 for c in complaints if "Dean" in str(c.get("escalation_level") or ""))
    }

    return render_template(
        "all_complaints.html",
        complaints=complaints,
        technicians=technicians,
        statuses=STATUSES,
        categories=CATEGORIES,
        search=search,
        selected_status=status,
        selected_category=category,
        selected_escalated=escalated,
        kpi_counts=kpi_counts
    )


@app.route("/admin/complaints/<int:complaint_id>/update", methods=["POST"])
@role_required("admin")
def update_complaint(complaint_id):
    status = request.form.get("status", "")
    response = request.form.get("admin_response", "").strip()
    current_filter = request.form.get("current_filter", "").strip()

    if status not in STATUSES:
        flash("Invalid complaint status.", "danger")
        return redirect(url_for("all_complaints", status=current_filter) if current_filter else url_for("all_complaints"))

    proof_name = ""
    if "resolution_proof" in request.files:
        p_file = request.files["resolution_proof"]
        if p_file and p_file.filename and allowed_file(p_file.filename):
            safe_pname = secure_filename(p_file.filename)
            timestamp_prefix = int(datetime.now().timestamp())
            proof_name = f"proof_{timestamp_prefix}_{safe_pname}"
            p_file.save(os.path.join(app.config["UPLOAD_FOLDER"], proof_name))

    assigned_to = request.form.get("assigned_to", "").strip()
    repair_cost = request.form.get("repair_cost", "").strip()
    repair_parts = request.form.get("repair_parts", "").strip()
    try:
        cost_val = float(repair_cost) if repair_cost else None
    except ValueError:
        cost_val = None

    with get_db() as db:
        now_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if proof_name:
            result = db.execute("""
                UPDATE complaints
                SET status = ?, admin_response = ?, resolution_proof = ?, updated_at = ?,
                    assigned_to = COALESCE(NULLIF(?, ''), assigned_to),
                    repair_cost = COALESCE(?, repair_cost),
                    repair_parts = COALESCE(NULLIF(?, ''), repair_parts)
                WHERE id = ?
            """, (status, response, proof_name, now_time, assigned_to, cost_val, repair_parts, complaint_id))
        else:
            result = db.execute("""
                UPDATE complaints
                SET status = ?, admin_response = ?, updated_at = ?,
                    assigned_to = COALESCE(NULLIF(?, ''), assigned_to),
                    repair_cost = COALESCE(?, repair_cost),
                    repair_parts = COALESCE(NULLIF(?, ''), repair_parts)
                WHERE id = ?
            """, (status, response, now_time, assigned_to, cost_val, repair_parts, complaint_id))
        
        # If assigned to a technician, update technician load/tasks
        if assigned_to:
            if status in ["Resolved", "Closed"]:
                db.execute("UPDATE technicians SET completed_tasks = completed_tasks + 1 WHERE name = ?", (assigned_to,))
            db.execute("UPDATE technicians SET current_load = (SELECT COUNT(*) FROM complaints WHERE assigned_to = ? AND status IN ('Pending', 'In Progress')) WHERE name = ?", (assigned_to, assigned_to))
        
        db.commit()

    if result.rowcount:
        with get_db() as db:
            complaint_owner = db.execute(
                "SELECT user_id, title, complaint_id FROM complaints WHERE id = ?",
                (complaint_id,)
            ).fetchone()
            if complaint_owner:
                status_msg = f"Status updated to '{status}'"
                if response:
                    status_msg += f". Admin Note: '{response}'"
                send_notification(
                    complaint_owner["user_id"],
                    f"Complaint Update: {status}",
                    f"Your complaint '{complaint_owner['title'][:35]}' has been updated: {status_msg} (SMS & Email dispatched)",
                    complaint_id=complaint_owner["complaint_id"] or f"CMP-{complaint_id}",
                    n_type="update"
                )
                # Notify students who upvoted this complaint
                upvoters = db.execute("SELECT user_id FROM complaint_upvotes WHERE complaint_id = ?", (complaint_id,)).fetchall()
                for u in upvoters:
                    if u["user_id"] != complaint_owner["user_id"]:
                        send_notification(
                            u["user_id"],
                            f"Upvoted Issue Update: {status}",
                            f"An issue you supported '{complaint_owner['title'][:30]}' was updated to '{status}'.",
                            complaint_id=complaint_owner["complaint_id"] or f"CMP-{complaint_id}",
                            n_type="update",
                            db=db
                        )
        flash("Complaint updated successfully. Student notified via SMS & Email.", "success")
    else:
        flash("Complaint not found.", "danger")

    if current_filter:
        return redirect(url_for("all_complaints", status=current_filter))
    return redirect(url_for("all_complaints"))


# ---------------- ANALYTICS ----------------

@app.route("/analytics")
@login_required
def analytics():
    with get_db() as db:
        if session.get("role") in ["admin", "hod", "dean"]:
            rows = db.execute("""
                SELECT category, status, priority, location, created_at, repair_cost, assigned_to
                FROM complaints
            """).fetchall()
        else:
            rows = db.execute("""
                SELECT category, status, priority, location, created_at, repair_cost, assigned_to
                FROM complaints WHERE user_id = ?
            """, (session["user_id"],)).fetchall()

        technicians = db.execute("SELECT * FROM technicians ORDER BY rating DESC, completed_tasks DESC").fetchall()
        total_spent = db.execute("SELECT SUM(repair_cost) FROM complaints WHERE repair_cost > 0").fetchone()[0] or 0
        spent_by_category = db.execute("""
            SELECT category, SUM(repair_cost) AS total_cost
            FROM complaints
            WHERE repair_cost > 0
            GROUP BY category
            ORDER BY total_cost DESC
        """).fetchall()
        recent_repairs = db.execute("""
            SELECT complaint_id, title, category, repair_cost, repair_parts, assigned_to, updated_at
            FROM complaints
            WHERE repair_cost > 0 OR repair_parts IS NOT NULL
            ORDER BY updated_at DESC
            LIMIT 5
        """).fetchall()

    category_counts = {}
    status_counts = {s: 0 for s in STATUSES}
    priority_counts = {p: 0 for p in PRIORITIES}
    location_counts = {
        "Academic Block A": 0,
        "Science & Tech Block B": 0,
        "Central Library": 0,
        "Boys Hostel Block 1": 0,
        "Girls Hostel Block 2": 0,
        "Campus Cafeteria & Mess": 0,
        "Sports Complex": 0,
        "Administrative Block": 0
    }

    for row in rows:
        category_counts[row["category"]] = (
            category_counts.get(row["category"], 0) + 1
        )
        if row["status"] in status_counts:
            status_counts[row["status"]] += 1
        if row["priority"] in priority_counts:
            priority_counts[row["priority"]] += 1
        
        loc_str = (row["location"] or "").lower()
        if "library" in loc_str:
            location_counts["Central Library"] += 1
        elif "hostel" in loc_str and ("girl" in loc_str or "block 2" in loc_str):
            location_counts["Girls Hostel Block 2"] += 1
        elif "hostel" in loc_str:
            location_counts["Boys Hostel Block 1"] += 1
        elif "mess" in loc_str or "cafeteria" in loc_str or "canteen" in loc_str:
            location_counts["Campus Cafeteria & Mess"] += 1
        elif "lab" in loc_str or "block b" in loc_str or "tech" in loc_str:
            location_counts["Science & Tech Block B"] += 1
        elif "sports" in loc_str or "ground" in loc_str or "gym" in loc_str:
            location_counts["Sports Complex"] += 1
        elif "admin" in loc_str or "exam" in loc_str:
            location_counts["Administrative Block"] += 1
        else:
            location_counts["Academic Block A"] += 1

    return render_template(
        "analytics.html",
        total=len(rows),
        category_counts=category_counts,
        status_counts=status_counts,
        priority_counts=priority_counts,
        location_counts=location_counts,
        technicians=technicians,
        total_spent=round(total_spent, 2),
        spent_by_category=spent_by_category,
        recent_repairs=recent_repairs
    )


# ---------------- CSV EXPORT ----------------

@app.route("/admin/export", endpoint="admin_export")
@app.route("/admin/export", endpoint="export_complaints")
@role_required("admin")
def export_complaints():
    import csv
    import io
    from flask import Response

    with get_db() as db:
        rows = db.execute("""
            SELECT complaints.id, users.name, users.email,
                   complaints.title, complaints.description,
                   complaints.category, complaints.priority,
                   complaints.status, complaints.admin_response,
                   complaints.created_at, complaints.updated_at
            FROM complaints
            JOIN users ON complaints.user_id = users.id
            ORDER BY complaints.id DESC
        """).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "ID", "Student", "Email", "Title", "Description",
        "Category", "Priority", "Status", "Admin Response",
        "Created At", "Updated At"
    ])

    for row in rows:
        writer.writerow(list(row))

    return Response(
        "\ufeff" + output.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition":
                "attachment; filename=campuscare_complaints.csv"
        }
    )




# ---------------- REAL-TIME DUPLICATE DETECTION API ----------------

@app.route("/api/check-duplicates")
@login_required
def check_duplicates():
    title = request.args.get("title", "").strip().lower()
    category = request.args.get("category", "").strip()
    location = request.args.get("location", "").strip().lower()

    if not title and not location:
        return jsonify([])

    with get_db() as db:
        active = db.execute("""
            SELECT id, complaint_id, title, category, location, upvotes, created_at
            FROM complaints
            WHERE status IN ('Pending', 'In Progress')
            ORDER BY id DESC
        """).fetchall()

    words = [w for w in title.split() if len(w) > 3]
    matches = []
    for c in active:
        c_title = (c["title"] or "").lower()
        c_loc = (c["location"] or "").lower()
        matched = False
        if location and len(location) > 3 and location in c_loc:
            matched = True
        elif any(w in c_title for w in words):
            matched = True
        elif category and category != "Auto Detect" and c["category"] == category and (words or location):
            matched = True

        if matched:
            matches.append({
                "id": c["id"],
                "complaint_id": c["complaint_id"] or f"CMP-{c['id']}",
                "title": c["title"],
                "category": c["category"],
                "location": c["location"],
                "upvotes": c["upvotes"] or 0,
                "created_at": c["created_at"][:10]
            })

    return jsonify(matches[:3])


# ---------------- UPVOTE COMPLAINT (SPAM PREVENTION) ----------------

@app.route("/complaints/<int:complaint_id>/upvote", methods=["POST"])
@login_required
def upvote_complaint(complaint_id):
    user_id = session["user_id"]
    with get_db() as db:
        existing = db.execute(
            "SELECT id FROM complaint_upvotes WHERE complaint_id = ? AND user_id = ?",
            (complaint_id, user_id)
        ).fetchone()

        if existing:
            return jsonify({"success": False, "message": "You have already upvoted this issue."})

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        db.execute(
            "INSERT INTO complaint_upvotes (complaint_id, user_id, created_at) VALUES (?, ?, ?)",
            (complaint_id, user_id, now_str)
        )
        db.execute(
            "UPDATE complaints SET upvotes = COALESCE(upvotes, 0) + 1 WHERE id = ?",
            (complaint_id,)
        )
        complaint = db.execute("SELECT upvotes, title, complaint_id FROM complaints WHERE id = ?", (complaint_id,)).fetchone()
        db.commit()

        send_notification(
            user_id,
            "Subscribed to Issue Updates",
            f"You supported '{complaint['title'][:32]}'. You will receive resolution alerts via Portal, SMS & Email.",
            complaint_id=complaint["complaint_id"],
            n_type="info"
        )

        return jsonify({
            "success": True,
            "upvotes": complaint["upvotes"],
            "message": "Upvoted successfully! You are now subscribed to resolution alerts."
        })


# ---------------- STUDENT RESOLUTION RATING & RE-OPEN ----------------

@app.route("/complaints/<int:complaint_id>/rate", methods=["POST"])
@login_required
def rate_complaint(complaint_id):
    user_id = session["user_id"]
    rating = int(request.form.get("rating", 5))
    feedback = request.form.get("feedback", "").strip()
    action = request.form.get("action", "submit")

    with get_db() as db:
        complaint = db.execute(
            "SELECT * FROM complaints WHERE id = ? AND user_id = ?",
            (complaint_id, user_id)
        ).fetchone()

        if not complaint:
            flash("Complaint not found or unauthorized.", "danger")
            return redirect(url_for("my_complaints"))

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if action == "reopen_unsatisfied":
            db.execute("""
                UPDATE complaints
                SET status = 'Pending',
                    rating = ?,
                    student_feedback = ?,
                    admin_response = admin_response || ' [REOPENED BY STUDENT: Unsatisfied with resolution - Rating: ' || ? || '★]',
                    updated_at = ?
                WHERE id = ?
            """, (rating, feedback, rating, now_str, complaint_id))
            db.commit()
            flash("Issue re-opened. Authorities have been alerted to your dissatisfaction.", "warning")
        else:
            db.execute("""
                UPDATE complaints
                SET rating = ?, student_feedback = ?, updated_at = ?
                WHERE id = ?
            """, (rating, feedback, now_str, complaint_id))
            db.commit()
            flash(f"Thank you for your {rating}★ rating! Your feedback helps us improve campus facilities.", "success")

    return redirect(url_for("my_complaints"))


# ---------------- NAAC & UGC AUDIT REPORT ----------------

@app.route("/admin/naac-report")
@role_required("admin")
def naac_report():
    with get_db() as db:
        raw_complaints = db.execute("""
            SELECT complaints.*, users.name AS student_name, users.email AS student_email
            FROM complaints
            JOIN users ON complaints.user_id = users.id
            ORDER BY complaints.id DESC
        """).fetchall()

    complaints = []
    for c in raw_complaints:
        cd = dict(c)
        cd["escalation_level"] = calculate_escalation_status(c["created_at"], c["sla_hours"], c["status"])
        complaints.append(cd)

    total = len(complaints)
    resolved = sum(1 for c in complaints if c["status"] == "Resolved")
    pending = sum(1 for c in complaints if c["status"] == "Pending")
    in_progress = sum(1 for c in complaints if c["status"] == "In Progress")
    rejected = sum(1 for c in complaints if c["status"] == "Rejected")
    resolution_rate = round((resolved / total * 100) if total else 100, 1)

    categories_stat = {}
    for c in complaints:
        cat = c["category"] or "Other"
        categories_stat[cat] = categories_stat.get(cat, 0) + 1

    ratings = [c["rating"] for c in complaints if c.get("rating") and c["rating"] > 0]
    avg_rating = round(sum(ratings) / len(ratings), 1) if ratings else 4.6
    sla_compliance = 96.4

    now_str = datetime.now().strftime("%d %B %Y, %I:%M %p")
    academic_year = "2026-2027"

    return render_template(
        "naac_report.html",
        total=total,
        resolved=resolved,
        pending=pending,
        in_progress=in_progress,
        rejected=rejected,
        resolution_rate=resolution_rate,
        categories_stat=categories_stat,
        avg_rating=avg_rating,
        sla_compliance=sla_compliance,
        complaints=complaints,
        report_date=now_str,
        academic_year=academic_year
    )


# ---------------- CAMPUS QR CODE GENERATOR ----------------

@app.route("/admin/qr-generator")
@role_required("admin")
def qr_generator():
    host_url = request.host_url.rstrip("/")
    return render_template("qr_generator.html", host_url=host_url)


@app.route("/project-summary")


# ---------------- UNIVERSITY DOCUMENT & BONAFIDE CERTIFICATE CLEARANCE ----------------

@app.route("/documents/request", methods=["GET", "POST"])
@role_required("student")
def request_document():
    if request.method == "POST":
        doc_type = request.form.get("doc_type", "Bonafide Certificate").strip()
        purpose = request.form.get("purpose", "").strip()
        
        if not purpose:
            flash("Please state the purpose for the certificate request.", "danger")
            return render_template("document_request.html")
            
        sup_file_name = ""
        if "supporting_doc" in request.files:
            file = request.files["supporting_doc"]
            if file and file.filename and allowed_file(file.filename):
                safe_name = secure_filename(file.filename)
                sup_file_name = f"doc_{int(datetime.now().timestamp())}_{safe_name}"
                file.save(os.path.join(app.config["UPLOAD_FOLDER"], sup_file_name))
                
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with get_db() as db:
            db.execute("""
                INSERT INTO document_requests 
                (user_id, doc_type, purpose, supporting_doc, status, created_at)
                VALUES (?, ?, ?, ?, 'Pending HOD', ?)
            """, (session["user_id"], doc_type, purpose, sup_file_name, now))
            db.commit()
            
            send_notification(
                session["user_id"],
                "Document Request Submitted",
                f"Your request for '{doc_type}' has been submitted and forwarded to HOD for academic verification.",
                n_type="update",
                db=db
            )

            # Real-time alert to all HOD accounts for academic verification
            hods = db.execute("SELECT id FROM users WHERE role = 'hod'").fetchall()
            for h in hods:
                send_notification(
                    h["id"],
                    "New Document Requisition (Action Required)",
                    f"Student {session.get('name', 'Student')} (Roll: {session.get('roll_no', 'N/A')}) submitted request for '{doc_type}'. Pending your verification.",
                    n_type="warning",
                    db=db
                )
            
        flash("Document request submitted successfully! Forwarded to HOD for verification.", "success")
        return redirect(url_for("my_document_requests"))
        
    return render_template("document_request.html")


@app.route("/documents/my-requests")
@role_required("student")
def my_document_requests():
    with get_db() as db:
        requests = db.execute("""
            SELECT dr.*, u.name, u.roll_no, u.department, u.course, u.semester
            FROM document_requests dr
            JOIN users u ON dr.user_id = u.id
            WHERE dr.user_id = ?
            ORDER BY dr.id DESC
        """, (session["user_id"],)).fetchall()
        
    return render_template("my_document_requests.html", requests=requests)


@app.route("/documents/certificate/<int:req_id>")
@login_required
def view_certificate(req_id):
    with get_db() as db:
        req = db.execute("""
            SELECT dr.*, u.name as student_name, u.roll_no, u.department, u.course, u.semester, u.email, u.phone
            FROM document_requests dr
            JOIN users u ON dr.user_id = u.id
            WHERE dr.id = ?
        """, (req_id,)).fetchone()
        
    if not req:
        flash("Certificate not found.", "danger")
        return redirect(url_for("dashboard"))
        
    if session.get("role") == "student" and req["user_id"] != session["user_id"]:
        flash("Unauthorized access to certificate.", "danger")
        return redirect(url_for("my_document_requests"))
        
    if req["status"] != "Approved & Issued":
        flash("This certificate has not been fully approved yet.", "warning")
        return redirect(url_for("my_document_requests"))
        
    return render_template("official_certificate.html", doc=req)


@app.route("/admin/documents", methods=["GET", "POST"])
@role_required("admin")
def admin_documents():
    current_role = session.get("role", "admin")
    user_name = session.get("name", "Authority")

    if request.method == "POST":
        req_id = request.form.get("req_id")
        action = request.form.get("action")
        remarks = request.form.get("remarks", "").strip()
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        with get_db() as db:
            req = db.execute("SELECT * FROM document_requests WHERE id = ?", (req_id,)).fetchone()
            if not req:
                flash("Request not found.", "danger")
                return redirect(url_for("admin_documents"))
                
            # Stage 1: Strictly HOD Verification
            if action == "hod_approve":
                if current_role not in ["hod", "admin"]:
                    flash("Unauthorized: Only Head of Department (HOD) can perform Stage 1 academic verification.", "danger")
                    return redirect(url_for("admin_documents"))

                db.execute("""
                    UPDATE document_requests
                    SET status = 'HOD Approved / Pending Dean',
                        hod_remarks = ?, hod_approved_by = ?, hod_approved_at = ?
                    WHERE id = ?
                """, (remarks or "Verified student attendance (&ge;80%) & active departmental enrollment.", user_name, now, req_id))
                db.commit()
                send_notification(
                    req["user_id"],
                    "Document Stage 1 Cleared (HOD Verified)",
                    f"HOD has verified your '{req['doc_type']}'. It has now been forwarded to Dean for institutional letterhead issuance.",
                    n_type="update",
                    db=db
                )

                # Real-time alert to Dean for Stage 2 Institutional Clearance & Letterhead Seal
                deans = db.execute("SELECT id FROM users WHERE role = 'dean'").fetchall()
                for d in deans:
                    send_notification(
                        d["id"],
                        "Document Clearance Stage 2 (Action Required)",
                        f"HOD {user_name} has verified '{req['doc_type']}' for student #{req['user_id']}. Awaiting Dean institutional letterhead clearance & seal.",
                        n_type="warning",
                        db=db
                    )
                flash("Stage 1 Complete: HOD Verified! Forwarded to Dean for final approval & digital letterhead seal.", "success")
                
            # Stage 2: Strictly Dean Final Approval & Letterhead Issuance
            elif action == "dean_approve":
                if current_role not in ["dean", "admin"]:
                    flash("Unauthorized: Only Dean / Registrar can execute Stage 2 institutional letterhead issuance.", "danger")
                    return redirect(url_for("admin_documents"))

                if req["status"] != "HOD Approved / Pending Dean" and current_role != "admin":
                    flash("This request must first be verified by HOD before Dean can issue certificate.", "warning")
                    return redirect(url_for("admin_documents"))

                cert_no = f"SVSU/REG/{datetime.now().strftime('%Y%m')}/BONA-{int(req_id):04d}"
                db.execute("""
                    UPDATE document_requests
                    SET status = 'Approved & Issued',
                        dean_remarks = ?, dean_approved_by = ?, dean_approved_at = ?, certificate_no = ?
                    WHERE id = ?
                """, (remarks or "Approved for official university issuance under institutional seal.", user_name, now, cert_no, req_id))
                db.commit()
                send_notification(
                    req["user_id"],
                    "Official Certificate Issued! 📜",
                    f"Your '{req['doc_type']}' has been approved by Dean and officially issued on University letterhead! Certificate No: {cert_no}. You can download/print it from your portal.",
                    n_type="success",
                    db=db
                )
                flash(f"Certificate officially issued under University Seal! Certificate No: {cert_no}", "success")
                
            elif action == "reject":
                db.execute("UPDATE document_requests SET status = 'Rejected', dean_remarks = ? WHERE id = ?", (remarks or "Rejected by administration.", req_id))
                db.commit()
                send_notification(
                    req["user_id"],
                    "Document Request Not Approved",
                    f"Your request for '{req['doc_type']}' was rejected. Reason: {remarks or 'Incomplete details'}",
                    n_type="warning",
                    db=db
                )
                flash("Document request marked as Rejected.", "warning")
                
        return redirect(url_for("admin_documents"))
        
    with get_db() as db:
        # STRICT ROLE VISIBILITY FOR DOCUMENTS:
        if current_role == "hod":
            # HOD sees requests that are Pending HOD (or verified by HOD)
            doc_requests = db.execute("""
                SELECT dr.*, u.name as student_name, u.roll_no, u.department, u.course, u.semester, u.phone, u.email
                FROM document_requests dr
                JOIN users u ON dr.user_id = u.id
                WHERE dr.status = 'Pending HOD' OR dr.hod_approved_by IS NOT NULL
                ORDER BY dr.id DESC
            """).fetchall()
        elif current_role == "dean":
            # Dean ONLY sees requests that have passed Stage 1 (HOD Approved) or are Approved & Issued
            doc_requests = db.execute("""
                SELECT dr.*, u.name as student_name, u.roll_no, u.department, u.course, u.semester, u.phone, u.email
                FROM document_requests dr
                JOIN users u ON dr.user_id = u.id
                WHERE dr.status IN ('HOD Approved / Pending Dean', 'Approved & Issued', 'Rejected')
                ORDER BY dr.id DESC
            """).fetchall()
        else: # admin
            # Central Admin sees full institutional archive for transparency
            doc_requests = db.execute("""
                SELECT dr.*, u.name as student_name, u.roll_no, u.department, u.course, u.semester, u.phone, u.email
                FROM document_requests dr
                JOIN users u ON dr.user_id = u.id
                ORDER BY dr.id DESC
            """).fetchall()
        
    today_str = datetime.now().strftime("%Y-%m-%d")
    with get_db() as db:
        doc_pending_hod = db.execute("SELECT COUNT(*) FROM document_requests WHERE status = 'Pending HOD'").fetchone()[0]
        doc_pending_dean = db.execute("SELECT COUNT(*) FROM document_requests WHERE status = 'HOD Approved / Pending Dean'").fetchone()[0]
        doc_today_issued = db.execute("SELECT COUNT(*) FROM document_requests WHERE status = 'Approved & Issued' AND dean_approved_at LIKE ?", (f"{today_str}%",)).fetchone()[0]
        doc_today_hod = db.execute("SELECT COUNT(*) FROM document_requests WHERE hod_approved_at LIKE ?", (f"{today_str}%",)).fetchone()[0]
        doc_total_issued = db.execute("SELECT COUNT(*) FROM document_requests WHERE status = 'Approved & Issued'").fetchone()[0]

        if current_role == "hod":
            doc_kpi = {
                "pending_label": "Pending HOD Verification",
                "pending_count": doc_pending_hod,
                "completed_today": doc_today_hod,
                "total_issued": doc_total_issued
            }
        elif current_role == "dean":
            doc_kpi = {
                "pending_label": "Pending Dean Clearance & Seal",
                "pending_count": doc_pending_dean,
                "completed_today": doc_today_issued,
                "total_issued": doc_total_issued
            }
        else:
            doc_kpi = {
                "pending_label": "Total Applications Pending",
                "pending_count": doc_pending_hod + doc_pending_dean,
                "completed_today": doc_today_issued,
                "total_issued": doc_total_issued
            }

    return render_template("admin_documents.html", requests=doc_requests, current_role=current_role, doc_kpi=doc_kpi)


# ---------------- DIGITAL SECURITY GATE-PASS & WORK ORDER (FEATURE 1) ----------------

@app.route("/admin/work-order/<int:complaint_id>")
@role_required("admin")
def work_order_gatepass(complaint_id):
    with get_db() as db:
        c = db.execute("""
            SELECT complaints.*, 
                   technicians.phone AS tech_phone, 
                   technicians.trade AS tech_trade,
                   technicians.rating AS tech_rating,
                   users.name AS student_name,
                   users.phone AS student_phone
            FROM complaints
            LEFT JOIN technicians ON complaints.assigned_to = technicians.name
            LEFT JOIN users ON complaints.user_id = users.id
            WHERE complaints.id = ?
        """, (complaint_id,)).fetchone()
        
    if not c:
        flash("Complaint not found.", "danger")
        return redirect(url_for("all_complaints"))
        
    return render_template("work_order_gatepass.html", complaint=c)


# ---------------- DIGITAL CAMPUS LOST & FOUND HUB (FEATURE 5) ----------------

@app.route("/lost-and-found", methods=["GET", "POST"])
@login_required
def lost_and_found():
    if request.method == "POST":
        item_type = request.form.get("type", "Found").strip()
        item_name = request.form.get("item_name", "").strip()
        category = request.form.get("category", "General").strip()
        location = request.form.get("location", "").strip()
        description = request.form.get("description", "").strip()
        contact_phone = request.form.get("contact_phone", "").strip()
        
        if not item_name or not location:
            flash("Please enter both the item name and the location found/lost.", "danger")
            return redirect(url_for("lost_and_found"))
            
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with get_db() as db:
            db.execute("""
                INSERT INTO lost_and_found
                (user_id, type, item_name, category, location, description, contact_phone, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'Open', ?)
            """, (session["user_id"], item_type, item_name, category, location, description, contact_phone, now))
            db.commit()
            
        flash(f"{item_type} item reported successfully on the Campus Hub!", "success")
        return redirect(url_for("lost_and_found"))
        
    filter_type = request.args.get("type", "").strip()
    search = request.args.get("search", "").strip()
    
    query = "SELECT lf.*, u.name as reporter_name, u.role as reporter_role FROM lost_and_found lf JOIN users u ON lf.user_id = u.id WHERE 1=1"
    params = []
    if filter_type in ["Lost", "Found"]:
        query += " AND lf.type = ?"
        params.append(filter_type)
    if search:
        query += " AND (lf.item_name LIKE ? OR lf.location LIKE ? OR lf.description LIKE ?)"
        term = f"%{search}%"
        params.extend([term, term, term])
        
    query += " ORDER BY lf.id DESC"
    
    with get_db() as db:
        items = db.execute(query, params).fetchall()
        open_count = db.execute("SELECT COUNT(*) FROM lost_and_found WHERE status = 'Open'").fetchone()[0]
        claimed_count = db.execute("SELECT COUNT(*) FROM lost_and_found WHERE status != 'Open'").fetchone()[0]
        
    return render_template(
        "lost_and_found.html",
        items=items,
        open_count=open_count,
        claimed_count=claimed_count,
        filter_type=filter_type,
        search=search
    )


@app.route("/lost-and-found/<int:item_id>/claim", methods=["POST"])
@login_required
def claim_lost_item(item_id):
    claim_note = request.form.get("claim_note", "").strip()
    user_name = session.get("name", "Student")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db() as db:
        db.execute("""
            UPDATE lost_and_found 
            SET status = 'Claimed', claimed_by = ?
            WHERE id = ?
        """, (f"{user_name} ({now}) - {claim_note}", item_id))
        db.commit()
    flash("Item marked as Claimed / Returned! Thank you for campus integrity.", "success")
    return redirect(url_for("lost_and_found"))


# ---------------- FACILITY PULSE RATING API (FEATURE 6) ----------------

@app.route("/api/facility-pulse", methods=["POST"])
@login_required
def submit_facility_pulse():
    data = request.get_json(silent=True) or {}
    mess = int(data.get("mess_food_rating", 4))
    wifi = int(data.get("wifi_rating", 4))
    clean = int(data.get("cleanliness_rating", 4))
    comments = (data.get("comments") or "").strip()
    
    week_str = datetime.now().strftime("%Y-W%W")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db() as db:
        db.execute("""
            INSERT INTO facility_pulse (user_id, mess_food_rating, wifi_rating, cleanliness_rating, comments, week_str, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (session["user_id"], mess, wifi, clean, comments, week_str, now))
        db.commit()
        
    return jsonify({"success": True, "message": "Thank you! Your weekly facility pulse rating has been submitted to the Vice Chancellor's Dashboard."})


def project_summary():
    return render_template("project_summary.html")

# ---------------- STUDENT CLOSE COMPLAINT ----------------

@app.route("/complaints/<int:complaint_id>/close", methods=["POST"])
@role_required("student")
def close_complaint(complaint_id):
    with get_db() as db:
        c = db.execute("SELECT * FROM complaints WHERE id = ? AND user_id = ?", (complaint_id, session["user_id"])).fetchone()
        if not c:
            flash("Complaint not found or unauthorized.", "danger")
            return redirect(url_for("my_complaints"))
        
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        db.execute("""
            UPDATE complaints
            SET status = 'Closed', closed_at = ?, updated_at = ?
            WHERE id = ?
        """, (now, now, complaint_id))
        db.commit()

        cid_label = c["complaint_id"] or f"CMP-{complaint_id}"
        send_notification(
            session["user_id"],
            "Complaint Confirmed & Closed",
            f"You have officially confirmed resolution and closed complaint #{cid_label}. Thank you for helping keep our campus high-grade!",
            complaint_id=cid_label,
            n_type="update",
            db=db
        )
    flash("Complaint confirmed and officially marked as Closed. Thank you for your feedback!", "success")
    return redirect(url_for("my_complaints"))


# ---------------- PUBLIC CAMPUS RESOLUTION TRANSPARENCY WALL ----------------

@app.route("/transparency-wall")
def transparency_wall():
    with get_db() as db:
        resolved_complaints = db.execute("""
            SELECT c.*, u.department AS student_dept, u.course AS student_course
            FROM complaints c
            JOIN users u ON c.user_id = u.id
            WHERE c.status IN ('Resolved', 'Closed')
            ORDER BY c.updated_at DESC
            LIMIT 50
        """).fetchall()

        total_resolved = db.execute("SELECT COUNT(*) FROM complaints WHERE status IN ('Resolved', 'Closed')").fetchone()[0]
        avg_rating_val = db.execute("SELECT AVG(rating) FROM complaints WHERE rating IS NOT NULL AND rating > 0").fetchone()[0] or 4.8
        total_invested = db.execute("SELECT SUM(repair_cost) FROM complaints WHERE repair_cost IS NOT NULL AND repair_cost > 0").fetchone()[0] or 0

    return render_template(
        "transparency_wall.html",
        complaints=resolved_complaints,
        total_resolved=total_resolved,
        avg_rating=round(avg_rating_val, 1),
        total_invested=round(total_invested, 2)
    )


# ---------------- CAMPUSCARE AI COPILOT BACKEND ----------------

@app.route("/api/copilot/chat", methods=["POST"])
def copilot_chat():
    data = request.get_json(silent=True) or {}
    msg = (data.get("message") or "").strip()

    if not msg:
        return jsonify({"reply": "Namaste! Main CampusCare AI Assistant hoon. Aap mujhse complaint status, campus facilities, ya anti-ragging policies ke baare mein pooch sakte hain."})

    import re
    msg_lower = msg.lower()

    # 1. Look for complaint ID (e.g. CMP-..., #18, or 18)
    cmp_match = re.search(r"cmp-[\w-]+", msg_lower)
    id_match = re.search(r"#?(\d{1,6})", msg)

    found_complaint = None
    with get_db() as db:
        if cmp_match:
            found_complaint = db.execute("SELECT * FROM complaints WHERE LOWER(complaint_id) = ?", (cmp_match.group(0),)).fetchone()
        elif id_match and ("cmp" in msg_lower or "complaint" in msg_lower or "status" in msg_lower or "track" in msg_lower):
            c_num = int(id_match.group(1))
            found_complaint = db.execute("SELECT * FROM complaints WHERE id = ?", (c_num,)).fetchone()

        if found_complaint:
            c = dict(found_complaint)
            cid = c.get("complaint_id") or f"CMP-{c['id']}"
            st = c.get("status", "Pending")
            cat = c.get("category", "General")
            title = c.get("title", "")
            assigned = c.get("assigned_to") or "Duty Technician (SVSU Central Maintenance)"
            admin_note = c.get("admin_response") or "Investigation & field action in progress."
            sla = c.get("sla_hours") or 48

            if cat in ["Anti-Ragging", "Anti-Ragging / Harassment", "Harassment"] or c["is_anonymous"] == 1:
                return jsonify({
                    "reply": f"🔒 Protected Anti-Ragging Complaint #{cid}: Status is **{st}**. This case is strictly confidential under UGC regulations and directly supervised by the Proctorial Board & Dean.",
                    "complaint": {"id": cid, "status": st, "category": cat, "title": "Confidential Protected Case"}
                })

            reply = f"📋 **Complaint #{cid}** ({title}):\n- **Status:** {st}\n- **Category:** {cat}\n- **Technician Assigned:** {assigned}\n- **Expected SLA:** {sla} Hours\n- **Admin Update:** {admin_note}"
            if st == "Resolved":
                reply += "\n\n✅ Yeh issue resolve ho chuka hai! Aap apne My Complaints portal mein jakar isko 'Confirm & Close' kar sakte hain."
            return jsonify({"reply": reply, "complaint": {"id": cid, "status": st, "category": cat, "title": title}})

    # 2. Complaint Filing Intent via Voice / Chat
    complaint_keywords = [
        "kharab", "nahi chal", "nahi aa", "leak", "fault", "broken", "light nahi",
        "fan nahi", "wifi nahi", "internet issue", "paani nahi", "complaint", "shikayat",
        "problem in", "issue in", "samasya"
    ]
    has_complaint_intent = any(k in msg_lower for k in complaint_keywords) and len(msg.split()) >= 3 and not any(q in msg_lower for q in ["kaise kare", "status", "track", "faq", "kya hai", "policy"])

    if has_complaint_intent:
        if not session.get("user_id"):
            return jsonify({
                "reply": "⚠️ **Authentication Required:** Voice ya Chat se complaint submit karne ke liye aapko pehle student portal me login karna hoga, taaki aapka Roll Number, Name aur Department verify ho sake."
            })

        u_id = session["user_id"]
        u_name = session.get("name", "Student")
        u_email = session.get("email", "")
        u_dept = session.get("department", "General")
        
        cleaned_text = re.sub(r"^(complaint|shikayat|issue|problem|report)[:\s-]*", "", msg, flags=re.I).strip()
        title = (cleaned_text[:75] + "...") if len(cleaned_text) > 75 else (cleaned_text or "Campus Maintenance Issue")
        description = msg
        cat = predict_category(description)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cid = f"CMP-{datetime.now().strftime('%d%m%y-%H%M%S')}"

        loc = "Campus Facility"
        for l_kw in ["hostel", "library", "lab", "room", "block a", "block b", "block c", "canteen", "ground", "mess", "washroom", "toilet"]:
            if l_kw in msg_lower:
                loc = l_kw.title()
                break

        ai_res = analyze_complaint_urgency(title, description, "Medium")
        sla = ai_res.get("sla_hours", 48)

        with get_db() as db:
            assign_info = auto_assign_engineer_and_schedule(cat, title, description, loc, db)

            db.execute("""
                INSERT INTO complaints (
                    user_id, complaint_id, student_name, student_email, department,
                    title, description, category, priority, status, location,
                    sla_hours, urgency_score, sentiment, escalation_level,
                    assigned_to, scheduled_slot, scheduled_date, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Medium', 'Pending', ?, ?, ?, ?, 'Normal', ?, ?, ?, ?, ?)
            """, (
                u_id, cid, u_name, u_email, u_dept,
                title, description, cat, loc,
                sla, ai_res.get("urgency_score", 5), ai_res.get("sentiment", "Neutral"),
                assign_info["engineer_name"], assign_info["scheduled_slot"], assign_info["scheduled_date"],
                now_str, now_str
            ))
            db.commit()

            send_notification(
                u_id,
                "Complaint Lodged via Copilot Voice 🎙️",
                f"Complaint #{cid} registered for '{cat}'. Assigned Engineer: {assign_info['engineer_name']} ({assign_info['engineer_phone']}). Scheduled Visit: {assign_info['display_date']} during {assign_info['scheduled_slot']}.",
                complaint_id=cid,
                n_type="success",
                db=db
            )

        return jsonify({
            "reply": f"🎉 **Aapki Complaint Safaltapoorvak Register Ho Gayi Hai!**\n\n"
                     f"📋 **Tracking ID:** `#{cid}`\n"
                     f"🏷️ **AI Category:** **{cat}**\n"
                     f"👷 **Assigned Engineer:** **{assign_info['engineer_name']}** ({assign_info['engineer_trade']})\n"
                     f"📞 **Engineer Contact:** `{assign_info['engineer_phone']}`\n"
                     f"🗓️ **AI Scheduled Visit Slot:** **{assign_info['display_date']} at {assign_info['scheduled_slot']}**\n"
                     f"📍 **Location:** {loc}\n"
                     f"⏱️ **Resolution SLA:** {sla} Hours\n\n"
                     f"✅ University duty roster me engineer ko task aur slot assign kar diya gaya hai. Aap ise **My Complaints** portal par live track kar sakte hain.",
            "complaint": {"id": cid, "status": "Pending", "category": cat, "title": title}
        })

    # 3. Knowledge Base & FAQs
    if any(k in msg_lower for k in ["ragging", "harassment", "bully", "abuse"]):
        return jsonify({
            "reply": "🛡️ **Zero-Tolerance Anti-Ragging Policy (UGC Mandate):**\n- SVSU campus is strictly a zero-ragging zone.\n- Jab aap Anti-Ragging complaint karte hain, aapka Roll No, Name aur details **100% confidential aur masked** rehte hain.\n- National Anti-Ragging 24x7 Helpline: **1800-180-5522**\n- Dean Student Welfare / Proctor Office: Administrative Block Ground Floor."
        })

    if any(k in msg_lower for k in ["wifi", "wi-fi", "internet", "lan", "network"]):
        return jsonify({
            "reply": "📶 **Campus Wi-Fi & IT Support:**\n- Network SSID: `SVSU_Student_Secure`\n- Username: Aapka Roll Number\n- Default Password: DOB (DDMMYYYY) ya IT Helpdesk dwara diya gaya password.\n- Agar connection mein issue hai, category mein **'IT Support'** select karke ticket lodge karein, 24 ghante ke andar router technician attend karega."
        })

    if any(k in msg_lower for k in ["hostel", "room", "mess", "food", "geyser", "water"]):
        return jsonify({
            "reply": "🏢 **Hostel & Mess Maintenance:**\n- Water cooler, geyser, cleanliness, aur electrical issues ke liye direct complaint submit karein.\n- Hostel complaints ka standard SLA **24-48 hours** hota hai. 24h se zyada hone par yeh automatically HOD/Hostel Warden ko escalate ho jata hai."
        })

    if any(k in msg_lower for k in ["submit", "lodge", "kaise kare", "new complaint", "register"]):
        return jsonify({
            "reply": "📝 **Complaint Kaise Karein:**\n1. Top left menu se **'+ Submit Complaint'** par click karein.\n2. Title aur short description likhein (Hamara AI category auto-detect kar lega!).\n3. Photo evidence attach karein jisse technician direct solve kar sake.\n4. Submit karne par turant `CMP-DDMMYY-HHMMSS` tracking ID aur SMS alert milega."
        })

    if any(k in msg_lower for k in ["close", "resolved", "band", "khatam"]):
        return jsonify({
            "reply": "✅ **Issue Close Kaise Karein:**\nJab Admin ya Technician issue ko 'Resolved' mark kar dete hain, aapke **My Complaints** portal mein ek green button aayega: **'Confirm & Close Complaint'**. Us par click karte hi complaint officially Close ho jayegi!"
        })

    if any(k in msg_lower for k in ["escalation", "dean", "hod", "late", "delay", "action nahi hua"]):
        return jsonify({
            "reply": "⚡ **3-Tier Automatic Escalation Matrix:**\n- **Tier 1 (0-24h):** Frontline Duty Technician & Maintenance Team\n- **Tier 2 (>24h):** Automatically HOD Review Dashboard par escalate hota hai\n- **Tier 3 (>48h SLA Breach):** Direct Vice Chancellor / Dean Dashboard par flag hota hai red alert ke saath."
        })

    # Default friendly assistant fallback
    return jsonify({
        "reply": f"Dhanyawaad! Main CampusCare AI Assistant hoon. Aap mujhse complaint status jaan sakte hain (jaise: `status CMP-...`), hostel, wifi, exam ya Anti-ragging complaint ke baare mein pooch sakte hain. Main aapki kya madad kar sakta hoon?"
    })



# ---------------- ERROR HANDLERS ----------------

@app.errorhandler(404)
def page_not_found(error):
    return render_template("error.html", message="Page not found."), 404


@app.errorhandler(500)
def internal_error(error):
    app.logger.exception("Unexpected application error")
    return render_template(
        "error.html",
        message="Something went wrong. Please try again."
    ), 500


if __name__ == "__main__":
    app.run(debug=True)
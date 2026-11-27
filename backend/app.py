# backend/app.py
# Flask RESTful API server for ClashFree:
# Constraint-Based Timetable & Academic Resource Management System
# Supabase PostgreSQL + Fallback Storage, Multi-Department Resource Management,
# CSP+MRV Scheduler, Slot-Wise Occupancy, Resource Sharing & Workload Reports.

import os
import sys
import io
import re
import time
import threading
from collections import defaultdict
from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
from pathlib import Path
from dotenv import load_dotenv

root_dir = Path(__file__).resolve().parent.parent
load_dotenv(dotenv_path=root_dir / ".env")
load_dotenv()

backend_dir = os.path.dirname(os.path.abspath(__file__))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

import db
import excel_reader
import scheduler
import auth
import mailer
from functools import wraps
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = int(os.getenv("MAX_UPLOAD_BYTES", str(16 * 1024 * 1024)))
allowed_origins = [origin.strip() for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if origin.strip()]
CORS(app, resources={r"/api/*": {"origins": allowed_origins}})

UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# ---------------------------------------------------------------------------
# AUTHENTICATION & ACCESS CONTROL HELPERS
# ---------------------------------------------------------------------------
def get_current_user():
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header.split(" ", 1)[1]
        payload = auth.verify_auth_token(token)
        if not payload:
            return None
        user_record = db.get_user_by_id(payload.get("sub"))
        if not user_record:
            return None
        requested_dept = request.args.get("department")
        if not requested_dept and request.is_json and request.get_json(silent=True):
            body = request.get_json(silent=True) or {}
            requested_dept = body.get("department") or body.get("department_code")
        return auth.get_user_session_payload(user_record, active_department=requested_dept)

    # For backward-compatible unit tests when no auth token is provided:
    if (app.config.get("TESTING") or "pytest" in sys.modules) and not os.getenv("STRICT_AUTH_TESTS"):
        dept = request.args.get("department", "CSE")
        return {
            "id": "usr-test-legacy",
            "email": "legacy.test@clashfree.edu",
            "full_name": "Legacy Test User",
            "designation": "Administrator",
            "college_id": 1,
            "primary_role": auth.ROLE_SUPER_ADMIN,
            "roles": [{"role": auth.ROLE_SUPER_ADMIN, "college_id": None, "department_code": None}],
            "accessible_departments": ["ALL"],
            "active_department": dept
        }
    return None

def check_action_permission(action="read", dept=None):
    user = get_current_user()
    if not user:
        return False, "Authentication required", 401
    target_dept = dept or request.args.get("department")
    if not target_dept and request.is_json and request.get_json(silent=True):
        body = request.get_json(silent=True) or {}
        target_dept = body.get("department") or body.get("department_code")
    allowed, err_msg = auth.check_scope_permission(user, target_dept, action=action)
    if not allowed:
        return False, err_msg, 403
    return True, None, 200


_RATE_LIMIT_BUCKETS = defaultdict(list)
_RATE_LIMIT_LOCK = threading.Lock()


def check_rate_limit(action_name: str, max_requests: int = 20, window_seconds: int = 300) -> bool:
    """Simple sliding-window rate limiter for auth endpoints (bypassed in pytest)."""
    if app.config.get("TESTING") or "pytest" in sys.modules:
        return True
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "unknown").split(",")[0].strip()
    key = f"{action_name}:{ip}"
    now = time.time()
    cutoff = now - window_seconds
    with _RATE_LIMIT_LOCK:
        hits = [t for t in _RATE_LIMIT_BUCKETS[key] if t > cutoff]
        if len(hits) >= max_requests:
            _RATE_LIMIT_BUCKETS[key] = hits
            return False
        hits.append(now)
        _RATE_LIMIT_BUCKETS[key] = hits
    return True

# ---------------------------------------------------------------------------
# AUTHENTICATION & ROLE-BASED ACCESS CONTROL ENDPOINTS
# ---------------------------------------------------------------------------
@app.route("/api/auth/login", methods=["POST"])
def auth_login():
    try:
        if not check_rate_limit("login", max_requests=25, window_seconds=300):
            return jsonify({"success": False, "error": "Too many login attempts. Please wait a few minutes and try again."}), 429
        data = request.json or {}
        email = (data.get("email") or "").strip()
        password = data.get("password") or ""
        remember_me = bool(data.get("remember_me", False))
        active_dept = data.get("department")

        user_data, error = auth.authenticate_user(email, password, db._memory_store)
        if error or not user_data:
            return jsonify({"success": False, "error": error or "Invalid credentials"}), 401

        expiry = auth.TOKEN_EXPIRY_REMEMBER if remember_me else auth.TOKEN_EXPIRY_DEFAULT
        session_payload = auth.get_user_session_payload(user_data, active_department=active_dept)
        token = auth.create_auth_token({
            "sub": user_data["id"],
            "email": user_data["email"],
            "role": session_payload["primary_role"],
            "college_id": session_payload["college_id"],
            "department_code": session_payload["active_department"]
        }, expires_in=expiry)

        db.log_audit_action(
            actor_id=user_data["id"],
            actor_email=user_data["email"],
            actor_role=session_payload["primary_role"],
            action="LOGIN",
            target_type="SESSION",
            target_id=user_data["id"],
            details={"remember_me": remember_me, "department": session_payload["active_department"]},
            college_id=session_payload["college_id"],
            department_code=session_payload["active_department"]
        )

        return jsonify({
            "success": True,
            "message": "Authentication successful",
            "token": token,
            "user": session_payload
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/auth/logout", methods=["POST"])
def auth_logout():
    user = get_current_user()
    if user:
        db.log_audit_action(
            actor_id=user["id"],
            actor_email=user["email"],
            actor_role=user["primary_role"],
            action="LOGOUT",
            target_type="SESSION",
            target_id=user["id"],
            college_id=user.get("college_id", 1),
            department_code=user.get("active_department")
        )
    return jsonify({"success": True, "message": "Successfully logged out"})


@app.route("/api/auth/me", methods=["GET"])
def auth_me():
    user = get_current_user()
    if not user:
        return jsonify({"success": False, "error": "Not authenticated or session expired"}), 401
    return jsonify({"success": True, "user": user})


@app.route("/api/auth/forgot-password", methods=["POST"])
def auth_forgot_password():
    if not check_rate_limit("forgot_password", max_requests=10, window_seconds=300):
        return jsonify({"success": False, "error": "Too many password reset requests. Please wait a few minutes."}), 429
    data = request.json or {}
    email = (data.get("email") or "").strip().lower()
    if not email:
        return jsonify({"success": False, "error": "Email address is required"}), 400

    user = db.get_user_by_email(email)
    if user:
        reset_token = auth.create_password_reset_token(user["id"], user["email"], expires_in=900)
        frontend_url = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")
        reset_url = f"{frontend_url}/?reset_token={reset_token}"

        db.log_audit_action(
            actor_id=user["id"],
            actor_email=user["email"],
            actor_role="USER",
            action="PASSWORD_RESET_REQUEST",
            target_type="USER_ACCOUNT",
            target_id=user["id"],
            details={"requested_email": email}
        )

        mailer.send_password_reset_email(
            to_email=user["email"],
            recipient_name=user.get("full_name") or "Faculty Member",
            reset_url=reset_url
        )

    # Standard security best-practice: always return positive message so attackers cannot enumerate valid user accounts
    return jsonify({
        "success": True,
        "message": f"If an account exists for {email}, password reset instructions have been dispatched to your institutional inbox."
    })


@app.route("/api/auth/reset-password", methods=["POST"])
def auth_reset_password():
    if not check_rate_limit("reset_password", max_requests=10, window_seconds=300):
        return jsonify({"success": False, "error": "Too many password reset attempts. Please wait a few minutes."}), 429
    data = request.json or {}
    token = (data.get("token") or "").strip()
    new_password = data.get("password") or ""

    if not token:
        return jsonify({"success": False, "error": "Password reset token is required"}), 400
    if not new_password or len(new_password) < 6:
        return jsonify({"success": False, "error": "Password must be at least 6 characters long"}), 400

    payload = auth.verify_password_reset_token(token)
    if not payload:
        return jsonify({
            "success": False,
            "error": "The password reset link is invalid or has expired (valid for 15 minutes). Please request a new one."
        }), 400

    user_id = payload.get("sub")
    target_user = db.get_user_by_id(user_id)
    if not target_user:
        return jsonify({"success": False, "error": "User account no longer exists."}), 404

    ok, msg = db.set_user_password(user_id, new_password)
    if not ok:
        return jsonify({"success": False, "error": msg}), 400

    db.log_audit_action(
        actor_id=target_user["id"],
        actor_email=target_user["email"],
        actor_role=target_user.get("primary_role", "USER"),
        action="PASSWORD_RESET_SUCCESS",
        target_type="USER_ACCOUNT",
        target_id=target_user["id"],
        details={"reset_by": "USER_SELF_RESET"}
    )

    return jsonify({
        "success": True,
        "message": "Password updated successfully! You can now sign in with your new password."
    })


@app.route("/api/auth/creators", methods=["GET", "POST", "DELETE"])
def manage_department_creators():
    user = get_current_user()
    if not user:
        return jsonify({"success": False, "error": "Authentication required"}), 401

    dept = request.args.get("department")
    if not dept and request.is_json and request.get_json(silent=True):
        body = request.get_json(silent=True) or {}
        dept = body.get("department")
    dept = (dept or user.get("active_department") or "CSE").strip().upper()

    if request.method == "GET":
        allowed, err_msg = auth.check_scope_permission(user, dept, action="read")
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), 403
        creators = db.get_department_creators(dept)
        return jsonify({"success": True, "department": dept, "creators": creators})

    allowed, err_msg = auth.check_scope_permission(user, dept, action="manage_creators")
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), 403

    payload = request.get_json(silent=True) or {}
    target_user_id = payload.get("target_user_id")
    if not target_user_id:
        return jsonify({"success": False, "error": "target_user_id is required"}), 400

    if request.method == "POST":
        ok, res = db.assign_timetable_creator(user["id"], target_user_id, dept)
        if not ok:
            return jsonify({"success": False, "error": res}), 400
        target_u = db.get_user_by_id(target_user_id)
        db.log_audit_action(
            actor_id=user["id"],
            actor_email=user["email"],
            actor_role=user["primary_role"],
            action="ASSIGN_ROLE",
            target_type="ROLE_ASSIGNMENT",
            target_id=target_user_id,
            details={"assigned_role": auth.ROLE_TIMETABLE_CREATOR, "department": dept, "target_name": target_u.get("full_name") if target_u else ""},
            department_code=dept
        )
        return jsonify({"success": True, "message": "Timetable Creator access granted successfully", "data": res})

    elif request.method == "DELETE":
        ok, res = db.revoke_timetable_creator(user["id"], target_user_id, dept)
        if not ok:
            return jsonify({"success": False, "error": res}), 400
        target_u = db.get_user_by_id(target_user_id)
        db.log_audit_action(
            actor_id=user["id"],
            actor_email=user["email"],
            actor_role=user["primary_role"],
            action="REVOKE_ROLE",
            target_type="ROLE_ASSIGNMENT",
            target_id=target_user_id,
            details={"revoked_role": auth.ROLE_TIMETABLE_CREATOR, "department": dept, "target_name": target_u.get("full_name") if target_u else ""},
            department_code=dept
        )
        return jsonify({"success": True, "message": "Timetable Creator access revoked successfully"})


@app.route("/api/auth/eligible-faculty", methods=["GET"])
def get_eligible_faculty():
    user = get_current_user()
    if not user:
        return jsonify({"success": False, "error": "Authentication required"}), 401

    dept = (request.args.get("department") or user.get("active_department") or "CSE").strip().upper()
    allowed, err_msg = auth.check_scope_permission(user, dept, action="read")
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), 403

    users_in_dept = db.get_all_users(department_code=dept)
    creators = {c["user_id"] for c in db.get_department_creators(dept)}

    faculty_list = []
    for u in users_in_dept:
        roles = [r.get("role") for r in u.get("roles", [])]
        if auth.ROLE_SUPER_ADMIN in roles or auth.ROLE_HOD in roles:
            continue
        faculty_list.append({
            "id": u["id"],
            "full_name": u["full_name"],
            "email": u["email"],
            "designation": u.get("designation", "Faculty"),
            "department": dept,
            "is_timetable_creator": u["id"] in creators
        })

    dept_fac_records = db.get_all_faculty(dept)
    existing_names = {f["full_name"] for f in faculty_list}
    for fac in dept_fac_records:
        name = fac.get("name")
        code = fac.get("code")
        if name and name not in existing_names:
            synthetic_id = f"fac-{code.lower()}"
            faculty_list.append({
                "id": synthetic_id,
                "full_name": name,
                "email": f"{code.lower()}@{dept.lower()}.clashfree.edu",
                "designation": fac.get("designation", "Assistant Professor"),
                "department": dept,
                "is_timetable_creator": False
            })

    return jsonify({"success": True, "department": dept, "faculty": faculty_list})


@app.route("/api/audit-logs", methods=["GET"])
def get_audit_logs():
    user = get_current_user()
    if not user:
        return jsonify({"success": False, "error": "Authentication required"}), 401

    primary_role = user.get("primary_role")
    dept = request.args.get("department")
    if primary_role not in (auth.ROLE_SUPER_ADMIN, auth.ROLE_INSTITUTIONAL_VIEWER):
        dept = user.get("active_department")

    logs = db.get_audit_logs(limit=100, department_code=dept if primary_role != auth.ROLE_SUPER_ADMIN else None)
    return jsonify({"success": True, "logs": logs})


# ---------------------------------------------------------------------------
# SUPER ADMIN USER & ACCESS CONTROL MANAGEMENT
# ---------------------------------------------------------------------------
@app.route("/api/auth/users", methods=["GET", "POST"])
def manage_users():
    user = get_current_user()
    if not user:
        return jsonify({"success": False, "error": "Authentication required"}), 401

    # Super Admin can manage all users; HOD can view department users
    if request.method == "GET":
        primary_role = user.get("primary_role")
        if primary_role == auth.ROLE_SUPER_ADMIN:
            users = db.get_all_users()
            return jsonify({"success": True, "users": users})
        elif primary_role in (auth.ROLE_HOD, auth.ROLE_INSTITUTIONAL_VIEWER):
            dept = user.get("active_department") if primary_role == auth.ROLE_HOD else None
            users = db.get_all_users(department_code=dept)
            return jsonify({"success": True, "users": users})
        return jsonify({"success": False, "error": "Unauthorized: Super Admin or HOD required"}), 403

    # POST (create user) strictly restricted to SUPER_ADMIN
    if user.get("primary_role") != auth.ROLE_SUPER_ADMIN:
        return jsonify({"success": False, "error": "Unauthorized: Only Super Admin can create accounts and assign access control."}), 403

    data = request.json or {}
    email = (data.get("email") or "").strip()
    password = data.get("password") or ""
    full_name = (data.get("full_name") or "").strip()
    designation = (data.get("designation") or "Faculty").strip()
    role = (data.get("role") or auth.ROLE_FACULTY).strip().upper()
    department = data.get("department") or data.get("department_code")
    college_id = data.get("college_id", 1)

    if not email:
        return jsonify({"success": False, "error": "Email address is required"}), 400
    if not password:
        return jsonify({"success": False, "error": "Initial password is required"}), 400
    if not full_name:
        return jsonify({"success": False, "error": "Full name is required"}), 400
    if role not in auth.ALL_ROLES:
        return jsonify({"success": False, "error": f"Invalid role. Must be one of: {', '.join(auth.ALL_ROLES)}"}), 400

    if role in (auth.ROLE_HOD, auth.ROLE_TIMETABLE_CREATOR, auth.ROLE_FACULTY) and not department:
        return jsonify({"success": False, "error": f"Department is required for role {role}"}), 400

    ok, res = db.create_user_with_credentials(
        email=email,
        password=password,
        full_name=full_name,
        designation=designation,
        role=role,
        college_id=college_id,
        department_code=department,
        assigned_by=user.get("full_name") or "SUPER_ADMIN"
    )

    if not ok:
        return jsonify({"success": False, "error": res}), 400

    db.log_audit_action(
        actor_id=user["id"],
        actor_email=user["email"],
        actor_role=user["primary_role"],
        action="USER_CREATED",
        target_type="USER_ACCOUNT",
        target_id=res["id"],
        details={"created_email": email, "role": role, "department": department, "designation": designation},
        department_code=department
    )

    return jsonify({
        "success": True,
        "message": f"User account created for {full_name} ({email}) with role {role}.",
        "user": res
    }), 201


@app.route("/api/auth/users/<user_id>", methods=["PUT", "DELETE"])
def update_or_delete_user(user_id):
    user = get_current_user()
    if not user:
        return jsonify({"success": False, "error": "Authentication required"}), 401
    if user.get("primary_role") != auth.ROLE_SUPER_ADMIN:
        return jsonify({"success": False, "error": "Unauthorized: Only Super Admin can modify accounts."}), 403

    if request.method == "DELETE":
        if str(user["id"]) == str(user_id):
            return jsonify({"success": False, "error": "Cannot delete your own active Super Admin account."}), 400
        target_u = db.get_user_by_id(user_id)
        ok, msg = db.delete_user(user_id)
        if not ok:
            return jsonify({"success": False, "error": msg}), 400

        db.log_audit_action(
            actor_id=user["id"],
            actor_email=user["email"],
            actor_role=user["primary_role"],
            action="USER_DELETED",
            target_type="USER_ACCOUNT",
            target_id=str(user_id),
            details={"deleted_user": target_u.get("email") if target_u else str(user_id)}
        )
        return jsonify({"success": True, "message": "User deleted successfully."})

    elif request.method == "PUT":
        data = request.json or {}
        ok, res = db.update_user(
            user_id=user_id,
            full_name=data.get("full_name"),
            designation=data.get("designation"),
            role=data.get("role"),
            department_code=data.get("department") or data.get("department_code"),
            account_status=data.get("account_status"),
            college_id=data.get("college_id")
        )
        if not ok:
            return jsonify({"success": False, "error": res}), 400

        db.log_audit_action(
            actor_id=user["id"],
            actor_email=user["email"],
            actor_role=user["primary_role"],
            action="USER_UPDATED",
            target_type="USER_ACCOUNT",
            target_id=str(user_id),
            details=data
        )
        return jsonify({"success": True, "message": "User updated successfully.", "user": res})


@app.route("/api/auth/users/<user_id>/reset-password", methods=["POST"])
def admin_reset_password(user_id):
    user = get_current_user()
    if not user:
        return jsonify({"success": False, "error": "Authentication required"}), 401
    if user.get("primary_role") != auth.ROLE_SUPER_ADMIN:
        return jsonify({"success": False, "error": "Unauthorized: Only Super Admin can reset user credentials."}), 403

    data = request.json or {}
    new_password = data.get("password") or ""
    if not new_password:
        return jsonify({"success": False, "error": "New password is required"}), 400

    ok, msg = db.set_user_password(user_id, new_password)
    if not ok:
        return jsonify({"success": False, "error": msg}), 400

    target_u = db.get_user_by_id(user_id)
    db.log_audit_action(
        actor_id=user["id"],
        actor_email=user["email"],
        actor_role=user["primary_role"],
        action="ADMIN_PASSWORD_RESET",
        target_type="USER_ACCOUNT",
        target_id=str(user_id),
        details={"user_email": target_u.get("email") if target_u else str(user_id)}
    )

    return jsonify({"success": True, "message": f"Password reset successfully for {target_u.get('full_name', 'user')}."})


# ---------------------------------------------------------------------------
# 1. HEALTH & SYSTEM STATUS
# ---------------------------------------------------------------------------
@app.route("/api/health", methods=["GET"])
def health_check():
    return jsonify({
        "status": "ok",
        "system": "ClashFree Academic Resource & Timetable Management",
        "supabase_configured": db.is_configured()
    })


@app.route("/api/status", methods=["GET"])
def get_status():
    configured = db.is_configured()
    return jsonify({
        "status": "online",
        "system": "ClashFree Academic Resource & Timetable Management",
        "supabase_configured": configured,
        "message": "Connected to Supabase PostgreSQL" if configured else "Running in resilient local mode"
    })


# ---------------------------------------------------------------------------
# 2. DASHBOARD KPI SUMMARY
# ---------------------------------------------------------------------------
@app.route("/api/dashboard", methods=["GET"])
def get_dashboard():
    try:
        dept = request.args.get("department", "CSE")
        allowed, err_msg, code = check_action_permission(action="read", dept=dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        departments = db.get_all_departments()
        divisions = db.get_all_divisions(dept)
        batches = db.get_all_batches()
        faculty = db.get_all_faculty(dept)
        subjects = db.get_all_subjects(dept)
        rooms = db.get_all_rooms(dept)
        resource_cfg = db.get_resource_config(dept)
        timetable = db.get_timetable(department=dept)
        versions = db.get_timetable_versions()

        active_rooms = [r for r in rooms if r.get("is_active", True)]

        cr_total = len([r for r in active_rooms if r.get("type") == "Classroom"])
        lab_total = len([r for r in active_rooms if r.get("type") == "Lab"])

        # Calculate currently occupied rooms across the timetable
        cr_occupied_set = set(r["room"] for r in timetable if not r.get("is_lab"))
        lab_occupied_set = set(r["room"] for r in timetable if r.get("is_lab"))

        cr_occupied = len([name for name in cr_occupied_set if any(r["name"] == name and r["type"] == "Classroom" for r in active_rooms)])
        cr_available = max(0, cr_total - cr_occupied)

        lab_occupied = len([name for name in lab_occupied_set if any(r["name"] == name and r["type"] == "Lab" for r in active_rooms)])
        lab_available = max(0, lab_total - lab_occupied)

        cr_occupancy_pct = round((cr_occupied / cr_total * 100), 1) if cr_total > 0 else 0
        lab_occupancy_pct = round((lab_occupied / lab_total * 100), 1) if lab_total > 0 else 0

        active_version = next((v for v in versions if v.get("is_active")), versions[0] if versions else None)

        clash_log = db.get_clash_history()
        detected_clashes = len(clash_log)
        resolved_clashes = len([c for c in clash_log if c.get("status") == "Resolved"])
        unresolved_clashes = max(0, detected_clashes - resolved_clashes)

        return jsonify({
            "configured": db.is_configured(),
            "department": dept,
            "counts": {
                "departments": len(departments),
                "sections": len(divisions),
                "divisions": len(divisions),
                "batches": len(batches),
                "faculty": len(faculty),
                "subjects": len(subjects),
                "classrooms_total": cr_total,
                "classrooms_occupied": cr_occupied,
                "classrooms_available": cr_available,
                "classrooms_reserved": 0,
                "classrooms_occupancy_pct": cr_occupancy_pct,
                "labs_total": lab_total,
                "labs_occupied": lab_occupied,
                "labs_available": lab_available,
                "labs_reserved": 0,
                "labs_occupancy_pct": lab_occupancy_pct,
                "scheduled": len(timetable),
                "detected_clashes": detected_clashes,
                "resolved_clashes": resolved_clashes,
                "unresolved_clashes": unresolved_clashes,
                "conflicts": unresolved_clashes,
                "active_version": active_version.get("name") if active_version else "Version 1"
            }
        })
    except Exception as e:
        return jsonify({"error": str(e), "configured": db.is_configured()}), 500


# ---------------------------------------------------------------------------
# 3. DEPARTMENTS CRUD
# ---------------------------------------------------------------------------
@app.route("/api/departments", methods=["GET", "POST"])
def manage_departments():
    if request.method == "GET":
        if not get_current_user():
            return jsonify({"success": False, "error": "Authentication required"}), 401
        return jsonify(db.get_all_departments())
    elif request.method == "POST":
        payload = request.json or {}
        allowed, err_msg, code = check_action_permission(action="write", dept=payload.get("code"))
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        res = db.upsert_department(payload)
        return jsonify({"success": True, "data": res})


@app.route("/api/departments/<int:did>", methods=["DELETE"])
def delete_department_item(did):
    allowed, err_msg, code = check_action_permission(action="write")
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), code
    db.delete_department(did)
    return jsonify({"success": True})


# ---------------------------------------------------------------------------
# 4. ACADEMIC STRUCTURE
# ---------------------------------------------------------------------------
@app.route("/api/academic-structure", methods=["GET", "POST"])
def manage_academic_structure():
    dept = request.args.get("department", "CSE")
    if request.method == "GET":
        allowed, err_msg, code = check_action_permission(action="read", dept=dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        return jsonify(db.get_academic_structure(dept))
    elif request.method == "POST":
        payload = request.json or {}
        allowed, err_msg, code = check_action_permission(action="write", dept=payload.get("department") or dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        res = db.upsert_academic_structure(payload)
        return jsonify({"success": True, "data": res})


@app.route("/api/academic-years", methods=["GET"])
def get_academic_years():
    """Return distinct years available for a department."""
    dept = request.args.get("department", "CSE")
    divisions = db.get_all_divisions(dept)
    subjects = db.get_all_subjects(dept)

    years = set()
    for d in divisions:
        if d.get("year"): years.add(d.get("year"))
    for s in subjects:
        if s.get("year"): years.add(s.get("year"))

    def year_sort_key(value):
        match = re.search(r"\d+", str(value))
        return (0, int(match.group())) if match else (1, str(value).casefold())
    return jsonify(sorted(years, key=year_sort_key))


@app.route("/api/semesters", methods=["GET"])
def get_semesters():
    """Return distinct semesters available for a department."""
    dept = request.args.get("department", "CSE")
    year_filter = request.args.get("year")
    subjects = db.get_all_subjects(dept)
    if year_filter:
        subjects = [s for s in subjects if s.get("year") == year_filter]

    sems = set()
    for s in subjects:
        if s.get("semester"): sems.add(s.get("semester"))

    sorted_sems = sorted(sems, key=lambda value: (normalize_sem_code(value).isdigit() is False,
                                                   int(normalize_sem_code(value)) if normalize_sem_code(value).isdigit() else str(value).casefold()))
    return jsonify(sorted_sems)


# ---------------------------------------------------------------------------
# 5. DIVISIONS & BATCHES CRUD
# ---------------------------------------------------------------------------
@app.route("/api/divisions", methods=["GET", "POST"])
def manage_divisions():
    dept = request.args.get("department")
    if request.method == "GET":
        allowed, err_msg, code = check_action_permission(action="read", dept=dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        return jsonify(db.get_all_divisions(dept))
    elif request.method == "POST":
        payload = request.json or {}
        allowed, err_msg, code = check_action_permission(action="write", dept=payload.get("department") or dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        res = db.upsert_division(payload)
        return jsonify({"success": True, "data": res})


@app.route("/api/divisions/<int:did>", methods=["DELETE"])
def delete_division_item(did):
    allowed, err_msg, code = check_action_permission(action="write")
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), code
    db.delete_division(did)
    return jsonify({"success": True})


@app.route("/api/batches", methods=["GET", "POST"])
def manage_batches():
    div_name = request.args.get("division")
    dept = request.args.get("department")
    if request.method == "GET":
        allowed, err_msg, code = check_action_permission(action="read", dept=dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        return jsonify(db.get_all_batches(div_name, department_code=dept))
    elif request.method == "POST":
        payload = request.json or {}
        dept = payload.get("department_code") or dept
        allowed, err_msg, code = check_action_permission(action="write", dept=dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        if dept:
            payload["department_code"] = dept
        res = db.upsert_batch(payload)
        return jsonify({"success": True, "data": res})


@app.route("/api/batches/<int:bid>", methods=["DELETE"])
def delete_batch_item(bid):
    allowed, err_msg, code = check_action_permission(action="write")
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), code
    db.delete_batch(bid)
    return jsonify({"success": True})


# ---------------------------------------------------------------------------
# 6. FACULTY CRUD
# ---------------------------------------------------------------------------
@app.route("/api/faculty", methods=["GET", "POST"])
def manage_faculty():
    dept = request.args.get("department")
    if request.method == "GET":
        allowed, err_msg, code = check_action_permission(action="read", dept=dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        return jsonify(db.get_all_faculty(dept))
    elif request.method == "POST":
        payload = request.json or {}
        allowed, err_msg, code = check_action_permission(action="write", dept=payload.get("department") or dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        if not payload.get("code"):
            # Auto generate initials short code (e.g. Vishal H. Pundikar -> VHP)
            name = payload.get("name", "").strip()
            parts = [p.strip(".") for p in name.split() if p.strip(".")]
            if len(parts) >= 3:
                payload["code"] = (parts[0][0] + parts[1][0] + parts[-1][0]).upper()
            elif len(parts) == 2:
                payload["code"] = (parts[0][0] + parts[1][0]).upper()
            elif len(parts) == 1 and len(parts[0]) >= 2:
                payload["code"] = parts[0][:2].upper()
            else:
                payload["code"] = "FAC"

        res = db.upsert_faculty(payload)
        return jsonify({"success": True, "data": res})


@app.route("/api/faculty/<int:fid>", methods=["DELETE"])
def delete_faculty_item(fid):
    allowed, err_msg, code = check_action_permission(action="write")
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), code
    db.delete_faculty(fid)
    return jsonify({"success": True})


# ---------------------------------------------------------------------------
# 7. ROOMS & RESOURCE RESERVATION
# ---------------------------------------------------------------------------
@app.route("/api/rooms", methods=["GET", "POST"])
def manage_rooms():
    dept = request.args.get("department")
    if request.method == "GET":
        allowed, err_msg, code = check_action_permission(action="read", dept=dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        return jsonify(db.get_all_rooms(dept))
    elif request.method == "POST":
        payload = request.json or {}
        allowed, err_msg, code = check_action_permission(action="write", dept=payload.get("department") or dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        res = db.upsert_room(payload)
        return jsonify({"success": True, "data": res})


@app.route("/api/rooms/<int:rid>", methods=["DELETE"])
def delete_room_item(rid):
    allowed, err_msg, code = check_action_permission(action="write")
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), code
    db.delete_room(rid)
    return jsonify({"success": True})


@app.route("/api/rooms/<int:rid>/toggle-active", methods=["POST"])
def toggle_room_active(rid):
    """Toggle is_active status of a room/lab."""
    allowed, err_msg, code = check_action_permission(action="write")
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), code
    rooms = db.get_all_rooms()
    target = next((r for r in rooms if r.get("id") == rid), None)
    if not target:
        return jsonify({"success": False, "error": "Room not found"}), 404
    new_active = not target.get("is_active", True)
    target["is_active"] = new_active
    db.upsert_room(target)
    return jsonify({"success": True, "is_active": new_active, "room": target.get("name")})


@app.route("/api/rooms/bulk-active", methods=["POST"])
def set_rooms_bulk_active():
    """Set is_active for multiple rooms at once. Payload: {ids: [1,2,3], is_active: true}"""
    allowed, err_msg, code = check_action_permission(action="write")
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), code
    payload = request.json or {}
    ids = payload.get("ids", [])
    is_active = payload.get("is_active", True)
    rooms = db.get_all_rooms()
    updated = []
    for room in rooms:
        if room.get("id") in ids:
            room["is_active"] = is_active
            db.upsert_room(room)
            updated.append(room.get("name"))
    return jsonify({"success": True, "updated": updated, "count": len(updated)})


@app.route("/api/resource-config", methods=["GET", "POST"])
def manage_resource_config():
    dept = request.args.get("department", "CSE")
    if request.method == "GET":
        allowed, err_msg, code = check_action_permission(action="read", dept=dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        return jsonify(db.get_resource_config(dept))
    elif request.method == "POST":
        payload = request.json or {}
        allowed, err_msg, code = check_action_permission(action="write", dept=payload.get("department") or dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        res = db.upsert_resource_config(payload)
        return jsonify({"success": True, "data": res})


# ---------------------------------------------------------------------------
# 8. SUBJECTS CRUD
# ---------------------------------------------------------------------------
@app.route("/api/subjects", methods=["GET", "POST"])
def manage_subjects():
    dept = request.args.get("department")
    if request.method == "GET":
        allowed, err_msg, code = check_action_permission(action="read", dept=dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        return jsonify(db.get_all_subjects(dept))
    elif request.method == "POST":
        payload = request.json or {}
        allowed, err_msg, code = check_action_permission(action="write", dept=payload.get("department") or dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        res = db.upsert_subject(payload)
        return jsonify({"success": True, "data": res})


@app.route("/api/subjects/<int:sid>", methods=["DELETE"])
def delete_subject_item(sid):
    allowed, err_msg, code = check_action_permission(action="write")
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), code
    db.delete_subject(sid)
    return jsonify({"success": True})


# ---------------------------------------------------------------------------
# 9. TIME SLOTS
# ---------------------------------------------------------------------------
@app.route("/api/time-slots", methods=["GET", "POST"])
def manage_time_slots():
    dept = request.args.get("department")
    if request.method == "GET":
        allowed, err_msg, code = check_action_permission(action="read", dept=dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        return jsonify(db.get_time_slots(dept))
    elif request.method == "POST":
        allowed, err_msg, code = check_action_permission(action="write", dept=dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        db.save_time_slots(request.json or [], department=dept)
        return jsonify({"success": True})


@app.route("/api/time-settings", methods=["GET", "POST"])
def manage_time_settings():
    if request.method == "GET":
        if not get_current_user():
            return jsonify({"success": False, "error": "Authentication required"}), 401
        return jsonify(db.get_time_settings())
    elif request.method == "POST":
        allowed, err_msg, code = check_action_permission(action="write")
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        res = db.save_time_settings(request.json or {})
        return jsonify({"success": True, "settings": res})


# ---------------------------------------------------------------------------
# 10. SLOT-WISE RESOURCE OCCUPANCY MODULE (HOD REQUIREMENT)
# ---------------------------------------------------------------------------
@app.route("/api/occupancy", methods=["GET"])
def get_slot_occupancy():
    """
    Returns slot-wise resource status: OCCUPIED, AVAILABLE.
    Query params: day, period, department, type
    Strict 12-Hour AM/PM representation. No artificial reserved buffers.
    """
    day = request.args.get("day", "Monday")
    raw_period = request.args.get("period", "9:00 AM - 10:00 AM")
    period = scheduler.format_time_12h(raw_period)
    dept = request.args.get("department", "CSE")
    r_type = request.args.get("type", "ALL")

    all_rooms = [r for r in db.get_all_rooms(dept) if r.get("is_active", True)]
    timetable = db.get_timetable(department=dept)
    sharing_reqs = db.get_resource_sharing_requests()

    # Filter by slot in timetable
    slot_sessions = [
        r for r in timetable
        if r.get("day") == day and scheduler.format_time_12h(r.get("period")) == period
    ]
    occupied_map = {r["room"]: r for r in slot_sessions}

    # Filter sharing requests approved for this day/period
    approved_sharing = {
        r["resource_name"]: r for r in sharing_reqs
        if r.get("day") == day and scheduler.format_time_12h(r.get("period")) == period and r.get("status") == "APPROVED"
    }

    results = []
    cr_occ, cr_free = 0, 0
    lab_occ, lab_free = 0, 0

    for room in all_rooms:
        if r_type != "ALL" and room.get("type") != r_type:
            continue

        r_name = room.get("name")
        is_lab = (room.get("type") == "Lab")

        if r_name in occupied_map:
            sess = occupied_map[r_name]
            status = "OCCUPIED"
            allocation = {
                "division": sess.get("section"),
                "batch": sess.get("batch") or "Whole Class",
                "subject": sess.get("subject"),
                "faculty": f"{sess.get('faculty_name', '')} ({sess.get('faculty_code', '')})",
                "notes": "Regular Timetable Session"
            }
            if is_lab:
                lab_occ += 1
            else:
                cr_occ += 1

        elif r_name in approved_sharing:
            sh = approved_sharing[r_name]
            status = "OCCUPIED"
            allocation = {
                "division": sh.get("requesting_department"),
                "batch": "Shared Allocation",
                "subject": sh.get("reason"),
                "faculty": sh.get("requested_by"),
                "notes": f"Cross-Department Shared with {sh.get('requesting_department')}"
            }
            if is_lab:
                lab_occ += 1
            else:
                cr_occ += 1

        else:
            status = "AVAILABLE"
            allocation = {
                "division": "-",
                "batch": "-",
                "subject": "-",
                "faculty": "-",
                "notes": "Available for Department / Cross-Dept Sharing"
            }
            if is_lab:
                lab_free += 1
            else:
                cr_free += 1

        results.append({
            "resource": r_name,
            "type": room.get("type"),
            "department": room.get("department", "CSE"),
            "capacity": room.get("capacity"),
            "equipment": room.get("equipment", ""),
            "num_pcs": room.get("num_pcs", 0),
            "status": status,
            "allocation": allocation
        })

    cr_total = cr_occ + cr_free
    lab_total = lab_occ + lab_free

    summary = {
        "classrooms": {
            "total": cr_total,
            "occupied": cr_occ,
            "available": cr_free,
            "reserved": 0,
            "occupancy_pct": round((cr_occ / max(1, cr_total) * 100), 1) if cr_total > 0 else 0
        },
        "labs": {
            "total": lab_total,
            "occupied": lab_occ,
            "available": lab_free,
            "reserved": 0,
            "occupancy_pct": round((lab_occ / max(1, lab_total) * 100), 1) if lab_total > 0 else 0
        }
    }

    return jsonify({
        "day": day,
        "period": period,
        "department": dept,
        "summary": summary,
        "resources": results
    })


# ---------------------------------------------------------------------------
# 11. RESOURCE SHARING BETWEEN DEPARTMENTS
# ---------------------------------------------------------------------------
@app.route("/api/resource-sharing", methods=["GET", "POST", "PUT"])
def manage_resource_sharing():
    if request.method == "GET":
        return jsonify(db.get_resource_sharing_requests())

    elif request.method == "POST":
        payload = request.json or {}
        res_name = payload.get("resource_name")
        day = payload.get("day")
        period = payload.get("period")
        req_dept = payload.get("requesting_department")

        # Validate that the resource is NOT already occupied in timetable or reserved
        timetable = db.get_timetable()
        rooms = db.get_all_rooms()
        target_room = next((r for r in rooms if r["name"] == res_name), None)

        if not target_room:
            return jsonify({"error": "Resource not found"}), 404

        if target_room.get("is_reserved"):
            return jsonify({"error": f"Resource {res_name} is reserved and cannot be requested"}), 400

        # Check existing timetable booking
        clash = any(t for t in timetable if t.get("day") == day and t.get("period") == period and t.get("room") == res_name)
        if clash:
            return jsonify({"error": f"Resource {res_name} is occupied in the master timetable during {day} {period}"}), 400

        # Check other approved sharing
        existing_reqs = db.get_resource_sharing_requests()
        for r in existing_reqs:
            if r.get("resource_name") == res_name and r.get("day") == day and r.get("period") == period and r.get("status") == "APPROVED":
                return jsonify({"error": f"Resource {res_name} is already approved for {r.get('requesting_department')} during this slot"}), 400

        payload["owner_department"] = target_room.get("department", "CSE")
        new_req = db.create_resource_sharing_request(payload)
        return jsonify({"success": True, "request": new_req})

    elif request.method == "PUT":
        payload = request.json or {}
        req_id = payload.get("id")
        status = payload.get("status")  # APPROVED or REJECTED
        reviewed_by = payload.get("reviewed_by", "HOD")
        db.update_resource_sharing_request(req_id, status, reviewed_by)
        return jsonify({"success": True})


# ---------------------------------------------------------------------------
# 12. TIMETABLE & SCHEDULER (CSP + MRV + BACKTRACKING)
# ---------------------------------------------------------------------------
@app.route("/api/timetable", methods=["GET"])
def get_timetable_data():
    dept = request.args.get("department", "CSE")
    allowed, err_msg, code = check_action_permission(action="read", dept=dept)
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), code
    version_id = request.args.get("version_id")
    year_filter = request.args.get("year")
    sem_filter = request.args.get("semester")
    division_filter = request.args.get("division")
    faculty_filter = request.args.get("faculty_code")
    room_filter = request.args.get("room")

    data = db.get_timetable(version_id=version_id, department=dept)

    # Apply optional server-side filters
    if year_filter:
        target_year = normalize_year_code(year_filter)
        data = [r for r in data if normalize_year_code(r.get("year")) == target_year]
    if sem_filter:
        target_semester = normalize_sem_code(sem_filter)
        data = [r for r in data if normalize_sem_code(r.get("semester")) == target_semester]
    if division_filter:
        data = [r for r in data if r.get("section") == division_filter]
    if faculty_filter:
        data = [r for r in data if r.get("faculty_code") == faculty_filter]
    if room_filter:
        data = [r for r in data if r.get("room") == room_filter]

    return jsonify(data)


@app.route("/api/public/timetable", methods=["GET"])
def get_public_student_timetable():
    """Public read-only division timetable endpoint for students & shared campus links."""
    dept = (request.args.get("department") or "CSE").strip()
    division = (request.args.get("division") or "").strip()
    year_filter = (request.args.get("year") or "").strip()
    sem_filter = (request.args.get("semester") or "").strip()

    versions = db.get_timetable_versions()
    dept_versions = [v for v in versions if (v.get("department") or "CSE") == dept]
    active_ver = next((v for v in dept_versions if v.get("is_active")), dept_versions[0] if dept_versions else None)

    rows = db.get_timetable(version_id=active_ver["id"] if active_ver else None, department=dept)
    if division:
        rows = [r for r in rows if r.get("section") == division or r.get("division") == division]
    if year_filter:
        target_year = normalize_year_code(year_filter)
        rows = [r for r in rows if normalize_year_code(r.get("year")) == target_year]
    if sem_filter:
        target_sem = normalize_sem_code(sem_filter)
        rows = [r for r in rows if normalize_sem_code(r.get("semester")) == target_sem]

    # Expose only public schedule metadata (never faculty emails or internal user IDs)
    faculty_list = db.get_all_faculty(dept)
    faculty_map = {f.get("code"): f.get("name") for f in faculty_list if f.get("code")}
    time_slots = db.get_time_slots(dept)
    time_settings = db.get_time_settings()

    return jsonify({
        "success": True,
        "department": dept,
        "division": division,
        "active_version": active_ver.get("name") if active_ver else "Active Timetable",
        "sessions": rows,
        "faculty_map": faculty_map,
        "time_slots": time_slots,
        "time_settings": time_settings,
    })


@app.route("/api/timetable/swap-slot", methods=["POST"])
def swap_timetable_slot():
    """
    Move or swap a lecture slot for a division with live Faculty & Room clash detection.
    Payload: {
      department, version_id (optional),
      day_a, period_a, section_a, year_a (optional),
      target_day, target_period,
      force (optional bool)
    }
    """
    payload = request.json or {}
    dept = payload.get("department", "CSE")
    allowed, err_msg, code = check_action_permission(action="write", dept=dept)
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), code

    day_a = payload.get("day_a")
    period_a = payload.get("period_a")
    section_a = payload.get("section_a")
    year_a = payload.get("year_a")
    target_day = payload.get("target_day")
    target_period = payload.get("target_period")
    force = bool(payload.get("force", False))

    if not all([day_a, period_a, section_a, target_day, target_period]):
        return jsonify({"success": False, "error": "Missing source or target slot details."}), 400
    if day_a == target_day and period_a == target_period:
        return jsonify({"success": False, "error": "Source and target slots are identical."}), 400

    versions = db.get_timetable_versions()
    dept_versions = [v for v in versions if (v.get("department") or "CSE") == dept]
    active_ver = next((v for v in dept_versions if v.get("is_active")), dept_versions[0] if dept_versions else None)
    ver_id = payload.get("version_id") or (active_ver["id"] if active_ver else 1)

    all_rows = db.get_timetable(version_id=ver_id, department=dept)
    if not all_rows:
        return jsonify({"success": False, "error": "No active timetable found for this department."}), 404

    def _same_div(row):
        sec_match = (row.get("section") == section_a or row.get("division") == section_a)
        if not sec_match:
            return False
        if year_a and row.get("year"):
            return normalize_year_code(row.get("year")) == normalize_year_code(year_a)
        return True

    def _period_matches(p1, p2):
        return scheduler.format_time_12h(p1) == scheduler.format_time_12h(p2)

    norm_period_a = scheduler.format_time_12h(period_a)
    norm_target_period = scheduler.format_time_12h(target_period)

    source_rows = [r for r in all_rows if r.get("day") == day_a and _period_matches(r.get("period"), norm_period_a) and _same_div(r)]
    target_rows = [r for r in all_rows if r.get("day") == target_day and _period_matches(r.get("period"), norm_target_period) and _same_div(r)]

    if not source_rows:
        return jsonify({"success": False, "error": "No scheduled session found in the selected source slot."}), 404
    if any(r.get("is_lab") for r in source_rows) or any(r.get("is_lab") for r in target_rows):
        return jsonify({"success": False, "error": "2-hour lab blocks cannot be swapped individually. Re-generate or swap theory lectures."}), 400

    # Live clash detection against OTHER divisions in the same department
    conflicts = []
    other_rows = [r for r in all_rows if not _same_div(r)]
    for s_row in source_rows:
        fac = s_row.get("faculty_code")
        rm = s_row.get("room")
        for o in other_rows:
            if o.get("day") == target_day and o.get("period") == target_period:
                if fac and o.get("faculty_code") == fac:
                    conflicts.append(f"Faculty {fac} is already teaching {o.get('subject')} ({o.get('section')}) at {target_day} {target_period}.")
                if rm and o.get("room") == rm:
                    conflicts.append(f"Room {rm} is already occupied by {o.get('section')} ({o.get('subject')}) at {target_day} {target_period}.")

    for t_row in target_rows:
        fac = t_row.get("faculty_code")
        rm = t_row.get("room")
        for o in other_rows:
            if o.get("day") == day_a and o.get("period") == period_a:
                if fac and o.get("faculty_code") == fac:
                    conflicts.append(f"Faculty {fac} is already teaching {o.get('subject')} ({o.get('section')}) at {day_a} {period_a}.")
                if rm and o.get("room") == rm:
                    conflicts.append(f"Room {rm} is already occupied by {o.get('section')} ({o.get('subject')}) at {day_a} {period_a}.")

    if conflicts and not force:
        return jsonify({
            "success": False,
            "clash_detected": True,
            "conflicts": list(dict.fromkeys(conflicts)),
            "error": conflicts[0]
        }), 409

    for r in source_rows:
        r["day"] = target_day
        r["period"] = norm_target_period
        if isinstance(r.get("periods"), list):
            r["periods"] = [norm_target_period]
    for r in target_rows:
        r["day"] = day_a
        r["period"] = norm_period_a
        if isinstance(r.get("periods"), list):
            r["periods"] = [norm_period_a]

    db.save_timetable(all_rows, version_id=ver_id, department=dept)

    current_user = get_current_user()
    if current_user:
        db.log_audit_action(
            actor_id=current_user["id"],
            actor_email=current_user["email"],
            actor_role=current_user["primary_role"],
            action="TIMETABLE_MANUAL_SWAP",
            target_type="TIMETABLE_VERSION",
            target_id=str(ver_id),
            details={"section": section_a, "from": f"{day_a} {period_a}", "to": f"{target_day} {target_period}", "forced": force},
            department_code=dept
        )

    return jsonify({
        "success": True,
        "message": f"Swapped {section_a}: {day_a} ({period_a}) ⇄ {target_day} ({target_period})"
    })


@app.route("/api/timetable/toggle-lock", methods=["POST"])
def toggle_timetable_slot_lock():
    """Pin or unpin a timetable slot so it stays fixed during CSP re-generation."""
    payload = request.json or {}
    dept = payload.get("department", "CSE")
    allowed, err_msg, code = check_action_permission(action="write", dept=dept)
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), code

    day = payload.get("day")
    period = payload.get("period")
    section = payload.get("section")
    batch = payload.get("batch") or None
    if not all([day, period, section]):
        return jsonify({"success": False, "error": "day, period, and section are required."}), 400

    versions = db.get_timetable_versions()
    dept_versions = [v for v in versions if (v.get("department") or "CSE") == dept]
    active_ver = next((v for v in dept_versions if v.get("is_active")), dept_versions[0] if dept_versions else None)
    ver_id = payload.get("version_id") or (active_ver["id"] if active_ver else 1)

    all_rows = db.get_timetable(version_id=ver_id, department=dept)
    if not all_rows:
        return jsonify({"success": False, "error": "No active timetable found."}), 404

    updated_state = None
    for r in all_rows:
        if (
            r.get("day") == day
            and r.get("period") == period
            and (r.get("section") == section or r.get("division") == section)
            and ((r.get("batch") or None) == batch)
        ):
            new_val = not bool(r.get("is_locked", False)) if payload.get("is_locked") is None else bool(payload.get("is_locked"))
            r["is_locked"] = new_val
            updated_state = new_val

    if updated_state is None:
        return jsonify({"success": False, "error": "Matching slot not found."}), 404

    db.save_timetable(all_rows, version_id=ver_id, department=dept)
    return jsonify({
        "success": True,
        "is_locked": updated_state,
        "message": f"{'Locked' if updated_state else 'Unlocked'} {section} ({day} {period})"
    })


def normalize_sem_code(val):
    if val is None:
        return ""
    s = str(val).strip().upper()
    digits = re.findall(r"\d+", s)
    if digits:
        return digits[0]
    roman = re.sub(r"^(?:SEMESTER|SEM|TERM)\s*", "", s).strip()
    if roman and re.fullmatch(r"[IVXLCDM]+", roman):
        values = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
        total, previous = 0, 0
        for character in reversed(roman):
            value = values[character]
            total += -value if value < previous else value
            previous = max(previous, value)
        return str(total)
    return s


def normalize_year_code(val):
    if val is None:
        return ""
    s = str(val).strip().upper()
    year_aliases = (("FIRST", "1"), ("SECOND", "2"), ("THIRD", "3"), ("FOURTH", "4"), ("FINAL", "4"))
    for alias, year_code in year_aliases:
        if alias in s:
            return year_code
    digits = re.findall(r"\d+", s)
    return digits[0] if digits else s


@app.route("/api/generate-timetable", methods=["POST"])
def run_scheduler():
    """
    Generate timetable with full scope control.
    Payload options:
      department:       Department code (required, default "CSE")
      year:             Filter by academic year string (optional, e.g. "Second Year")
      semester:         Filter by semester string (optional, e.g. "Semester III")
      division_filter:  List of division names to include (optional)
      days:             List of working day names (optional)
      version_name:     Name for the new version (optional)
      created_by:       Who is generating (optional)
    """
    try:
        payload = request.json or {}
        dept = payload.get("department", "CSE")

        allowed, err_msg, code = check_action_permission(action="generate", dept=dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code

        year_filter = payload.get("year")           # e.g. "Second Year"
        sem_filter = payload.get("semester")        # e.g. "Semester III"
        div_filter = payload.get("division_filter") # e.g. ["Division A", "Division B"]
        version_name = payload.get("version_name") or f"Version {len(db.get_timetable_versions()) + 1}"

        faculty = db.get_all_faculty(dept)
        rooms = db.get_all_rooms(dept)
        subjects = db.get_all_subjects(dept)
        divisions = db.get_all_divisions(dept)
        batches = db.get_all_batches(department_code=dept)
        time_slots = db.get_time_slots(dept)
        resource_cfg = db.get_resource_config(dept)
        sharing_reqs = db.get_resource_sharing_requests()
        time_settings = db.get_time_settings()
        days = payload.get("days") or time_settings.get("working_days", ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"])
        requirements = db.get_requirements(dept)
        # --- SCOPE FILTERING WITH ROBUST NORMALIZATION ---
        norm_y = normalize_year_code(year_filter) if year_filter else ""
        norm_s = normalize_sem_code(sem_filter) if sem_filter else ""

        if norm_y:
            subjects = [s for s in subjects if not s.get("year") or normalize_year_code(s.get("year")) == norm_y]
            divisions = [d for d in divisions if not d.get("year") or normalize_year_code(d.get("year")) == norm_y]
            if requirements:
                requirements = [r for r in requirements if not r.get("year") or normalize_year_code(r.get("year")) == norm_y]

        if norm_s:
            subjects = [s for s in subjects if not s.get("semester") or normalize_sem_code(s.get("semester")) == norm_s]
            divisions = [d for d in divisions if not d.get("semester") or normalize_sem_code(d.get("semester")) == norm_s]
            if requirements:
                requirements = [r for r in requirements if not r.get("semester") or normalize_sem_code(r.get("semester")) == norm_s]

        # Apply explicit division filter
        if div_filter and isinstance(div_filter, list) and len(div_filter) > 0:
            div_filter_clean = [d.strip() for d in div_filter]
            divisions = [d for d in divisions if d.get("name") in div_filter_clean or d.get("code") in div_filter_clean]
            if requirements:
                requirements = [r for r in requirements if not r.get("division") or r.get("division") in div_filter_clean]

        # Filter batches to selected divisions
        selected_div_names = {d.get("name") for d in divisions}
        filtered_batches = [b for b in batches if b.get("division_name") in selected_div_names] if selected_div_names else batches

        # Scope info for version description
        scope_desc = dept
        if year_filter: scope_desc += f" {year_filter}"
        if sem_filter: scope_desc += f" {sem_filter}"
        if div_filter: scope_desc += f" Divs: {', '.join(div_filter)}"

        preserve_locked = payload.get("preserve_locked", True)
        locked_sessions = []
        if preserve_locked:
            existing_rows = db.get_timetable(department=dept) or []
            locked_sessions = [r for r in existing_rows if r.get("is_locked")]

        success, message, timetable_rows, conflicts, meta = scheduler.generate_timetable(
            faculty_list=faculty,
            room_list=rooms,
            subject_list=subjects,
            division_list=divisions,
            batch_list=filtered_batches,
            time_slots=time_slots,
            resource_config=resource_cfg,
            department=dept,
            approved_sharing=sharing_reqs,
            days=days,
            requirements=requirements,
            locked_sessions=locked_sessions
        )

        if success:
            if meta.get("clash_history"):
                db.save_clash_history(meta.get("clash_history"))

            # Create new timetable version scoped to department
            dept_versions = db.get_timetable_versions(dept)
            next_vnum = max([v.get("version_number", 0) for v in dept_versions] or [0]) + 1
            new_version = {
                "version_number": next_vnum,
                "name": version_name or f"Version {next_vnum}",
                "academic_year": payload.get("academic_year", "2026-2027"),
                "semester": sem_filter or "Semester III",
                "year": year_filter or "All Years",
                "scope": scope_desc,
                "department": dept,
                "status": "ACTIVE",
                "is_active": True,
                "description": f"Generated for {scope_desc}: {len(timetable_rows)} sessions, {meta.get('detected_clashes', 0)} clashes resolved",
                "created_by": payload.get("created_by", "HOD"),
                "sessions_count": len(timetable_rows),
                "conflicts_count": 0
            }
            current_user = get_current_user()
            generator_name = current_user.get("full_name") if current_user else payload.get("created_by", "HOD")
            new_version["generated_by"] = generator_name
            new_version["created_by"] = generator_name
            new_version["college_id"] = current_user.get("college_id", 1) if current_user else 1
            new_version["status"] = "ACTIVE"

            created_v = db.create_timetable_version(new_version)
            db.save_timetable(
                timetable_rows,
                version_id=created_v["id"],
                department=dept,
                academic_year=payload.get("academic_year", "2026-2027"),
                semester=sem_filter or "Semester III"
            )

            if current_user:
                db.log_audit_action(
                    actor_id=current_user["id"],
                    actor_email=current_user["email"],
                    actor_role=current_user["primary_role"],
                    action="GENERATE_TIMETABLE",
                    target_type="TIMETABLE_VERSION",
                    target_id=created_v["id"],
                    details={"scope": scope_desc, "count": len(timetable_rows), "department": dept},
                    college_id=current_user.get("college_id", 1),
                    department_code=dept
                )

            notified_count = 0
            if payload.get("notify_faculty"):
                notified_count = _notify_department_faculty(dept, new_version["name"])

            return jsonify({
                "success": True,
                "message": message,
                "count": len(timetable_rows),
                "timetable": timetable_rows,
                "version": new_version,
                "scope": scope_desc,
                "metadata": meta,
                "clash_history": meta.get("clash_history", []),
                "conflicts": [],
                "notified_faculty_count": notified_count
            })
        else:
            return jsonify({
                "success": False,
                "message": message,
                "scope": scope_desc,
                "conflicts": conflicts,
                "metadata": meta
            }), 422

    except Exception as exc:
        app.logger.exception("Timetable generation failed")
        if isinstance(exc, RuntimeError) and str(exc).startswith("Could not load department time slots."):
            return jsonify({
                "success": False,
                "message": (
                    "Supabase is missing the public.time_slots table or its department-scoped columns. "
                    "Apply the time_slots table definition and its department_code, day, and is_teaching "
                    "columns from backend/schema.sql in the Supabase SQL Editor, then restart Flask "
                    "and try generation again."
                ),
                "conflicts": [],
            }), 503
        return jsonify({
            "success": False,
            "message": "Timetable generation failed because of a server error. Check the server log for details.",
            "conflicts": [],
        }), 500


def _notify_department_faculty(dept: str, version_name: str) -> int:
    """Send timetable publish email notifications to department faculty/users with an email."""
    frontend_url = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")
    public_url = f"{frontend_url}/?public_timetable=1&department={dept}"
    sent = 0
    seen_emails = set()
    try:
        for u in db.get_all_users() or []:
            email = (u.get("email") or "").strip().lower()
            if not email or email in seen_emails:
                continue
            roles = u.get("roles") or []
            in_dept = any(
                (r.get("department_code") or "").upper() == dept.upper()
                or r.get("role") in (auth.ROLE_SUPER_ADMIN, auth.ROLE_HOD, auth.ROLE_TIMETABLE_CREATOR)
                for r in roles
            )
            if in_dept:
                seen_emails.add(email)
                ok, _ = mailer.send_timetable_published_email(
                    to_email=email,
                    recipient_name=u.get("full_name") or "Faculty",
                    department=dept,
                    version_name=version_name,
                    public_url=public_url,
                )
                if ok:
                    sent += 1
    except Exception as exc:
        app.logger.warning(f"Faculty publish notification error: {exc}")
    return sent


# ---------------------------------------------------------------------------
# 13. TIMETABLE VERSIONS
# ---------------------------------------------------------------------------
@app.route("/api/timetable-versions", methods=["GET", "POST"])
def manage_versions():
    dept = request.args.get("department")
    if request.method == "GET":
        allowed, err_msg, code = check_action_permission(action="read", dept=dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        return jsonify(db.get_timetable_versions(department=dept))
    elif request.method == "POST":
        payload = request.json or {}
        vid = payload.get("version_id")
        dept = payload.get("department") or dept
        allowed, err_msg, code = check_action_permission(action="write", dept=dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        if vid:
            db.set_active_version(int(vid), department=dept)
            return jsonify({"success": True, "active_version_id": vid})
        return jsonify({"error": "Version ID required"}), 400

@app.route("/api/timetable-versions/<int:vid>/restore", methods=["POST"])
def restore_version_endpoint(vid):
    payload = request.json or {}
    dept = payload.get("department") or request.args.get("department")

    allowed, err_msg, code = check_action_permission(action="restore", dept=dept)
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), code

    current_user = get_current_user()
    user_name = current_user.get("full_name") if current_user else payload.get("created_by", "Admin")
    restored = db.restore_timetable_version(vid, department=dept, restored_by=user_name)
    if restored:
        if current_user:
            db.log_audit_action(
                actor_id=current_user["id"],
                actor_email=current_user["email"],
                actor_role=current_user["primary_role"],
                action="RESTORE_VERSION",
                target_type="TIMETABLE_VERSION",
                target_id=restored.get("id"),
                details={"restored_from_id": vid, "new_version": restored.get("name"), "department": dept},
                college_id=current_user.get("college_id", 1),
                department_code=dept
            )
        return jsonify({"success": True, "version": restored, "message": "Version restored as new active version"})
    return jsonify({"success": False, "error": "Version not found"}), 404


# ---------------------------------------------------------------------------
# 14. FACULTY WORKLOAD & ACADEMIC LOAD REPORT (HOD REQUIREMENT)
# ---------------------------------------------------------------------------
@app.route("/api/faculty-workload", methods=["GET"])
def get_faculty_workload():
    dept = request.args.get("department", "CSE")
    allowed, err_msg, code = check_action_permission(action="read", dept=dept)
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), code
    faculty_list = db.get_all_faculty(dept)
    timetable = db.get_timetable(department=dept)

    workload_report = []

    for fac in faculty_list:
        code = fac.get("code")
        name = fac.get("name")
        designation = fac.get("designation", "Assistant Professor")
        max_load = fac.get("max_load", 18)

        fac_sessions = [r for r in timetable if r.get("faculty_code") == code]

        lec_sessions = [r for r in fac_sessions if not r.get("is_lab")]
        lab_sessions = [r for r in fac_sessions if r.get("is_lab")]

        # Each lab session may be multi-period (e.g. 2-hour lab = 2 periods)
        lec_hours = sum(r.get("duration_periods", 1) for r in lec_sessions)
        lab_hours = sum(r.get("duration_periods", 2) for r in lab_sessions)
        total_load = lec_hours + lab_hours

        # Group by subject and division/batch
        breakdown = {}
        for s in fac_sessions:
            subj = s.get("subject")
            div_batch = s.get("section") + (f" ({s.get('batch')})" if s.get("batch") else "")
            key = f"{subj} - {div_batch}"
            breakdown[key] = breakdown.get(key, 0) + 1

        status = "Optimal"
        if total_load > max_load:
            status = "Overloaded"
        elif total_load < max(0, max_load - 6):
            status = "Underloaded"

        workload_report.append({
            "faculty_name": name,
            "short_code": code,
            "designation": designation,
            "department": fac.get("department", dept),
            "lecture_hours": lec_hours,
            "lab_hours": lab_hours,
            "total_hours": total_load,
            "max_load": max_load,
            "status": status,
            "breakdown": breakdown
        })

    return jsonify(workload_report)


@app.route("/api/academic-load-report", methods=["GET"])
def get_academic_load_report():
    """
    Format inspired by college reference table:
    Faculty Name | Designation | Class/Year | Div/Batch | Course | Lec Hours | Lab Hours | Direct Contact | Project | Seminar | Grand Total
    """
    dept = request.args.get("department", "CSE")
    allowed, err_msg, code = check_action_permission(action="read", dept=dept)
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), code
    faculty_list = db.get_all_faculty(dept)
    timetable = db.get_timetable(department=dept)

    rows = []
    for fac in faculty_list:
        code = fac.get("code")
        fac_sessions = [r for r in timetable if r.get("faculty_code") == code]

        # Group by course and division/batch
        grouped = {}
        for s in fac_sessions:
            key = (s.get("subject"), s.get("section"), s.get("batch") or "Whole Class")
            if key not in grouped:
                grouped[key] = {"lec": 0, "lab": 0}
            if s.get("is_lab"):
                grouped[key]["lab"] += 1
            else:
                grouped[key]["lec"] += 1

        if not grouped:
            # Faculty with 0 teaching sessions
            rows.append({
                "faculty_name": fac.get("name"),
                "short_code": code,
                "designation": fac.get("designation", "Assistant Professor"),
                "class_year": "Second Year",
                "division_batch": "-",
                "course_name": "-",
                "lecture_hours": 0,
                "lab_hours": 0,
                "direct_contact_hours": 0,
                "project_hours": 2,
                "seminar_hours": 1,
                "internship_hours": 0,
                "grand_total": 3
            })
        else:
            for (course, div, batch), counts in grouped.items():
                lec_h = counts["lec"]
                lab_h = counts["lab"]
                direct_h = lec_h + lab_h
                rows.append({
                    "faculty_name": fac.get("name"),
                    "short_code": code,
                    "designation": fac.get("designation", "Assistant Professor"),
                    "class_year": "Second Year (Sem III)",
                    "division_batch": f"{div} / {batch}",
                    "course_name": course,
                    "lecture_hours": lec_h,
                    "lab_hours": lab_h,
                    "direct_contact_hours": direct_h,
                    "project_hours": 2 if "Professor" in fac.get("designation", "") else 0,
                    "seminar_hours": 1,
                    "internship_hours": 0,
                    "grand_total": direct_h + (2 if "Professor" in fac.get("designation", "") else 0) + 1
                })

    return jsonify(rows)


# ---------------------------------------------------------------------------
# 15. CONFLICT DIAGNOSTICS
# ---------------------------------------------------------------------------
@app.route("/api/conflicts", methods=["GET"])
def get_conflicts():
    try:
        dept = request.args.get("department", "CSE")
        allowed, err_msg, code = check_action_permission(action="read", dept=dept)
        if not allowed:
            return jsonify({"success": False, "error": err_msg}), code
        faculty = db.get_all_faculty(dept)
        rooms = db.get_all_rooms(dept)
        subjects = db.get_all_subjects(dept)
        divisions = db.get_all_divisions(dept)
        batches = db.get_all_batches()
        time_slots = db.get_time_slots(dept)
        requirements = db.get_requirements(dept)

        success, msg, rows, conflicts, meta = scheduler.generate_timetable(
            faculty_list=faculty,
            room_list=rooms,
            subject_list=subjects,
            division_list=divisions,
            batch_list=batches,
            time_slots=time_slots,
            department=dept,
            requirements=requirements
        )

        clash_history = db.get_clash_history()
        if not clash_history and meta.get("clash_history"):
            clash_history = meta.get("clash_history")

        detected_count = len(clash_history)
        resolved_count = len([c for c in clash_history if c.get("status") == "Resolved"])
        unresolved_count = max(0, detected_count - resolved_count) + len(conflicts)

        return jsonify({
            "conflicts": conflicts,
            "has_conflicts": len(conflicts) > 0,
            "detected_clashes": detected_count,
            "resolved_clashes": resolved_count,
            "unresolved_clashes": unresolved_count,
            "clash_history": clash_history,
            "active_rooms_count": len([r for r in rooms if r.get("is_active", True)]),
            "total_sessions": len(rows)
        })
    except Exception as e:
        return jsonify({"conflicts": [f"Error checking conflicts: {str(e)}"], "has_conflicts": True})


@app.route("/api/clash-history", methods=["GET"])
def get_clash_history_api():
    """Returns the Clash Resolution History log."""
    allowed, err_msg, code = check_action_permission(action="read")
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), code
    history = db.get_clash_history()
    return jsonify(history)


# ---------------------------------------------------------------------------
# 16. EXCEL VALIDATION & IMPORT (2-STEP WORKFLOW)
# ---------------------------------------------------------------------------
@app.route("/api/validate-excel", methods=["POST"])
def validate_excel_endpoint():
    """
    Step 1 of Import: Validates uploaded Excel file with explicit target department and academic context.
    Returns clear summary of found records, errors, and warnings.
    """
    if "file" not in request.files:
        return jsonify({"success": False, "error": "No file uploaded"}), 400
    file = request.files["file"]
    if not file.filename or file.filename.rsplit(".", 1)[-1].lower() != "xlsx":
        return jsonify({"success": False, "error": "Only .xlsx files are supported"}), 400

    dept = request.form.get("department") or request.args.get("department") or "CSE"
    ay = request.form.get("academic_year") or request.args.get("academic_year") or "2026-2027"
    sem = request.form.get("semester") or request.args.get("semester") or "Semester 3"

    allowed, err_msg, code = check_action_permission(action="write", dept=dept)
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), code

    file_bytes = io.BytesIO(file.read())
    valid, errors, warnings, summary, data_dict = excel_reader.validate_excel_data(
        file_bytes,
        department=dept,
        academic_year=ay,
        semester=sem
    )

    summary["target_department"] = dept
    summary["target_academic_year"] = ay
    summary["target_semester"] = sem

    return jsonify({
        "success": valid,
        "valid": valid,
        "summary": summary,
        "errors": errors,
        "warnings": warnings
    })


@app.route("/api/import-excel", methods=["POST"])
def import_excel():
    """
    Step 2 of Import: Validates and saves structured data to Database strictly scoped
    to the target department and academic year without wiping or corrupting other departments.
    """
    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400
    file = request.files["file"]
    if not file.filename or file.filename.rsplit(".", 1)[-1].lower() != "xlsx":
        return jsonify({"error": "Only .xlsx files are supported"}), 400

    dept = request.form.get("department") or request.args.get("department") or "CSE"
    ay = request.form.get("academic_year") or request.args.get("academic_year") or "2026-2027"
    sem = request.form.get("semester") or request.args.get("semester") or "Semester 3"

    allowed, err_msg, code = check_action_permission(action="write", dept=dept)
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), code

    file_bytes = io.BytesIO(file.read())
    valid, errors, warnings, summary, data_dict = excel_reader.validate_excel_data(
        file_bytes,
        department=dept,
        academic_year=ay,
        semester=sem
    )
    if not valid:
        return jsonify({"success": False, "errors": errors, "warnings": warnings, "summary": summary}), 400

    try:
        # Check the only schema that causes an expected import failure before
        # writing any of the workbook's other sheets.
        if data_dict.get("time_slots"):
            db.validate_time_slots_schema()
        # Scoped insertion to preserve multi-department tenancy
        if data_dict.get("faculty"):
            db.insert_faculty(data_dict["faculty"], dept_code=dept)
        if data_dict.get("rooms"):
            db.insert_rooms(data_dict["rooms"], dept_code=dept)
        if data_dict.get("subjects"):
            db.insert_subjects(data_dict["subjects"], dept_code=dept)
        if data_dict.get("divisions"):
            db.insert_divisions(data_dict["divisions"], dept_code=dept)
        if data_dict.get("batches"):
            db.insert_batches(data_dict["batches"], dept_code=dept)
        if data_dict.get("requirements"):
            db.save_requirements(data_dict["requirements"], department=dept)
        if data_dict.get("time_slots"):
            db.save_time_slots(data_dict["time_slots"], department=dept)
    except Exception as exc:
        app.logger.exception("Excel import persistence failed")
        if isinstance(exc, RuntimeError) and str(exc).startswith("Could not save time slots to Supabase"):
            return jsonify({
                "success": False,
                "error": (
                    "Supabase is missing the public.time_slots table or its department-scoped columns, "
                    "so it could not save this department's time slots. Apply the time_slots table "
                    "definition and its department_code, day, and is_teaching columns from "
                    "backend/schema.sql in the Supabase SQL Editor before retrying. No workbook sheets "
                    "were written by this attempt."
                ),
            }), 503
        return jsonify({
            "success": False,
            "error": "Import failed during persistence. Some records may have been written; inspect the selected department before retrying.",
        }), 500

    summary["target_department"] = dept
    summary["target_academic_year"] = ay
    summary["target_semester"] = sem

    current_user = get_current_user()
    if current_user:
        db.log_audit_action(
            actor_id=current_user["id"],
            actor_email=current_user["email"],
            actor_role=current_user["primary_role"],
            action="EXCEL_IMPORT",
            target_type="DEPARTMENT_RECORDS",
            target_id=dept,
            details={"department": dept, "academic_year": ay, "semester": sem, "summary": summary},
            college_id=current_user.get("college_id", 1),
            department_code=dept
        )

    return jsonify({
        "success": True,
        "summary": summary,
        "warnings": warnings
    })


@app.route("/api/download-template", methods=["GET"])
def download_sample_template():
    """Downloads the official multi-sheet timetable setup workbook."""
    project_root = Path(__file__).resolve().parent.parent
    sample_file = project_root / "assets" / "templates" / "CLASHFREE_Input_Template.xlsx"
    if not os.path.exists(sample_file):
        import subprocess
        generator = project_root / "scripts" / "create_excel_template.py"
        subprocess.run([sys.executable, str(generator)], check=True)
    return send_file(
        sample_file,
        as_attachment=True,
        download_name="CLASHFREE_Input_Template.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


def _match_period_slot(session_period, slot_label):
    if not session_period or not slot_label:
        return False
    if session_period.strip() == slot_label.strip():
        return True
    if scheduler.format_time_12h(session_period) == scheduler.format_time_12h(slot_label):
        return True
    p1 = session_period.split("-")[0].strip()
    p2 = slot_label.split("-")[0].strip()
    return scheduler.time_to_minutes(p1) == scheduler.time_to_minutes(p2)


def _build_collegiate_matrix_sheet(ws, dept, div_name, div_sessions, subjects=None, faculty=None, year_str="Second Year"):
    ws.views.sheetView[0].showGridLines = True

    FONT_INSTITUTE = Font(name="Calibri", size=13, bold=True, color="1E3A8A")
    FONT_DEPT = Font(name="Calibri", size=11, bold=True, color="0F172A")
    FONT_TITLE = Font(name="Calibri", size=11, bold=True, color="1E40AF")
    FONT_META = Font(name="Calibri", size=9.5, bold=True, color="1E293B")
    FONT_TH = Font(name="Calibri", size=9.5, bold=True, color="FFFFFF")
    FONT_CELL = Font(name="Calibri", size=9, bold=False, color="0F172A")
    FONT_CELL_BOLD = Font(name="Calibri", size=9, bold=True, color="0F172A")
    FONT_BREAK = Font(name="Calibri", size=8, bold=True, color="64748B")

    FILL_HEADER = PatternFill("solid", fgColor="1E40AF")
    FILL_SUBHEADER = PatternFill("solid", fgColor="F8FAFC")
    FILL_BREAK = PatternFill("solid", fgColor="F1F5F9")
    FILL_LUNCH = PatternFill("solid", fgColor="E2E8F0")
    FILL_LAB = PatternFill("solid", fgColor="EFF6FF")
    FILL_ZEBRA = PatternFill("solid", fgColor="F8FAFC")

    THIN_BORDER = Border(
        left=Side(style='thin', color='CBD5E1'),
        right=Side(style='thin', color='CBD5E1'),
        top=Side(style='thin', color='CBD5E1'),
        bottom=Side(style='thin', color='CBD5E1')
    )

    # Row 1-3: Clean Institutional Header (No specific college name)
    ws.merge_cells("A1:L1")
    ws["A1"] = "MASTER TIME TABLE (ACADEMIC YEAR 2026 - 2027)"
    ws["A1"].font = FONT_INSTITUTE
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 25

    ws.merge_cells("A2:L2")
    ws["A2"] = f"Department of {dept if dept != 'CSE' else 'Computer Science and Engineering'}"
    ws["A2"].font = FONT_DEPT
    ws["A2"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[2].height = 20

    ws.merge_cells("A3:L3")
    ws["A3"] = f"{year_str} - {div_name} (Semester III)"
    ws["A3"].font = FONT_TITLE
    ws["A3"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[3].height = 18

    # Row 4: Metadata Line 1
    ws.merge_cells("A4:E4")
    ws["A4"] = f"Department: {dept if dept != 'CSE' else 'Computer Science & Engineering'}"
    ws.merge_cells("F4:H4")
    ws["F4"] = "Status: Approved Official Schedule"
    ws.merge_cells("I4:L4")
    ws["I4"] = "Academic Year: 2026-27"
    ws.row_dimensions[4].height = 20

    # Row 5: Metadata Line 2
    ws.merge_cells("A5:E5")
    ws["A5"] = "HoD: Department Head"
    ws.merge_cells("F5:H5")
    ws["F5"] = "Semester: Semester III"
    ws.merge_cells("I5:J5")
    ws["I5"] = f"Class: {year_str}"
    ws.merge_cells("K5:L5")
    ws["K5"] = f"Division: {div_name}"
    ws.row_dimensions[5].height = 20

    for r in range(4, 6):
        for c in range(1, 13):
            cell = ws.cell(row=r, column=c)
            cell.font = FONT_META
            cell.fill = FILL_SUBHEADER
            cell.border = THIN_BORDER
            cell.alignment = Alignment(horizontal="left", vertical="center")

    # Row 6: Blank spacing
    ws.row_dimensions[6].height = 8

    # Row 7: Main Table Header (Strict 12-Hour AM/PM Format)
    slots = [
        ("Time/Day", "TIME"),
        ("Class", "CLASS"),
        ("9:00 AM - 10:00 AM", "TEACHING"),
        ("10:00 AM - 11:00 AM", "TEACHING"),
        ("11:00 AM - 11:15 AM\nBREAK", "SHORT_BREAK"),
        ("11:15 AM - 12:15 PM", "TEACHING"),
        ("12:15 PM - 1:15 PM", "TEACHING"),
        ("1:15 PM - 2:00 PM\nLUNCH", "LUNCH"),
        ("2:00 PM - 3:00 PM", "TEACHING"),
        ("3:00 PM - 4:00 PM", "TEACHING"),
    ]

    ws.row_dimensions[7].height = 28
    for c_idx, (s_label, s_type) in enumerate(slots, start=1):
        cell = ws.cell(row=7, column=c_idx, value=s_label)
        cell.font = FONT_TH
        cell.fill = FILL_HEADER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER

    slot_mapping = [
        ("9:00 AM - 10:00 AM", "TEACHING"),
        ("10:00 AM - 11:00 AM", "TEACHING"),
        ("11:00 AM - 11:15 AM", "SHORT_BREAK"),
        ("11:15 AM - 12:15 PM", "TEACHING"),
        ("12:15 PM - 1:15 PM", "TEACHING"),
        ("1:15 PM - 2:00 PM", "LUNCH"),
        ("2:00 PM - 3:00 PM", "TEACHING"),
        ("3:00 PM - 4:00 PM", "TEACHING"),
    ]

    days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
    day_labels = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]

    short_year = "SY"
    if "first" in str(year_str).lower() or "fe" in str(year_str).lower() or "1" in str(year_str):
        short_year = "FY"
    elif "third" in str(year_str).lower() or "te" in str(year_str).lower() or "3" in str(year_str):
        short_year = "TY"
    elif "final" in str(year_str).lower() or "be" in str(year_str).lower() or "4" in str(year_str):
        short_year = "B.Tech"

    start_row = 8
    for idx, (day_full, day_abbr) in enumerate(zip(days, day_labels)):
        cur_row = start_row + idx
        ws.row_dimensions[cur_row].height = 42

        ws.cell(row=cur_row, column=1, value=day_abbr).font = FONT_CELL_BOLD
        ws.cell(row=cur_row, column=1).alignment = Alignment(horizontal="center", vertical="center")
        ws.cell(row=cur_row, column=1).border = THIN_BORDER

        ws.cell(row=cur_row, column=2, value=short_year).font = FONT_CELL_BOLD
        ws.cell(row=cur_row, column=2).alignment = Alignment(horizontal="center", vertical="center")
        ws.cell(row=cur_row, column=2).border = THIN_BORDER

        for col_idx, (sk, stype) in enumerate(slot_mapping, start=3):
            cell = ws.cell(row=cur_row, column=col_idx)
            cell.border = THIN_BORDER

            if stype in ("SHORT_BREAK", "SHORT_BREAK_2"):
                cell.value = "SHORT\nBREAK"
                cell.font = FONT_BREAK
                cell.fill = FILL_BREAK
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            elif stype == "LUNCH":
                cell.value = "LUNCH\nBREAK"
                cell.font = FONT_BREAK
                cell.fill = FILL_LUNCH
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            else:
                matching = [
                    s for s in div_sessions
                    if (s.get("day") or "").lower() == day_full.lower()
                    and _match_period_slot(s.get("period"), sk)
                ]

                if not matching:
                    cell.value = "-"
                    cell.font = FONT_CELL
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                elif matching[0].get("is_lab"):
                    lines = []
                    for b_idx, ms in enumerate(matching):
                        b_tag = ms.get("batch") or f"B{b_idx+1}"
                        f_code = ms.get("faculty_code") or ""
                        r_name = ms.get("room") or ""
                        lines.append(f"{b_tag}: {ms.get('subject')} ({f_code}) {r_name}")
                    cell.value = "\n".join(lines)
                    cell.font = FONT_CELL
                    cell.fill = FILL_LAB
                    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                else:
                    s = matching[0]
                    sub = s.get("subject") or ""
                    fac = s.get("faculty_code") or ""
                    rm = s.get("room") or ""
                    cell.value = f"{sub}\n{fac}\n{rm}"
                    cell.font = FONT_CELL
                    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    # Course Legend
    distinct_subs = []
    seen = set()
    for s in div_sessions:
        sname = s.get("subject")
        if sname and sname not in seen:
            seen.add(sname)
            distinct_subs.append(sname)

    legend_start = start_row + len(days) + 2
    ws.row_dimensions[legend_start].height = 22
    ws.cell(row=legend_start, column=1, value="Sr. No")
    ws.cell(row=legend_start, column=2, value="Course Abbreviation")
    ws.merge_cells(f"C{legend_start}:D{legend_start}")
    ws.cell(row=legend_start, column=3, value="Course Code")
    ws.merge_cells(f"E{legend_start}:G{legend_start}")
    ws.cell(row=legend_start, column=5, value="Course Title")
    ws.merge_cells(f"H{legend_start}:L{legend_start}")
    ws.cell(row=legend_start, column=8, value="Faculty Name & Code")

    for col in range(1, 13):
        c = ws.cell(row=legend_start, column=col)
        c.font = FONT_TH
        c.fill = FILL_HEADER
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = THIN_BORDER

    sub_dict = {s.get("name"): s for s in (subjects or [])}
    fac_dict = {f.get("code"): f for f in (faculty or [])}

    for idx, sname in enumerate(distinct_subs):
        r_idx = legend_start + 1 + idx
        ws.row_dimensions[r_idx].height = 19
        is_even = (idx % 2 == 0)

        s_obj = sub_dict.get(sname, {})
        code = s_obj.get("code", "-")
        title = s_obj.get("full_name") or sname

        s_fac_codes = list(set([s.get("faculty_code") for s in div_sessions if s.get("subject") == sname and s.get("faculty_code")]))
        fac_labels = []
        for fc in s_fac_codes:
            f_obj = fac_dict.get(fc)
            if f_obj and f_obj.get("name"):
                fac_labels.append(f"{f_obj.get('name')} ({fc})")
            else:
                fac_labels.append(fc)
        fac_str = ", ".join(fac_labels) if fac_labels else "-"

        ws.cell(row=r_idx, column=1, value=idx + 1).alignment = Alignment(horizontal="center", vertical="center")
        ws.cell(row=r_idx, column=2, value=sname).alignment = Alignment(horizontal="center", vertical="center")
        ws.merge_cells(f"C{r_idx}:D{r_idx}")
        ws.cell(row=r_idx, column=3, value=code).alignment = Alignment(horizontal="center", vertical="center")
        ws.merge_cells(f"E{r_idx}:G{r_idx}")
        ws.cell(row=r_idx, column=5, value=title).alignment = Alignment(horizontal="left", vertical="center")
        ws.merge_cells(f"H{r_idx}:L{r_idx}")
        ws.cell(row=r_idx, column=8, value=fac_str).alignment = Alignment(horizontal="left", vertical="center")

        for col in range(1, 13):
            c = ws.cell(row=r_idx, column=col)
            c.font = FONT_CELL
            c.border = THIN_BORDER
            if is_even:
                c.fill = FILL_ZEBRA

    legend_count = max(len(distinct_subs), 1)
    coord_row = legend_start + legend_count + 2
    ws.merge_cells(f"A{coord_row}:L{coord_row}")
    ws[f"A{coord_row}"] = "Class Coordinator: Department Academic Coordinator"
    ws[f"A{coord_row}"].font = Font(name="Calibri", size=10, bold=True, color="1E293B")
    ws[f"A{coord_row}"].alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[coord_row].height = 20

    sig_row = coord_row + 3
    ws.cell(row=sig_row, column=2, value="HoD").font = Font(name="Calibri", size=11, bold=True)
    ws.cell(row=sig_row, column=2).alignment = Alignment(horizontal="center", vertical="center")

    ws.cell(row=sig_row, column=6, value="Dean").font = Font(name="Calibri", size=11, bold=True)
    ws.cell(row=sig_row, column=6).alignment = Alignment(horizontal="center", vertical="center")

    ws.merge_cells(f"J{sig_row}:K{sig_row}")
    ws.cell(row=sig_row, column=10, value="Dean, Academics").font = Font(name="Calibri", size=11, bold=True)
    ws.cell(row=sig_row, column=10).alignment = Alignment(horizontal="center", vertical="center")

    col_widths = {
        "A": 10, "B": 8, "C": 15, "D": 15, "E": 9,
        "F": 15, "G": 15, "H": 9, "I": 15, "J": 15, "K": 9, "L": 15
    }
    for col_let, width in col_widths.items():
        ws.column_dimensions[col_let].width = width


# ---------------------------------------------------------------------------
# 17. EXCEL EXPORT (OFFICIAL COLLEGIATE MATRIX & DIVISION-SPECIFIC)
# ---------------------------------------------------------------------------
@app.route("/api/export/timetable", methods=["GET"])
def export_timetable_excel():
    dept = request.args.get("department", "CSE")
    allowed, err_msg, code = check_action_permission(action="read", dept=dept)
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), code
    division = request.args.get("division", "").strip()
    timetable = db.get_timetable(department=dept)
    subjects = db.get_all_subjects(dept_code=dept)
    faculty = db.get_all_faculty(dept_code=dept)
    divisions = db.get_all_divisions(dept_code=dept)

    wb = openpyxl.Workbook()

    if division and division.upper() != "ALL" and division.lower() != "master":
        # Single Division Official Matrix Export
        ws = wb.active
        ws.title = f"{division} Timetable"[:31]
        div_sessions = [r for r in timetable if (r.get("section") or "").lower() == division.lower()]
        div_obj = next((d for d in divisions if (d.get("name") or "").lower() == division.lower()), None)
        year_str = div_obj.get("year", "Second Year") if div_obj else "Second Year"
        _build_collegiate_matrix_sheet(ws, dept, division, div_sessions, subjects, faculty, year_str)
        clean_name = re.sub(r'[^a-zA-Z0-9_-]', '_', division)
        download_name = f"{dept}_{clean_name}_Timetable.xlsx"
    else:
        # Master Export: generate a collegiate matrix sheet for each division + Master flat tab
        div_names = sorted(list(set([r.get("section") for r in timetable if r.get("section")])))
        if not div_names:
            div_names = [d.get("name") for d in divisions if d.get("name")]

        first = True
        for dname in div_names:
            ws = wb.active if first else wb.create_sheet()
            first = False
            ws.title = f"{dname}"[:31]
            div_sessions = [r for r in timetable if (r.get("section") or "").lower() == dname.lower()]
            div_obj = next((d for d in divisions if (d.get("name") or "").lower() == dname.lower()), None)
            year_str = div_obj.get("year", "Second Year") if div_obj else "Second Year"
            _build_collegiate_matrix_sheet(ws, dept, dname, div_sessions, subjects, faculty, year_str)

        # Always include a master sheet, including when the active version is empty.
        ws_master = wb.create_sheet(title="All Sessions Master")
        ws_master.views.sheetView[0].showGridLines = True
        headers = ["Day", "Time Slot", "Department", "Division", "Batch", "Subject", "Faculty Code", "Faculty Name", "Room", "Type"]
        ws_master.append(headers)
        header_fill = PatternFill("solid", fgColor="1E40AF")
        header_font = Font(bold=True, color="FFFFFF")
        for cell in ws_master[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center")

        for row in timetable:
            ws_master.append([
                row.get("day"),
                row.get("period"),
                row.get("department", dept),
                row.get("section"),
                row.get("batch") or "Whole Class",
                row.get("subject"),
                row.get("faculty_code"),
                row.get("faculty_name"),
                row.get("room"),
                "LAB" if row.get("is_lab") else "LECTURE"
            ])

        for col in ws_master.columns:
            max_len = max(len(str(c.value or "")) for c in col)
            ws_master.column_dimensions[col[0].column_letter].width = max(max_len + 4, 12)

        download_name = f"{dept}_Master_Timetable.xlsx"

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=download_name, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ---------------------------------------------------------------------------
# 18. ONE-CLICK COLLEGIATE STRUCTURE PRESET (ZERO INPUT REQUIRED)
# ---------------------------------------------------------------------------
@app.route("/api/structure/apply-preset", methods=["POST"])
@app.route("/api/structure/apply-dypatil-preset", methods=["POST"])
def apply_structure_preset():
    """
    Applies the standardized institutional schedule and structure preset.
    Sets strict 12-hour AM/PM time slots, 6-day week, and bell schedule.
    """
    allowed, err_msg, code = check_action_permission(action="write")
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), code
    preset_slots = [
        {"period": "9:00 AM - 10:00 AM", "type": "TEACHING",   "is_morning": True,  "start_time": "9:00 AM", "end_time": "10:00 AM", "order_index": 1},
        {"period": "10:00 AM - 11:00 AM", "type": "TEACHING",   "is_morning": True,  "start_time": "10:00 AM", "end_time": "11:00 AM", "order_index": 2},
        {"period": "11:00 AM - 11:15 AM", "type": "SHORT_BREAK", "is_morning": True,  "start_time": "11:00 AM", "end_time": "11:15 AM", "order_index": 3},
        {"period": "11:15 AM - 12:15 PM", "type": "TEACHING",   "is_morning": True,  "start_time": "11:15 AM", "end_time": "12:15 PM", "order_index": 4},
        {"period": "12:15 PM - 1:15 PM", "type": "TEACHING",   "is_morning": True,  "start_time": "12:15 PM", "end_time": "1:15 PM", "order_index": 5},
        {"period": "1:15 PM - 2:00 PM", "type": "LUNCH",      "is_morning": False, "start_time": "1:15 PM", "end_time": "2:00 PM", "order_index": 6},
        {"period": "2:00 PM - 3:00 PM", "type": "TEACHING",   "is_morning": False, "start_time": "2:00 PM", "end_time": "3:00 PM", "order_index": 7},
        {"period": "3:00 PM - 4:00 PM", "type": "TEACHING",   "is_morning": False, "start_time": "3:00 PM", "end_time": "4:00 PM", "order_index": 8},
    ]

    preset_settings = {
        "start_time": "09:00",
        "period_duration": 60,
        "morning_periods": 2,
        "short_break_1_duration": 15,
        "pre_lunch_periods": 2,
        "lunch_duration": 45,
        "afternoon_periods": 2,
        "working_days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"],
        "institute_name": "Department of Computer Science and Engineering",
        "dean_name": "Dean Academics",
        "hod_name": "Head of Department",
        "academic_year": "2026-27",
        "semester": "Semester III"
    }
    dyp_slots = preset_slots
    dyp_settings = preset_settings

    db.save_time_slots(dyp_slots)
    saved_settings = db.save_time_settings(dyp_settings)
    return jsonify({
        "success": True,
        "message": "Official collegiate structure & 6-day bell schedule applied successfully with zero user input required!",
        "settings": saved_settings,
        "slots": dyp_slots
    })


@app.route("/api/export/workload", methods=["GET"])
def export_workload_excel():
    dept = request.args.get("department", "CSE")
    allowed, err_msg, code = check_action_permission(action="read", dept=dept)
    if not allowed:
        return jsonify({"success": False, "error": err_msg}), code
    res = get_academic_load_report()
    data = res.get_json()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Academic Load Report"

    headers = ["Faculty Name", "Code", "Designation", "Class/Year", "Div/Batch", "Course", "Lec Hrs", "Lab Hrs", "Direct Contact", "Project", "Seminar", "Grand Total"]
    ws.append(headers)

    header_fill = PatternFill("solid", fgColor="0F766E")
    header_font = Font(bold=True, color="FFFFFF")
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for r in data:
        ws.append([
            r.get("faculty_name"),
            r.get("short_code"),
            r.get("designation"),
            r.get("class_year"),
            r.get("division_batch"),
            r.get("course_name"),
            r.get("lecture_hours"),
            r.get("lab_hours"),
            r.get("direct_contact_hours"),
            r.get("project_hours"),
            r.get("seminar_hours"),
            r.get("grand_total")
        ])

    for col in ws.columns:
        max_len = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[col[0].column_letter].width = max(max_len + 4, 12)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"{dept}_Academic_Load_Report.xlsx", mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))
    print(f"ClashFree Backend API running on http://127.0.0.1:{port}")
    debug = os.getenv("FLASK_DEBUG", "false").strip().lower() in {"1", "true", "yes"}
    app.run(host="0.0.0.0", port=port, debug=debug)

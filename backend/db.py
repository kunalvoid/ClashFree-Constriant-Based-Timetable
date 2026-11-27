# backend/db.py
# Handles database storage for ClashFree:
# 1. Supabase PostgreSQL when SUPABASE_URL and SUPABASE_KEY are provided.
# 2. Resilient local fallback store (data_store.json) for extended schema
#    attributes or if tables haven't been run in Supabase SQL editor yet.

import os
import json
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv
import auth

root_dir = Path(__file__).resolve().parent.parent
load_dotenv(dotenv_path=root_dir / ".env")
load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "")

_client = None

STORE_FILE = Path(__file__).resolve().parent / "data_store.json"

DEFAULT_STORE = {
    "departments": [
        {"id": 1, "code": "CSE", "name": "Computer Science and Engineering"},
        {"id": 2, "code": "E&TC", "name": "Electronics & Telecommunication Engineering"},
        {"id": 3, "code": "MECH", "name": "Mechanical Engineering"}
    ],
    "academic_structure": [
        {"id": 1, "department_code": "CSE", "degree": "B.Tech", "year": "Second Year", "semester": "Semester III", "academic_year": "2026-2027"},
        {"id": 2, "department_code": "E&TC", "degree": "B.Tech", "year": "Second Year", "semester": "Semester III", "academic_year": "2026-2027"}
    ],
    "divisions": [
        {"id": 1, "department_code": "CSE", "degree": "B.Tech", "year": "Second Year", "semester": "Semester III", "name": "Division A", "code": "CSE-A", "strength": 75},
        {"id": 2, "department_code": "CSE", "degree": "B.Tech", "year": "Second Year", "semester": "Semester III", "name": "Division B", "code": "CSE-B", "strength": 72}
    ],
    "batches": [
        {"id": 1, "division_name": "Division A", "name": "A1", "strength": 38},
        {"id": 2, "division_name": "Division A", "name": "A2", "strength": 37},
        {"id": 3, "division_name": "Division B", "name": "B1", "strength": 36},
        {"id": 4, "division_name": "Division B", "name": "B2", "strength": 36}
    ],
    "sections": [
        {"id": 1, "name": "CSE-A", "strength": 75, "department": "CSE"},
        {"id": 2, "name": "CSE-B", "strength": 72, "department": "CSE"}
    ],
    "rooms": [
        {"id": 1, "name": "CR-01", "type": "Classroom", "capacity": 80, "department": "CSE", "lab_type": "", "num_pcs": 0, "equipment": "Projector, Audio", "is_reserved": False, "reservation_reason": ""},
        {"id": 2, "name": "CR-02", "type": "Classroom", "capacity": 80, "department": "CSE", "lab_type": "", "num_pcs": 0, "equipment": "Projector, Smartboard", "is_reserved": False, "reservation_reason": ""},
        {"id": 3, "name": "CR-03", "type": "Classroom", "capacity": 75, "department": "CSE", "lab_type": "", "num_pcs": 0, "equipment": "Projector", "is_reserved": False, "reservation_reason": ""},
        {"id": 4, "name": "CR-04", "type": "Classroom", "capacity": 80, "department": "CSE", "lab_type": "", "num_pcs": 0, "equipment": "Projector", "is_reserved": False, "reservation_reason": ""},
        {"id": 5, "name": "CR-05", "type": "Classroom", "capacity": 80, "department": "CSE", "lab_type": "", "num_pcs": 0, "equipment": "Projector", "is_reserved": True, "reservation_reason": "Reserved for HOD Seminar / Electives"},
        {"id": 6, "name": "LAB-01", "type": "Lab", "capacity": 40, "department": "CSE", "lab_type": "Computer Lab", "num_pcs": 40, "equipment": "40 PCs, High-Speed LAN", "is_reserved": False, "reservation_reason": ""},
        {"id": 7, "name": "LAB-02", "type": "Lab", "capacity": 40, "department": "CSE", "lab_type": "Computer Lab", "num_pcs": 40, "equipment": "40 PCs, Linux OS", "is_reserved": False, "reservation_reason": ""},
        {"id": 8, "name": "LAB-03", "type": "Lab", "capacity": 40, "department": "CSE", "lab_type": "Computer Lab", "num_pcs": 40, "equipment": "40 PCs, Database Server", "is_reserved": False, "reservation_reason": ""},
        {"id": 9, "name": "LAB-04", "type": "Lab", "capacity": 40, "department": "CSE", "lab_type": "Computer Lab", "num_pcs": 40, "equipment": "40 PCs, AI Workstations", "is_reserved": True, "reservation_reason": "Reserved for Research / Project Work"},
        {"id": 10, "name": "CR-11", "type": "Classroom", "capacity": 70, "department": "E&TC", "lab_type": "", "num_pcs": 0, "equipment": "Projector", "is_reserved": False, "reservation_reason": ""},
        {"id": 11, "name": "LAB-05", "type": "Lab", "capacity": 40, "department": "E&TC", "lab_type": "Electronics Lab", "num_pcs": 20, "equipment": "DSO, Function Generators", "is_reserved": False, "reservation_reason": ""}
    ],
    "resource_config": [
        {"id": 1, "department": "CSE", "reserved_classrooms_count": 1, "reserved_labs_count": 1, "student_pc_ratio": "1:1"},
        {"id": 2, "department": "E&TC", "reserved_classrooms_count": 1, "reserved_labs_count": 0, "student_pc_ratio": "1:1"}
    ],
    "faculty": [
        {"id": 1, "name": "Mr. Vishal H. Pundikar", "code": "VHP", "designation": "Assistant Professor", "department": "CSE", "subjects": ["DSA", "DS Lab"], "available_from": "09:00", "available_to": "17:00", "preferred_time": "Morning", "blocked_slots": [], "max_load": 18},
        {"id": 2, "name": "Dr. Vikas L. Bhise", "code": "VLB", "designation": "Associate Professor", "department": "CSE", "subjects": ["DS Lab", "DBMS"], "available_from": "09:00", "available_to": "17:00", "preferred_time": "Morning", "blocked_slots": [], "max_load": 18},
        {"id": 3, "name": "Dr. Amit R. Sharma", "code": "ARS", "designation": "Professor & HOD", "department": "CSE", "subjects": ["TOC", "Maths"], "available_from": "09:00", "available_to": "13:00", "preferred_time": "Morning", "blocked_slots": ["Friday 2:00 PM - 3:00 PM"], "max_load": 12},
        {"id": 4, "name": "Mrs. Sneha P. Desai", "code": "SPD", "designation": "Assistant Professor", "department": "CSE", "subjects": ["OS", "CN"], "available_from": "11:00", "available_to": "17:00", "preferred_time": "Afternoon", "blocked_slots": [], "max_load": 18},
        {"id": 5, "name": "Mr. Rahul K. Mehta", "code": "RKM", "designation": "Assistant Professor", "department": "CSE", "subjects": ["OS", "TOC"], "available_from": "09:00", "available_to": "17:00", "preferred_time": "Any", "blocked_slots": [], "max_load": 18},
        {"id": 6, "name": "Ms. Priya S. Joshi", "code": "PSJ", "designation": "Assistant Professor", "department": "CSE", "subjects": ["DBMS", "CN"], "available_from": "09:00", "available_to": "15:00", "preferred_time": "Morning", "blocked_slots": [], "max_load": 16}
    ],
    "subjects": [
        {"id": 1, "name": "DSA", "code": "CS301", "department": "CSE", "year": "Second Year", "semester": "Semester III", "lectures_per_week": 4, "labs_per_week": 0, "requires_lab": False, "lab_type": "", "student_pc_ratio": 1.0},
        {"id": 2, "name": "DS Lab", "code": "CS302L", "department": "CSE", "year": "Second Year", "semester": "Semester III", "lectures_per_week": 0, "labs_per_week": 2, "requires_lab": True, "lab_type": "Computer Lab", "student_pc_ratio": 1.0},
        {"id": 3, "name": "DBMS", "code": "CS303", "department": "CSE", "year": "Second Year", "semester": "Semester III", "lectures_per_week": 3, "labs_per_week": 0, "requires_lab": False, "lab_type": "", "student_pc_ratio": 1.0},
        {"id": 4, "name": "OS", "code": "CS304", "department": "CSE", "year": "Second Year", "semester": "Semester III", "lectures_per_week": 3, "labs_per_week": 0, "requires_lab": False, "lab_type": "", "student_pc_ratio": 1.0},
        {"id": 5, "name": "CN", "code": "CS305", "department": "CSE", "year": "Second Year", "semester": "Semester III", "lectures_per_week": 3, "labs_per_week": 0, "requires_lab": False, "lab_type": "", "student_pc_ratio": 1.0},
        {"id": 6, "name": "Maths", "code": "CS306", "department": "CSE", "year": "Second Year", "semester": "Semester III", "lectures_per_week": 3, "labs_per_week": 0, "requires_lab": False, "lab_type": "", "student_pc_ratio": 1.0},
        {"id": 7, "name": "TOC", "code": "CS307", "department": "CSE", "year": "Second Year", "semester": "Semester III", "lectures_per_week": 3, "labs_per_week": 0, "requires_lab": False, "lab_type": "", "student_pc_ratio": 1.0}
    ],
    "time_slots": [
        {"period": "9:00 AM - 10:00 AM", "type": "TEACHING",   "is_morning": True,  "start_time": "9:00 AM", "end_time": "10:00 AM", "order_index": 1},
        {"period": "10:00 AM - 11:00 AM", "type": "TEACHING",   "is_morning": True,  "start_time": "10:00 AM", "end_time": "11:00 AM", "order_index": 2},
        {"period": "11:00 AM - 11:15 AM", "type": "SHORT_BREAK", "is_morning": True,  "start_time": "11:00 AM", "end_time": "11:15 AM", "order_index": 3},
        {"period": "11:15 AM - 12:15 PM", "type": "TEACHING",   "is_morning": True,  "start_time": "11:15 AM", "end_time": "12:15 PM", "order_index": 4},
        {"period": "12:15 PM - 1:15 PM", "type": "TEACHING",   "is_morning": True,  "start_time": "12:15 PM", "end_time": "1:15 PM", "order_index": 5},
        {"period": "1:15 PM - 2:00 PM", "type": "LUNCH",      "is_morning": False, "start_time": "1:15 PM", "end_time": "2:00 PM", "order_index": 6},
        {"period": "2:00 PM - 3:00 PM", "type": "TEACHING",   "is_morning": False, "start_time": "2:00 PM", "end_time": "3:00 PM", "order_index": 7},
        {"period": "3:00 PM - 4:00 PM", "type": "TEACHING",   "is_morning": False, "start_time": "3:00 PM", "end_time": "4:00 PM", "order_index": 8}
    ],
    "timetable_versions": [
        {"id": 1, "version_number": 1, "name": "Version 1 (Initial)", "academic_year": "2026-2027", "semester": "Semester III", "department": "CSE", "description": "Baseline generated schedule", "is_active": True, "created_by": "HOD CSE"}
    ],
    "timetable": [],
    "resource_sharing_requests": [
        {
            "id": 1,
            "resource_name": "CR-03",
            "day": "Monday",
            "period": "2:00 PM - 3:00 PM",
            "owner_department": "CSE",
            "requesting_department": "E&TC",
            "reason": "Guest lecture on Embedded Systems",
            "status": "APPROVED",
            "requested_by": "E&TC Coordinator",
            "reviewed_by": "HOD CSE"
        }
    ]
}

def _load_local_store():
    if not STORE_FILE.exists():
        new_store = dict(DEFAULT_STORE)
        auth.ensure_seed_auth_data(new_store)
        _save_local_store(new_store)
        return new_store
    try:
        with open(STORE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            # Ensure all keys exist
            for k, v in DEFAULT_STORE.items():
                if k not in data or (isinstance(data[k], list) and not data[k] and v):
                    data[k] = v
            auth.ensure_seed_auth_data(data)
            return data
    except Exception:
        fallback = dict(DEFAULT_STORE)
        auth.ensure_seed_auth_data(fallback)
        return fallback

def _save_local_store(data):
    try:
        with open(STORE_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        print(f"Error saving local store: {e}")

_memory_store = _load_local_store()

def is_configured() -> bool:
    """Check if valid Supabase credentials exist."""
    return bool(
        SUPABASE_URL 
        and SUPABASE_KEY 
        and not SUPABASE_URL.startswith("https://your-project")
        and not SUPABASE_KEY.startswith("your-")
    )

_last_network_check = 0
_network_is_online = None

def is_network_online():
    global _last_network_check, _network_is_online
    import time, socket
    from urllib.parse import urlparse
    now = time.time()
    if _network_is_online is not None and (now - _last_network_check) < 30:
        return _network_is_online
    _last_network_check = now
    try:
        host = urlparse(SUPABASE_URL).hostname
        if host:
            socket.setdefaulttimeout(0.5)
            socket.getaddrinfo(host, 443)
            _network_is_online = True
            return True
    except Exception:
        pass
    _network_is_online = False
    return False

REQUIRE_SUPABASE = os.getenv("REQUIRE_SUPABASE", "").lower() in ("1", "true", "yes")

def get_client():
    global _client
    if not is_configured() or not is_network_online():
        if REQUIRE_SUPABASE:
            raise RuntimeError("REQUIRE_SUPABASE is enabled, but Supabase is not configured or unreachable.")
        return None
    if _client is None:
        try:
            from supabase import create_client
            _client = create_client(SUPABASE_URL, SUPABASE_KEY)
        except Exception as exc:
            if REQUIRE_SUPABASE:
                raise RuntimeError(f"Failed to initialize Supabase client: {exc}") from exc
            _client = None
    return _client

# ---------------------------------------------------------------------------
# DEPARTMENTS
# ---------------------------------------------------------------------------
def get_all_departments():
    client = get_client()
    raw = []
    if client:
        try:
            res = client.table("departments").select("*").order("code").execute()
            if res.data:
                raw = res.data
        except Exception:
            pass
    if not raw:
        raw = _memory_store.get("departments", DEFAULT_STORE.get("departments", []))

    seen = set()
    unique = []
    for d in raw:
        code = (d.get("code") or "").strip().upper()
        if code and code not in seen:
            seen.add(code)
            unique.append(d)
    return unique

def upsert_department(record: dict):
    client = get_client()
    if client:
        try:
            res = client.table("departments").upsert(record).execute()
            if res.data:
                record = res.data[0]
        except Exception:
            pass
    depts = _memory_store.setdefault("departments", [])
    dept_code = (record.get("code") or "").strip().upper()
    for idx, d in enumerate(depts):
        if (record.get("id") and d.get("id") == record["id"]) or (dept_code and (d.get("code") or "").strip().upper() == dept_code):
            record["id"] = d.get("id", record.get("id"))
            depts[idx] = record
            break
    else:
        if "id" not in record or not record["id"]:
            record["id"] = max([d.get("id", 0) for d in depts] or [0]) + 1
        depts.append(record)
    _save_local_store(_memory_store)
    return record

def delete_department(dept_id: int):
    client = get_client()
    if client:
        try:
            client.table("departments").delete().eq("id", dept_id).execute()
        except Exception:
            pass
    _memory_store["departments"] = [d for d in _memory_store.get("departments", []) if d.get("id") != dept_id]
    _save_local_store(_memory_store)

# ---------------------------------------------------------------------------
# ACADEMIC STRUCTURE
# ---------------------------------------------------------------------------
def get_academic_structure(dept_code="CSE"):
    client = get_client()
    if client:
        try:
            q = client.table("academic_structure").select("*")
            if dept_code:
                q = q.eq("department_code", dept_code)
            res = q.execute()
            if res.data:
                return res.data
        except Exception:
            pass
    items = _memory_store.get("academic_structure", [])
    if dept_code:
        return [i for i in items if i.get("department_code") == dept_code]
    return items

def upsert_academic_structure(record: dict):
    client = get_client()
    if client:
        try:
            client.table("academic_structure").upsert(record).execute()
        except Exception:
            pass
    structs = _memory_store.setdefault("academic_structure", [])
    if "id" not in record or not record["id"]:
        record["id"] = max([s.get("id", 0) for s in structs] or [0]) + 1
        structs.append(record)
    else:
        for idx, s in enumerate(structs):
            if s.get("id") == record["id"]:
                structs[idx] = record
                break
        else:
            structs.append(record)
    _save_local_store(_memory_store)
    return record

# ---------------------------------------------------------------------------
# DIVISIONS & SECTIONS
# ---------------------------------------------------------------------------
def get_all_divisions(dept_code=None):
    client = get_client()
    if client:
        try:
            q = client.table("divisions").select("*").order("name")
            if dept_code:
                q = q.eq("department_code", dept_code)
            res = q.execute()
            if res.data:
                return res.data
        except Exception:
            pass
    divs = _memory_store.get("divisions", [])
    if dept_code:
        return [d for d in divs if d.get("department_code") == dept_code]
    return divs

def upsert_division(record: dict):
    client = get_client()
    if client:
        try:
            client.table("divisions").upsert(record).execute()
        except Exception:
            pass
    divs = _memory_store.setdefault("divisions", [])
    if "id" not in record or not record["id"]:
        record["id"] = max([d.get("id", 0) for d in divs] or [0]) + 1
        divs.append(record)
    else:
        for idx, d in enumerate(divs):
            if d.get("id") == record["id"]:
                divs[idx] = record
                break
        else:
            divs.append(record)
    
    # Also sync to sections table for backward compatibility
    upsert_section({"name": record.get("name"), "strength": record.get("strength", 60), "department": record.get("department_code", "CSE")})
    _save_local_store(_memory_store)
    return record

def insert_divisions(division_list: list, dept_code: str = None):
    client = get_client()
    if client:
        try:
            if dept_code:
                client.table("divisions").delete().eq("department_code", dept_code).execute()
            else:
                client.table("divisions").delete().neq("id", 0).execute()
            if division_list:
                client.table("divisions").insert(division_list).execute()
        except Exception:
            pass

    existing = _memory_store.get("divisions", [])
    if dept_code:
        # Retain divisions of other departments
        retained = [d for d in existing if d.get("department_code") != dept_code and d.get("department") != dept_code]
    else:
        retained = []

    max_id = max([d.get("id", 0) for d in retained] or [0])
    for idx, d in enumerate(division_list):
        if dept_code and not d.get("department_code"):
            d["department_code"] = dept_code
        if "id" not in d or not d["id"]:
            max_id += 1
            d["id"] = max_id
        retained.append(d)

    _memory_store["divisions"] = retained
    _save_local_store(_memory_store)

def delete_division(div_id: int):
    client = get_client()
    if client:
        try:
            client.table("divisions").delete().eq("id", div_id).execute()
        except Exception:
            pass
    _memory_store["divisions"] = [d for d in _memory_store.get("divisions", []) if d.get("id") != div_id]
    _save_local_store(_memory_store)

# ---------------------------------------------------------------------------
# BATCHES
# ---------------------------------------------------------------------------
def get_all_batches(division_name=None, department_code=None):
    client = get_client()
    if client:
        try:
            q = client.table("batches").select("*").order("name")
            if division_name:
                q = q.eq("division_name", division_name)
            if department_code:
                q = q.eq("department_code", department_code)
            res = q.execute()
            if res.data is not None:
                return res.data
        except Exception:
            pass
    batches = _memory_store.get("batches", [])
    if division_name:
        batches = [b for b in batches if b.get("division_name") == division_name]
    if department_code:
        divisions = _memory_store.get("divisions", [])

        def belongs_to_department(batch):
            stored_department = batch.get("department_code")
            if stored_department:
                return stored_department == department_code
            # Legacy JSON rows may be scoped only by division name. Infer ownership
            # only when that name maps to one department; ambiguous rows stay hidden.
            owners = {
                d.get("department_code") or d.get("department")
                for d in divisions
                if d.get("name") == batch.get("division_name")
                and (d.get("department_code") or d.get("department"))
            }
            return owners == {department_code}

        batches = [b for b in batches if belongs_to_department(b)]
    return batches

def upsert_batch(record: dict):
    client = get_client()
    if client:
        try:
            client.table("batches").upsert(record).execute()
        except Exception:
            pass
    batches = _memory_store.setdefault("batches", [])
    if "id" not in record or not record["id"]:
        record["id"] = max([b.get("id", 0) for b in batches] or [0]) + 1
        batches.append(record)
    else:
        for idx, b in enumerate(batches):
            if b.get("id") == record["id"]:
                batches[idx] = record
                break
        else:
            batches.append(record)
    _save_local_store(_memory_store)
    return record

def insert_batches(batch_list: list, dept_code: str = None):
    client = get_client()
    if client:
        try:
            if dept_code:
                client.table("batches").delete().eq("department_code", dept_code).execute()
            else:
                client.table("batches").delete().neq("id", 0).execute()
            if batch_list:
                client.table("batches").insert(batch_list).execute()
        except Exception:
            pass

    existing = _memory_store.get("batches", [])
    if dept_code:
        retained = [b for b in existing if b.get("department_code") != dept_code]
    else:
        retained = []

    max_id = max([b.get("id", 0) for b in retained] or [0])
    for idx, b in enumerate(batch_list):
        if dept_code and not b.get("department_code"):
            b["department_code"] = dept_code
        if "id" not in b or not b["id"]:
            max_id += 1
            b["id"] = max_id
        retained.append(b)

    _memory_store["batches"] = retained
    _save_local_store(_memory_store)

def delete_batch(batch_id: int):
    client = get_client()
    if client:
        try:
            client.table("batches").delete().eq("id", batch_id).execute()
        except Exception:
            pass
    _memory_store["batches"] = [b for b in _memory_store.get("batches", []) if b.get("id") != batch_id]
    _save_local_store(_memory_store)

# ---------------------------------------------------------------------------
# SECTIONS (BACKWARD COMPATIBILITY)
# ---------------------------------------------------------------------------
def get_all_sections():
    client = get_client()
    if client:
        try:
            res = client.table("sections").select("*").order("name").execute()
            if res.data:
                return res.data
        except Exception:
            pass
    return _memory_store.get("sections", [])

def insert_sections(section_list: list):
    client = get_client()
    if client:
        try:
            client.table("sections").delete().neq("id", 0).execute()
            if section_list:
                cleaned = [{"name": s.get("name"), "strength": s.get("strength", 60)} for s in section_list]
                client.table("sections").insert(cleaned).execute()
        except Exception:
            pass
    _memory_store["sections"] = list(section_list)
    _save_local_store(_memory_store)

def upsert_section(record: dict):
    client = get_client()
    if client:
        try:
            cleaned = {"name": record.get("name"), "strength": record.get("strength", 60)}
            if "id" in record and record["id"]:
                cleaned["id"] = record["id"]
            client.table("sections").upsert(cleaned).execute()
        except Exception:
            pass
    secs = _memory_store.setdefault("sections", [])
    for idx, s in enumerate(secs):
        if s.get("name") == record.get("name"):
            secs[idx] = record
            break
    else:
        if "id" not in record or not record["id"]:
            record["id"] = max([s.get("id", 0) for s in secs] or [0]) + 1
        secs.append(record)
    _save_local_store(_memory_store)

def delete_section(sec_id: int):
    client = get_client()
    if client:
        try:
            client.table("sections").delete().eq("id", sec_id).execute()
        except Exception:
            pass
    _memory_store["sections"] = [s for s in _memory_store.get("sections", []) if s.get("id") != sec_id]
    _save_local_store(_memory_store)

# ---------------------------------------------------------------------------
# ROOMS & RESOURCES
# ---------------------------------------------------------------------------
def get_all_rooms(dept_code=None):
    client = get_client()
    supa_rooms = []
    if client:
        try:
            res = client.table("rooms").select("*").order("name").execute()
            supa_rooms = res.data or []
        except Exception:
            pass

    # Merge Supabase rooms with local metadata store
    local_rooms = {r["name"]: r for r in _memory_store.get("rooms", [])}
    merged = []
    
    if supa_rooms:
        for sr in supa_rooms:
            name = sr.get("name")
            extra = local_rooms.get(name, {})
            is_reserved = sr.get("is_reserved", extra.get("is_reserved", False))
            # is_active is the inverse of is_reserved; also check local store override
            is_active_local = extra.get("is_active")
            if is_active_local is not None:
                is_active = is_active_local
            else:
                is_active = not is_reserved
            item = {
                "id": sr.get("id"),
                "name": name,
                "type": sr.get("type", "Classroom"),
                "capacity": sr.get("capacity", 60),
                "department": sr.get("department") or extra.get("department", "CSE"),
                "lab_type": sr.get("lab_type") or extra.get("lab_type", "Computer Lab" if sr.get("type") == "Lab" else ""),
                "num_pcs": sr.get("num_pcs") if sr.get("num_pcs") is not None else extra.get("num_pcs", 35 if sr.get("type") == "Lab" else 0),
                "equipment": sr.get("equipment") or extra.get("equipment", "Projector, LAN"),
                "is_reserved": is_reserved,
                "is_active": is_active,
                "reservation_reason": sr.get("reservation_reason") or extra.get("reservation_reason", ""),
                "is_shared": extra.get("is_shared", False)  # College shared resource flag
            }
            merged.append(item)
    else:
        merged = list(_memory_store.get("rooms", []))

    if dept_code:
        # Include department-specific rooms plus globally shared college resources
        return [r for r in merged if r.get("department") == dept_code or r.get("is_shared") or r.get("department") == "COLLEGE"]
    return merged

def upsert_room(record: dict):
    client = get_client()
    if client:
        try:
            # First try with all columns
            client.table("rooms").upsert(record).execute()
        except Exception:
            try:
                # Fallback to core columns if extra columns not in Supabase schema yet
                core_record = {
                    "name": record.get("name"),
                    "type": record.get("type"),
                    "capacity": record.get("capacity", 60)
                }
                if "id" in record and record["id"]:
                    core_record["id"] = record["id"]
                client.table("rooms").upsert(core_record).execute()
            except Exception as e:
                print(f"Supabase upsert room error: {e}")

    rooms = _memory_store.setdefault("rooms", [])
    if "id" not in record or not record["id"]:
        record["id"] = max([r.get("id", 0) for r in rooms] or [0]) + 1
        rooms.append(record)
    else:
        for idx, r in enumerate(rooms):
            if r.get("id") == record["id"] or r.get("name") == record.get("name"):
                rooms[idx] = record
                break
        else:
            rooms.append(record)
    _save_local_store(_memory_store)
    return record

def insert_rooms(room_list: list, dept_code: str = None):
    client = get_client()
    if client:
        try:
            if dept_code:
                client.table("rooms").delete().eq("department", dept_code).execute()
            else:
                client.table("rooms").delete().neq("id", 0).execute()
            cleaned = []
            for r in room_list:
                cleaned.append({
                    "name": r.get("name"),
                    "type": r.get("type", "Classroom"),
                    "capacity": r.get("capacity", 60),
                    "department": r.get("department") or dept_code or "CSE"
                })
            client.table("rooms").insert(cleaned).execute()
        except Exception as e:
            print(f"Supabase insert rooms error: {e}")

    existing = _memory_store.get("rooms", [])
    if dept_code:
        # Retain other department rooms and shared college resources
        retained = [r for r in existing if r.get("department") != dept_code and not r.get("is_shared")]
    else:
        retained = []

    max_id = max([r.get("id", 0) for r in retained] or [0])
    for idx, r in enumerate(room_list):
        if dept_code and not r.get("department"):
            r["department"] = dept_code
        if "id" not in r or not r["id"]:
            max_id += 1
            r["id"] = max_id
        retained.append(r)

    _memory_store["rooms"] = retained
    _save_local_store(_memory_store)

def delete_room(room_id: int):
    client = get_client()
    if client:
        try:
            client.table("rooms").delete().eq("id", room_id).execute()
        except Exception:
            pass
    _memory_store["rooms"] = [r for r in _memory_store.get("rooms", []) if r.get("id") != room_id]
    _save_local_store(_memory_store)

# ---------------------------------------------------------------------------
# RESOURCE CONFIGURATION & RESERVATION (HOD REQUIREMENT)
# ---------------------------------------------------------------------------
def get_resource_config(dept_code="CSE"):
    client = get_client()
    if client:
        try:
            res = client.table("resource_config").select("*").eq("department", dept_code).execute()
            if res.data:
                return res.data[0]
        except Exception:
            pass
    configs = _memory_store.get("resource_config", [])
    for c in configs:
        if c.get("department") == dept_code:
            return c
    default_cfg = {
        "department": dept_code,
        "reserved_classrooms_count": 1,
        "reserved_labs_count": 1,
        "student_pc_ratio": "1:1"
    }
    configs.append(default_cfg)
    _save_local_store(_memory_store)
    return default_cfg

def upsert_resource_config(record: dict):
    client = get_client()
    if client:
        try:
            client.table("resource_config").upsert(record).execute()
        except Exception:
            pass
    configs = _memory_store.setdefault("resource_config", [])
    for idx, c in enumerate(configs):
        if c.get("department") == record.get("department"):
            configs[idx] = record
            break
    else:
        if "id" not in record:
            record["id"] = len(configs) + 1
        configs.append(record)
    _save_local_store(_memory_store)
    return record

# ---------------------------------------------------------------------------
# FACULTY
# ---------------------------------------------------------------------------
def get_all_faculty(dept_code=None):
    client = get_client()
    supa_fac = []
    if client:
        try:
            res = client.table("faculty").select("*").order("name").execute()
            supa_fac = res.data or []
        except Exception:
            pass

    local_fac = {f.get("code") or f.get("name"): f for f in _memory_store.get("faculty", [])}
    merged = []
    
    if supa_fac:
        for sf in supa_fac:
            code = sf.get("code")
            extra = local_fac.get(code, local_fac.get(sf.get("name"), {}))
            merged.append({
                "id": sf.get("id"),
                "name": sf.get("name"),
                "code": sf.get("code") or extra.get("code", "FAC"),
                "designation": sf.get("designation") or extra.get("designation", "Assistant Professor"),
                "department": sf.get("department") or extra.get("department", "CSE"),
                "subjects": sf.get("subjects") or extra.get("subjects", []),
                "available_from": sf.get("available_from") or extra.get("available_from", "09:00"),
                "available_to": sf.get("available_to") or extra.get("available_to", "17:00"),
                "availability": extra.get("availability") or sf.get("availability", ""),  # Rich string e.g. "Mon-Fri 9:00 AM-4:00 PM"
                "preferred_time": sf.get("preferred_time") or extra.get("preferred_time", "Any"),
                "preference": extra.get("preference") or sf.get("preferred_time", "Any"),  # Alias
                "blocked_slots": sf.get("blocked_slots") or extra.get("blocked_slots", []),
                "max_load": sf.get("max_load") or extra.get("max_load", 20)
            })
    else:
        merged = list(_memory_store.get("faculty", []))

    if dept_code:
        return [f for f in merged if f.get("department") == dept_code]
    return merged

def upsert_faculty(record: dict):
    client = get_client()
    if client:
        try:
            client.table("faculty").upsert(record).execute()
        except Exception:
            try:
                # Core columns fallback
                core = {
                    "name": record.get("name"),
                    "code": record.get("code"),
                    "subjects": record.get("subjects", []),
                    "available_from": record.get("available_from", "09:00"),
                    "available_to": record.get("available_to", "17:00"),
                    "preferred_time": record.get("preferred_time", "Any"),
                    "max_load": record.get("max_load", 20)
                }
                if "id" in record and record["id"]:
                    core["id"] = record["id"]
                client.table("faculty").upsert(core).execute()
            except Exception as e:
                print(f"Supabase upsert faculty error: {e}")

    fac = _memory_store.setdefault("faculty", [])
    if "id" not in record or not record["id"]:
        record["id"] = max([f.get("id", 0) for f in fac] or [0]) + 1
        fac.append(record)
    else:
        for idx, f in enumerate(fac):
            if f.get("id") == record["id"] or f.get("code") == record.get("code"):
                fac[idx] = record
                break
        else:
            fac.append(record)
    _save_local_store(_memory_store)
    return record

def insert_faculty(faculty_list: list, dept_code: str = None):
    client = get_client()
    if client:
        try:
            if dept_code:
                client.table("faculty").delete().eq("department", dept_code).execute()
            else:
                client.table("faculty").delete().neq("id", 0).execute()
            cleaned = []
            for f in faculty_list:
                cleaned.append({
                    "name": f.get("name"),
                    "code": f.get("code"),
                    "department": f.get("department") or dept_code or "CSE",
                    "subjects": f.get("subjects", []),
                    "available_from": f.get("available_from", "09:00"),
                    "available_to": f.get("available_to", "17:00"),
                    "preferred_time": f.get("preferred_time", "Any"),
                    "max_load": f.get("max_load", 20)
                })
            client.table("faculty").insert(cleaned).execute()
        except Exception as e:
            print(f"Supabase insert faculty error: {e}")

    existing = _memory_store.get("faculty", [])
    if dept_code:
        retained = [f for f in existing if f.get("department") != dept_code]
    else:
        retained = []

    max_id = max([f.get("id", 0) for f in retained] or [0])
    for idx, f in enumerate(faculty_list):
        if dept_code and not f.get("department"):
            f["department"] = dept_code
        if "id" not in f or not f["id"]:
            max_id += 1
            f["id"] = max_id
        retained.append(f)

    _memory_store["faculty"] = retained
    _save_local_store(_memory_store)

def delete_faculty(faculty_id: int):
    client = get_client()
    if client:
        try:
            client.table("faculty").delete().eq("id", faculty_id).execute()
        except Exception:
            pass
    _memory_store["faculty"] = [f for f in _memory_store.get("faculty", []) if f.get("id") != faculty_id]
    _save_local_store(_memory_store)

# ---------------------------------------------------------------------------
# SUBJECTS
# ---------------------------------------------------------------------------
def get_all_subjects(dept_code=None):
    client = get_client()
    supa_sub = []
    if client:
        try:
            res = client.table("subjects").select("*").order("name").execute()
            supa_sub = res.data or []
        except Exception:
            pass

    local_sub = {s["name"]: s for s in _memory_store.get("subjects", [])}
    merged = []
    
    if supa_sub:
        for ss in supa_sub:
            name = ss.get("name")
            extra = local_sub.get(name, {})
            merged.append({
                "id": ss.get("id"),
                "name": name,
                "code": ss.get("code") or extra.get("code", ""),
                "department": ss.get("department") or extra.get("department", "CSE"),
                "year": ss.get("year") or extra.get("year", "Second Year"),
                "semester": ss.get("semester") or extra.get("semester", "Semester III"),
                "lectures_per_week": ss.get("lectures_per_week", 3),
                "labs_per_week": ss.get("labs_per_week", 0),
                "requires_lab": ss.get("requires_lab", False),
                "lab_type": ss.get("lab_type") or extra.get("lab_type", "Computer Lab" if ss.get("requires_lab") else ""),
                "student_pc_ratio": ss.get("student_pc_ratio", extra.get("student_pc_ratio", 1.0))
            })
    else:
        merged = list(_memory_store.get("subjects", []))

    if dept_code:
        return [s for s in merged if s.get("department") == dept_code]
    return merged

def upsert_subject(record: dict):
    client = get_client()
    if client:
        try:
            client.table("subjects").upsert(record).execute()
        except Exception:
            try:
                core = {
                    "name": record.get("name"),
                    "code": record.get("code"),
                    "lectures_per_week": record.get("lectures_per_week", 3),
                    "labs_per_week": record.get("labs_per_week", 0),
                    "requires_lab": record.get("requires_lab", False)
                }
                if "id" in record and record["id"]:
                    core["id"] = record["id"]
                client.table("subjects").upsert(core).execute()
            except Exception as e:
                print(f"Supabase upsert subject error: {e}")

    subs = _memory_store.setdefault("subjects", [])
    if "id" not in record or not record["id"]:
        record["id"] = max([s.get("id", 0) for s in subs] or [0]) + 1
        subs.append(record)
    else:
        for idx, s in enumerate(subs):
            if s.get("id") == record["id"] or s.get("name") == record.get("name"):
                subs[idx] = record
                break
        else:
            subs.append(record)
    _save_local_store(_memory_store)
    return record

def insert_subjects(subject_list: list, dept_code: str = None):
    client = get_client()
    if client:
        try:
            if dept_code:
                client.table("subjects").delete().eq("department", dept_code).execute()
            else:
                client.table("subjects").delete().neq("id", 0).execute()
            cleaned = []
            for s in subject_list:
                cleaned.append({
                    "name": s.get("name"),
                    "code": s.get("code"),
                    "department": s.get("department") or dept_code or "CSE",
                    "lectures_per_week": s.get("lectures_per_week", 3),
                    "labs_per_week": s.get("labs_per_week", 0),
                    "requires_lab": s.get("requires_lab", False)
                })
            client.table("subjects").insert(cleaned).execute()
        except Exception as e:
            print(f"Supabase insert subjects error: {e}")

    existing = _memory_store.get("subjects", [])
    if dept_code:
        retained = [s for s in existing if s.get("department") != dept_code]
    else:
        retained = []

    max_id = max([s.get("id", 0) for s in retained] or [0])
    for idx, s in enumerate(subject_list):
        if dept_code and not s.get("department"):
            s["department"] = dept_code
        if "id" not in s or not s["id"]:
            max_id += 1
            s["id"] = max_id
        retained.append(s)

    _memory_store["subjects"] = retained
    _save_local_store(_memory_store)

def delete_subject(subject_id: int):
    client = get_client()
    if client:
        try:
            client.table("subjects").delete().eq("id", subject_id).execute()
        except Exception:
            pass
    _memory_store["subjects"] = [s for s in _memory_store.get("subjects", []) if s.get("id") != subject_id]
    _save_local_store(_memory_store)

# ---------------------------------------------------------------------------
# TIME SLOTS
# ---------------------------------------------------------------------------
DEFAULT_TIME_SLOTS = [
    {"period": "9:00 AM - 10:00 AM", "type": "TEACHING",   "is_morning": True,  "start_time": "9:00 AM", "end_time": "10:00 AM", "order_index": 1},
    {"period": "10:00 AM - 11:00 AM", "type": "TEACHING",   "is_morning": True,  "start_time": "10:00 AM", "end_time": "11:00 AM", "order_index": 2},
    {"period": "11:00 AM - 11:15 AM", "type": "SHORT_BREAK", "is_morning": True,  "start_time": "11:00 AM", "end_time": "11:15 AM", "order_index": 3},
    {"period": "11:15 AM - 12:15 PM", "type": "TEACHING",   "is_morning": True,  "start_time": "11:15 AM", "end_time": "12:15 PM", "order_index": 4},
    {"period": "12:15 PM - 1:15 PM", "type": "TEACHING",   "is_morning": True,  "start_time": "12:15 PM", "end_time": "1:15 PM", "order_index": 5},
    {"period": "1:15 PM - 2:00 PM", "type": "LUNCH",      "is_morning": False, "start_time": "1:15 PM", "end_time": "2:00 PM", "order_index": 6},
    {"period": "2:00 PM - 3:00 PM", "type": "TEACHING",   "is_morning": False, "start_time": "2:00 PM", "end_time": "3:00 PM", "order_index": 7},
    {"period": "3:00 PM - 4:00 PM", "type": "TEACHING",   "is_morning": False, "start_time": "3:00 PM", "end_time": "4:00 PM", "order_index": 8}
]
OFFICIAL_DYPATIL_SLOTS = DEFAULT_TIME_SLOTS

def _deduplicate_slots(slots_list):
    if not slots_list:
        return list(DEFAULT_TIME_SLOTS)
    seen = set()
    unique = []
    import scheduler
    for s in slots_list:
        raw_p = s.get("period") or f"{s.get('start_time')}-{s.get('end_time')}"
        if not raw_p:
            continue
        p = scheduler.format_time_12h(raw_p)
        key = (str(s.get("day", "")).strip().casefold(), p)
        if key in seen:
            continue
        seen.add(key)
        s_copy = dict(s)
        s_copy["period"] = p
        if s_copy.get("start_time"):
            s_copy["start_time"] = scheduler.format_time_12h(s_copy["start_time"])
        if s_copy.get("end_time"):
            s_copy["end_time"] = scheduler.format_time_12h(s_copy["end_time"])
        unique.append(s_copy)
    # Preserve the workbook's per-day ordering. Legacy global schedules have
    # no day/order contract and retain their historical sequential ordering.
    if not any(s.get("day") for s in unique):
        for idx, s in enumerate(unique, start=1):
            s["order_index"] = idx
    return unique

def get_time_slots(department=None):
    client = get_client()
    if client:
        try:
            query = client.table("time_slots").select("*")
            if department:
                query = query.eq("department_code", department)
            res = query.order("order_index").execute()
            if res.data:
                return _deduplicate_slots(res.data)
        except Exception:
            # If department_code column is missing in Supabase, try querying global slots
            try:
                res = client.table("time_slots").select("*").order("order_index").execute()
                if res.data:
                    return _deduplicate_slots(res.data)
            except Exception:
                pass
    # Resilient fallback to memory/json store
    raw = _memory_store.get("time_slots", DEFAULT_STORE.get("time_slots", OFFICIAL_DYPATIL_SLOTS))
    if department:
        scoped = _memory_store.get("time_slots_by_department", {}).get(department)
        if scoped:
            return _deduplicate_slots(scoped)
    return _deduplicate_slots(raw)

def validate_time_slots_schema():
    """Fail before an import writes other sheets if Supabase lacks slot columns."""
    client = get_client()
    if not client:
        return
    try:
        client.table("time_slots").select(
            "department_code,day,is_teaching"
        ).limit(0).execute()
    except Exception as exc:
        raise RuntimeError(
            "Could not save time slots to Supabase; check the table and department-scoped columns."
        ) from exc

def save_time_slots(slots_list: list, department=None):
    cleaned = _deduplicate_slots(slots_list)
    if department:
        cleaned = [{**slot, "department_code": department} for slot in cleaned]
    client = get_client()
    if client:
        validate_time_slots_schema()
        try:
            delete_query = client.table("time_slots").delete()
            if department:
                delete_query = delete_query.eq("department_code", department)
            else:
                delete_query = delete_query.neq("id", 0)
            delete_query.execute()
            client.table("time_slots").insert(cleaned).execute()
        except Exception as exc:
            raise RuntimeError("Could not save time slots to Supabase; check the table and department-scoped columns.") from exc
    if department:
        scoped_slots = _memory_store.setdefault("time_slots_by_department", {})
        scoped_slots[department] = list(cleaned)
    else:
        _memory_store["time_slots"] = list(cleaned)
    _save_local_store(_memory_store)

DEFAULT_TIME_SETTINGS = {
    "start_time": "09:00",
    "period_duration": 60,
    "morning_periods": 2,
    "short_break_1_duration": 10,
    "pre_lunch_periods": 2,
    "lunch_duration": 40,
    "afternoon_periods": 2,
    "short_break_2_duration": 10,
    "final_periods": 1,
    "working_days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
}

def get_time_settings():
    return _memory_store.get("time_settings", DEFAULT_TIME_SETTINGS)

def save_time_settings(settings: dict):
    _memory_store["time_settings"] = dict(settings)
    _save_local_store(_memory_store)
    return _memory_store["time_settings"]

# ---------------------------------------------------------------------------
# TIMETABLE & VERSIONS
# ---------------------------------------------------------------------------
def get_timetable_versions(department=None):
    client = get_client()
    if client:
        try:
            q = client.table("timetable_versions").select("*").order("version_number")
            if department:
                q = q.eq("department", department)
            res = q.execute()
            if res.data:
                return res.data
        except Exception:
            pass
    versions = _memory_store.get("timetable_versions", DEFAULT_STORE.get("timetable_versions", []))
    if department:
        return [v for v in versions if v.get("department") == department]
    return versions

def get_active_timetable_version(department="CSE", academic_year=None, semester=None):
    versions = get_timetable_versions(department)
    for v in versions:
        if v.get("is_active"):
            if academic_year and v.get("academic_year") and v.get("academic_year") != academic_year:
                continue
            if semester and v.get("semester") and v.get("semester") != semester:
                continue
            return v
    # Fallback to the latest version for that department if no explicit active flag
    if versions:
        return versions[-1]
    return None

def get_timetable(version_id=None, department=None, academic_year=None, semester=None):
    all_tt = _memory_store.get("timetable", [])

    if version_id:
        target_rows = [r for r in all_tt if str(r.get("version_id")) == str(version_id)]
    else:
        active_ver = get_active_timetable_version(department=department or "CSE", academic_year=academic_year, semester=semester)
        if active_ver:
            target_rows = [r for r in all_tt if str(r.get("version_id")) == str(active_ver.get("id"))]
        else:
            target_rows = []

    if department:
        target_rows = [r for r in target_rows if r.get("department") == department]

    return target_rows

def save_timetable(rows: list, version_id=1, department="CSE", academic_year=None, semester=None):
    for r in rows:
        r["version_id"] = version_id
        r["department"] = department
        if academic_year and not r.get("academic_year"):
            r["academic_year"] = academic_year
        if semester and not r.get("semester"):
            r["semester"] = semester

    client = get_client()
    if client:
        try:
            # Delete only existing rows with this exact version_id and department
            client.table("timetable").delete().eq("version_id", version_id).eq("department", department).execute()
            if rows:
                client.table("timetable").insert(rows).execute()
        except Exception as e:
            print(f"Supabase save timetable error: {e}")

    # Retain all historical versions and other departments in local persistent store
    current_store = _memory_store.get("timetable", [])
    retained = [r for r in current_store if not (str(r.get("version_id")) == str(version_id) and r.get("department") == department)]
    retained.extend(rows)
    _memory_store["timetable"] = retained
    _save_local_store(_memory_store)

def clear_timetable(department=None):
    client = get_client()
    if client:
        try:
            if department:
                client.table("timetable").delete().eq("department", department).execute()
            else:
                client.table("timetable").delete().neq("id", 0).execute()
        except Exception:
            pass
    if department:
        _memory_store["timetable"] = [r for r in _memory_store.get("timetable", []) if r.get("department") != department]
    else:
        _memory_store["timetable"] = []
    _save_local_store(_memory_store)

def create_timetable_version(version_dict: dict):
    dept = version_dict.get("department", "CSE")
    versions = _memory_store.setdefault("timetable_versions", [])

    # If new version is marked active, archive previous active versions in the same department
    if version_dict.get("is_active"):
        for v in versions:
            if v.get("department") == dept:
                v["is_active"] = False
                v["status"] = "ARCHIVED"

    if "id" not in version_dict:
        version_dict["id"] = max([v.get("id", 0) for v in versions] or [0]) + 1

    client = get_client()
    if client:
        try:
            if version_dict.get("is_active"):
                client.table("timetable_versions").update({"is_active": False, "status": "ARCHIVED"}).eq("department", dept).execute()
            client.table("timetable_versions").insert(version_dict).execute()
        except Exception:
            pass

    versions.append(version_dict)
    _save_local_store(_memory_store)
    return version_dict

def set_active_version(version_id: int, department: str = None):
    versions = _memory_store.get("timetable_versions", [])
    target = None
    for v in versions:
        if str(v.get("id")) == str(version_id) or str(v.get("version_number")) == str(version_id):
            target = v
            break

    if not target:
        return False

    dept = target.get("department") or department

    client = get_client()
    if client:
        try:
            if dept:
                client.table("timetable_versions").update({"is_active": False, "status": "ARCHIVED"}).eq("department", dept).execute()
            else:
                client.table("timetable_versions").update({"is_active": False, "status": "ARCHIVED"}).neq("id", 0).execute()
            client.table("timetable_versions").update({"is_active": True, "status": "ACTIVE"}).eq("id", target.get("id")).execute()
        except Exception:
            pass

    for v in versions:
        if not dept or v.get("department") == dept:
            if str(v.get("id")) == str(target.get("id")):
                v["is_active"] = True
                v["status"] = "ACTIVE"
            else:
                v["is_active"] = False
                v["status"] = "ARCHIVED"

    _save_local_store(_memory_store)
    return True

def restore_timetable_version(version_id: int, department: str = None, restored_by: str = "Admin"):
    """
    Clones a historical timetable version into a brand-new ACTIVE version,
    preserving complete historical integrity without destroying old versions.
    """
    from datetime import datetime
    versions = _memory_store.get("timetable_versions", [])
    target = None
    for v in versions:
        if str(v.get("id")) == str(version_id) or str(v.get("version_number")) == str(version_id):
            target = v
            break

    if not target:
        return None

    dept = target.get("department") or department or "CSE"
    dept_versions = [v for v in versions if v.get("department") == dept]
    next_num = max([v.get("version_number", 0) for v in dept_versions] or [0]) + 1

    # Fetch rows from the target historical version
    historical_rows = [r for r in _memory_store.get("timetable", []) if str(r.get("version_id")) == str(target.get("id"))]

    # Create new active version
    new_version_id = max([v.get("id", 0) for v in versions] or [0]) + 1
    new_version = {
        "id": new_version_id,
        "version_number": next_num,
        "name": f"Version {next_num} (Restored from Version {target.get('version_number', target.get('id'))})",
        "department": dept,
        "academic_year": target.get("academic_year", "2026-2027"),
        "semester": target.get("semester", "Semester III"),
        "scope": target.get("scope", f"{dept} Timetable"),
        "status": "ACTIVE",
        "is_active": True,
        "created_at": datetime.now().strftime("%d %b %Y, %I:%M %p"),
        "created_by": f"Restored by {restored_by}",
        "sessions_count": len(historical_rows),
        "conflicts_count": 0
    }

    # Archive previous active versions in this department
    for v in versions:
        if v.get("department") == dept:
            v["is_active"] = False
            v["status"] = "ARCHIVED"

    versions.append(new_version)

    # Clone historical rows with new version_id
    cloned_rows = []
    for r in historical_rows:
        rc = dict(r)
        rc["version_id"] = new_version_id
        rc["department"] = dept
        cloned_rows.append(rc)

    # Save cloned rows
    current_tt = _memory_store.get("timetable", [])
    current_tt.extend(cloned_rows)
    _memory_store["timetable"] = current_tt

    _save_local_store(_memory_store)
    return new_version

# ---------------------------------------------------------------------------
# RESOURCE SHARING REQUESTS (CROSS-DEPARTMENT WORKFLOW)
# ---------------------------------------------------------------------------
def get_resource_sharing_requests():
    client = get_client()
    if client:
        try:
            res = client.table("resource_sharing_requests").select("*").order("created_at").execute()
            if res.data:
                return res.data
        except Exception:
            pass
    return _memory_store.get("resource_sharing_requests", DEFAULT_STORE["resource_sharing_requests"])

def create_resource_sharing_request(record: dict):
    record["status"] = "PENDING"
    client = get_client()
    if client:
        try:
            res = client.table("resource_sharing_requests").insert(record).execute()
            if res.data:
                record = res.data[0]
        except Exception:
            pass
    reqs = _memory_store.setdefault("resource_sharing_requests", [])
    if "id" not in record:
        record["id"] = max([r.get("id", 0) for r in reqs] or [0]) + 1
    reqs.append(record)
    _save_local_store(_memory_store)
    return record

def update_resource_sharing_request(req_id: int, status: str, reviewed_by: str = "HOD"):
    client = get_client()
    if client:
        try:
            client.table("resource_sharing_requests").update({"status": status, "reviewed_by": reviewed_by}).eq("id", req_id).execute()
        except Exception:
            pass
    for r in _memory_store.get("resource_sharing_requests", []):
        if r.get("id") == req_id:
            r["status"] = status
            r["reviewed_by"] = reviewed_by
            break
    _save_local_store(_memory_store)

# ---------------------------------------------------------------------------
# CLASH RESOLUTION HISTORY & TEACHING REQUIREMENTS
# ---------------------------------------------------------------------------
def get_clash_history():
    return _memory_store.get("clash_history", [])

def save_clash_history(clash_list: list):
    _memory_store["clash_history"] = list(clash_list)
    _save_local_store(_memory_store)

def get_requirements(department: str = None):
    reqs = _memory_store.get("requirements", [])
    if department:
        return [r for r in reqs if r.get("department") == department]
    return reqs

def save_requirements(req_list: list, department: str = "CSE"):
    existing = _memory_store.get("requirements", [])
    retained = [r for r in existing if r.get("department") != department]
    for r in req_list:
        if not r.get("department"):
            r["department"] = department
        retained.append(r)
    _memory_store["requirements"] = retained
    _save_local_store(_memory_store)

# ---------------------------------------------------------------------------
# USERS, ROLES & AUDIT LOG ACCESS
# ---------------------------------------------------------------------------
def get_user_by_email(email: str):
    if not email:
        return None
    clean_email = email.strip().lower()
    client = get_client()
    if client:
        try:
            res = client.table("user_profiles").select("*").eq("email", clean_email).limit(1).execute()
            if res.data:
                u = res.data[0]
                roles_res = client.table("user_roles").select("*").eq("user_id", u["id"]).execute()
                u["roles"] = roles_res.data or []
                return u
        except Exception:
            pass
    profiles = _memory_store.get("user_profiles", [])
    u = next((p for p in profiles if p.get("email", "").strip().lower() == clean_email), None)
    if u:
        u_copy = dict(u)
        u_copy["roles"] = [r for r in _memory_store.get("user_roles", []) if str(r.get("user_id")) == str(u["id"])]
        return u_copy
    return None

def get_user_by_id(user_id: str):
    if not user_id:
        return None
    client = get_client()
    if client:
        try:
            res = client.table("user_profiles").select("*").eq("id", str(user_id)).limit(1).execute()
            if res.data:
                u = res.data[0]
                roles_res = client.table("user_roles").select("*").eq("user_id", str(user_id)).execute()
                u["roles"] = roles_res.data or []
                return u
        except Exception:
            pass
    profiles = _memory_store.get("user_profiles", [])
    u = next((p for p in profiles if str(p.get("id")) == str(user_id)), None)
    if u:
        u_copy = dict(u)
        u_copy["roles"] = [r for r in _memory_store.get("user_roles", []) if str(r.get("user_id")) == str(user_id)]
        return u_copy
    return None

def get_all_users(college_id: int = None, department_code: str = None):
    profiles = _memory_store.get("user_profiles", [])
    roles = _memory_store.get("user_roles", [])
    results = []
    for p in profiles:
        u_roles = [r for r in roles if str(r.get("user_id")) == str(p.get("id"))]
        if department_code and not any(r.get("department_code") == department_code for r in u_roles):
            continue
        p_clean = dict(p)
        p_clean.pop("password_hash", None)
        p_clean["roles"] = u_roles
        results.append(p_clean)
    return results

def get_department_creators(department_code: str):
    """Return all faculty assigned as TIMETABLE_CREATOR for a given department."""
    if not department_code:
        return []
    dept = department_code.strip().upper()
    roles = _memory_store.get("user_roles", [])
    profiles = {str(p.get("id")): p for p in _memory_store.get("user_profiles", [])}

    creator_roles = [
        r for r in roles 
        if r.get("role") == auth.ROLE_TIMETABLE_CREATOR and (r.get("department_code") or "").upper() == dept
    ]

    creators = []
    for r in creator_roles:
        u = profiles.get(str(r.get("user_id")))
        assigner = profiles.get(str(r.get("assigned_by")))
        assigner_name = assigner.get("full_name") if assigner else r.get("assigned_by", "HOD")
        if u:
            creators.append({
                "role_id": r.get("id"),
                "user_id": u.get("id"),
                "full_name": u.get("full_name"),
                "email": u.get("email"),
                "designation": u.get("designation"),
                "department_code": dept,
                "assigned_by": assigner_name,
                "assigned_by_id": r.get("assigned_by"),
                "created_at": r.get("created_at")
            })
    return creators

def assign_timetable_creator(hod_user_id: str, target_user_id: str, department_code: str):
    """HOD grants TIMETABLE_CREATOR role to eligible faculty in their department."""
    if not target_user_id or not department_code:
        return False, "Target user and department are required"
    dept = department_code.strip().upper()
    roles = _memory_store.setdefault("user_roles", [])

    # Check if already has TIMETABLE_CREATOR in this department
    existing = next(
        (r for r in roles if str(r.get("user_id")) == str(target_user_id) 
         and r.get("role") == auth.ROLE_TIMETABLE_CREATOR 
         and (r.get("department_code") or "").upper() == dept),
        None
    )
    if existing:
        return True, "User is already a Timetable Creator for this department"

    next_id = max([r.get("id", 0) for r in roles] or [0]) + 1
    new_role = {
        "id": next_id,
        "user_id": str(target_user_id),
        "role": auth.ROLE_TIMETABLE_CREATOR,
        "college_id": 1,
        "department_code": dept,
        "assigned_by": str(hod_user_id),
        "created_at": datetime.now().isoformat()
    }
    roles.append(new_role)

    # Also sync to Supabase if client is available
    client = get_client()
    if client:
        try:
            client.table("user_roles").insert(new_role).execute()
        except Exception:
            pass

    _save_local_store(_memory_store)
    return True, new_role

def revoke_timetable_creator(hod_user_id: str, target_user_id: str, department_code: str):
    """HOD revokes TIMETABLE_CREATOR role from faculty in their department."""
    if not target_user_id or not department_code:
        return False, "Target user and department are required"
    dept = department_code.strip().upper()
    roles = _memory_store.get("user_roles", [])
    before_len = len(roles)
    updated = [
        r for r in roles 
        if not (str(r.get("user_id")) == str(target_user_id) 
                and r.get("role") == auth.ROLE_TIMETABLE_CREATOR 
                and (r.get("department_code") or "").upper() == dept)
    ]
    if len(updated) == before_len:
        return False, "No active Timetable Creator assignment found for this user in this department"

    _memory_store["user_roles"] = updated

    client = get_client()
    if client:
        try:
            client.table("user_roles").delete().eq("user_id", str(target_user_id)).eq("role", auth.ROLE_TIMETABLE_CREATOR).eq("department_code", dept).execute()
        except Exception:
            pass

    _save_local_store(_memory_store)
    return True, "Timetable Creator access revoked successfully"

def get_audit_logs(limit: int = 100, department_code: str = None):
    logs = _memory_store.get("audit_logs", [])
    if department_code:
        dept = department_code.strip().upper()
        logs = [l for l in logs if not l.get("department_code") or l.get("department_code") == dept]
    return logs[:limit]

def log_audit_action(actor_id: str, actor_email: str, actor_role: str, action: str, target_type: str = None, target_id: str = None, details = None, college_id: int = 1, department_code: str = None):
    entry = auth.record_audit_log(
        _memory_store,
        actor_id=actor_id,
        actor_email=actor_email,
        actor_role=actor_role,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details,
        college_id=college_id,
        department_code=department_code
    )
    _save_local_store(_memory_store)
    return entry

def create_user_with_credentials(email: str, password: str, full_name: str, designation: str, role: str, college_id: int = 1, department_code: str = None, assigned_by: str = "SUPER_ADMIN"):
    """Super Admin creates a new user profile, sets their password, and assigns role and scope."""
    if not email or not password or not full_name:
        return False, "Email, password, and full name are required."

    clean_email = email.strip().lower()
    profiles = _memory_store.setdefault("user_profiles", [])
    roles = _memory_store.setdefault("user_roles", [])

    if any(p.get("email", "").strip().lower() == clean_email for p in profiles):
        return False, f"A user with email '{clean_email}' already exists."

    import secrets
    tag = role.lower()[:3] if role else "usr"
    user_id = f"usr-{tag}-{secrets.token_hex(4)}"
    password_hash = auth.hash_password(password)

    new_profile = {
        "id": user_id,
        "email": clean_email,
        "full_name": full_name.strip(),
        "designation": designation.strip() if designation else "Faculty",
        "college_id": int(college_id or 1),
        "account_status": "ACTIVE",
        "password_hash": password_hash,
        "created_at": datetime.now().isoformat()
    }
    profiles.append(new_profile)

    next_role_id = max([r.get("id", 0) for r in roles] or [0]) + 1
    clean_dept = department_code.strip().upper() if department_code else None
    if role not in (auth.ROLE_HOD, auth.ROLE_TIMETABLE_CREATOR, auth.ROLE_FACULTY):
        clean_dept = None  # Super Admin and Institutional Viewers don't have single department restriction

    primary_role_entry = {
        "id": next_role_id,
        "user_id": user_id,
        "role": role,
        "college_id": int(college_id or 1) if role != auth.ROLE_SUPER_ADMIN else None,
        "department_code": clean_dept,
        "assigned_by": assigned_by,
        "created_at": datetime.now().isoformat()
    }
    roles.append(primary_role_entry)

    # If role is TIMETABLE_CREATOR, also assign underlying FACULTY role
    if role == auth.ROLE_TIMETABLE_CREATOR:
        roles.append({
            "id": next_role_id + 1,
            "user_id": user_id,
            "role": auth.ROLE_FACULTY,
            "college_id": int(college_id or 1),
            "department_code": clean_dept,
            "assigned_by": assigned_by,
            "created_at": datetime.now().isoformat()
        })

    # Also synchronize to Supabase if connected
    client = get_client()
    if client:
        try:
            client.table("user_profiles").insert(new_profile).execute()
            client.table("user_roles").insert(primary_role_entry).execute()
        except Exception:
            pass

    _save_local_store(_memory_store)

    safe_profile = dict(new_profile)
    safe_profile.pop("password_hash", None)
    safe_profile["roles"] = [r for r in roles if str(r.get("user_id")) == user_id]
    return True, safe_profile

def update_user(user_id: str, full_name: str = None, designation: str = None, role: str = None, department_code: str = None, account_status: str = None, college_id: int = None):
    """Super Admin updates an existing user's attributes or role/scope."""
    profiles = _memory_store.get("user_profiles", [])
    target = next((p for p in profiles if str(p.get("id")) == str(user_id)), None)
    if not target:
        return False, "User not found"

    if full_name is not None:
        target["full_name"] = full_name.strip()
    if designation is not None:
        target["designation"] = designation.strip()
    if account_status is not None:
        target["account_status"] = account_status.strip().upper()
    if college_id is not None:
        target["college_id"] = int(college_id)

    roles = _memory_store.get("user_roles", [])
    if role is not None:
        # Update primary role entry for user
        user_roles = [r for r in roles if str(r.get("user_id")) == str(user_id)]
        clean_dept = department_code.strip().upper() if department_code else None
        if user_roles:
            user_roles[0]["role"] = role
            user_roles[0]["department_code"] = clean_dept
        else:
            next_role_id = max([r.get("id", 0) for r in roles] or [0]) + 1
            roles.append({
                "id": next_role_id,
                "user_id": str(user_id),
                "role": role,
                "college_id": target.get("college_id", 1),
                "department_code": clean_dept,
                "assigned_by": "SUPER_ADMIN",
                "created_at": datetime.now().isoformat()
            })
    elif department_code is not None:
        clean_dept = department_code.strip().upper()
        for r in roles:
            if str(r.get("user_id")) == str(user_id):
                r["department_code"] = clean_dept

    client = get_client()
    if client:
        try:
            update_data = {
                "full_name": target.get("full_name"),
                "designation": target.get("designation"),
                "account_status": target.get("account_status"),
                "college_id": target.get("college_id")
            }
            client.table("user_profiles").update(update_data).eq("id", str(user_id)).execute()
        except Exception:
            pass

    _save_local_store(_memory_store)

    safe_profile = dict(target)
    safe_profile.pop("password_hash", None)
    safe_profile["roles"] = [r for r in roles if str(r.get("user_id")) == str(user_id)]
    return True, safe_profile

def set_user_password(user_id: str, new_password: str):
    """Super Admin resets a user's password."""
    if not new_password or len(new_password.strip()) < 4:
        return False, "Password must be at least 4 characters long."

    profiles = _memory_store.get("user_profiles", [])
    target = next((p for p in profiles if str(p.get("id")) == str(user_id)), None)
    if not target:
        return False, "User not found"

    new_hash = auth.hash_password(new_password)
    target["password_hash"] = new_hash

    client = get_client()
    if client:
        try:
            client.table("user_profiles").update({"password_hash": new_hash}).eq("id", str(user_id)).execute()
        except Exception:
            pass

    _save_local_store(_memory_store)
    return True, "Password updated successfully"

def delete_user(user_id: str):
    """Super Admin deletes a user account."""
    profiles = _memory_store.get("user_profiles", [])
    target = next((p for p in profiles if str(p.get("id")) == str(user_id)), None)
    if not target:
        return False, "User not found"

    _memory_store["user_profiles"] = [p for p in profiles if str(p.get("id")) != str(user_id)]
    _memory_store["user_roles"] = [r for r in _memory_store.get("user_roles", []) if str(r.get("user_id")) != str(user_id)]

    client = get_client()
    if client:
        try:
            client.table("user_roles").delete().eq("user_id", str(user_id)).execute()
            client.table("user_profiles").delete().eq("id", str(user_id)).execute()
        except Exception:
            pass

    _save_local_store(_memory_store)
    return True, "User deleted successfully"




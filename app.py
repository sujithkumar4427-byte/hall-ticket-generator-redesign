import os
import io
import zipfile
import random
from functools import wraps
from datetime import datetime

import pandas as pd
from flask import (Flask, render_template, request, redirect, url_for,
                    flash, send_file, abort, jsonify)
from flask_login import (LoginManager, login_user, logout_user, login_required,             current_user)
from flask_wtf import CSRFProtect
from werkzeug.utils import secure_filename

from config import Config
from models import (db, Admin, Exam, Student, Allocation, ExamHall, Department, Semester,
                     Subject, ExamSubject, Faculty, InvigilatorAssignment, Notification, AuditLog,
                     EligibilityRule, ROLES, ROLE_SUPER_ADMIN, EXAM_TYPES)
from utils import (generate_qr_image, build_hall_ticket_pdf, build_attendance_sheet_pdf,
                    send_ticket_email, send_plain_email)

app = Flask(__name__)
app.config.from_object(Config)
app.config["MAIL_CONFIGURED"] = bool(
    app.config.get("MAIL_SERVER") and app.config.get("MAIL_USERNAME") and app.config.get("MAIL_PASSWORD")
)

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
os.makedirs(app.config["TICKET_FOLDER"], exist_ok=True)
os.makedirs(app.config["QR_FOLDER"], exist_ok=True)

db.init_app(app)
csrf = CSRFProtect(app)

login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.init_app(app)


@app.template_filter("timeago")
def timeago_filter(dt):
    """Render a datetime as a short relative string, e.g. '3h ago', 'Just now'."""
    if not dt:
        return ""
    delta = datetime.utcnow() - dt
    seconds = int(delta.total_seconds())
    if seconds < 60:
        return "Just now"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h ago"
    days = hours // 24
    if days < 7:
        return f"{days}d ago"
    weeks = days // 7
    if weeks < 5:
        return f"{weeks}w ago"
    months = days // 30
    if months < 12:
        return f"{months}mo ago"
    years = days // 365
    return f"{years}y ago"


ACTION_ICON_MAP = {
    "student": "user",
    "exam": "file-text",
    "hall": "building",
    "faculty": "users",
    "notification": "bell",
    "allocation": "grid",
    "ticket": "ticket",
    "department": "layers",
    "subject": "book",
    "admin": "shield",
    "attendance": "check-circle",
    "invigilator": "eye",
}


ACTION_LABELS = {
    "student.create": "New student added — {details}",
    "exam.create": "Exam created — {details}",
    "hall.create": "Exam hall added — {details}",
    "faculty.create": "Faculty account added — {details}",
    "faculty.delete": "Faculty account removed — {details}",
    "department.create": "Department added — {details}",
    "subject.create": "Subject added — {details}",
    "notification.create": "Notice posted — {details}",
    "allocation.create": "Seat allocation completed — {details}",
    "ticket.generate": "Hall tickets generated — {details}",
    "attendance.mark": "Attendance marked — {details}",
    "invigilator.assign": "Invigilator assigned — {details}",
}


def _activity_text(entry):
    template = ACTION_LABELS.get(entry.action)
    if template:
        return template.format(details=entry.details)
    return f"{entry.action} — {entry.details}" if entry.details else entry.action


def _action_icon(action):
    prefix = (action or "").split(".")[0]
    return ACTION_ICON_MAP.get(prefix, "activity")


@app.context_processor
def inject_admin_chrome():
    """Small, real (never fake) values the admin sidebar/header need on every
    page — not just the dashboard route. Kept cheap (single COUNT query)."""
    if not (current_user.is_authenticated and isinstance(current_user, Admin)):
        return {}
    pending_tickets = Allocation.query.filter_by(ticket_generated=False).count()
    return {
        "today": datetime.utcnow(),
        "sidebar_pending_tickets": pending_tickets,
    }


@login_manager.user_loader
def load_user(user_id):
    """user_id is prefixed, e.g. 'admin-3', 'student-12', 'faculty-4'."""
    try:
        kind, raw_id = user_id.split("-", 1)
        raw_id = int(raw_id)
    except (ValueError, AttributeError):
        return None
    if kind == "admin":
        return db.session.get(Admin, raw_id)
    if kind == "student":
        return db.session.get(Student, raw_id)
    if kind == "faculty":
        return db.session.get(Faculty, raw_id)
    return None


def allowed_file(filename, allowed_set):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in allowed_set


def admin_required(f):
    """Restrict a route to logged-in Admin accounts only."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated or not isinstance(current_user, Admin):
            flash("Please log in as an admin to access that page.", "error")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper


def student_required(f):
    """Restrict a route to logged-in Student accounts only."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated or not isinstance(current_user, Student):
            flash("Please log in as a student to access that page.", "error")
            return redirect(url_for("student_login"))
        return f(*args, **kwargs)
    return wrapper


def faculty_required(f):
    """Restrict a route to logged-in Faculty accounts only."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated or not isinstance(current_user, Faculty):
            flash("Please log in as faculty to access that page.", "error")
            return redirect(url_for("faculty_login"))
        return f(*args, **kwargs)
    return wrapper


def super_admin_required(f):
    """Restrict a route to super_admin role only (e.g. deleting things, managing admins)."""
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated or not isinstance(current_user, Admin) or not current_user.is_super_admin:
            flash("Only a Super Admin can do that.", "error")
            return redirect(url_for("dashboard"))
        return f(*args, **kwargs)
    return wrapper


def log_action(action, details=""):
    """Write an audit log entry for the currently logged-in actor."""
    try:
        if isinstance(current_user, Admin):
            role, name = "admin", current_user.username
        elif isinstance(current_user, Faculty):
            role, name = "faculty", current_user.username
        elif isinstance(current_user, Student):
            role, name = "student", current_user.roll_no
        else:
            role, name = "unknown", "unknown"
        db.session.add(AuditLog(actor_role=role, actor_name=name, action=action, details=details))
        db.session.commit()
    except Exception:
        db.session.rollback()  # never let logging break the actual request


@app.context_processor
def inject_globals():
    return {"institution_name": app.config["INSTITUTION_NAME"]}


@app.errorhandler(404)
def handle_404(e):
    return render_template("404.html"), 404


@app.errorhandler(403)
def handle_403(e):
    return render_template("403.html"), 403


@app.errorhandler(500)
def handle_500(e):
    db.session.rollback()  # clear any broken transaction so the app keeps working
    return render_template("500.html"), 500


@app.route("/photos/<filename>")
@admin_required
def student_photo(filename):
    path = os.path.join(app.config["UPLOAD_FOLDER"], secure_filename(filename))
    if not os.path.exists(path):
        abort(404)
    return send_file(path)


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------
@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        admin = Admin.query.filter_by(username=username).first()
        if admin and admin.check_password(password):
            login_user(admin)
            return redirect(url_for("dashboard"))
        flash("Invalid username or password.", "error")
    return render_template("login.html")


@app.route("/logout")
@admin_required
def logout():
    logout_user()
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# Student self-service: login, first-time account setup, own tickets
# ---------------------------------------------------------------------------
@app.route("/student/login", methods=["GET", "POST"])
def student_login():
    if current_user.is_authenticated and isinstance(current_user, Student):
        return redirect(url_for("student_dashboard"))
    if request.method == "POST":
        roll_no = request.form.get("roll_no", "").strip()
        password = request.form.get("password", "")
        student = Student.query.filter_by(roll_no=roll_no).first()
        if not student or not student.has_account or not student.check_password(password):
            flash("Invalid roll number or password.", "error")
        else:
            login_user(student)
            return redirect(url_for("student_dashboard"))
    return render_template("student_login.html")


@app.route("/student/setup", methods=["GET", "POST"])
def student_setup():
    """First-time account activation: a student proves who they are with roll_no + the
    email on file, then sets a password. This avoids needing a separate admin-driven invite step."""
    if request.method == "POST":
        roll_no = request.form.get("roll_no", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        student = Student.query.filter_by(roll_no=roll_no).first()
        if not student or not student.email or student.email.strip().lower() != email:
            flash("We couldn't match that roll number and email to a student record. Contact your admin office.", "error")
        elif student.has_account:
            flash("An account already exists for this roll number. Please log in instead.", "error")
        elif len(password) < 6:
            flash("Password must be at least 6 characters.", "error")
        elif password != confirm:
            flash("Passwords do not match.", "error")
        else:
            student.set_password(password)
            db.session.commit()
            flash("Account activated! You can now log in.", "success")
            return redirect(url_for("student_login"))
    return render_template("student_setup.html")


@app.route("/student/logout")
@student_required
def student_logout():
    logout_user()
    return redirect(url_for("student_login"))


@app.route("/student")
@student_required
def student_dashboard():
    student = current_user
    allocations = (Allocation.query.filter_by(student_id=student.id)
                   .join(Exam).order_by(Exam.created_at.desc()).all())
    notifications = Notification.query.filter(
        db.or_(Notification.department_id.is_(None), Notification.department_id == student.department_id)
    ).filter(
        db.or_(Notification.semester_id.is_(None), Notification.semester_id == student.semester_id)
    ).order_by(Notification.created_at.desc()).limit(10).all()
    return render_template("student_dashboard.html", student=student, allocations=allocations, notifications=notifications)


@app.route("/student/ticket/<int:allocation_id>")
@student_required
def student_download_ticket(allocation_id):
    allocation = Allocation.query.get_or_404(allocation_id)
    if allocation.student_id != current_user.id:
        abort(403)
    if not allocation.ticket_generated or not allocation.ticket_filename:
        flash("Your hall ticket for this exam hasn't been generated yet. Check back closer to the exam.", "error")
        return redirect(url_for("student_dashboard"))
    path = os.path.join(app.config["TICKET_FOLDER"], allocation.ticket_filename)
    if not os.path.exists(path):
        abort(404)
    return send_file(path, as_attachment=True, download_name=allocation.ticket_filename)


@app.route("/student/account", methods=["GET", "POST"])
@student_required
def student_account():
    if request.method == "POST":
        current_pw = request.form.get("current_password", "")
        new_pw = request.form.get("new_password", "")
        confirm_pw = request.form.get("confirm_password", "")
        if not current_user.check_password(current_pw):
            flash("Current password is incorrect.", "error")
        elif len(new_pw) < 6:
            flash("New password must be at least 6 characters.", "error")
        elif new_pw != confirm_pw:
            flash("New passwords do not match.", "error")
        else:
            current_user.set_password(new_pw)
            db.session.commit()
            flash("Password updated.", "success")
            return redirect(url_for("student_dashboard"))
    return render_template("student_account.html", student=current_user)


# ---------------------------------------------------------------------------
# Faculty / Invigilator: login, assigned rooms, attendance
# ---------------------------------------------------------------------------
@app.route("/faculty/login", methods=["GET", "POST"])
def faculty_login():
    if current_user.is_authenticated and isinstance(current_user, Faculty):
        return redirect(url_for("faculty_dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        faculty = Faculty.query.filter_by(username=username).first()
        if not faculty or not faculty.check_password(password):
            flash("Invalid username or password.", "error")
        else:
            login_user(faculty)
            return redirect(url_for("faculty_dashboard"))
    return render_template("faculty_login.html")


@app.route("/faculty/logout")
@faculty_required
def faculty_logout():
    logout_user()
    return redirect(url_for("faculty_login"))


@app.route("/faculty")
@faculty_required
def faculty_dashboard():
    assignments = (InvigilatorAssignment.query.filter_by(faculty_id=current_user.id)
                   .join(Exam).order_by(Exam.created_at.desc()).all())
    return render_template("faculty_dashboard.html", faculty=current_user, assignments=assignments)


@app.route("/faculty/exams/<int:exam_id>/halls/<int:hall_id>/roster")
@faculty_required
def faculty_room_roster(exam_id, hall_id):
    assignment = InvigilatorAssignment.query.filter_by(
        faculty_id=current_user.id, exam_id=exam_id, exam_hall_id=hall_id).first()
    if not assignment:
        flash("You are not assigned to this room for this exam.", "error")
        return redirect(url_for("faculty_dashboard"))
    exam = Exam.query.get_or_404(exam_id)
    hall = ExamHall.query.get_or_404(hall_id)
    allocations = (Allocation.query.filter_by(exam_id=exam_id, exam_hall_id=hall_id)
                   .join(Student).order_by(Student.roll_no).all())
    total = len(allocations)
    marked = sum(1 for a in allocations if a.attendance_marked)
    return render_template("faculty_roster.html", exam=exam, hall=hall, allocations=allocations,
                            total=total, marked=marked)


@app.route("/faculty/exams/<int:exam_id>/halls/<int:hall_id>/scan")
@faculty_required
def faculty_scan(exam_id, hall_id):
    assignment = InvigilatorAssignment.query.filter_by(
        faculty_id=current_user.id, exam_id=exam_id, exam_hall_id=hall_id).first()
    if not assignment:
        flash("You are not assigned to this room for this exam.", "error")
        return redirect(url_for("faculty_dashboard"))
    exam = Exam.query.get_or_404(exam_id)
    hall = ExamHall.query.get_or_404(hall_id)
    total = Allocation.query.filter_by(exam_id=exam_id, exam_hall_id=hall_id).count()
    marked = Allocation.query.filter_by(exam_id=exam_id, exam_hall_id=hall_id, attendance_marked=True).count()
    return render_template("scan.html", exam=exam, total=total, marked=marked,
                            faculty_hall=hall, scan_endpoint=url_for("api_faculty_scan", exam_id=exam_id, hall_id=hall_id))


@app.route("/api/faculty/exams/<int:exam_id>/halls/<int:hall_id>/scan", methods=["POST"])
@faculty_required
def api_faculty_scan(exam_id, hall_id):
    assignment = InvigilatorAssignment.query.filter_by(
        faculty_id=current_user.id, exam_id=exam_id, exam_hall_id=hall_id).first()
    if not assignment:
        return jsonify({"ok": False, "reason": "not_assigned", "message": "You are not assigned to this room."}), 403

    data = request.get_json(silent=True) or {}
    code = (data.get("code") or "").strip()
    if "code=" in code:
        code = code.split("code=")[-1]

    allocation = Allocation.query.filter_by(verification_code=code).first()
    if not allocation:
        return jsonify({"ok": False, "reason": "not_found", "message": "No ticket matches this QR code."}), 404
    if allocation.exam_id != exam_id:
        return jsonify({"ok": False, "reason": "wrong_exam", "message": "This ticket belongs to a different exam.",
                         "student": allocation.student.name, "roll_no": allocation.student.roll_no}), 409
    if allocation.exam_hall_id != hall_id:
        return jsonify({"ok": False, "reason": "wrong_room",
                         "message": f"This student is assigned to {allocation.hall}, not this room.",
                         "student": allocation.student.name, "roll_no": allocation.student.roll_no}), 409

    already = allocation.attendance_marked
    if not already:
        allocation.attendance_marked = True
        allocation.attendance_marked_at = datetime.utcnow()
        db.session.commit()
        log_action("attendance.mark", f"{allocation.student.roll_no} for exam {exam_id} by faculty {current_user.username}")

    total = Allocation.query.filter_by(exam_id=exam_id, exam_hall_id=hall_id).count()
    marked = Allocation.query.filter_by(exam_id=exam_id, exam_hall_id=hall_id, attendance_marked=True).count()
    return jsonify({"ok": True, "already_marked": already, "student": allocation.student.name,
                     "roll_no": allocation.student.roll_no, "hall": allocation.hall, "seat_no": allocation.seat_no,
                     "total": total, "marked": marked})


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
@app.route("/")
@admin_required
def dashboard():
    total_allocations = Allocation.query.count()
    tickets_generated = Allocation.query.filter_by(ticket_generated=True).count()
    stats = {
        "students": Student.query.count(),
        "exams": Exam.query.count(),
        "halls": ExamHall.query.count(),
        "departments": Department.query.count(),
        "subjects": Subject.query.count(),
        "faculty": Faculty.query.count(),
        "allocations": total_allocations,
        "tickets_generated": tickets_generated,
        "tickets_pending": total_allocations - tickets_generated,
    }
    recent_exams = Exam.query.order_by(Exam.created_at.desc()).limit(5).all()
    activity_entries = AuditLog.query.order_by(AuditLog.timestamp.desc()).limit(8).all()
    recent_activities = [
        {"icon": _action_icon(e.action), "text": _activity_text(e), "time": e.timestamp}
        for e in activity_entries
    ]
    recent_notices = Notification.query.order_by(Notification.created_at.desc()).limit(3).all()

    # Students per department (for the chart)
    dept_counts = (
        db.session.query(Department.code, db.func.count(Student.id))
        .join(Student, Student.department_id == Department.id)
        .group_by(Department.code).all()
    )

    # Students per semester (for the chart)
    sem_counts = (
        db.session.query(Semester.label, db.func.count(Student.id))
        .join(Student, Student.semester_id == Semester.id)
        .group_by(Semester.label).order_by(Semester.number).all()
    )

    # Ticket generation progress per exam (for the chart)
    exam_progress = []
    for exam in Exam.query.order_by(Exam.created_at).all():
        total = Allocation.query.filter_by(exam_id=exam.id).count()
        done = Allocation.query.filter_by(exam_id=exam.id, ticket_generated=True).count()
        if total:
            exam_progress.append({"name": exam.name, "total": total, "done": done})

    return render_template("dashboard.html", stats=stats, recent_exams=recent_exams,
                            dept_counts=dept_counts, sem_counts=sem_counts, exam_progress=exam_progress,
                            recent_activities=recent_activities, recent_notices=recent_notices)


# ---------------------------------------------------------------------------
# Academics: Departments, Semesters, Subjects
# ---------------------------------------------------------------------------
@app.route("/departments")
@admin_required
def departments():
    all_departments = Department.query.order_by(Department.name).all()
    return render_template("departments.html", departments=all_departments)


@app.route("/departments/new", methods=["POST"])
@admin_required
def new_department():
    name = request.form.get("name", "").strip()
    code = request.form.get("code", "").strip().upper()
    if not name or not code:
        flash("Both name and code are required.", "error")
        return redirect(url_for("departments"))
    dept = Department(name=name, code=code)
    db.session.add(dept)
    try:
        db.session.commit()
        log_action("department.create", f"{code} ({name})")
        flash(f"Department '{name}' added.", "success")
    except Exception:
        db.session.rollback()
        flash("A department with that name or code already exists.", "error")
    return redirect(url_for("departments"))


@app.route("/departments/<int:dept_id>/delete", methods=["POST"])
@admin_required
@super_admin_required
def delete_department(dept_id):
    dept = Department.query.get_or_404(dept_id)
    db.session.delete(dept)
    db.session.commit()
    flash("Department deleted. Students/subjects that referenced it now show no department.", "success")
    return redirect(url_for("departments"))


@app.route("/semesters")
@admin_required
def semesters():
    all_semesters = Semester.query.order_by(Semester.number).all()
    return render_template("semesters.html", semesters=all_semesters)


@app.route("/semesters/new", methods=["POST"])
@admin_required
def new_semester():
    try:
        number = int(request.form.get("number", "").strip())
    except (ValueError, TypeError):
        flash("Semester number must be a number.", "error")
        return redirect(url_for("semesters"))
    label = request.form.get("label", "").strip() or f"Semester {number}"
    sem = Semester(number=number, label=label)
    db.session.add(sem)
    try:
        db.session.commit()
        flash(f"'{label}' added.", "success")
    except Exception:
        db.session.rollback()
        flash("That semester number already exists.", "error")
    return redirect(url_for("semesters"))


@app.route("/semesters/<int:sem_id>/delete", methods=["POST"])
@admin_required
@super_admin_required
def delete_semester(sem_id):
    sem = Semester.query.get_or_404(sem_id)
    db.session.delete(sem)
    db.session.commit()
    flash("Semester deleted.", "success")
    return redirect(url_for("semesters"))


@app.route("/subjects")
@admin_required
def subjects():
    all_subjects = Subject.query.order_by(Subject.code).all()
    return render_template("subjects.html", subjects=all_subjects)


@app.route("/subjects/new", methods=["GET", "POST"])
@admin_required
def new_subject():
    if request.method == "POST":
        dept_id = request.form.get("department_id") or None
        sem_id = request.form.get("semester_id") or None
        subject = Subject(
            name=request.form["name"].strip(),
            code=request.form["code"].strip().upper(),
            department_id=int(dept_id) if dept_id else None,
            semester_id=int(sem_id) if sem_id else None,
        )
        db.session.add(subject)
        try:
            db.session.commit()
            log_action("subject.create", f"{subject.code} ({subject.name})")
            flash(f"Subject '{subject.name}' added.", "success")
            return redirect(url_for("subjects"))
        except Exception:
            db.session.rollback()
            flash("That subject code already exists for this department.", "error")
    all_departments = Department.query.order_by(Department.name).all()
    all_semesters = Semester.query.order_by(Semester.number).all()
    return render_template("subject_form.html", subject=None, departments=all_departments, semesters=all_semesters)


@app.route("/subjects/<int:subject_id>/edit", methods=["GET", "POST"])

@app.route("/subjects/import", methods=["GET", "POST"])
@admin_required
def import_subjects():
    if request.method == "POST":
        file = request.files.get("file")

        if not file or not file.filename.lower().endswith(".csv"):
            flash("Please upload a CSV file.", "error")
            return redirect(url_for("import_subjects"))

        try:
            df = pd.read_csv(file)
            df.columns = [
                str(c).strip().lower().replace(" ", "_")
                for c in df.columns
            ]
        except Exception as e:
            flash(f"Could not read CSV file: {e}", "error")
            return redirect(url_for("import_subjects"))

        required = {
            "semester_number",
            "subject_code",
            "department_code",
            "subject_name"
        }

        missing = required - set(df.columns)
        if missing:
            flash(
                f"Missing columns: {', '.join(sorted(missing))}",
                "error"
            )
            return redirect(url_for("import_subjects"))

        departments = {
            d.code.strip().upper(): d
            for d in Department.query.all()
        }
        semesters = {
            s.number: s
            for s in Semester.query.all()
        }

        added = 0
        skipped = 0
        errors = []

        seen_codes = set()

        for index, row in df.iterrows():
            line = index + 2

            code = str(row["subject_code"]).strip().upper()
            name = str(row["subject_name"]).strip()
            dept_code = str(row["department_code"]).strip().upper()

            try:
                sem_number = int(float(row["semester_number"]))
            except (ValueError, TypeError):
                errors.append(f"Row {line}: Invalid semester number.")
                continue

            if not code or code.lower() == "nan" or not name or name.lower() == "nan":
                errors.append(f"Row {line}: Subject code or name is missing.")
                continue

            department = departments.get(dept_code)
            semester = semesters.get(sem_number)

            if not department:
                errors.append(f"Row {line}: Department '{dept_code}' not found.")
                continue

            if not semester:
                errors.append(f"Row {line}: Semester {sem_number} not found.")
                continue

            key = (code, department.id)

            if key in seen_codes or Subject.query.filter_by(
                code=code,
                department_id=department.id
            ).first():
                skipped += 1
                continue

            seen_codes.add(key)

            db.session.add(Subject(
                name=name,
                code=code,
                department_id=department.id,
                semester_id=semester.id
            ))
            added += 1

        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            flash("Import failed. No subjects were saved.", "error")
            return redirect(url_for("import_subjects"))

        flash(
            f"Import finished: {added} added, {skipped} duplicates skipped, "
            f"{len(errors)} invalid rows.",
            "success" if not errors else "warning"
        )

        for error in errors[:10]:
            flash(error, "error")

        return redirect(url_for("subjects"))

    return render_template("import_subjects.html")

@app.route("/subjects/<int:subject_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_subject(subject_id):
    subject = Subject.query.get_or_404(subject_id)
    if request.method == "POST":
        dept_id = request.form.get("department_id") or None
        sem_id = request.form.get("semester_id") or None
        subject.name = request.form["name"].strip()
        subject.code = request.form["code"].strip().upper()
        subject.department_id = int(dept_id) if dept_id else None
        subject.semester_id = int(sem_id) if sem_id else None
        db.session.commit()
        flash("Subject updated.", "success")
        return redirect(url_for("subjects"))
    all_departments = Department.query.order_by(Department.name).all()
    all_semesters = Semester.query.order_by(Semester.number).all()
    return render_template("subject_form.html", subject=subject, departments=all_departments, semesters=all_semesters)


@app.route("/subjects/<int:subject_id>/delete", methods=["POST"])
@admin_required
@super_admin_required
def delete_subject(subject_id):
    subject = Subject.query.get_or_404(subject_id)
    db.session.delete(subject)
    db.session.commit()
    flash("Subject deleted.", "success")
    return redirect(url_for("subjects"))


# ---------------------------------------------------------------------------
# Exams CRUD
# ---------------------------------------------------------------------------

@app.route("/exams/<int:exam_id>/eligibility-rules", methods=["GET", "POST"])
@super_admin_required
def eligibility_rules(exam_id):
    exam = Exam.query.get_or_404(exam_id)
    rule = EligibilityRule.query.filter_by(exam_id=exam_id).first()

    if request.method == "POST":
        attendance_enabled = request.form.get("attendance_enabled") == "on"
        cie_enabled = request.form.get("cie_enabled") == "on"

        try:
            minimum_attendance = (
                float(request.form.get("minimum_attendance", ""))
                if attendance_enabled else None
            )
            minimum_cie_marks = (
                float(request.form.get("minimum_cie_marks", ""))
                if cie_enabled else None
            )
        except (ValueError, TypeError):
            flash("Enter valid numeric attendance and CIE thresholds.", "error")
            return redirect(url_for("eligibility_rules", exam_id=exam_id))

        if attendance_enabled and not 0 <= minimum_attendance <= 100:
            flash("Minimum attendance must be between 0 and 100.", "error")
            return redirect(url_for("eligibility_rules", exam_id=exam_id))

        if cie_enabled and not 0 <= minimum_cie_marks <= 100:
            flash("Minimum CIE marks must be between 0 and 100.", "error")
            return redirect(url_for("eligibility_rules", exam_id=exam_id))

        if rule is None:
            rule = EligibilityRule(exam_id=exam_id, created_by=current_user.id)
            db.session.add(rule)

        rule.attendance_enabled = attendance_enabled
        rule.minimum_attendance = minimum_attendance
        rule.cie_enabled = cie_enabled
        rule.minimum_cie_marks = minimum_cie_marks
        rule.fee_check_enabled = request.form.get("fee_check_enabled") == "on"
        rule.subject_check_enabled = request.form.get("subject_check_enabled") == "on"
        rule.backlog_check_enabled = request.form.get("backlog_check_enabled") == "on"
        rule.updated_at = datetime.utcnow()

        db.session.commit()
        flash("Eligibility rules saved successfully.", "success")
        return redirect(url_for("eligibility_rules", exam_id=exam_id))

    return render_template("eligibility_rules.html", exam=exam, rule=rule)


@app.route("/exams")
@admin_required
def exams():
    all_exams = Exam.query.order_by(Exam.created_at.desc()).all()
    return render_template("exams.html", exams=all_exams)


@app.route("/exams/new", methods=["GET", "POST"])
@admin_required
def new_exam():
    if request.method == "POST":
        dept_id = request.form.get("department_id") or None
        sem_id = request.form.get("semester_id") or None
        exam = Exam(
            name=request.form["name"].strip(),
            exam_type=request.form.get("exam_type", EXAM_TYPES[1]),
            department_id=int(dept_id) if dept_id else None,
            semester_id=int(sem_id) if sem_id else None,
            venue=request.form["venue"].strip(),
            reporting_time=request.form.get("reporting_time", "").strip(),
            instructions=request.form.get("instructions", "").strip(),
        )
        db.session.add(exam)
        db.session.flush()  # get exam.id before adding subjects

        subject_ids = request.form.getlist("subject_id[]")
        exam_dates = request.form.getlist("subject_date[]")
        start_times = request.form.getlist("subject_start[]")
        end_times = request.form.getlist("subject_end[]")
        added_subjects = 0
        for sid, sdate, sstart, send in zip(subject_ids, exam_dates, start_times, end_times):
            if not sid or not sdate or not sstart or not send:
                continue
            db.session.add(ExamSubject(exam_id=exam.id, subject_id=int(sid),
                                        exam_date=sdate.strip(), start_time=sstart.strip(), end_time=send.strip()))
            added_subjects += 1

        db.session.commit()
        log_action("exam.create", f"{exam.name} ({added_subjects} subject(s))")
        flash(f"Exam '{exam.name}' created with {added_subjects} subject(s).", "success")
        return redirect(url_for("exams"))

    all_departments = Department.query.order_by(Department.name).all()
    all_semesters = Semester.query.order_by(Semester.number).all()
    all_subjects = Subject.query.order_by(Subject.code).all()
    return render_template("exam_form.html", exam=None, exam_types=EXAM_TYPES,
                            departments=all_departments, semesters=all_semesters, subjects=all_subjects)


@app.route("/exams/<int:exam_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_exam(exam_id):
    exam = Exam.query.get_or_404(exam_id)
    if request.method == "POST":
        dept_id = request.form.get("department_id") or None
        sem_id = request.form.get("semester_id") or None
        exam.name = request.form["name"].strip()
        exam.exam_type = request.form.get("exam_type", EXAM_TYPES[1])
        exam.department_id = int(dept_id) if dept_id else None
        exam.semester_id = int(sem_id) if sem_id else None
        exam.venue = request.form["venue"].strip()
        exam.reporting_time = request.form.get("reporting_time", "").strip()
        exam.instructions = request.form.get("instructions", "").strip()

        # Replace the subject-wise timetable entirely with what was submitted
        ExamSubject.query.filter_by(exam_id=exam.id).delete()
        subject_ids = request.form.getlist("subject_id[]")
        exam_dates = request.form.getlist("subject_date[]")
        start_times = request.form.getlist("subject_start[]")
        end_times = request.form.getlist("subject_end[]")
        for sid, sdate, sstart, send in zip(subject_ids, exam_dates, start_times, end_times):
            if not sid or not sdate or not sstart or not send:
                continue
            db.session.add(ExamSubject(exam_id=exam.id, subject_id=int(sid),
                                        exam_date=sdate.strip(), start_time=sstart.strip(), end_time=send.strip()))

        db.session.commit()
        flash("Exam updated.", "success")
        return redirect(url_for("exams"))

    all_departments = Department.query.order_by(Department.name).all()
    all_semesters = Semester.query.order_by(Semester.number).all()
    all_subjects = Subject.query.order_by(Subject.code).all()
    return render_template("exam_form.html", exam=exam, exam_types=EXAM_TYPES,
                            departments=all_departments, semesters=all_semesters, subjects=all_subjects)


@app.route("/exams/<int:exam_id>/delete", methods=["POST"])
@admin_required
@super_admin_required
def delete_exam(exam_id):
    exam = Exam.query.get_or_404(exam_id)
    db.session.delete(exam)
    db.session.commit()
    flash("Exam deleted.", "success")
    return redirect(url_for("exams"))


# ---------------------------------------------------------------------------
# Students
# ---------------------------------------------------------------------------
@app.route("/students")
@admin_required
def students():
    q = request.args.get("q", "").strip()
    dept_filter = request.args.get("department_id", "").strip()
    sem_filter = request.args.get("semester_id", "").strip()
    query = Student.query
    if q:
        like = f"%{q}%"
        query = query.filter(db.or_(Student.name.ilike(like), Student.roll_no.ilike(like)))
    if dept_filter:
        query = query.filter(Student.department_id == int(dept_filter))
    if sem_filter:
        query = query.filter(Student.semester_id == int(sem_filter))
    all_students = query.order_by(Student.roll_no).all()
    all_departments = Department.query.order_by(Department.name).all()
    all_semesters = Semester.query.order_by(Semester.number).all()
    return render_template("students.html", students=all_students, q=q,
                            departments=all_departments, semesters=all_semesters,
                            dept_filter=dept_filter, sem_filter=sem_filter)


@app.route("/students/new", methods=["GET", "POST"])
@admin_required
def new_student():
    if request.method == "POST":
        photo_filename = ""
        photo = request.files.get("photo")
        if photo and photo.filename and allowed_file(photo.filename, app.config["ALLOWED_PHOTO_EXT"]):
            roll = secure_filename(request.form["roll_no"].strip())
            ext = photo.filename.rsplit(".", 1)[1].lower()
            photo_filename = f"{roll}.{ext}"
            photo.save(os.path.join(app.config["UPLOAD_FOLDER"], photo_filename))

        dept_id = request.form.get("department_id") or None
        sem_id = request.form.get("semester_id") or None
        student = Student(
            roll_no=request.form["roll_no"].strip(),
            name=request.form["name"].strip(),
            department_id=int(dept_id) if dept_id else None,
            semester_id=int(sem_id) if sem_id else None,
            section=request.form.get("section", "").strip(),
            email=request.form.get("email", "").strip(),
            phone=request.form.get("phone", "").strip(),
            photo_filename=photo_filename,
        )
        db.session.add(student)
        try:
            db.session.commit()
            log_action("student.create", f"{student.roll_no} ({student.name})")
            flash(f"Student '{student.name}' added.", "success")
            return redirect(url_for("students"))
        except Exception:
            db.session.rollback()
            flash("Roll number already exists.", "error")
    all_departments = Department.query.order_by(Department.name).all()
    all_semesters = Semester.query.order_by(Semester.number).all()
    return render_template("student_form.html", student=None, departments=all_departments, semesters=all_semesters)


@app.route("/students/<int:student_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_student(student_id):
    student = Student.query.get_or_404(student_id)
    all_departments = Department.query.order_by(Department.name).all()
    all_semesters = Semester.query.order_by(Semester.number).all()
    if request.method == "POST":
        new_roll = request.form["roll_no"].strip()
        if new_roll != student.roll_no and Student.query.filter_by(roll_no=new_roll).first():
            flash("That roll number is already used by another student.", "error")
            return render_template("student_form.html", student=student, departments=all_departments, semesters=all_semesters)

        photo = request.files.get("photo")
        if photo and photo.filename and allowed_file(photo.filename, app.config["ALLOWED_PHOTO_EXT"]):
            ext = photo.filename.rsplit(".", 1)[1].lower()
            photo_filename = f"{secure_filename(new_roll)}.{ext}"
            photo.save(os.path.join(app.config["UPLOAD_FOLDER"], photo_filename))
            student.photo_filename = photo_filename

        dept_id = request.form.get("department_id") or None
        sem_id = request.form.get("semester_id") or None
        student.roll_no = new_roll
        student.name = request.form["name"].strip()
        student.department_id = int(dept_id) if dept_id else None
        student.semester_id = int(sem_id) if sem_id else None
        student.section = request.form.get("section", "").strip()
        student.email = request.form.get("email", "").strip()
        student.phone = request.form.get("phone", "").strip()
        db.session.commit()
        flash(f"Student '{student.name}' updated.", "success")
        return redirect(url_for("students"))
    return render_template("student_form.html", student=student, departments=all_departments, semesters=all_semesters)


@app.route("/students/<int:student_id>/delete", methods=["POST"])
@admin_required
@super_admin_required
def delete_student(student_id):
    student = Student.query.get_or_404(student_id)
    db.session.delete(student)
    db.session.commit()
    flash("Student deleted.", "success")
    return redirect(url_for("students"))


@app.route("/students/upload", methods=["GET", "POST"])
@admin_required
def upload_students():
    if request.method == "POST":
        file = request.files.get("file")
        if not file or not allowed_file(file.filename, app.config["ALLOWED_IMPORT_EXT"]):
            flash("Please upload a .csv or .xlsx file.", "error")
            return redirect(url_for("upload_students"))

        try:
            if file.filename.lower().endswith(".csv"):
                df = pd.read_csv(file)
            else:
                df = pd.read_excel(file)
        except Exception as e:
            flash(f"Could not read file: {e}", "error")
            return redirect(url_for("upload_students"))

        required_cols = {"roll_no", "name"}
        df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]
        missing = required_cols - set(df.columns)
        if missing:
            flash(f"Missing required columns: {', '.join(missing)}. "
                  f"Required: roll_no, name (optional: department_code, semester_number, section, email, phone)", "error")
            return redirect(url_for("upload_students"))

        dept_by_code = {d.code.upper(): d for d in Department.query.all()}
        sem_by_number = {s.number: s for s in Semester.query.all()}

        added, skipped, unmatched_dept, unmatched_sem = 0, 0, 0, 0
        for _, row in df.iterrows():
            roll_no = str(row["roll_no"]).strip()
            if not roll_no or roll_no.lower() == "nan":
                continue
            if Student.query.filter_by(roll_no=roll_no).first():
                skipped += 1
                continue

            dept_id = None
            dept_code = str(row.get("department_code", "")).strip().upper() if pd.notna(row.get("department_code", "")) else ""
            if dept_code:
                dept = dept_by_code.get(dept_code)
                if dept:
                    dept_id = dept.id
                else:
                    unmatched_dept += 1

            sem_id = None
            sem_raw = row.get("semester_number", "")
            if pd.notna(sem_raw) and str(sem_raw).strip():
                try:
                    sem_num = int(float(sem_raw))
                    sem = sem_by_number.get(sem_num)
                    if sem:
                        sem_id = sem.id
                    else:
                        unmatched_sem += 1
                except (ValueError, TypeError):
                    unmatched_sem += 1

            student = Student(
                roll_no=roll_no,
                name=str(row["name"]).strip(),
                department_id=dept_id,
                semester_id=sem_id,
                section=str(row.get("section", "")).strip() if pd.notna(row.get("section", "")) else "",
                email=str(row.get("email", "")).strip() if pd.notna(row.get("email", "")) else "",
                phone=str(row.get("phone", "")).strip() if pd.notna(row.get("phone", "")) else "",
            )
            db.session.add(student)
            added += 1
        db.session.commit()

        msg = f"Import complete: {added} added, {skipped} skipped (duplicate roll numbers)."
        if unmatched_dept:
            msg += f" {unmatched_dept} row(s) had a department_code that didn't match any existing department."
        if unmatched_sem:
            msg += f" {unmatched_sem} row(s) had a semester_number that didn't match any existing semester."
        flash(msg, "success" if not (unmatched_dept or unmatched_sem) else "error")
        return redirect(url_for("students"))

    all_departments = Department.query.order_by(Department.name).all()
    all_semesters = Semester.query.order_by(Semester.number).all()
    return render_template("upload_students.html", departments=all_departments, semesters=all_semesters)


@app.route("/students/export")
@admin_required
def export_students():
    students_list = Student.query.order_by(Student.roll_no).all()
    df = pd.DataFrame([{
        "Roll No": s.roll_no, "Name": s.name,
        "Department": s.department.name if s.department else "",
        "Department Code": s.department.code if s.department else "",
        "Semester": s.semester.label if s.semester else "",
        "Section": s.section, "Email": s.email, "Phone": s.phone,
        "Has Photo": "Yes" if s.photo_filename else "No",
    } for s in students_list])
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Students")
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name="students.xlsx",
                      mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ---------------------------------------------------------------------------
# Exam Halls
# ---------------------------------------------------------------------------
@app.route("/halls")
@admin_required
def halls():
    all_halls = ExamHall.query.order_by(ExamHall.name).all()
    return render_template("halls.html", halls=all_halls)


@app.route("/halls/new", methods=["GET", "POST"])
@admin_required
def new_hall():
    if request.method == "POST":
        hall = ExamHall(
            name=request.form["name"].strip(),
            capacity=int(request.form.get("capacity", 30)),
            building=request.form.get("building", "").strip(),
            floor=request.form.get("floor", "").strip(),
        )
        db.session.add(hall)
        try:
            db.session.commit()
            log_action("hall.create", f"{hall.name} (capacity {hall.capacity})")
            flash(f"Hall '{hall.name}' added.", "success")
            return redirect(url_for("halls"))
        except Exception:
            db.session.rollback()
            flash("A hall with that name already exists.", "error")
    return render_template("hall_form.html", hall=None)


@app.route("/halls/<int:hall_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_hall(hall_id):
    hall = ExamHall.query.get_or_404(hall_id)
    if request.method == "POST":
        hall.name = request.form["name"].strip()
        hall.capacity = int(request.form.get("capacity", 30))
        hall.building = request.form.get("building", "").strip()
        hall.floor = request.form.get("floor", "").strip()
        db.session.commit()
        flash("Hall updated.", "success")
        return redirect(url_for("halls"))
    return render_template("hall_form.html", hall=hall)


@app.route("/halls/<int:hall_id>/delete", methods=["POST"])
@admin_required
@super_admin_required
def delete_hall(hall_id):
    hall = ExamHall.query.get_or_404(hall_id)
    db.session.delete(hall)
    db.session.commit()
    flash("Hall deleted.", "success")
    return redirect(url_for("halls"))


# ---------------------------------------------------------------------------
# Seat allocation
# ---------------------------------------------------------------------------
@app.route("/exams/<int:exam_id>/allocate", methods=["GET", "POST"])
@admin_required
def allocate_seats(exam_id):
    exam = Exam.query.get_or_404(exam_id)
    all_halls = ExamHall.query.order_by(ExamHall.name).all()

    if request.method == "POST":
        hall_ids = request.form.getlist("hall_ids")
        dept_filter = request.form.get("department_filter", "").strip()
        sem_filter = request.form.get("semester_filter", "").strip()
        shuffle = request.form.get("shuffle") == "on"

        if not hall_ids:
            flash("Select at least one exam hall.", "error")
            return redirect(url_for("allocate_seats", exam_id=exam_id))

        selected_halls = [db.session.get(ExamHall, int(hid)) for hid in hall_ids]
        selected_halls = [h for h in selected_halls if h]

        query = Student.query
        if dept_filter:
            query = query.filter(Student.department_id == int(dept_filter))
        if sem_filter:
            query = query.filter(Student.semester_id == int(sem_filter))
        candidate_students = query.order_by(Student.roll_no).all()

        if shuffle:
            random.shuffle(candidate_students)

        # clear existing allocations for this exam before re-allocating
        Allocation.query.filter_by(exam_id=exam_id).delete()
        db.session.commit()

        hall_idx, seat_counter = 0, 1
        created = 0
        for student in candidate_students:
            if hall_idx >= len(selected_halls):
                break  # ran out of total capacity
            hall = selected_halls[hall_idx]
            allocation = Allocation(
                student_id=student.id,
                exam_id=exam_id,
                exam_hall_id=hall.id,
                hall=hall.name,
                seat_no=f"{hall.name}-{seat_counter:03d}",
            )
            db.session.add(allocation)
            created += 1
            seat_counter += 1
            if seat_counter > hall.capacity:
                seat_counter = 1
                hall_idx += 1

        db.session.commit()
        skipped = len(candidate_students) - created
        msg = f"Seat allocation complete: {created} student(s) allocated."
        if skipped > 0:
            msg += f" {skipped} student(s) could not be seated — total hall capacity was exceeded."
        log_action("allocation.create", f"{exam.name}: {created} student(s) across {len(selected_halls)} hall(s)")
        flash(msg, "success" if skipped == 0 else "error")
        return redirect(url_for("exams"))

    all_departments = Department.query.order_by(Department.name).all()
    all_semesters = Semester.query.order_by(Semester.number).all()
    return render_template("allocate_seats.html", exam=exam, all_halls=all_halls,
                            departments=all_departments, semesters=all_semesters)


# ---------------------------------------------------------------------------
# Hall ticket generation
# ---------------------------------------------------------------------------
def _generate_ticket_for_allocation(allocation: Allocation):
    student = allocation.student
    exam = allocation.exam
    exam_subjects = ExamSubject.query.filter_by(exam_id=exam.id).order_by(
        ExamSubject.exam_date, ExamSubject.start_time
    ).all()

    photo_path = ""
    if student.photo_filename:
        photo_path = os.path.join(app.config["UPLOAD_FOLDER"], student.photo_filename)

    qr_data = f"HALLTICKET|roll={student.roll_no}|exam={exam.id}|code={allocation.verification_code}"
    qr_path = os.path.join(app.config["QR_FOLDER"], f"{allocation.id}.png")
    generate_qr_image(qr_data, qr_path)

    ticket_filename = f"HallTicket_{student.roll_no}_{exam.id}.pdf"
    ticket_path = os.path.join(app.config["TICKET_FOLDER"], ticket_filename)

    verify_url = url_for("verify_ticket", code=allocation.verification_code, _external=True)

    build_hall_ticket_pdf(
        ticket_path,
        institution_name=app.config["INSTITUTION_NAME"],
        institution_address=app.config["INSTITUTION_ADDRESS"],
        student=student, exam=exam, allocation=allocation, exam_subjects=exam_subjects,
        photo_path=photo_path, qr_path=qr_path,
        verify_base_url=verify_url,
    )

    allocation.ticket_generated = True
    allocation.ticket_filename = ticket_filename
    db.session.commit()
    return ticket_path


@app.route("/exams/<int:exam_id>/tickets", methods=["GET", "POST"])
@admin_required
def generate_tickets(exam_id):
    exam = Exam.query.get_or_404(exam_id)
    allocations = Allocation.query.filter_by(exam_id=exam_id).all()

    if request.method == "POST":
        if not allocations:
            flash("No students allocated to this exam yet. Allocate seats first.", "error")
            return redirect(url_for("generate_tickets", exam_id=exam_id))

        for allocation in allocations:
            _generate_ticket_for_allocation(allocation)

        log_action("ticket.generate", f"{exam.name}: {len(allocations)} ticket(s)")
        flash(f"Generated {len(allocations)} hall ticket(s).", "success")
        return redirect(url_for("generate_tickets", exam_id=exam_id))

    return render_template("generate_tickets.html", exam=exam, allocations=allocations,
                            mail_configured=app.config["MAIL_CONFIGURED"])


@app.route("/exams/<int:exam_id>/tickets/download-all")
@admin_required
def download_all_tickets(exam_id):
    exam = Exam.query.get_or_404(exam_id)
    allocations = Allocation.query.filter_by(exam_id=exam_id, ticket_generated=True).all()
    if not allocations:
        flash("No generated tickets to download yet.", "error")
        return redirect(url_for("generate_tickets", exam_id=exam_id))

    mem_zip = io.BytesIO()
    with zipfile.ZipFile(mem_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for allocation in allocations:
            path = os.path.join(app.config["TICKET_FOLDER"], allocation.ticket_filename)
            if os.path.exists(path):
                zf.write(path, arcname=allocation.ticket_filename)
    mem_zip.seek(0)
    zip_name = f"HallTickets_{exam.name.replace(' ', '_')}.zip"
    return send_file(mem_zip, as_attachment=True, download_name=zip_name, mimetype="application/zip")


@app.route("/tickets/<filename>")
@admin_required
def download_ticket(filename):
    path = os.path.join(app.config["TICKET_FOLDER"], secure_filename(filename))
    if not os.path.exists(path):
        abort(404)
    return send_file(path, as_attachment=True, download_name=filename)


# ---------------------------------------------------------------------------
# Attendance sheets & allocation export
# ---------------------------------------------------------------------------
@app.route("/exams/<int:exam_id>/attendance")
@admin_required
def attendance_sheet(exam_id):
    exam = Exam.query.get_or_404(exam_id)
    allocations = (Allocation.query.filter_by(exam_id=exam_id)
                   .join(Student).order_by(Allocation.hall, Student.roll_no).all())
    if not allocations:
        flash("No students allocated to this exam yet.", "error")
        return redirect(url_for("generate_tickets", exam_id=exam_id))

    # group by hall, preserving hall order of first appearance
    halls_map = {}
    for a in allocations:
        halls_map.setdefault(a.hall, []).append(a)

    out_path = os.path.join(app.config["TICKET_FOLDER"], f"Attendance_{exam.id}.pdf")
    build_attendance_sheet_pdf(
        out_path,
        institution_name=app.config["INSTITUTION_NAME"],
        exam=exam, halls_map=halls_map,
    )
    return send_file(out_path, as_attachment=True,
                      download_name=f"Attendance_{exam.name.replace(' ', '_')}.pdf")


@app.route("/exams/<int:exam_id>/allocations/export")
@admin_required
def export_allocations(exam_id):
    exam = Exam.query.get_or_404(exam_id)
    allocations = (Allocation.query.filter_by(exam_id=exam_id)
                   .join(Student).order_by(Allocation.hall, Student.roll_no).all())
    df = pd.DataFrame([{
        "Roll No": a.student.roll_no, "Name": a.student.name,
        "Department": a.student.department.code if a.student.department else "",
        "Semester": a.student.semester.label if a.student.semester else "",
        "Hall": a.hall, "Seat No": a.seat_no,
        "Ticket Generated": "Yes" if a.ticket_generated else "No",
        "Verification Code": a.verification_code,
    } for a in allocations])
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Seating")
    buf.seek(0)
    fname = f"Seating_{exam.name.replace(' ', '_')}.xlsx"
    return send_file(buf, as_attachment=True, download_name=fname,
                      mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.route("/exams/<int:exam_id>/attendance/export")
@admin_required
def export_attendance_report(exam_id):
    exam = Exam.query.get_or_404(exam_id)
    allocations = (Allocation.query.filter_by(exam_id=exam_id)
                   .join(Student).order_by(Allocation.hall, Student.roll_no).all())
    df = pd.DataFrame([{
        "Roll No": a.student.roll_no, "Name": a.student.name,
        "Department": a.student.department.code if a.student.department else "",
        "Semester": a.student.semester.label if a.student.semester else "",
        "Hall": a.hall, "Seat No": a.seat_no,
        "Status": "Present" if a.attendance_marked else "Absent",
        "Marked At": a.attendance_marked_at.strftime("%Y-%m-%d %H:%M:%S") if a.attendance_marked_at else "",
    } for a in allocations])
    total = len(allocations)
    present = sum(1 for a in allocations if a.attendance_marked)
    summary_df = pd.DataFrame([
        {"Metric": "Total Allocated", "Value": total},
        {"Metric": "Present", "Value": present},
        {"Metric": "Absent", "Value": total - present},
        {"Metric": "Attendance %", "Value": round(present / total * 100, 1) if total else 0},
    ])
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        summary_df.to_excel(writer, index=False, sheet_name="Summary")
        df.to_excel(writer, index=False, sheet_name="Attendance")
    buf.seek(0)
    fname = f"Attendance_Report_{exam.name.replace(' ', '_')}.xlsx"
    return send_file(buf, as_attachment=True, download_name=fname,
                      mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ---------------------------------------------------------------------------
# Reports hub
# ---------------------------------------------------------------------------
@app.route("/reports")
@admin_required
def reports():
    all_exams = Exam.query.order_by(Exam.created_at.desc()).all()
    return render_template("reports.html", exams=all_exams)


@app.route("/reports/students-by-department")
@admin_required
def export_students_by_department():
    rows = (db.session.query(Department.name, Department.code, db.func.count(Student.id))
            .outerjoin(Student, Student.department_id == Department.id)
            .group_by(Department.id).order_by(Department.name).all())
    df = pd.DataFrame([{"Department": name, "Code": code, "Student Count": count} for name, code, count in rows])
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="By Department")
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name="students_by_department.xlsx",
                      mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.route("/reports/students-by-semester")
@admin_required
def export_students_by_semester():
    rows = (db.session.query(Semester.label, Semester.number, db.func.count(Student.id))
            .outerjoin(Student, Student.semester_id == Semester.id)
            .group_by(Semester.id).order_by(Semester.number).all())
    df = pd.DataFrame([{"Semester": label, "Number": number, "Student Count": count} for label, number, count in rows])
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="By Semester")
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name="students_by_semester.xlsx",
                      mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.route("/reports/exam-schedule")
@admin_required
def export_exam_schedule():
    rows = []
    for exam in Exam.query.order_by(Exam.created_at).all():
        for es in exam.subjects:
            rows.append({
                "Exam": exam.name, "Type": exam.exam_type,
                "Department": exam.department.code if exam.department else "All",
                "Semester": exam.semester.label if exam.semester else "All",
                "Subject Code": es.subject.code, "Subject": es.subject.name,
                "Date": es.exam_date, "Start": es.start_time, "End": es.end_time,
                "Venue": exam.venue,
            })
    df = pd.DataFrame(rows)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Exam Schedule")
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name="exam_schedule.xlsx",
                      mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ---------------------------------------------------------------------------
# Email delivery of tickets
# ---------------------------------------------------------------------------
def _send_one_ticket_email(allocation: Allocation):
    """Returns (success: bool, message: str)."""
    student = allocation.student
    exam = allocation.exam
    if not student.email:
        return False, f"{student.name} ({student.roll_no}) has no email on file."
    if not allocation.ticket_generated or not allocation.ticket_filename:
        return False, f"{student.name} ({student.roll_no}) — ticket not generated yet."

    ticket_path = os.path.join(app.config["TICKET_FOLDER"], allocation.ticket_filename)
    if not os.path.exists(ticket_path):
        return False, f"{student.name} ({student.roll_no}) — ticket file missing on disk."

    subject = f"Hall Ticket — {exam.name}"
    date_range = f"{exam.first_date} to {exam.last_date}" if exam.first_date != exam.last_date else exam.first_date
    body = (
        f"Dear {student.name},\n\n"
        f"Please find attached your hall ticket for \"{exam.name}\" ({date_range}) "
        f"at {exam.venue}.\n\n"
        f"Hall: {allocation.hall}\nSeat: {allocation.seat_no}\n\n"
        f"Please bring this ticket along with a valid photo ID to every paper.\n\n"
        f"Regards,\n{app.config['INSTITUTION_NAME']}"
    )
    try:
        send_ticket_email(
            mail_server=app.config["MAIL_SERVER"], mail_port=app.config["MAIL_PORT"],
            mail_use_tls=app.config["MAIL_USE_TLS"], mail_username=app.config["MAIL_USERNAME"],
            mail_password=app.config["MAIL_PASSWORD"], mail_from=app.config["MAIL_DEFAULT_SENDER"],
            to_email=student.email, subject=subject, body=body,
            attachment_path=ticket_path, attachment_filename=allocation.ticket_filename,
        )
        return True, f"Sent to {student.name} ({student.email})."
    except Exception as e:
        return False, f"{student.name} ({student.roll_no}) — failed to send: {e}"


@app.route("/exams/<int:exam_id>/tickets/<int:allocation_id>/email", methods=["POST"])
@admin_required
def email_ticket(exam_id, allocation_id):
    if not app.config["MAIL_CONFIGURED"]:
        flash("Email is not configured. Set MAIL_SERVER, MAIL_USERNAME and MAIL_PASSWORD as environment variables.", "error")
        return redirect(url_for("generate_tickets", exam_id=exam_id))

    allocation = Allocation.query.get_or_404(allocation_id)
    success, message = _send_one_ticket_email(allocation)
    flash(message, "success" if success else "error")
    return redirect(url_for("generate_tickets", exam_id=exam_id))


@app.route("/exams/<int:exam_id>/tickets/email-all", methods=["POST"])
@admin_required
def email_all_tickets(exam_id):
    exam = Exam.query.get_or_404(exam_id)
    if not app.config["MAIL_CONFIGURED"]:
        flash("Email is not configured. Set MAIL_SERVER, MAIL_USERNAME and MAIL_PASSWORD as environment variables.", "error")
        return redirect(url_for("generate_tickets", exam_id=exam_id))

    allocations = Allocation.query.filter_by(exam_id=exam_id, ticket_generated=True).all()
    if not allocations:
        flash("No generated tickets to email yet.", "error")
        return redirect(url_for("generate_tickets", exam_id=exam_id))

    sent, failed = 0, []
    for allocation in allocations:
        ok, message = _send_one_ticket_email(allocation)
        if ok:
            sent += 1
        else:
            failed.append(message)

    if sent:
        flash(f"Emailed {sent} ticket(s) successfully.", "success")
    if failed:
        preview = "; ".join(failed[:5])
        more = f" (+{len(failed)-5} more)" if len(failed) > 5 else ""
        flash(f"{len(failed)} email(s) failed: {preview}{more}", "error")
    return redirect(url_for("generate_tickets", exam_id=exam_id))


# ---------------------------------------------------------------------------
# QR-based attendance marking (webcam scan at the exam hall door)
# ---------------------------------------------------------------------------
@app.route("/exams/<int:exam_id>/scan")
@admin_required
def scan_attendance(exam_id):
    exam = Exam.query.get_or_404(exam_id)
    total = Allocation.query.filter_by(exam_id=exam_id).count()
    marked = Allocation.query.filter_by(exam_id=exam_id, attendance_marked=True).count()
    return render_template("scan.html", exam=exam, total=total, marked=marked)


@app.route("/api/exams/<int:exam_id>/scan", methods=["POST"])
@admin_required
def api_mark_attendance(exam_id):
    """Called by the browser-camera QR scanner. Expects JSON: {"code": "<verification_code>"}"""
    data = request.get_json(silent=True) or {}
    code = (data.get("code") or "").strip()

    # The QR payload is "HALLTICKET|roll=...|exam=...|code=..." — extract just the code if the full string was scanned
    if "code=" in code:
        code = code.split("code=")[-1]

    allocation = Allocation.query.filter_by(verification_code=code).first()
    if not allocation:
        return jsonify({"ok": False, "reason": "not_found", "message": "No ticket matches this QR code."}), 404

    if allocation.exam_id != exam_id:
        return jsonify({
            "ok": False, "reason": "wrong_exam",
            "message": f"This ticket belongs to a different exam ({allocation.exam.name}).",
            "student": allocation.student.name, "roll_no": allocation.student.roll_no,
        }), 409

    already = allocation.attendance_marked
    if not already:
        allocation.attendance_marked = True
        allocation.attendance_marked_at = datetime.utcnow()
        db.session.commit()

    total = Allocation.query.filter_by(exam_id=exam_id).count()
    marked = Allocation.query.filter_by(exam_id=exam_id, attendance_marked=True).count()

    return jsonify({
        "ok": True,
        "already_marked": already,
        "student": allocation.student.name,
        "roll_no": allocation.student.roll_no,
        "hall": allocation.hall,
        "seat_no": allocation.seat_no,
        "total": total,
        "marked": marked,
    })


@app.route("/exams/<int:exam_id>/attendance/status")
@admin_required
def attendance_status(exam_id):
    total = Allocation.query.filter_by(exam_id=exam_id).count()
    marked = Allocation.query.filter_by(exam_id=exam_id, attendance_marked=True).count()
    return jsonify({"total": total, "marked": marked})


@app.route("/exams/<int:exam_id>/attendance/reset", methods=["POST"])
@admin_required
@super_admin_required
def reset_attendance(exam_id):
    Allocation.query.filter_by(exam_id=exam_id).update({
        Allocation.attendance_marked: False, Allocation.attendance_marked_at: None
    })
    db.session.commit()
    flash("Attendance reset for this exam.", "success")
    return redirect(url_for("scan_attendance", exam_id=exam_id))


# ---------------------------------------------------------------------------
# Public ticket verification (no login required — e.g. scanned via QR)
# ---------------------------------------------------------------------------
@app.route("/verify/<code>")
def verify_ticket(code):
    allocation = Allocation.query.filter_by(verification_code=code).first()
    if not allocation:
        return render_template("verify.html", found=False)
    return render_template("verify.html", found=True, allocation=allocation,
                            student=allocation.student, exam=allocation.exam)


# ---------------------------------------------------------------------------
# Faculty / Invigilator management (admin side)
# ---------------------------------------------------------------------------
@app.route("/admin/faculty")
@admin_required
def faculty_list():
    all_faculty = Faculty.query.order_by(Faculty.name).all()
    all_departments = Department.query.order_by(Department.name).all()
    return render_template("faculty_list.html", faculty_members=all_faculty, departments=all_departments)


@app.route("/admin/faculty/new", methods=["POST"])
@admin_required
def new_faculty():
    username = request.form.get("username", "").strip()
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip()
    password = request.form.get("password", "")
    dept_id = request.form.get("department_id") or None

    if not username or not name or len(password) < 6:
        flash("Username, name, and a password of at least 6 characters are required.", "error")
        return redirect(url_for("faculty_list"))
    if Faculty.query.filter_by(username=username).first():
        flash("That username is already taken.", "error")
        return redirect(url_for("faculty_list"))

    faculty = Faculty(username=username, name=name, email=email,
                       department_id=int(dept_id) if dept_id else None)
    faculty.set_password(password)
    db.session.add(faculty)
    db.session.commit()
    log_action("faculty.create", f"{username} ({name})")
    flash(f"Faculty account '{name}' created.", "success")
    return redirect(url_for("faculty_list"))


@app.route("/admin/faculty/<int:faculty_id>/delete", methods=["POST"])
@admin_required
@super_admin_required
def delete_faculty(faculty_id):
    faculty = Faculty.query.get_or_404(faculty_id)
    log_action("faculty.delete", f"{faculty.username} ({faculty.name})")
    db.session.delete(faculty)
    db.session.commit()
    flash("Faculty account removed.", "success")
    return redirect(url_for("faculty_list"))


@app.route("/exams/<int:exam_id>/invigilators", methods=["GET", "POST"])
@admin_required
def exam_invigilators(exam_id):
    exam = Exam.query.get_or_404(exam_id)

    if request.method == "POST":
        hall_id = request.form.get("exam_hall_id")
        faculty_id = request.form.get("faculty_id")
        if not hall_id or not faculty_id:
            flash("Select both a hall and a faculty member.", "error")
            return redirect(url_for("exam_invigilators", exam_id=exam_id))
        existing = InvigilatorAssignment.query.filter_by(
            exam_id=exam_id, exam_hall_id=int(hall_id), faculty_id=int(faculty_id)).first()
        if existing:
            flash("That faculty member is already assigned to that hall for this exam.", "error")
        else:
            db.session.add(InvigilatorAssignment(exam_id=exam_id, exam_hall_id=int(hall_id),
                                                   faculty_id=int(faculty_id)))
            db.session.commit()
            log_action("invigilator.assign", f"exam={exam_id} hall={hall_id} faculty={faculty_id}")
            flash("Invigilator assigned.", "success")
        return redirect(url_for("exam_invigilators", exam_id=exam_id))

    # Halls actually used by this exam's seat allocations
    used_hall_ids = [row[0] for row in db.session.query(Allocation.exam_hall_id)
                     .filter_by(exam_id=exam_id).distinct().all() if row[0]]
    used_halls = ExamHall.query.filter(ExamHall.id.in_(used_hall_ids)).all() if used_hall_ids else []
    all_faculty = Faculty.query.order_by(Faculty.name).all()
    assignments = (InvigilatorAssignment.query.filter_by(exam_id=exam_id)
                   .join(ExamHall).order_by(ExamHall.name).all())
    return render_template("exam_invigilators.html", exam=exam, used_halls=used_halls,
                            all_faculty=all_faculty, assignments=assignments)


@app.route("/exams/<int:exam_id>/invigilators/<int:assignment_id>/delete", methods=["POST"])
@admin_required
def delete_invigilator_assignment(exam_id, assignment_id):
    assignment = InvigilatorAssignment.query.get_or_404(assignment_id)
    db.session.delete(assignment)
    db.session.commit()
    flash("Invigilator assignment removed.", "success")
    return redirect(url_for("exam_invigilators", exam_id=exam_id))


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------
def _send_plain_email(to_email, subject, body):
    send_plain_email(
        mail_server=app.config["MAIL_SERVER"], mail_port=app.config["MAIL_PORT"],
        mail_use_tls=app.config["MAIL_USE_TLS"], mail_username=app.config["MAIL_USERNAME"],
        mail_password=app.config["MAIL_PASSWORD"], mail_from=app.config["MAIL_DEFAULT_SENDER"],
        to_email=to_email, subject=subject, body=body,
    )


@app.route("/notifications")
@admin_required
def notifications():
    all_notifications = Notification.query.order_by(Notification.created_at.desc()).limit(100).all()
    all_departments = Department.query.order_by(Department.name).all()
    all_semesters = Semester.query.order_by(Semester.number).all()
    return render_template("notifications.html", notifications=all_notifications,
                            departments=all_departments, semesters=all_semesters,
                            mail_configured=app.config["MAIL_CONFIGURED"])


@app.route("/notifications/new", methods=["POST"])
@admin_required
def new_notification():
    title = request.form.get("title", "").strip()
    message = request.form.get("message", "").strip()
    dept_id = request.form.get("department_id") or None
    sem_id = request.form.get("semester_id") or None
    send_email_now = request.form.get("send_email") == "on"

    if not title or not message:
        flash("Title and message are required.", "error")
        return redirect(url_for("notifications"))

    notice = Notification(
        title=title, message=message,
        department_id=int(dept_id) if dept_id else None,
        semester_id=int(sem_id) if sem_id else None,
        created_by=current_user.username,
    )
    db.session.add(notice)
    db.session.commit()
    log_action("notification.create", title)

    sent_count, failed_count = 0, 0
    if send_email_now and app.config["MAIL_CONFIGURED"]:
        query = Student.query.filter(Student.email != "")
        if notice.department_id:
            query = query.filter(Student.department_id == notice.department_id)
        if notice.semester_id:
            query = query.filter(Student.semester_id == notice.semester_id)
        for student in query.all():
            try:
                _send_plain_email(student.email, title, message)
                sent_count += 1
            except Exception:
                failed_count += 1
        notice.emailed = sent_count > 0
        db.session.commit()

    msg = f"Notification '{title}' posted."
    if send_email_now:
        if not app.config["MAIL_CONFIGURED"]:
            msg += " Email was requested but MAIL_SERVER is not configured, so no emails were sent."
        else:
            msg += f" Emailed to {sent_count} student(s)."
            if failed_count:
                msg += f" {failed_count} email(s) failed."
    flash(msg, "success")
    return redirect(url_for("notifications"))


@app.route("/notifications/<int:notification_id>/delete", methods=["POST"])
@admin_required
def delete_notification(notification_id):
    notice = Notification.query.get_or_404(notification_id)
    db.session.delete(notice)
    db.session.commit()
    flash("Notification removed.", "success")
    return redirect(url_for("notifications"))


# ---------------------------------------------------------------------------
# Audit Log
# ---------------------------------------------------------------------------
@app.route("/audit-log")
@admin_required
@super_admin_required
def audit_log():
    entries = AuditLog.query.order_by(AuditLog.timestamp.desc()).limit(300).all()
    return render_template("audit_log.html", entries=entries)


# ---------------------------------------------------------------------------
# Admin account management
# ---------------------------------------------------------------------------
@app.route("/account/password", methods=["GET", "POST"])
@admin_required
def change_password():
    if request.method == "POST":
        current_pw = request.form.get("current_password", "")
        new_pw = request.form.get("new_password", "")
        confirm_pw = request.form.get("confirm_password", "")

        if not current_user.check_password(current_pw):
            flash("Current password is incorrect.", "error")
        elif len(new_pw) < 6:
            flash("New password must be at least 6 characters.", "error")
        elif new_pw != confirm_pw:
            flash("New passwords do not match.", "error")
        else:
            current_user.set_password(new_pw)
            db.session.commit()
            flash("Password updated successfully.", "success")
            return redirect(url_for("dashboard"))
    return render_template("change_password.html")


@app.route("/admins")
@admin_required
@super_admin_required
def admins():
    all_admins = Admin.query.order_by(Admin.username).all()
    return render_template("admins.html", admins=all_admins, roles=ROLES)


@app.route("/admins/new", methods=["POST"])
@admin_required
@super_admin_required
def new_admin():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    role = request.form.get("role", "staff")
    if role not in ROLES:
        role = "staff"
    if not username or len(password) < 6:
        flash("Username required and password must be at least 6 characters.", "error")
        return redirect(url_for("admins"))
    if Admin.query.filter_by(username=username).first():
        flash("That username is already taken.", "error")
        return redirect(url_for("admins"))
    admin = Admin(username=username, role=role)
    admin.set_password(password)
    db.session.add(admin)
    db.session.commit()
    flash(f"Admin '{username}' created with role '{admin.role_label}'.", "success")
    return redirect(url_for("admins"))


@app.route("/admins/<int:admin_id>/delete", methods=["POST"])
@admin_required
@super_admin_required
def delete_admin(admin_id):
    if admin_id == current_user.id:
        flash("You cannot delete your own account.", "error")
        return redirect(url_for("admins"))
    admin = Admin.query.get_or_404(admin_id)
    db.session.delete(admin)
    db.session.commit()
    flash("Admin account removed.", "success")
    return redirect(url_for("admins"))


# ---------------------------------------------------------------------------
# CLI helper: create DB + default admin
# ---------------------------------------------------------------------------
@app.cli.command("init-db")
def init_db():
    """Initialize database and create secure demo admin."""
    db.create_all()

    username = os.environ.get("DEMO_ADMIN_USERNAME")
    password = os.environ.get("DEMO_ADMIN_PASSWORD")

    if not username or not password:
        raise RuntimeError(
            "Set DEMO_ADMIN_USERNAME and DEMO_ADMIN_PASSWORD."
        )

    admin = Admin.query.filter_by(username=username).first()

    if not admin:
        admin = Admin(username=username, role=ROLE_SUPER_ADMIN)
        admin.set_password(password)
        db.session.add(admin)
        db.session.commit()
        print("Demo admin account created.")
    else:
        print("Demo admin account already exists.")
if __name__ == "__main__":
    with app.app_context():
        db.create_all()
        if not Admin.query.filter_by(username="admin").first():
            admin = Admin(username="admin", role=ROLE_SUPER_ADMIN)
            admin.set_password("admin123")
            db.session.add(admin)
            db.session.commit()
            print("Created default admin -> username: admin | password: admin123")
    debug_mode = os.environ.get("FLASK_DEBUG", "true").lower() == "true"
    app.run(debug=debug_mode, host="0.0.0.0", port=5000)

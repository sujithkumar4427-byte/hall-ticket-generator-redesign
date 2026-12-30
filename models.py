import secrets
from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()


ROLE_SUPER_ADMIN = "super_admin"
ROLE_EXAM_OFFICER = "exam_officer"
ROLE_STAFF = "staff"
ROLES = [ROLE_SUPER_ADMIN, ROLE_EXAM_OFFICER, ROLE_STAFF]

EXAM_TYPES = ["Internal Assessment", "Semester End Examination", "Supplementary / Re-exam", "Practical Examination"]


class Admin(UserMixin, db.Model):
    __tablename__ = "admins"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default=ROLE_STAFF)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def is_super_admin(self):
        return self.role == ROLE_SUPER_ADMIN

    @property
    def role_label(self):
        return {"super_admin": "Super Admin", "exam_officer": "Exam Officer", "staff": "Staff"}.get(self.role, self.role)

    def get_id(self):
        return f"admin-{self.id}"


class Department(db.Model):
    __tablename__ = "departments"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), unique=True, nullable=False)   # e.g. "Computer Science & Engineering"
    code = db.Column(db.String(20), unique=True, nullable=False)    # e.g. "CSE"
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    students = db.relationship("Student", backref="department", lazy="dynamic")
    subjects = db.relationship("Subject", backref="department", lazy="dynamic")


class Semester(db.Model):
    __tablename__ = "semesters"
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.Integer, unique=True, nullable=False)     # e.g. 5
    label = db.Column(db.String(40), nullable=False)                # e.g. "Semester 5"

    students = db.relationship("Student", backref="semester", lazy="dynamic")
    subjects = db.relationship("Subject", backref="semester", lazy="dynamic")


class Subject(db.Model):
    __tablename__ = "subjects"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)                # e.g. "Database Management Systems"
    code = db.Column(db.String(30), nullable=False)                 # e.g. "CS501"
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=True)
    semester_id = db.Column(db.Integer, db.ForeignKey("semesters.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint("code", "department_id", name="uq_subject_code_dept"),
    )


class Exam(db.Model):
    """An examination *session* — e.g. 'B.Tech CSE Sem 5 End Semester Exams, Nov 2026'.
    Contains one or more subjects (papers), each with its own date/time via ExamSubject."""
    __tablename__ = "exams"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    exam_type = db.Column(db.String(60), nullable=False, default=EXAM_TYPES[1])
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=True)  # null = all departments
    semester_id = db.Column(db.Integer, db.ForeignKey("semesters.id"), nullable=True)      # null = all semesters
    venue = db.Column(db.String(200), nullable=False)          # examination center name
    reporting_time = db.Column(db.String(20), default="")      # e.g. "30 minutes before each paper"
    instructions = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    department = db.relationship("Department")
    semester = db.relationship("Semester")
    allocations = db.relationship("Allocation", backref="exam", cascade="all, delete-orphan")
    subjects = db.relationship("ExamSubject", backref="exam", cascade="all, delete-orphan",
                                order_by="ExamSubject.exam_date, ExamSubject.start_time")

    @property
    def course_label(self):
        dept = self.department.code if self.department else "All Depts"
        sem = self.semester.label if self.semester else "All Semesters"
        return f"{dept} — {sem}"

    @property
    def first_date(self):
        dates = [s.exam_date for s in self.subjects if s.exam_date]
        return min(dates) if dates else ""

    @property
    def last_date(self):
        dates = [s.exam_date for s in self.subjects if s.exam_date]
        return max(dates) if dates else ""


class ExamSubject(db.Model):
    """One paper/subject within an Exam session, with its own date and time."""
    __tablename__ = "exam_subjects"
    id = db.Column(db.Integer, primary_key=True)
    exam_id = db.Column(db.Integer, db.ForeignKey("exams.id"), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey("subjects.id"), nullable=False)
    exam_date = db.Column(db.String(20), nullable=False)       # YYYY-MM-DD
    start_time = db.Column(db.String(20), nullable=False)      # e.g. "10:00 AM"
    end_time = db.Column(db.String(20), nullable=False)

    subject = db.relationship("Subject")


class ExamHall(db.Model):
    __tablename__ = "exam_halls"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)     # e.g. "Hall A"
    capacity = db.Column(db.Integer, nullable=False, default=30)
    building = db.Column(db.String(120), default="")
    floor = db.Column(db.String(40), default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    allocations = db.relationship("Allocation", backref="hall_ref", lazy="dynamic")


class Student(UserMixin, db.Model):
    __tablename__ = "students"
    id = db.Column(db.Integer, primary_key=True)
    roll_no = db.Column(db.String(50), unique=True, nullable=False)
    name = db.Column(db.String(150), nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=True)
    semester_id = db.Column(db.Integer, db.ForeignKey("semesters.id"), nullable=True)
    section = db.Column(db.String(20), default="")
    email = db.Column(db.String(150), default="")
    phone = db.Column(db.String(20), default="")
    photo_filename = db.Column(db.String(255), default="")   # relative filename in uploads/photos
    password_hash = db.Column(db.String(255), nullable=True)  # null until the student sets a password
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    allocations = db.relationship("Allocation", backref="student", cascade="all, delete-orphan")

    @property
    def course_label(self):
        dept = self.department.code if self.department else "—"
        sem = self.semester.label if self.semester else "—"
        return f"{dept} / {sem}"

    @property
    def has_account(self):
        return bool(self.password_hash)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return bool(self.password_hash) and check_password_hash(self.password_hash, password)

    def get_id(self):
        # Prefix so Flask-Login can distinguish Student sessions from Admin/Faculty sessions
        return f"student-{self.id}"


class Faculty(UserMixin, db.Model):
    __tablename__ = "faculty"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    name = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(150), default="")
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    department = db.relationship("Department")
    assignments = db.relationship("InvigilatorAssignment", backref="faculty", cascade="all, delete-orphan")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def get_id(self):
        return f"faculty-{self.id}"


class InvigilatorAssignment(db.Model):
    """Assigns a faculty member to invigilate a specific hall for a specific exam."""
    __tablename__ = "invigilator_assignments"
    id = db.Column(db.Integer, primary_key=True)
    exam_id = db.Column(db.Integer, db.ForeignKey("exams.id"), nullable=False)
    exam_hall_id = db.Column(db.Integer, db.ForeignKey("exam_halls.id"), nullable=False)
    faculty_id = db.Column(db.Integer, db.ForeignKey("faculty.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    exam = db.relationship("Exam")
    exam_hall = db.relationship("ExamHall")

    __table_args__ = (
        db.UniqueConstraint("exam_id", "exam_hall_id", "faculty_id", name="uq_invigilator_assignment"),
    )


class Notification(db.Model):
    """An announcement, optionally scoped to a department/semester and optionally emailed out."""
    __tablename__ = "notifications"
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=True)  # null = everyone
    semester_id = db.Column(db.Integer, db.ForeignKey("semesters.id"), nullable=True)      # null = everyone
    created_by = db.Column(db.String(80), default="")
    emailed = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    department = db.relationship("Department")
    semester = db.relationship("Semester")


class AuditLog(db.Model):
    """Tracks important admin/faculty actions for accountability."""
    __tablename__ = "audit_logs"
    id = db.Column(db.Integer, primary_key=True)
    actor_role = db.Column(db.String(20), nullable=False)   # 'admin', 'faculty', 'student'
    actor_name = db.Column(db.String(120), nullable=False)
    action = db.Column(db.String(120), nullable=False)      # e.g. "student.create", "exam.delete"
    details = db.Column(db.Text, default="")
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)


class Allocation(db.Model):
    """Links a student to an exam (session) with hall/seat + a unique verification code (used in the QR).
    The hall ticket PDF lists every ExamSubject under exam.subjects as a timetable."""
    __tablename__ = "allocations"
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("students.id"), nullable=False)
    exam_id = db.Column(db.Integer, db.ForeignKey("exams.id"), nullable=False)
    exam_hall_id = db.Column(db.Integer, db.ForeignKey("exam_halls.id"), nullable=True)
    hall = db.Column(db.String(80), nullable=False)   # display name, kept even if hall record is later deleted
    seat_no = db.Column(db.String(20), nullable=False)
    attendance_marked = db.Column(db.Boolean, default=False)
    attendance_marked_at = db.Column(db.DateTime, nullable=True)
    verification_code = db.Column(db.String(40), unique=True, nullable=False,
                                   default=lambda: secrets.token_hex(8))
    ticket_generated = db.Column(db.Boolean, default=False)
    ticket_filename = db.Column(db.String(255), default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint("student_id", "exam_id", name="uq_student_exam"),
    )

# ---------------------------------------------------------------------------
# Eligibility Management
# ---------------------------------------------------------------------------

class ExamRegistration(db.Model):
    """A student's application for a particular examination."""
    __tablename__ = "exam_registrations"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("students.id"), nullable=False)
    exam_id = db.Column(db.Integer, db.ForeignKey("exams.id"), nullable=False)

    registration_number = db.Column(db.String(50), unique=True, nullable=True)
    registration_date = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    fee_status = db.Column(db.String(20), default="pending", nullable=False)
    application_status = db.Column(db.String(20), default="submitted", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    student = db.relationship("Student")
    exam = db.relationship("Exam")
    subjects = db.relationship(
        "ExamRegistrationSubject",
        backref="registration",
        cascade="all, delete-orphan"
    )

    __table_args__ = (
        db.UniqueConstraint("student_id", "exam_id", name="uq_exam_registration"),
    )


class ExamRegistrationSubject(db.Model):
    """Papers selected by a student in an examination application."""
    __tablename__ = "exam_registration_subjects"

    id = db.Column(db.Integer, primary_key=True)
    registration_id = db.Column(
        db.Integer, db.ForeignKey("exam_registrations.id"), nullable=False
    )
    exam_subject_id = db.Column(
        db.Integer, db.ForeignKey("exam_subjects.id"), nullable=False
    )
    subject_type = db.Column(db.String(20), default="regular", nullable=False)
    registration_status = db.Column(
        db.String(20), default="registered", nullable=False
    )
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    exam_subject = db.relationship("ExamSubject")

    __table_args__ = (
        db.UniqueConstraint(
            "registration_id", "exam_subject_id",
            name="uq_registration_exam_subject"
        ),
    )


class EligibilityRule(db.Model):
    """Configurable eligibility criteria for an examination."""
    __tablename__ = "eligibility_rules"

    id = db.Column(db.Integer, primary_key=True)
    exam_id = db.Column(
        db.Integer, db.ForeignKey("exams.id"), nullable=False, unique=True
    )

    attendance_enabled = db.Column(db.Boolean, default=False, nullable=False)
    minimum_attendance = db.Column(db.Float, nullable=True)

    cie_enabled = db.Column(db.Boolean, default=False, nullable=False)
    minimum_cie_marks = db.Column(db.Float, nullable=True)

    fee_check_enabled = db.Column(db.Boolean, default=True, nullable=False)
    subject_check_enabled = db.Column(db.Boolean, default=True, nullable=False)
    backlog_check_enabled = db.Column(db.Boolean, default=True, nullable=False)

    created_by = db.Column(db.Integer, db.ForeignKey("admins.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow,
        onupdate=datetime.utcnow, nullable=False
    )

    exam = db.relationship("Exam")
    creator = db.relationship("Admin", foreign_keys=[created_by])


class StudentEligibility(db.Model):
    """Overall eligibility evaluation for one examination registration."""
    __tablename__ = "student_eligibilities"

    id = db.Column(db.Integer, primary_key=True)
    registration_id = db.Column(
        db.Integer, db.ForeignKey("exam_registrations.id"),
        nullable=False, unique=True
    )
    student_id = db.Column(db.Integer, db.ForeignKey("students.id"), nullable=False)
    exam_id = db.Column(db.Integer, db.ForeignKey("exams.id"), nullable=False)

    attendance_status = db.Column(db.String(20), default="pending", nullable=False)
    cie_status = db.Column(db.String(20), default="pending", nullable=False)
    fee_status = db.Column(db.String(20), default="pending", nullable=False)
    subject_status = db.Column(db.String(20), default="pending", nullable=False)

    overall_status = db.Column(db.String(20), default="pending", nullable=False)
    approval_status = db.Column(db.String(20), default="pending", nullable=False)

    checked_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow,
        onupdate=datetime.utcnow, nullable=False
    )

    registration = db.relationship("ExamRegistration")
    student = db.relationship("Student")
    exam = db.relationship("Exam")

    subject_results = db.relationship(
        "SubjectEligibility",
        backref="eligibility",
        cascade="all, delete-orphan"
    )

    evidence = db.relationship(
        "EligibilityEvidence",
        backref="eligibility",
        cascade="all, delete-orphan",
        foreign_keys="EligibilityEvidence.eligibility_id"
    )

    approvals = db.relationship(
        "EligibilityApproval",
        backref="eligibility",
        cascade="all, delete-orphan"
    )

    audit_entries = db.relationship(
        "EligibilityAuditLog",
        backref="eligibility",
        cascade="all, delete-orphan"
    )

    __table_args__ = (
        db.UniqueConstraint("student_id", "exam_id", name="uq_student_eligibility"),
    )


class SubjectEligibility(db.Model):
    """Eligibility result for an individual registered examination paper."""
    __tablename__ = "subject_eligibilities"

    id = db.Column(db.Integer, primary_key=True)
    eligibility_id = db.Column(
        db.Integer, db.ForeignKey("student_eligibilities.id"), nullable=False
    )
    registration_subject_id = db.Column(
        db.Integer,
        db.ForeignKey("exam_registration_subjects.id"),
        nullable=False
    )

    attendance_percentage = db.Column(db.Float, nullable=True)
    cie_marks = db.Column(db.Float, nullable=True)
    eligibility_status = db.Column(
        db.String(20), default="pending", nullable=False
    )
    remarks = db.Column(db.Text, default="")
    checked_at = db.Column(db.DateTime, nullable=True)

    registration_subject = db.relationship("ExamRegistrationSubject")

    __table_args__ = (
        db.UniqueConstraint(
            "eligibility_id", "registration_subject_id",
            name="uq_subject_eligibility"
        ),
    )


class EligibilityEvidence(db.Model):
    """Documents and supporting evidence submitted for eligibility."""
    __tablename__ = "eligibility_evidence"

    id = db.Column(db.Integer, primary_key=True)
    eligibility_id = db.Column(
        db.Integer, db.ForeignKey("student_eligibilities.id"), nullable=False
    )
    subject_eligibility_id = db.Column(
        db.Integer, db.ForeignKey("subject_eligibilities.id"), nullable=True
    )

    evidence_type = db.Column(db.String(50), nullable=False)
    file_path = db.Column(db.String(255), nullable=True)
    verification_status = db.Column(
        db.String(20), default="pending", nullable=False
    )

    uploaded_by_admin_id = db.Column(
        db.Integer, db.ForeignKey("admins.id"), nullable=True
    )
    verified_by_admin_id = db.Column(
        db.Integer, db.ForeignKey("admins.id"), nullable=True
    )
    verified_at = db.Column(db.DateTime, nullable=True)
    remarks = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    subject_eligibility = db.relationship("SubjectEligibility")
    uploaded_by = db.relationship("Admin", foreign_keys=[uploaded_by_admin_id])
    verified_by = db.relationship("Admin", foreign_keys=[verified_by_admin_id])


class EligibilityApproval(db.Model):
    """Stores every administrator approval or rejection decision."""
    __tablename__ = "eligibility_approvals"

    id = db.Column(db.Integer, primary_key=True)
    eligibility_id = db.Column(
        db.Integer, db.ForeignKey("student_eligibilities.id"), nullable=False
    )
    approved_by = db.Column(db.Integer, db.ForeignKey("admins.id"), nullable=False)

    approval_role = db.Column(db.String(30), nullable=False)
    decision = db.Column(db.String(20), nullable=False)
    remarks = db.Column(db.Text, default="")
    approved_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    admin = db.relationship("Admin")


class EligibilityAuditLog(db.Model):
    """Records changes to eligibility and approval decisions."""
    __tablename__ = "eligibility_audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    eligibility_id = db.Column(
        db.Integer, db.ForeignKey("student_eligibilities.id"), nullable=False
    )
    admin_id = db.Column(db.Integer, db.ForeignKey("admins.id"), nullable=True)

    action = db.Column(db.String(100), nullable=False)
    old_status = db.Column(db.String(30), default="")
    new_status = db.Column(db.String(30), default="")
    remarks = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

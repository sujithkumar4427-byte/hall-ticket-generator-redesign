# 🎓 Hall Ticket Generation System

\<p align="center">   A Web-Based College Examination Management System \</p>

\<p align="center">   \<a href="[https://hall-ticket-generator-redesign.onrender.com](https://hall-ticket-generator-redesign.onrender.com)">Live Demo\</a> ·   \<a href="[https://github.com/sujithkumar4427-byte/hall-ticket-generator-redesign](https://github.com/sujithkumar4427-byte/hall-ticket-generator-redesign)">GitHub Repository\</a> \</p>

\<p align="center">   \<img src="[https://img.shields.io/badge/Python-3.13-blue?logo=python](https://img.shields.io/badge/Python-3.13-blue?logo=python)" />   \<img src="[https://img.shields.io/badge/Flask-3.0-black?logo=flask](https://img.shields.io/badge/Flask-3.0-black?logo=flask)" />   \<img src="[https://img.shields.io/badge/Database-SQLite-blue?logo=sqlite](https://img.shields.io/badge/Database-SQLite-blue?logo=sqlite)" />   \<img src="[https://img.shields.io/badge/Deployment-Render-purple](https://img.shields.io/badge/Deployment-Render-purple)" />   \<img src="[https://img.shields.io/badge/Tests-Pytest-green](https://img.shields.io/badge/Tests-Pytest-green)" /> \</p>

## 📌 Project Overview

The **Hall Ticket Generation System** is a centralized, web-based college examination management application developed using Python Flask and SQLite.

It streamlines examination activities such as student management, academic structure management, examination scheduling, seat allocation, hall ticket generation, QR-code verification, attendance tracking, and reporting.

The application provides three separate portals for administrators, faculty/invigilators, and students, with role-based access control and secure authentication.

**Live Application:** [https://hall-ticket-generator-redesign.onrender.com](https://hall-ticket-generator-redesign.onrender.com)

**Repository:** [https://github.com/sujithkumar4427-byte/hall-ticket-generator-redesign](https://github.com/sujithkumar4427-byte/hall-ticket-generator-redesign)

## 📸 Application Screenshots

### Admin Dashboard

![Admin Dashboard](docs/screenshots/admin-dashboard.png)

### Student Management

![Student Management](docs/screenshots/student-management-design.png)
## Features

### Academics & Exams
- **Academic structure** — real Departments, Semesters, and Subjects; students
  and exams are linked to these instead of free-text fields
- **Multi-subject examinations** — an "Exam" is a session (e.g. "End Semester
  Examinations — Nov 2026") that can contain any number of subject papers,
  each with its own date and time. One hall ticket lists the full subject-wise
  timetable, exactly like a real college hall ticket
- **Exam hall management** — real halls with name, capacity, building and floor
- **Real seat allocation** — pick which halls to use from checkboxes; students
  fill each hall to its actual capacity, in roll order or shuffled, optionally
  filtered by department/semester

### Three Portals
- **Admin portal** — full management access, role-gated (Super Admin / Exam
  Officer / Staff — only Super Admins can delete records or manage other
  admin accounts)
- **Faculty / Invigilator portal** — separate login; faculty see only the
  exam halls they've been assigned to, can view the room roster, and mark
  attendance by scanning tickets
- **Student portal** — students activate their own account (roll number +
  the email on file + a chosen password), then log in to view their own
  exams, download their hall tickets, see announcements, and change their password

### Hall Tickets & Verification
- **PDF hall tickets** — student photo, a unique hall ticket number,
  department/semester/section, a subject-wise timetable table, seat number, and a QR code
- **QR-code verification** — each ticket has a unique code; opening its link
  (`/verify/<code>`) shows a public page confirming the student's identity, exam, hall and seat
- **Attendance sheets** — one-click PDF, grouped by hall, with signature lines
- **QR-based attendance marking** — admins scan from any exam's "Scan
  Attendance" page; faculty scan from their own assigned-room page. Manual
  code-entry fallback if a camera isn't available.
- **Email delivery** — send a ticket to a student's email as a PDF attachment,
  individually or in bulk

### Notifications & Accountability
- **Notifications** — post announcements scoped to everyone, a department, or
  a semester; optionally email them out immediately. Students see relevant
  notices on their dashboard.
- **Audit log** — every significant admin/faculty action (creating/deleting
  students, exams, faculty, marking attendance, posting notices, assigning
  invigilators) is recorded with actor, action, and timestamp — viewable by Super Admins
- **CSRF protection** — all state-changing forms and the QR-scan AJAX calls are
  protected via Flask-WTF

### Reports
- Per-exam **attendance report** (present/absent + attendance %) as Excel
- Students-by-department and students-by-semester exports
- Full exam schedule export (every subject/date/time across every exam)
- Seating list and full student list exports

### Everything Else
- **Bulk import/export** — CSV/Excel for students; ZIP download of all
  tickets for an exam
- **Advanced dashboard** — counts, per-exam ticket-generation progress bars,
  and department/semester bar charts
- **Dark mode**, **mobile-responsive UI**, **print-friendly styling**
- **Custom 403/404/500 error pages** — no raw stack traces shown to users
- **Automated test suite** (pytest) covering auth, CRUD, exam/subject
  timetables, seat allocation, ticket generation, QR verification, attendance
  marking, and role-based authorization boundaries

## Project Structure

```
hall_ticket_system/
├── app.py                 # Flask app & all routes
├── config.py               # Configuration (paths, branding, email — edit institution details here)
├── models.py                # Admin, Department, Semester, Subject, Exam, ExamSubject, ExamHall,
│                             #   Student, Faculty, InvigilatorAssignment, Notification, AuditLog, Allocation
├── utils.py                  # QR code + hall ticket + attendance sheet PDF generation, email sending
├── requirements.txt
├── templates/                # Jinja2 HTML templates (admin, faculty, and student views)
├── static/style.css           # Light/dark theme variables + responsive/print rules
├── tests/                     # pytest suite — see "Running Tests" below
├── uploads/photos/           # Uploaded student photos land here
└── generated/
    ├── tickets/               # Generated PDF hall tickets & attendance sheets
    └── qrcodes/                # Generated QR code images
```

### Data model at a glance

- **Department** (name, code) and **Semester** (number, label) are lookup tables.
- **Subject** (name, code) optionally belongs to a Department + Semester.
- **Exam** is a *session* — optionally targets one Department/Semester (or
  "all"), with a `venue`, `exam_type`, `reporting_time`, and instructions.
- **ExamSubject** is a join row: one subject's date/time within an Exam.
- **Student** belongs to a Department + Semester (+ optional section), and can
  optionally have a `password_hash` to log into the student portal.
- **Faculty** is a separate login-capable account, optionally tied to a Department.
- **InvigilatorAssignment** links a Faculty member to a specific Exam + Hall.
- **ExamHall** is a physical room with a capacity.
- **Allocation** ties a Student to an Exam with a hall/seat, a unique QR
  verification code, ticket-generation status, and attendance status.
- **Notification** is an announcement, optionally scoped to a Department/Semester.
- **AuditLog** records `(actor_role, actor_name, action, details, timestamp)`.

## Setup

1. **Install dependencies** (Python 3.10+ recommended):
   ```bash
   pip install -r requirements.txt
   ```

2. **Run the app** — the first run automatically creates `hall_tickets.db`
   and a default **Super Admin** account:
   ```bash
   python app.py
   ```
   - Username: `admin`
   - Password: `admin123`

   **Change this password before any real use** — log in, go to
   **Account → Change Password**, or from the Admins page create your own
   Super Admin and remove the default one.

3. Open **http://localhost:5000** in your browser and log in.

## Three Portals — Login URLs

| Portal | URL | Who uses it |
|---|---|---|
| Admin | `/login` | Exam office staff — full management |
| Faculty | `/faculty/login` | Invigilators — assigned rooms + attendance scanning |
| Student | `/student/login` | Students — view their own exams/tickets |

**Students self-activate**: an admin creates the Student record (with an
email on file); the student then visits `/student/setup`, enters their roll
number + that same email to prove identity, and chooses a password. There's
no separate "registration" step for admins to run — just make sure the
student's email is correct when you add or import them.

**Faculty accounts are admin-created only** (Faculty → Add Faculty Account) —
there's no self-registration for invigilators, since assigning exam access
should go through the exam office.

## Enabling Email Delivery (optional)

Ticket emailing and notification emails are off until you configure SMTP
credentials as environment variables before starting the app:

```bash
export MAIL_SERVER=smtp.gmail.com
export MAIL_PORT=587
export MAIL_USE_TLS=true
export MAIL_USERNAME=you@gmail.com
export MAIL_PASSWORD=your-app-password   # for Gmail, use an App Password, not your login password
export MAIL_DEFAULT_SENDER=you@gmail.com
python app.py
```

Once set: "Email" buttons appear on the ticket-management page, and the
"also email this now" checkbox on Notifications actually sends. Without these
variables, those options are hidden/disabled with a note explaining what to configure.

## QR Attendance Scanning

Two ways to scan:
- **Admin-side**: from any exam's ticket page, click **"📷 Scan Attendance (QR)"**
  — scans for that entire exam, any hall.
- **Faculty-side**: from their dashboard ("My Rooms"), a faculty member clicks
  **"📷 Scan Attendance"** for a room they're assigned to — scans are scoped to
  just that exam + hall; a ticket for a different room is rejected with a
  clear message.

Both use the device camera (works great on a phone/tablet browser) with a
live Present/Total counter, and both fall back to a manual "enter
verification code" box if the camera isn't available.

## Typical Workflow

1. **Set up academics** — Departments → add each department (name + code);
   Semesters → add each semester number in use; Subjects → add subjects,
   each optionally tied to a department/semester.
2. **Add exam halls** — Halls → Add Hall, give each a name and real seating capacity.
3. **Add students** — either one-by-one (Students → Add Student, with optional
   photo) or in bulk (Students → Bulk Import) using a CSV/Excel file with
   columns: `roll_no, name` (required) and `department_code, semester_number,
   section, email, phone` (optional). A correct email lets the student
   activate their own portal login later.
4. **Add faculty accounts** (optional, for invigilator scanning) — Faculty →
   Add Faculty Account.
5. **Create an exam** — Exams → New Exam. Pick an exam type, optionally scope
   it to one department/semester, set the venue and reporting time, then add
   one row per subject with its own date/time — this becomes the timetable
   printed on the hall ticket.
6. **Allocate seats** — from the Exams list, click "Allocate Seats", check off
   which halls to use (each fills to its own capacity), optionally filter by
   department/semester or shuffle the order.
7. **Assign invigilators** (optional) — from the Exams list, click
   "Invigilators", and assign a faculty member to each hall used by that exam.
8. **Generate tickets** — click "Tickets" for that exam, then "Generate All
   Tickets". This creates one PDF per student with their photo, a unique hall
   ticket number, the full subject-wise timetable, seat number, and a QR code.
9. **Print the attendance sheet** — same page, "Attendance Sheet (PDF)" —
   one printable roster per hall with signature columns.
10. **Distribute** — download individual PDFs, the full ZIP, email tickets
    directly to students, or export the seating list to Excel.
11. **Post a notification** (optional) — Notices → let students know the
    schedule is out, optionally emailing everyone matching a department/semester.
12. **On exam day** — an admin or the assigned faculty member opens the Scan
    page and scans each student's ticket to mark attendance live.
13. **Verify at the exam hall** — scanning the QR code (or opening the printed
    verification link) opens `/verify/<code>`, a public page confirming the
    ticket is genuine.
14. **Pull reports afterward** — Reports → attendance report (present/absent
    + %), seating list, department/semester stats, or the full exam schedule.

## Admin Roles

| Role | Can do |
|---|---|
| **Super Admin** | Everything, including deleting exams/students/halls/faculty, managing other admin accounts, viewing the Audit Log |
| **Exam Officer** | Manage exams, halls, students, faculty, allocations, tickets, notifications (no deletes, no admin management) |
| **Staff** | Same day-to-day access as Exam Officer, intended for front-desk/data-entry use |

Manage accounts from **Admins** (visible only to Super Admins). Every admin
can update their own password from **Account**. Every significant action
(creating/deleting records, marking attendance, posting notices, assigning
invigilators) is recorded in the **Audit Log** (Super Admin only).

## Running Tests

An automated pytest suite covers authentication (all three portals), student
CRUD, exam/subject-timetable creation, seat allocation capacity limits, ticket
generation, QR verification, attendance marking, and role-based authorization
boundaries (confirming students/faculty/staff genuinely can't reach routes
they shouldn't — not just that the buttons are hidden).

```bash
pip install -r requirements.txt   # includes pytest
pytest tests/ -v
```

Tests run against a temporary SQLite database (created and destroyed per
test) and don't touch your real `hall_tickets.db`.

## Customization

- **Branding**: edit `INSTITUTION_NAME` and `INSTITUTION_ADDRESS` in `config.py`.
- **Ticket layout**: edit `build_hall_ticket_pdf()` in `utils.py` (built with
  reportlab — positions are in mm from the page edges).
- **Attendance sheet layout**: edit `build_attendance_sheet_pdf()` in `utils.py`.
- **Default instructions**: edit the `default_instructions` string in `utils.py`,
  or override per-exam via the "Special Instructions" field when creating an exam.
- **Theme colors**: edit the CSS variables at the top of `static/style.css`
  (`:root` for light mode, `[data-theme="dark"]` for dark mode).

## Notes on Production Use

By default this runs with Flask's built-in dev server in debug mode, which is
fine for local use or a trusted internal network but **not for public deployment**.
For production:
- Set `FLASK_DEBUG=false` as an environment variable (defaults to `true` for
  local development convenience) — debug mode shows an interactive traceback
  on errors instead of the custom 500 page, and should never be on in production
- Run behind a real WSGI server (e.g. `gunicorn app:app`)
- Set a strong, secret `SECRET_KEY` via environment variable
- Put it behind HTTPS
- Consider PostgreSQL/MySQL instead of SQLite if you expect heavy concurrent use
- CSRF protection (Flask-WTF) is already enabled by default

## Roadmap Status

This build covers Phases A through F of the original roadmap:
- **Phase A** — Academic structure (Departments/Semesters/Subjects) + multi-subject exams
- **Phase B** — Student self-login and portal
- **Phase C** — Faculty/Invigilator accounts, room assignment, invigilator-driven attendance
- **Phase D** — Notifications (in-app + optional email)
- **Phase E** — Audit log, CSRF protection, custom 403/404/500 pages
- **Phase F** — Expanded reports (attendance, dept/semester stats, exam schedule) + automated test suite

Ideas for further extension:
- SMS delivery of tickets (alongside the existing email delivery)
- Per-hall floor plans with visual seat maps
- Automatic reminder emails as the exam date approaches
- Pagination on the Audit Log and student list for very large datasets
- REST API layer with token auth, if you need programmatic access outside the browser UI


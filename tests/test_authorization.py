from conftest import login_admin


def test_student_cannot_access_admin_pages(client, app, super_admin):
    from app import db
    from models import Student

    login_admin(client, super_admin)
    with app.app_context():
        student = Student(roll_no="CSE101", name="Neha Sharma", email="neha@example.com")
        db.session.add(student)
        db.session.commit()
    client.get("/logout")

    client.post("/student/setup", data={
        "roll_no": "CSE101", "email": "neha@example.com",
        "password": "student123", "confirm_password": "student123",
    })
    client.post("/student/login", data={"roll_no": "CSE101", "password": "student123"})

    for path in ["/students", "/exams", "/departments", "/admins", "/admin/faculty"]:
        resp = client.get(path, follow_redirects=False)
        assert resp.status_code in (302, 403), f"student was not blocked from {path}"


def test_faculty_cannot_access_admin_pages(client, app, super_admin):
    from app import db
    from models import Faculty

    login_admin(client, super_admin)
    with app.app_context():
        faculty = Faculty(username="profsmith", name="Prof. Smith")
        faculty.set_password("faculty123")
        db.session.add(faculty)
        db.session.commit()
    client.get("/logout")

    client.post("/faculty/login", data={"username": "profsmith", "password": "faculty123"})

    for path in ["/students", "/exams", "/departments", "/admins", "/admin/faculty"]:
        resp = client.get(path, follow_redirects=False)
        assert resp.status_code in (302, 403), f"faculty was not blocked from {path}"


def test_staff_admin_cannot_delete_exam(client, staff_admin):
    login_admin(client, staff_admin)
    client.post("/exams/new", data={
        "name": "Test Exam", "exam_type": "Internal Assessment", "venue": "Block B",
    })
    resp = client.post("/exams/1/delete", follow_redirects=True)
    assert b"Super Admin" in resp.data


def test_staff_admin_cannot_manage_other_admins(client, staff_admin):
    login_admin(client, staff_admin)
    resp = client.get("/admins", follow_redirects=True)
    assert b"Super Admin" in resp.data


def test_unauthenticated_cannot_access_faculty_portal(client):
    resp = client.get("/faculty", follow_redirects=False)
    assert resp.status_code == 302


def test_unauthenticated_cannot_access_admin_faculty_management(client):
    resp = client.get("/admin/faculty", follow_redirects=False)
    assert resp.status_code == 302


def test_unauthenticated_cannot_access_student_portal(client):
    resp = client.get("/student", follow_redirects=False)
    assert resp.status_code == 302

import re
from conftest import login_admin


def _setup_and_generate_ticket(client):
    client.post("/departments/new", data={"name": "Computer Science", "code": "CSE"})
    client.post("/halls/new", data={"name": "Hall A", "capacity": "5"})
    client.post("/students/new", data={"roll_no": "CSE101", "name": "Neha Sharma", "department_id": "1"})
    client.post("/exams/new", data={
        "name": "Test Exam", "exam_type": "Internal Assessment",
        "venue": "Block B", "reporting_time": "",
    })
    resp = client.get("/exams/1/allocate")
    hall_ids = re.findall(r'name="hall_ids" value="(\d+)"', resp.get_data(as_text=True))
    client.post("/exams/1/allocate", data={"hall_ids": hall_ids})
    client.post("/exams/1/tickets")


def test_qr_verification_valid_code(client, super_admin, app):
    login_admin(client, super_admin)
    _setup_and_generate_ticket(client)

    from models import Allocation
    with app.app_context():
        code = Allocation.query.first().verification_code

    resp = client.get(f"/verify/{code}")
    assert b"Valid Hall Ticket" in resp.data
    assert b"Neha Sharma" in resp.data


def test_qr_verification_invalid_code(client, super_admin):
    login_admin(client, super_admin)
    resp = client.get("/verify/nonexistent-code-123")
    assert b"Not Found" in resp.data


def test_mark_attendance_via_api(client, super_admin, app):
    login_admin(client, super_admin)
    _setup_and_generate_ticket(client)

    from models import Allocation
    with app.app_context():
        code = Allocation.query.first().verification_code

    resp = client.post("/api/exams/1/scan", json={"code": code})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["ok"] is True
    assert data["already_marked"] is False

    with app.app_context():
        allocation = Allocation.query.first()
        assert allocation.attendance_marked is True


def test_mark_attendance_twice_reports_already_marked(client, super_admin, app):
    login_admin(client, super_admin)
    _setup_and_generate_ticket(client)

    from models import Allocation
    with app.app_context():
        code = Allocation.query.first().verification_code

    client.post("/api/exams/1/scan", json={"code": code})
    resp = client.post("/api/exams/1/scan", json={"code": code})
    data = resp.get_json()
    assert data["already_marked"] is True


def test_mark_attendance_invalid_code_returns_404(client, super_admin):
    login_admin(client, super_admin)
    resp = client.post("/api/exams/1/scan", json={"code": "bogus"})
    assert resp.status_code == 404

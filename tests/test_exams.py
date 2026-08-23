import re
from conftest import login_admin


def _setup_full_academics(client):
    client.post("/departments/new", data={"name": "Computer Science", "code": "CSE"})
    client.post("/semesters/new", data={"number": "5", "label": "Semester 5"})
    client.post("/subjects/new", data={"name": "DBMS", "code": "CS501", "department_id": "1", "semester_id": "1"})
    client.post("/halls/new", data={"name": "Hall A", "capacity": "5"})
    client.post("/students/new", data={
        "roll_no": "CSE101", "name": "Neha Sharma",
        "department_id": "1", "semester_id": "1", "email": "neha@example.com",
    })


def test_create_exam_with_subject_timetable(client, super_admin):
    login_admin(client, super_admin)
    _setup_full_academics(client)

    resp = client.post("/exams/new", data={
        "name": "Test Exam", "exam_type": "Semester End Examination",
        "department_id": "1", "semester_id": "1", "venue": "Block B", "reporting_time": "",
        "subject_id[]": "1", "subject_date[]": "2026-10-01",
        "subject_start[]": "9:00 AM", "subject_end[]": "12:00 PM",
    }, follow_redirects=True)
    assert resp.status_code == 200

    resp = client.get("/exams")
    assert b"Test Exam" in resp.data
    assert b"2026-10-01" in resp.data


def test_seat_allocation_respects_capacity(client, super_admin):
    login_admin(client, super_admin)
    client.post("/departments/new", data={"name": "Computer Science", "code": "CSE"})
    client.post("/halls/new", data={"name": "Hall A", "capacity": "2"})  # only 2 seats
    for roll in ["S1", "S2", "S3"]:  # 3 students, 2 seats
        client.post("/students/new", data={"roll_no": roll, "name": roll, "department_id": "1"})
    client.post("/exams/new", data={
        "name": "Capacity Test", "exam_type": "Internal Assessment",
        "venue": "Block B", "reporting_time": "",
    })

    resp = client.get("/exams/1/allocate")
    hall_ids = re.findall(r'name="hall_ids" value="(\d+)"', resp.get_data(as_text=True))
    resp = client.post("/exams/1/allocate", data={"hall_ids": hall_ids}, follow_redirects=True)
    # should warn that not everyone could be seated
    assert b"could not be seated" in resp.data


def test_generate_ticket_creates_allocation_record(client, super_admin, app):
    login_admin(client, super_admin)
    _setup_full_academics(client)
    client.post("/exams/new", data={
        "name": "Test Exam", "exam_type": "Semester End Examination",
        "department_id": "1", "semester_id": "1", "venue": "Block B", "reporting_time": "",
        "subject_id[]": "1", "subject_date[]": "2026-10-01",
        "subject_start[]": "9:00 AM", "subject_end[]": "12:00 PM",
    })
    resp = client.get("/exams/1/allocate")
    hall_ids = re.findall(r'name="hall_ids" value="(\d+)"', resp.get_data(as_text=True))
    client.post("/exams/1/allocate", data={"hall_ids": hall_ids})
    client.post("/exams/1/tickets")

    from models import Allocation
    with app.app_context():
        allocation = Allocation.query.first()
        assert allocation.ticket_generated is True
        assert allocation.ticket_filename != ""

import os
import smtplib
from email.message import EmailMessage
import qrcode
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader


def generate_qr_image(data: str, out_path: str):
    """Generate a QR code PNG encoding the verification data."""
    img = qrcode.make(data, box_size=6, border=2)
    img.save(out_path)
    return out_path


def build_hall_ticket_pdf(out_path, *, institution_name, institution_address,
                           student, exam, allocation, exam_subjects, photo_path, qr_path,
                           verify_base_url=""):
    """
    Render a single hall ticket as a PDF, including a subject-wise timetable.
    student, exam, allocation are model instances (or simple namespaces with matching attrs).
    exam_subjects: list of ExamSubject rows (each with .subject.code, .subject.name, .exam_date, .start_time, .end_time)
    """
    c = canvas.Canvas(out_path, pagesize=A4)
    width, height = A4

    margin = 15 * mm
    card_top = height - margin
    card_width = width - 2 * margin

    # --- Outer border (double-line effect) ---
    c.setLineWidth(1.5)
    c.setStrokeColor(colors.HexColor("#1F3A5F"))
    c.rect(margin, margin, card_width, height - 2 * margin, stroke=1, fill=0)
    c.setLineWidth(0.5)
    c.setStrokeColor(colors.HexColor("#C9A227"))
    c.rect(margin + 2.5 * mm, margin + 2.5 * mm, card_width - 5 * mm, height - 2 * margin - 5 * mm, stroke=1, fill=0)

    # --- Header band with gradient-like effect ---
    header_h = 30 * mm
    c.setFillColor(colors.HexColor("#1F3A5F"))
    c.rect(margin, card_top - header_h, card_width, header_h, stroke=0, fill=1)
    # Accent line under header
    c.setFillColor(colors.HexColor("#C9A227"))
    c.rect(margin, card_top - header_h - 1.5 * mm, card_width, 1.5 * mm, stroke=0, fill=1)

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 17)
    c.drawCentredString(width / 2, card_top - 11 * mm, institution_name)
    c.setFont("Helvetica", 10)
    c.drawCentredString(width / 2, card_top - 17 * mm, institution_address)
    c.setFont("Helvetica-Bold", 13)
    c.drawCentredString(width / 2, card_top - 25 * mm, "EXAMINATION HALL TICKET")

    ty = card_top - header_h - 12 * mm

    # --- Photo box (top right of body) with border ---
    photo_w, photo_h = 32 * mm, 38 * mm
    photo_x = width - margin - 12 * mm - photo_w
    photo_y = ty - photo_h + 4 * mm
    c.setStrokeColor(colors.HexColor("#1F3A5F"))
    c.setLineWidth(1.0)
    c.rect(photo_x, photo_y, photo_w, photo_h, stroke=1, fill=0)
    if photo_path and os.path.exists(photo_path):
        try:
            c.drawImage(ImageReader(photo_path), photo_x + 1, photo_y + 1,
                        width=photo_w - 2, height=photo_h - 2,
                        preserveAspectRatio=True, anchor='c', mask='auto')
        except Exception:
            c.setFont("Helvetica", 8)
            c.setFillColor(colors.HexColor("#6B7280"))
            c.drawCentredString(photo_x + photo_w / 2, photo_y + photo_h / 2, "Photo")
    else:
        c.setFont("Helvetica", 8)
        c.setFillColor(colors.HexColor("#6B7280"))
        c.drawCentredString(photo_x + photo_w / 2, photo_y + photo_h / 2, "Photo")

    # --- Student details (left column) ---
    label_x = margin + 12 * mm
    value_x = label_x + 42 * mm
    line_gap = 7.5 * mm

    def field(label, value, ty):
        c.setFont("Helvetica-Bold", 10)
        c.setFillColor(colors.HexColor("#1F3A5F"))
        c.drawString(label_x, ty, label)
        c.setFont("Helvetica", 10)
        c.setFillColor(colors.black)
        c.drawString(value_x, ty, str(value))
        return ty - line_gap

    dept_name = student.department.name if student.department else "-"
    sem_label = student.semester.label if student.semester else "-"
    hall_ticket_no = f"HT-{exam.id:04d}-{allocation.id:05d}"

    ty = field("Student Name", student.name, ty)
    ty = field("Roll Number / USN", student.roll_no, ty)
    ty = field("Department", dept_name, ty)
    ty = field("Semester", sem_label, ty)
    if student.section:
        ty = field("Section", student.section, ty)

    # move below photo box for the rest (ensure no overlap)
    ty = min(ty, photo_y - 8 * mm)

    # --- Section divider ---
    c.setLineWidth(0.8)
    c.setStrokeColor(colors.HexColor("#C9A227"))
    c.line(margin + 6 * mm, ty, width - margin - 6 * mm, ty)
    ty -= 10 * mm

    c.setFont("Helvetica-Bold", 11)
    c.setFillColor(colors.HexColor("#1F3A5F"))
    c.drawString(label_x, ty, "EXAMINATION DETAILS")
    ty -= 9 * mm

    ty = field("Hall Ticket No.", hall_ticket_no, ty)
    ty = field("Examination", exam.name, ty)
    ty = field("Exam Type", exam.exam_type, ty)
    ty = field("Examination Center", exam.venue, ty)
    ty = field("Examination Hall", allocation.hall, ty)
    ty = field("Seat Number", allocation.seat_no, ty)
    if exam.reporting_time:
        ty = field("Reporting Time", exam.reporting_time, ty)

    ty -= 4 * mm
    c.setLineWidth(0.8)
    c.setStrokeColor(colors.HexColor("#C9A227"))
    c.line(margin + 6 * mm, ty, width - margin - 6 * mm, ty)
    ty -= 10 * mm

    # --- Subject-wise timetable ---
    c.setFont("Helvetica-Bold", 11)
    c.setFillColor(colors.HexColor("#1F3A5F"))
    c.drawString(label_x, ty, "SUBJECT-WISE TIMETABLE")
    ty -= 8 * mm

    col_code = label_x
    col_subject = label_x + 22 * mm
    col_date = label_x + 92 * mm
    col_time = label_x + 122 * mm
    table_right = width - margin - 12 * mm
    row_h = 6.5 * mm

    # Table header with accent background
    c.setFillColor(colors.HexColor("#1F3A5F"))
    c.rect(label_x, ty - row_h + 2 * mm, table_right - label_x, row_h, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(col_code + 1 * mm, ty - 4 * mm, "Code")
    c.drawString(col_subject + 1 * mm, ty - 4 * mm, "Subject")
    c.drawString(col_date + 1 * mm, ty - 4 * mm, "Date")
    c.drawString(col_time + 1 * mm, ty - 4 * mm, "Time")
    ty -= row_h

    c.setFont("Helvetica", 8.5)
    if exam_subjects:
        for idx, es in enumerate(exam_subjects):
            if ty - row_h < margin + 40 * mm:
                # Running out of room mid-table — continue the timetable on a fresh page
                c.showPage()
                c.setLineWidth(1.5)
                c.setStrokeColor(colors.HexColor("#1F3A5F"))
                c.rect(margin, margin, card_width, height - 2 * margin, stroke=1, fill=0)
                c.setLineWidth(0.5)
                c.setStrokeColor(colors.HexColor("#C9A227"))
                c.rect(margin + 2.5 * mm, margin + 2.5 * mm, card_width - 5 * mm, height - 2 * margin - 5 * mm, stroke=1, fill=0)
                c.setFillColor(colors.HexColor("#1F3A5F"))
                c.setFont("Helvetica-Bold", 11)
                c.drawString(margin + 12 * mm, card_top - 14 * mm,
                             f"Timetable (continued) — {student.name} ({student.roll_no})")
                ty = card_top - 26 * mm
                c.setFillColor(colors.HexColor("#1F3A5F"))
                c.rect(label_x, ty - row_h + 2 * mm, table_right - label_x, row_h, stroke=0, fill=1)
                c.setFillColor(colors.white)
                c.setFont("Helvetica-Bold", 8.5)
                c.drawString(col_code + 1 * mm, ty - 4 * mm, "Code")
                c.drawString(col_subject + 1 * mm, ty - 4 * mm, "Subject")
                c.drawString(col_date + 1 * mm, ty - 4 * mm, "Date")
                c.drawString(col_time + 1 * mm, ty - 4 * mm, "Time")
                ty -= row_h
                c.setFont("Helvetica", 8.5)

            # Alternate row shading
            if idx % 2 == 0:
                c.setFillColor(colors.HexColor("#F4F6F9"))
                c.rect(label_x, ty - row_h + 2 * mm, table_right - label_x, row_h, stroke=0, fill=1)
            c.setStrokeColor(colors.HexColor("#DADFE6"))
            c.setLineWidth(0.4)
            c.line(label_x, ty - row_h + 2 * mm, table_right, ty - row_h + 2 * mm)
            c.setFillColor(colors.black)
            c.drawString(col_code + 1 * mm, ty - 4 * mm, es.subject.code)
            c.drawString(col_subject + 1 * mm, ty - 4 * mm, es.subject.name[:40])
            c.drawString(col_date + 1 * mm, ty - 4 * mm, es.exam_date)
            c.drawString(col_time + 1 * mm, ty - 4 * mm, f"{es.start_time}-{es.end_time}")
            ty -= row_h
    else:
        c.setFont("Helvetica-Oblique", 8.5)
        c.setFillColor(colors.black)
        c.drawString(col_code + 1 * mm, ty - 4 * mm, "No subjects have been added to this examination yet.")
        ty -= row_h

    ty -= 6 * mm

    # If there isn't enough room left for the QR/instructions/signature block, continue on a fresh page
    required_space = 55 * mm
    if (ty - margin) < required_space:
        c.showPage()
        c.setLineWidth(1.5)
        c.setStrokeColor(colors.HexColor("#1F3A5F"))
        c.rect(margin, margin, card_width, height - 2 * margin, stroke=1, fill=0)
        c.setLineWidth(0.5)
        c.setStrokeColor(colors.HexColor("#C9A227"))
        c.rect(margin + 2.5 * mm, margin + 2.5 * mm, card_width - 5 * mm, height - 2 * margin - 5 * mm, stroke=1, fill=0)
        c.setFillColor(colors.HexColor("#1F3A5F"))
        c.setFont("Helvetica-Bold", 11)
        c.drawString(margin + 12 * mm, card_top - 14 * mm, f"{hall_ticket_no} — {student.name} ({student.roll_no})")
        ty = card_top - 26 * mm

    # --- QR code + verification code ---
    qr_size = 26 * mm
    if qr_path and os.path.exists(qr_path):
        c.drawImage(ImageReader(qr_path), label_x, ty - qr_size, width=qr_size, height=qr_size)
    c.setFont("Helvetica", 8)
    c.setFillColor(colors.black)
    c.drawString(label_x, ty - qr_size - 5 * mm, f"Verification Code: {allocation.verification_code}")
    if verify_base_url:
        c.drawString(label_x, ty - qr_size - 9 * mm, f"Verify at: {verify_base_url}")

    # --- Instructions box with border ---
    instr_x = label_x + qr_size + 15 * mm
    instr_w = table_right - instr_x
    c.setFont("Helvetica-Bold", 9)
    c.setFillColor(colors.HexColor("#1F3A5F"))
    c.drawString(instr_x, ty, "Instructions:")
    c.setFont("Helvetica", 8)
    c.setFillColor(colors.black)
    default_instructions = (
        exam.instructions.strip() if exam.instructions and exam.instructions.strip() else
        "1. Bring this hall ticket and a valid photo ID to every paper.\n"
        "2. Arrive at least 30 minutes before the scheduled time.\n"
        "3. Electronic devices are not permitted inside the hall.\n"
        "4. Follow all instructions given by the invigilator."
    )
    ln_y = ty - 5 * mm
    for line in default_instructions.split("\n"):
        words = line.split(" ")
        cur = ""
        for w in words:
            test = (cur + " " + w).strip()
            if c.stringWidth(test, "Helvetica", 8) > instr_w:
                c.drawString(instr_x, ln_y, cur)
                ln_y -= 4 * mm
                cur = w
            else:
                cur = test
        if cur:
            c.drawString(instr_x, ln_y, cur)
            ln_y -= 4 * mm

    ty = min(ty - qr_size - 9 * mm, ln_y) - 6 * mm

    # --- Signature lines ---
    sig_y = ty
    c.setLineWidth(0.8)
    c.setStrokeColor(colors.black)
    c.line(label_x, sig_y, label_x + 50 * mm, sig_y)
    c.setFont("Helvetica", 8)
    c.setFillColor(colors.black)
    c.drawString(label_x, sig_y - 4 * mm, "Student Signature")

    sig2_x = table_right - 50 * mm
    c.line(sig2_x, sig_y, sig2_x + 50 * mm, sig_y)
    c.drawString(sig2_x, sig_y - 4 * mm, "Controller of Examinations")

    c.showPage()
    c.save()
    return out_path


def build_attendance_sheet_pdf(out_path, *, institution_name, exam, halls_map):
    """
    Render a room-wise attendance sheet PDF.
    halls_map: dict of { hall_name: [Allocation, ...] }, one page per hall.
    """
    c = canvas.Canvas(out_path, pagesize=A4)
    width, height = A4
    margin = 15 * mm

    for hall_name, allocations in halls_map.items():
        y = height - margin

        # Header with accent band
        c.setFillColor(colors.HexColor("#1F3A5F"))
        c.rect(margin, y - 20 * mm, width - 2 * margin, 20 * mm, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 15)
        c.drawCentredString(width / 2, y - 8 * mm, institution_name)
        c.setFont("Helvetica", 10)
        c.drawCentredString(width / 2, y - 14 * mm, "EXAMINATION ATTENDANCE SHEET")

        y -= 30 * mm
        c.setFillColor(colors.black)
        c.setFont("Helvetica-Bold", 11)
        c.drawString(margin, y, f"Exam: {exam.name}")
        c.drawRightString(width - margin, y, f"Dates: {exam.first_date} to {exam.last_date}" if exam.first_date != exam.last_date else f"Date: {exam.first_date}")
        y -= 6 * mm
        c.setFont("Helvetica", 10)
        c.drawString(margin, y, f"Type: {exam.exam_type}")
        c.drawRightString(width - margin, y, f"Hall: {hall_name}")
        y -= 6 * mm
        c.drawString(margin, y, f"Total Students in this Hall: {len(allocations)}")

        y -= 12 * mm

        # Table header
        col_seat = margin
        col_roll = margin + 25 * mm
        col_name = margin + 65 * mm
        col_sign = margin + 135 * mm
        row_h = 8.5 * mm

        def draw_row_header():
            nonlocal y
            c.setFillColor(colors.HexColor("#1F3A5F"))
            c.rect(margin, y - row_h + 2 * mm, width - 2 * margin, row_h, stroke=0, fill=1)
            c.setFillColor(colors.white)
            c.setFont("Helvetica-Bold", 9)
            c.drawString(col_seat + 1 * mm, y - 4 * mm, "Seat")
            c.drawString(col_roll + 1 * mm, y - 4 * mm, "Roll No")
            c.drawString(col_name + 1 * mm, y - 4 * mm, "Student Name")
            c.drawString(col_sign + 1 * mm, y - 4 * mm, "Signature")
            y -= row_h

        draw_row_header()

        c.setFont("Helvetica", 9)
        for idx, a in enumerate(allocations):
            if y < margin + 20 * mm:
                c.showPage()
                y = height - margin
                draw_row_header()
                c.setFont("Helvetica", 9)

            # Alternate row shading
            if idx % 2 == 0:
                c.setFillColor(colors.HexColor("#F4F6F9"))
                c.rect(margin, y - row_h + 2 * mm, width - 2 * margin, row_h, stroke=0, fill=1)
            c.setStrokeColor(colors.HexColor("#DADFE6"))
            c.setLineWidth(0.4)
            c.line(margin, y - row_h + 2 * mm, width - margin, y - row_h + 2 * mm)

            c.setFillColor(colors.black)
            c.drawString(col_seat + 1 * mm, y - 4 * mm, a.seat_no)
            c.drawString(col_roll + 1 * mm, y - 4 * mm, a.student.roll_no)
            c.drawString(col_name + 1 * mm, y - 4 * mm, a.student.name[:35])
            y -= row_h

        # Footer signatures
        y -= 14 * mm
        if y < margin + 20 * mm:
            c.showPage()
            y = height - margin - 20 * mm

        c.setStrokeColor(colors.black)
        c.setLineWidth(0.8)
        c.line(margin, y, margin + 55 * mm, y)
        c.setFont("Helvetica", 8)
        c.drawString(margin, y - 4 * mm, "Invigilator Signature")

        c.line(width - margin - 55 * mm, y, width - margin, y)
        c.drawString(width - margin - 55 * mm, y - 4 * mm, "Controller of Examinations")

    c.save()
    return out_path


def send_ticket_email(*, mail_server, mail_port, mail_use_tls, mail_username,
                       mail_password, mail_from, to_email, subject, body,
                       attachment_path, attachment_filename):
    """Send a hall ticket PDF as an email attachment via SMTP. Raises on failure."""
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = mail_from
    msg["To"] = to_email
    msg.set_content(body)

    with open(attachment_path, "rb") as f:
        msg.add_attachment(f.read(), maintype="application", subtype="pdf",
                            filename=attachment_filename)

    with smtplib.SMTP(mail_server, mail_port, timeout=20) as server:
        if mail_use_tls:
            server.starttls()
        server.login(mail_username, mail_password)
        server.send_message(msg)


def send_plain_email(*, mail_server, mail_port, mail_use_tls, mail_username,
                      mail_password, mail_from, to_email, subject, body):
    """Send a plain-text email with no attachment (used for notifications). Raises on failure."""
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = mail_from
    msg["To"] = to_email
    msg.set_content(body)

    with smtplib.SMTP(mail_server, mail_port, timeout=20) as server:
        if mail_use_tls:
            server.starttls()
        server.login(mail_username, mail_password)
        server.send_message(msg)
"""Printable IAEC meeting attendance sheet and agenda PDFs."""
from __future__ import annotations

from sqlalchemy.orm import Session

from crud.exceptions import CRUDNotFoundError
from crud.formb_internal import get_meeting_form_b_summary
from crud.iaec_members import get_meeting_attendance
from crud.iaec_schedule_v_pdf import _default_item1_text
from database.lmcpafm_models import FormB, FormBInvestigator, IAECMeeting
from utils.date_format import format_display_date
from utils.pdf_branding import BrandedPDF, _safe_text


def _pdf_bytes(pdf: BrandedPDF) -> bytes:
    out = pdf.output(dest="S")
    if isinstance(out, (bytes, bytearray)):
        return bytes(out)
    return out.encode("latin-1")


def _meeting_or_raise(db: Session, meeting_id: int) -> IAECMeeting:
    meeting = db.query(IAECMeeting).filter(IAECMeeting.id == meeting_id).first()
    if meeting is None:
        raise CRUDNotFoundError("Meeting not found.")
    return meeting


def meeting_file_stem(meeting: IAECMeeting) -> str:
    number = str(meeting.meeting_number or meeting.id).replace("/", "_").replace(" ", "_")
    date_label = meeting.date.strftime("%d-%m-%Y") if meeting.date else "undated"
    return f"IAEC_Meeting_{number}_{date_label}"


def _meeting_meta_lines(meeting: IAECMeeting) -> list[str]:
    time_text = f" at {meeting.meeting_time}" if meeting.meeting_time else ""
    return [
        f"Meeting number: {meeting.meeting_number or meeting.id}",
        f"Date: {format_display_date(meeting.date)}{time_text}",
        f"Venue: {meeting.venue or '-'}",
    ]


def _clean_name(value: str | None) -> str:
    return " ".join((value or "").split())


def format_form_b_investigators(db: Session, form_b_id: int, fallback_pi: str | None) -> str:
    rows = (
        db.query(FormBInvestigator)
        .filter(FormBInvestigator.form_b_id == form_b_id)
        .order_by(FormBInvestigator.id.asc())
        .all()
    )
    pi_names: list[str] = []
    co_names: list[str] = []
    student_names: list[str] = []
    seen: set[str] = set()

    def _add(bucket: list[str], name: str) -> None:
        cleaned = _clean_name(name)
        key = cleaned.lower()
        if not cleaned or key in seen:
            return
        seen.add(key)
        bucket.append(cleaned)

    for row in rows:
        role = (row.project_role or "").strip().lower()
        if role == "principal_investigator":
            _add(pi_names, row.name)
        elif role == "co_investigator":
            _add(co_names, row.name)
        elif role == "student_contributor":
            _add(student_names, row.name)

    if not pi_names and fallback_pi:
        _add(pi_names, fallback_pi)

    parts: list[str] = []
    if pi_names:
        parts.append(", ".join(pi_names) + " (PI)")
    if co_names:
        parts.append(", ".join(co_names) + " (Co-I)")
    if student_names:
        parts.append(", ".join(student_names) + " (Student)")
    return "; ".join(parts) if parts else (_clean_name(fallback_pi) or "-")


def format_animal_requirements(requirements: list[dict]) -> str:
    if not requirements:
        return "-"
    parts = []
    for row in requirements:
        species = (row.get("species_name") or "").strip()
        strain = (row.get("strain_name") or "").strip()
        count = row.get("count")
        label = species
        if strain:
            label = f"{species} / {strain}" if species else strain
        if count is not None:
            label = f"{label} ({count})" if label else str(count)
        if label:
            parts.append(label)
    return "; ".join(parts) if parts else "-"


def department_for_form_b(db: Session, form_b_id: int) -> str:
    form_b = db.query(FormB).filter(FormB.id == form_b_id).first()
    if form_b is None or not isinstance(form_b.application_data, dict):
        return "-"
    step1 = form_b.application_data.get("step1") or {}
    department = _clean_name(step1.get("department") if isinstance(step1, dict) else None)
    return department or "-"


class _AttendancePDF(BrandedPDF):
    def header(self):
        super().header()
        self.set_font("Helvetica", "B", 10)
        self.cell(0, 6, "IAEC Meeting Attendance Sheet", ln=True, align="C")
        self.ln(1)


class _AgendaPDF(BrandedPDF):
    def header(self):
        super().header()
        self.set_font("Helvetica", "B", 10)
        self.cell(0, 6, "IAEC Meeting Agenda", ln=True, align="C")
        self.ln(1)


def render_meeting_attendance_sheet_pdf(db: Session, meeting_id: int) -> bytes:
    meeting = _meeting_or_raise(db, meeting_id)
    attendance = get_meeting_attendance(db, meeting_id)

    pdf = _AttendancePDF()
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.add_page()
    pdf.set_font("Helvetica", "", 10)
    for line in _meeting_meta_lines(meeting):
        pdf.set_x(pdf.l_margin)
        pdf.cell(0, 6, _safe_text(line), ln=True)
    pdf.ln(2)
    pdf.set_font("Helvetica", "I", 9)
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(
        pdf.epw,
        5,
        _safe_text("Members may mark Present and sign against their names."),
    )
    pdf.ln(3)

    cols = [12, 62, 52, 22, 42]
    headers = ["S.No.", "Name", "Designation in IAEC", "Present", "Signature with date"]
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_x(pdf.l_margin)
    for width, label in zip(cols, headers):
        pdf.cell(width, 8, _safe_text(label), border=1, align="C")
    pdf.ln()

    pdf.set_font("Helvetica", "", 9)
    if not attendance:
        pdf.set_x(pdf.l_margin)
        pdf.cell(
            sum(cols),
            8,
            _safe_text("No IAEC members configured. Add members before printing this sheet."),
            border=1,
            ln=True,
        )
    else:
        for index, entry in enumerate(attendance, start=1):
            pdf.set_x(pdf.l_margin)
            pdf.cell(cols[0], 10, str(index), border=1, align="C")
            pdf.cell(cols[1], 10, _safe_text((entry.get("full_name") or "")[:40]), border=1)
            pdf.cell(cols[2], 10, _safe_text((entry.get("designation") or "")[:34]), border=1)
            pdf.cell(cols[3], 10, "", border=1)
            pdf.cell(cols[4], 10, "", border=1)
            pdf.ln()

    pdf.ln(8)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_x(pdf.l_margin)
    pdf.cell(90, 6, _safe_text("Member Secretary: ______________________"), ln=False)
    pdf.cell(0, 6, _safe_text("Chairperson: ______________________"), ln=True)
    return _pdf_bytes(pdf)


def render_meeting_agenda_pdf(db: Session, meeting_id: int) -> bytes:
    meeting = _meeting_or_raise(db, meeting_id)
    protocol_rows = get_meeting_form_b_summary(db, meeting_id)
    item1 = (meeting.minutes_item1 or "").strip() or _default_item1_text(db, meeting)
    item2 = (meeting.minutes_item2 or meeting.minutes or "").strip() or "Other agenda items, if any."

    pdf = _AgendaPDF(orientation="L")
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.add_page()
    pdf.set_font("Helvetica", "", 10)
    for line in _meeting_meta_lines(meeting):
        pdf.set_x(pdf.l_margin)
        pdf.cell(0, 6, _safe_text(line), ln=True)
    pdf.ln(3)

    pdf.set_font("Helvetica", "B", 11)
    pdf.set_x(pdf.l_margin)
    pdf.cell(0, 7, _safe_text("Item 1 - Confirmation of previous minutes"), ln=True)
    pdf.set_font("Helvetica", "", 10)
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(pdf.epw, 5, _safe_text(item1))
    pdf.ln(3)

    pdf.set_font("Helvetica", "B", 11)
    pdf.set_x(pdf.l_margin)
    pdf.cell(0, 7, _safe_text("Item 2 - Other agenda"), ln=True)
    pdf.set_font("Helvetica", "", 10)
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(pdf.epw, 5, _safe_text(item2))
    pdf.ln(3)

    pdf.set_font("Helvetica", "B", 11)
    pdf.set_x(pdf.l_margin)
    pdf.cell(0, 7, _safe_text("Item 3 - Form B protocols for consideration"), ln=True)
    pdf.ln(1)

    if not protocol_rows:
        pdf.set_font("Helvetica", "", 10)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, 5, _safe_text("No Form B applications are assigned to this meeting."))
        return _pdf_bytes(pdf)

    raw_cols = [12, 46, 100, 78, 42]
    scale = pdf.epw / sum(raw_cols)
    cols = [width * scale for width in raw_cols]
    headers = ["#", "Protocol", "Title", "Investigators", "Animals"]

    def _draw_agenda_row(cells: list[str], *, header: bool = False) -> None:
        line_h = 4.2
        pdf.set_font("Helvetica", "B" if header else "", 8)
        heights = [
            max(1, len(pdf.multi_cell(width - 2, line_h, _safe_text(cell), split_only=True)))
            for width, cell in zip(cols, cells)
        ]
        row_h = max(8, line_h * max(heights) + 2)
        if pdf.get_y() + row_h > pdf.page_break_trigger:
            pdf.add_page()
            _draw_agenda_row(headers, header=True)
            pdf.set_font("Helvetica", "B" if header else "", 8)
        y0 = pdf.get_y()
        x = pdf.l_margin
        for width, cell in zip(cols, cells):
            pdf.rect(x, y0, width, row_h)
            pdf.set_xy(x + 1, y0 + 1)
            pdf.multi_cell(width - 2, line_h, _safe_text(cell))
            x += width
        pdf.set_xy(pdf.l_margin, y0 + row_h)

    _draw_agenda_row(headers, header=True)
    for index, row in enumerate(protocol_rows, start=1):
        investigators = format_form_b_investigators(
            db, row["form_b_id"], row.get("investigator_name")
        )
        _draw_agenda_row(
            [
                str(index),
                row.get("protocol_number") or "Pending",
                row.get("project_title") or "",
                investigators,
                format_animal_requirements(row.get("animal_requirements") or []),
            ]
        )

    pdf.ln(6)
    pdf.set_font("Helvetica", "I", 8)
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(
        pdf.epw,
        4,
        _safe_text(f"Protocols on agenda: {len(protocol_rows)}"),
    )
    return _pdf_bytes(pdf)

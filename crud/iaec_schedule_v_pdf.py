from __future__ import annotations

from sqlalchemy import func
from sqlalchemy.orm import Session

from crud.exceptions import CRUDNotFoundError
from crud.formb_study_plan import get_study_plan_total_animals
from crud.iaec_members import get_meeting_attendance
from database.lmcpafm_models import Cage, IAECMeeting
from utils.date_format import format_display_date
from utils.institution import (
    get_cpcsea_registration_number,
    get_establishment_address,
    get_establishment_name,
)
from utils.pdf_branding import BrandedPDF, _safe_text


class _ScheduleVPDF(BrandedPDF):
    def header(self):
        super().header()
        self.set_x(self.l_margin)
        self.set_font("Helvetica", "B", 10)
        self.cell(0, 6, "IAEC Meeting Minutes (Schedule V format)", ln=True, align="C")
        self.ln(1)


def _paragraph(pdf: BrandedPDF, text: str, height: float = 5) -> None:
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(pdf.epw, height, _safe_text(text))


def _pdf_bytes(pdf: BrandedPDF) -> bytes:
    out = pdf.output(dest="S")
    if isinstance(out, (bytes, bytearray)):
        return bytes(out)
    return out.encode("latin-1")


def get_total_housing_capacity(db: Session) -> int:
    total = db.query(func.coalesce(func.sum(Cage.capacity), 0)).scalar()
    return int(total or 0)


def _format_species_str(requirements: list[dict]) -> str:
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
        if count:
            label = f"{label} ({count})"
        if label:
            parts.append(label)
    return "; ".join(parts) if parts else "-"


def _proposed_animal_count(db: Session, form_b_id: int, requirements: list[dict]) -> int | None:
    from_study_plan = get_study_plan_total_animals(db, form_b_id)
    if from_study_plan is not None:
        return from_study_plan
    if requirements:
        return sum(int(row.get("count") or 0) for row in requirements)
    return None




def _default_item1_text(db: Session, meeting: IAECMeeting) -> str:
    previous = (
        db.query(IAECMeeting)
        .filter(IAECMeeting.date < meeting.date)
        .order_by(IAECMeeting.date.desc(), IAECMeeting.id.desc())
        .first()
    )
    if previous is None:
        return (
            "Not applicable - no prior IAEC meeting on record. "
            "Minutes of the previous meeting were not required."
        )
    prev_no = previous.meeting_number or str(previous.id)
    prev_date = format_display_date(previous.date)
    return (
        f"The minutes of IAEC meeting No. {prev_no} held on {prev_date} were read. "
        "The committee confirmed the minutes as recorded."
    )


def render_schedule_v_pdf(db: Session, meeting_id: int) -> bytes:
    meeting = db.query(IAECMeeting).filter(IAECMeeting.id == meeting_id).first()
    if meeting is None:
        raise CRUDNotFoundError("Meeting not found.")

    attendance = get_meeting_attendance(db, meeting_id)

    from crud.iaec_meeting_minutes import build_meeting_agenda_minutes

    agenda_items = build_meeting_agenda_minutes(db, meeting)
    item1_entry = next((item for item in agenda_items if item["section"] == "item1"), None)
    item1 = (item1_entry or {}).get("agenda") or _default_item1_text(db, meeting)
    item1_discussion = ((item1_entry or {}).get("discussion") or "").strip()
    item2_entries = [item for item in agenda_items if item["section"] == "item2"]
    protocol_entries = [item for item in agenda_items if item["section"] == "item3"]

    pdf = _ScheduleVPDF()
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.add_page()
    pdf.set_x(pdf.l_margin)

    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 7, "Format for submission of minutes of the meeting of IAEC (Schedule V)", ln=True)
    pdf.set_font("Helvetica", "I", 8)
    _paragraph(
        pdf,
        "Upload signed copy to CPCSEA Establishment Login within 15 days of the meeting. "
        "Minutes may be signed physically with ink or digitally.",
        height=4,
    )
    pdf.ln(2)

    pdf.set_font("Helvetica", "", 10)
    _paragraph(pdf, f"Name and address of establishment: {get_establishment_name()}")
    _paragraph(pdf, get_establishment_address())
    _paragraph(pdf, f"Registration number of establishment: {get_cpcsea_registration_number()}")
    _paragraph(
        pdf,
        f"Date and time of IAEC meeting: {format_display_date(meeting.date)}"
        f"{f' at {meeting.meeting_time}' if meeting.meeting_time else ''}",
    )
    _paragraph(pdf, f"Venue: {meeting.venue or '-'}")
    if meeting.meeting_number:
        _paragraph(pdf, f"IAEC meeting number: {meeting.meeting_number}")

    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 6, "Minutes of the Meeting", ln=True)
    pdf.ln(1)

    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(0, 5, "Item No. 1: Reading and confirmation of minutes of last IAEC meeting", ln=True)
    pdf.set_font("Helvetica", "", 9)
    _paragraph(pdf, item1, height=4)
    if item1_discussion:
        pdf.set_font("Helvetica", "B", 9)
        _paragraph(pdf, "Discussion:", height=4)
        pdf.set_font("Helvetica", "", 9)
        _paragraph(pdf, item1_discussion, height=4)
    pdf.ln(2)

    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(0, 5, "Item No. 2: Agenda (other business)", ln=True)
    pdf.set_font("Helvetica", "", 9)
    if not item2_entries:
        _paragraph(pdf, "Other agenda items as discussed in the meeting.", height=4)
    for entry in item2_entries:
        pdf.set_font("Helvetica", "B", 9)
        _paragraph(pdf, f"{entry['number']}. {entry['agenda']}", height=4)
        discussion = (entry.get("discussion") or "").strip()
        pdf.set_font("Helvetica", "", 9)
        _paragraph(pdf, f"Discussion: {discussion or 'Not recorded.'}", height=4)
        pdf.ln(1)
    pdf.ln(1)

    pdf.add_page(orientation="L")
    pdf.set_margins(10, 38, 10)
    pdf.set_x(pdf.l_margin)

    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(
        0,
        5,
        "Item No. 3: Decision / Recommendation of IAEC on research protocols",
        ln=True,
    )
    pdf.ln(1)

    from crud.iaec_meeting_minutes import build_meeting_approval_table

    approval_rows = build_meeting_approval_table(db, meeting_id)
    raw_cols = [38, 62, 58, 24, 28, 50]
    scale = pdf.epw / sum(raw_cols)
    col_widths = [width * scale for width in raw_cols]
    headers = [
        "Project ID",
        "Project Title",
        "Name of Investigators",
        "No. of animals requested",
        "No. of animals approved by IAEC",
        "Remarks",
    ]

    def _draw_approval_row(cells: list[str], *, header: bool = False) -> None:
        line_h = 3.8
        pdf.set_font("Helvetica", "B" if header else "", 7)
        heights = [
            max(1, len(pdf.multi_cell(width - 2, line_h, _safe_text(cell), split_only=True)))
            for width, cell in zip(col_widths, cells)
        ]
        row_h = max(8, line_h * max(heights) + 2)
        if pdf.get_y() + row_h > pdf.page_break_trigger:
            pdf.add_page(orientation="L")
            pdf.set_margins(10, 38, 10)
            _draw_approval_row(headers, header=True)
            pdf.set_font("Helvetica", "B" if header else "", 7)
        y0 = pdf.get_y()
        x = pdf.l_margin
        for width, cell in zip(col_widths, cells):
            pdf.rect(x, y0, width, row_h)
            pdf.set_xy(x + 1, y0 + 1)
            pdf.multi_cell(width - 2, line_h, _safe_text(cell))
            x += width
        pdf.set_xy(pdf.l_margin, y0 + row_h)

    _draw_approval_row(headers, header=True)
    if not approval_rows:
        pdf.set_font("Helvetica", "", 8)
        pdf.set_x(pdf.l_margin)
        pdf.cell(sum(col_widths), 6, _safe_text("No protocols assigned to this meeting."), border=1, ln=True)
    for row in approval_rows:
        requested = row.get("animals_requested")
        approved = row.get("animals_approved")
        _draw_approval_row(
            [
                row.get("project_id") or "Pending",
                row.get("project_title") or "",
                row.get("investigators") or "",
                "-" if requested is None else str(requested),
                "-" if approved is None else str(approved),
                row.get("remarks") or "",
            ]
        )

    protocol_discussions = [
        entry for entry in protocol_entries if (entry.get("discussion") or "").strip()
    ]
    if protocol_discussions:
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_x(pdf.l_margin)
        pdf.cell(0, 5, "Discussion on research protocols", ln=True)
        pdf.set_font("Helvetica", "", 8)
        for entry in protocol_discussions:
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(
                pdf.epw,
                4,
                _safe_text(
                    f"{entry['number']} {entry.get('protocol_number') or ''}: {entry['discussion']}"
                ),
            )

    pdf.add_page(orientation="P")
    pdf.set_margins(10, 38, 10)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 8, _safe_text("Attendance sheet - IAEC members present"), ln=True)
    pdf.ln(2)

    att_cols = [10, 55, 65, 60]
    pdf.set_font("Helvetica", "B", 9)
    for width, label in zip(att_cols, ["S.No.", "Name", "Designation in IAEC", "Signature with date"]):
        pdf.cell(width, 7, _safe_text(label), border=1)
    pdf.ln()

    pdf.set_font("Helvetica", "", 9)
    if not attendance:
        pdf.cell(
            sum(att_cols),
            8,
            _safe_text("No IAEC members configured. Add members in LMCPAFM before exporting."),
            border=1,
            ln=True,
        )
    else:
        serial = 0
        for entry in attendance:
            if not entry.get("present"):
                continue
            serial += 1
            pdf.cell(att_cols[0], 8, str(serial), border=1)
            pdf.cell(att_cols[1], 8, _safe_text(entry["full_name"][:40]), border=1)
            pdf.cell(att_cols[2], 8, _safe_text(entry["designation"][:45]), border=1)
            pdf.cell(att_cols[3], 8, "", border=1)
            pdf.ln()

        absent = [e["full_name"] for e in attendance if not e.get("present")]
        if absent:
            pdf.ln(3)
            pdf.set_font("Helvetica", "", 9)
            _paragraph(pdf, f"Members absent: {', '.join(absent)}")

    pdf.ln(6)
    pdf.set_font("Helvetica", "I", 8)
    _paragraph(
        pdf,
        "Certification: Member Secretary and Chairperson signatures appear on the signed copy "
        "uploaded to CPCSEA.",
        height=4,
    )

    return _pdf_bytes(pdf)

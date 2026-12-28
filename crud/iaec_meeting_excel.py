"""Excel summary of Form B applications assigned to an IAEC meeting."""
from __future__ import annotations

from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.page import PageMargins
from sqlalchemy.orm import Session

from crud.exceptions import CRUDNotFoundError
from crud.formb_internal import get_meeting_form_b_summary
from crud.iaec_meeting_documents import (
    department_for_form_b,
    format_animal_requirements,
    format_form_b_investigators,
    meeting_file_stem,
)
from database.lmcpafm_models import IAECMeeting
from utils.date_format import format_display_date


def render_meeting_form_b_excel(db: Session, meeting_id: int) -> tuple[bytes, str]:
    meeting = db.query(IAECMeeting).filter(IAECMeeting.id == meeting_id).first()
    if meeting is None:
        raise CRUDNotFoundError("Meeting not found.")

    rows = get_meeting_form_b_summary(db, meeting_id)
    wb = Workbook()
    ws = wb.active
    ws.title = "IAEC print list"

    navy = PatternFill("solid", fgColor="1F4E79")
    pale = PatternFill("solid", fgColor="F4F7FB")
    light = PatternFill("solid", fgColor="D6E3F0")
    amber = PatternFill("solid", fgColor="FFF2CC")
    thin = Border(
        left=Side(style="thin", color="8A93A0"),
        right=Side(style="thin", color="8A93A0"),
        top=Side(style="thin", color="8A93A0"),
        bottom=Side(style="thin", color="8A93A0"),
    )
    wrap = Alignment(vertical="center", wrap_text=True)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    protocol_align = Alignment(horizontal="center", vertical="center", wrap_text=False)

    headers = [
        "Sr.",
        "Protocol No.",
        "Project title",
        "Investigators",
        "Department",
        "Animals",
        "Decision",
        "Remarks",
    ]

    ws.merge_cells("A1:H1")
    ws["A1"] = "L. M. College of Pharmacy — IAEC Meeting Form B Summary"
    ws["A1"].font = Font(bold=True, size=14, color="1F4E79")

    time_text = f"    Time: {meeting.meeting_time}" if meeting.meeting_time else ""
    venue_text = f"    Venue: {meeting.venue}" if meeting.venue else ""
    ws.merge_cells("A2:H2")
    ws["A2"] = (
        f"Meeting No. {meeting.meeting_number or meeting.id}    "
        f"Date: {format_display_date(meeting.date)}{time_text}{venue_text}    "
        f"Assigned Form B: {len(rows)}"
    )
    ws["A2"].font = Font(bold=True, size=10)

    header_row = 4
    for col, header in enumerate(headers, start=1):
        cell = ws.cell(header_row, col, header)
        cell.font = Font(bold=True, color="FFFFFF", size=9)
        cell.fill = navy
        cell.alignment = center
        cell.border = thin

    total_animals = 0
    for index, row in enumerate(rows, start=1):
        excel_row = header_row + index
        requirements = row.get("animal_requirements") or []
        animal_count = sum(int(item.get("count") or 0) for item in requirements)
        total_animals += animal_count
        animals = format_animal_requirements(requirements).replace("; ", "\n")
        decision = (row.get("decision") or "").replace("_", " ")
        values = [
            index,
            row.get("protocol_number") or "Pending",
            row.get("project_title") or "",
            format_form_b_investigators(db, row["form_b_id"], row.get("investigator_name")),
            department_for_form_b(db, row["form_b_id"]),
            animals,
            decision,
            row.get("decision_remarks") or "",
        ]
        for col, value in enumerate(values, start=1):
            cell = ws.cell(excel_row, col, value)
            cell.border = thin
            cell.font = Font(size=8)
            if col == 2:
                cell.alignment = protocol_align
            elif col in {1, 6}:
                cell.alignment = center
            else:
                cell.alignment = wrap
            if index % 2 == 0:
                cell.fill = pale
        ws.cell(excel_row, 7).fill = amber
        ws.cell(excel_row, 8).fill = amber
        ws.row_dimensions[excel_row].height = 32

    total_row = header_row + max(len(rows), 0) + 1
    ws.merge_cells(start_row=total_row, start_column=1, end_row=total_row, end_column=5)
    ws.cell(total_row, 1, "Total proposed animals")
    ws.cell(total_row, 6, total_animals if rows else 0)
    for col in range(1, 9):
        cell = ws.cell(total_row, col)
        cell.fill = light
        cell.border = thin
        cell.font = Font(bold=True, size=8)

    widths = {"A": 5, "B": 22, "C": 46, "D": 34, "E": 16, "F": 18, "G": 12, "H": 18}
    for col, width in widths.items():
        ws.column_dimensions[col].width = width

    ws.freeze_panes = "A5"
    ws.print_title_rows = "1:4"
    ws.print_area = f"A1:H{total_row}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 2
    ws.page_setup.horizontalCentered = True
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins = PageMargins(left=0.35, right=0.35, top=0.45, bottom=0.4, header=0.2, footer=0.2)
    ws.oddFooter.left.text = "For IAEC members"
    ws.oddFooter.right.text = "Page &P of &N"
    ws.print_options.horizontalCentered = True

    buffer = BytesIO()
    wb.save(buffer)
    filename = f"{meeting_file_stem(meeting)}_FormB_Summary.xlsx"
    return buffer.getvalue(), filename

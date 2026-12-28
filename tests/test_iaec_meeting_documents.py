from datetime import date, datetime, timezone
from io import BytesIO

from openpyxl import load_workbook

from database.lmcpafm_models import FormB, FormBInvestigator, IAECMeeting, IAECMember, IAECProject


def _seed_meeting_with_form(db):
    meeting = IAECMeeting(
        date=date(2026, 12, 28),
        meeting_number="8",
        meeting_time="13:00",
        venue="AIC Conference Room",
        minutes="",
        minutes_item1="",
        minutes_item2="Any other matter with permission of the Chair.",
    )
    project = IAECProject(
        title="Printable meeting Excel project",
        investigator_name="Meet Patel",
        principal_investigator="Meet Patel",
        protocol_number="LMCP/IAEC/2026/8/005",
        status="submitted",
    )
    member = IAECMember(
        full_name="Dr IAEC Chair",
        designation="Chairperson",
        display_order=1,
        active=True,
    )
    db.add_all([meeting, project, member])
    db.flush()
    form_b = FormB(
        project_id=project.id,
        date=date(2026, 12, 1),
        meeting_id=meeting.id,
        submitted_at=datetime.now(timezone.utc),
        application_data={"step1": {"department": "Pharmacology", "principal_investigator": "Meet Patel"}},
    )
    db.add(form_b)
    db.flush()
    db.add_all(
        [
            FormBInvestigator(
                form_b_id=form_b.id,
                name="Meet Patel",
                project_role="principal_investigator",
            ),
            FormBInvestigator(
                form_b_id=form_b.id,
                name="Dr Bharat Patel",
                project_role="co_investigator",
            ),
        ]
    )
    db.commit()
    db.refresh(meeting)
    return meeting


def test_meeting_attendance_sheet_download(client, iaec_auth_headers):
    from database.database import SessionLocal

    db = SessionLocal()
    meeting = _seed_meeting_with_form(db)
    db.close()

    res = client.get(
        f"/iaec/meeting/{meeting.id}/attendance-sheet/download",
        headers=iaec_auth_headers,
    )
    assert res.status_code == 200, res.text
    assert res.headers["content-type"] == "application/pdf"
    assert res.content.startswith(b"%PDF")
    assert "Attendance_Sheet.pdf" in res.headers.get("content-disposition", "")


def test_meeting_agenda_download(client, iaec_auth_headers):
    from database.database import SessionLocal

    db = SessionLocal()
    meeting = _seed_meeting_with_form(db)
    db.close()

    res = client.get(
        f"/iaec/meeting/{meeting.id}/agenda/download",
        headers=iaec_auth_headers,
    )
    assert res.status_code == 200, res.text
    assert res.headers["content-type"] == "application/pdf"
    assert res.content.startswith(b"%PDF")
    assert "Agenda.pdf" in res.headers.get("content-disposition", "")


def test_meeting_form_b_excel_download(client, iaec_auth_headers):
    from database.database import SessionLocal

    db = SessionLocal()
    meeting = _seed_meeting_with_form(db)
    db.close()

    res = client.get(
        f"/iaec/meeting/{meeting.id}/form-b-summary/xlsx",
        headers=iaec_auth_headers,
    )
    assert res.status_code == 200, res.text
    assert "spreadsheetml.sheet" in res.headers["content-type"]
    assert res.content[:2] == b"PK"
    workbook = load_workbook(BytesIO(res.content))
    sheet = workbook["IAEC print list"]
    assert sheet["A1"].value.startswith("L. M. College of Pharmacy")
    assert sheet["D4"].value == "Investigators"
    assert sheet["B5"].value == "LMCP/IAEC/2026/8/005"
    assert "Meet Patel (PI)" in str(sheet["D5"].value)
    assert "Dr Bharat Patel (Co-I)" in str(sheet["D5"].value)
    assert sheet["E5"].value == "Pharmacology"
    assert sheet.page_setup.orientation == "landscape"

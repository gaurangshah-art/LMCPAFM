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


def test_attendance_lists_chair_nominee_and_linked_nominee_first():
    from database.database import SessionLocal
    from crud.iaec_members import get_meeting_attendance

    db = SessionLocal()
    meeting = IAECMeeting(
        date=date(2026, 12, 28),
        meeting_number="8",
        meeting_time="13:00",
        venue="AIC Conference Room",
        minutes="",
    )
    db.add(meeting)
    db.add_all(
        [
            IAECMember(
                full_name="Dr Outside Scientist",
                designation="Scientist from out side of the Institute",
                display_order=0,
                active=True,
            ),
            IAECMember(
                full_name="Dr Chair",
                designation="Chairman",
                display_order=1,
                active=True,
            ),
            IAECMember(
                full_name="Dr Member Secretary",
                designation="Member Secretary",
                display_order=1,
                active=True,
            ),
            IAECMember(
                full_name="Dr Main Nominee",
                designation="CCSEA Main Nominee",
                display_order=2,
                active=True,
            ),
            IAECMember(
                full_name="Dr Linked Nominee",
                designation="Linked Nominee",
                display_order=3,
                active=True,
            ),
            IAECMember(
                full_name="Dr Social Nominee",
                designation="Socially aware Nominee",
                display_order=5,
                active=True,
            ),
        ]
    )
    db.commit()
    db.refresh(meeting)
    names = [row["full_name"] for row in get_meeting_attendance(db, meeting.id)]
    db.close()

    wanted = [
        "Dr Chair",
        "Dr Member Secretary",
        "Dr Main Nominee",
        "Dr Linked Nominee",
        "Dr Outside Scientist",
        "Dr Social Nominee",
    ]
    ordered = [name for name in names if name in wanted]
    assert ordered == wanted
    assert names.index("Dr Chair") < names.index("Dr Outside Scientist")
    assert names.index("Dr Member Secretary") < names.index("Dr Outside Scientist")
    assert names.index("Dr Main Nominee") < names.index("Dr Social Nominee")
    assert names.index("Dr Linked Nominee") < names.index("Dr Social Nominee")


def test_meeting_protocols_are_listed_in_protocol_number_order():
    from database.database import SessionLocal
    from crud.formb_internal import get_meeting_form_b_summary

    db = SessionLocal()
    meeting = IAECMeeting(
        date=date(2026, 12, 28),
        meeting_number="8",
        meeting_time="13:00",
        venue="AIC Conference Room",
        minutes="",
    )
    later = IAECProject(
        title="Later protocol",
        investigator_name="A",
        protocol_number="LMCP/IAEC/2026/8/005",
        status="submitted",
    )
    earlier = IAECProject(
        title="Earlier protocol",
        investigator_name="B",
        protocol_number="LMCP/IAEC/2026/8/002",
        status="submitted",
    )
    db.add_all([meeting, later, earlier])
    db.flush()
    db.add_all(
        [
            FormB(
                project_id=later.id,
                date=date(2026, 11, 1),
                meeting_id=meeting.id,
                submitted_at=datetime.now(timezone.utc),
            ),
            FormB(
                project_id=earlier.id,
                date=date(2026, 12, 1),
                meeting_id=meeting.id,
                submitted_at=datetime.now(timezone.utc),
            ),
        ]
    )
    db.commit()
    db.refresh(meeting)
    numbers = [row["protocol_number"] for row in get_meeting_form_b_summary(db, meeting.id)]
    db.close()

    assert numbers == ["LMCP/IAEC/2026/8/002", "LMCP/IAEC/2026/8/005"]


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

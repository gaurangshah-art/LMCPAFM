from datetime import date, datetime, timezone

from database.database import SessionLocal
from database.lmcpafm_models import FormB, IAECMeeting, IAECProject


def test_meeting_details_include_agenda_discussion_slots(client, iaec_auth_headers):
    db = SessionLocal()
    meeting = IAECMeeting(
        date=date(2026, 12, 28),
        meeting_number="8",
        meeting_time="13:00",
        venue="AIC Conference Room",
        minutes="",
        minutes_item1="Previous minutes were confirmed.",
        minutes_item2=(
            "To visit the animal facility and review the animal inventory.\n"
            "Appointment of new veterinarian Dr. Jinnal Patel."
        ),
    )
    project = IAECProject(
        title="PCOS protocol",
        investigator_name="Dr. Gaurang Shah",
        protocol_number="LMCP/IAEC/2026/8/025",
        status="submitted",
    )
    db.add_all([meeting, project])
    db.flush()
    form_b = FormB(
        project_id=project.id,
        date=date(2026, 12, 19),
        meeting_id=meeting.id,
        submitted_at=datetime.now(timezone.utc),
    )
    db.add(form_b)
    db.commit()
    db.refresh(meeting)
    db.refresh(form_b)
    meeting_id = meeting.id
    form_b_id = form_b.id
    db.close()

    details = client.get(f"/iaec/meeting/{meeting_id}/details", headers=iaec_auth_headers)
    assert details.status_code == 200, details.text
    items = details.json()["agenda_items"]
    titles = [item["title"] for item in items]
    assert "Confirmation of previous minutes" in titles
    assert "Appointment of new veterinarian Dr. Jinnal Patel." in titles
    assert any(item.get("protocol_number") == "LMCP/IAEC/2026/8/025" for item in items)

    save = client.patch(
        f"/iaec/meeting/{meeting_id}",
        json={
            "minutes_item1": "Previous minutes were confirmed.",
            "minutes_item2": (
                "To visit the animal facility and review the animal inventory.\n"
                "Appointment of new veterinarian Dr. Jinnal Patel."
            ),
            "agenda_discussions": {
                "item1": "The committee confirmed the previous minutes.",
                "item2": {
                    "To visit the animal facility and review the animal inventory.": (
                        "The committee visited the facility and noted the inventory."
                    ),
                    "Appointment of new veterinarian Dr. Jinnal Patel.": (
                        "The committee noted the appointment of Dr. Jinnal Patel."
                    ),
                },
                "protocols": {
                    str(form_b_id): "The committee discussed the PCOS protocol.",
                },
            },
        },
        headers=iaec_auth_headers,
    )
    assert save.status_code == 200, save.text

    refreshed = client.get(f"/iaec/meeting/{meeting_id}/details", headers=iaec_auth_headers)
    assert refreshed.status_code == 200, refreshed.text
    discussions = {
        item["title"]: item["discussion"] for item in refreshed.json()["agenda_items"]
    }
    assert discussions["Confirmation of previous minutes"] == (
        "The committee confirmed the previous minutes."
    )
    assert discussions["Appointment of new veterinarian Dr. Jinnal Patel."] == (
        "The committee noted the appointment of Dr. Jinnal Patel."
    )
    protocol_item = next(
        item
        for item in refreshed.json()["agenda_items"]
        if item.get("protocol_number") == "LMCP/IAEC/2026/8/025"
    )
    assert protocol_item["discussion"] == "The committee discussed the PCOS protocol."

    approval_table = refreshed.json()["approval_table"]
    assert approval_table[0]["project_id"] == "LMCP/IAEC/2026/8/025"
    assert approval_table[0]["project_title"] == "PCOS protocol"
    assert "Dr. Gaurang Shah" in approval_table[0]["investigators"]

    pdf = client.get(
        f"/iaec/meeting/{meeting_id}/schedule-v/download",
        headers=iaec_auth_headers,
    )
    assert pdf.status_code == 200, pdf.text
    assert pdf.content.startswith(b"%PDF")

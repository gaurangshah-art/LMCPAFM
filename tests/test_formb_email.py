from datetime import date, datetime, timezone
from io import BytesIO
import zipfile

from database.lmcpafm_models import FormB, IAECMeeting, IAECProject


def _meeting(**overrides):
    values = {
        "date": date(2026, 7, 23),
        "meeting_number": "4",
        "meeting_time": "10:30",
        "venue": "IAEC Conference Room",
        "minutes": "minutes",
    }
    values.update(overrides)
    return IAECMeeting(**values)


def _seed_invitation_ready_form_b(db):
    meeting = _meeting()
    project = IAECProject(
        title="Email Test Project",
        investigator_name="Dr Email",
        principal_investigator="Dr Email",
        protocol_number="LMCP/IAEC/2026/4/001",
    )
    db.add_all([meeting, project])
    db.flush()
    form_b = FormB(
        project_id=project.id,
        date=date.today(),
        meeting_id=meeting.id,
        submitted_at=datetime.now(timezone.utc),
        application_data={
            "step1": {
                "contact_email": "pi@lmcp.ac.in",
                "principal_investigator": "Dr Email",
            }
        },
    )
    db.add(form_b)
    db.commit()
    db.refresh(form_b)
    return meeting, form_b


def test_meeting_invitation_requires_step1_email(client, iaec_auth_headers):
    from database.database import SessionLocal

    db = SessionLocal()
    meeting = _meeting(meeting_number="5", minutes="m")
    project = IAECProject(
        title="Missing Email",
        investigator_name="Dr Missing",
        protocol_number="LMCP/IAEC/2026/5/001",
    )
    db.add_all([meeting, project])
    db.flush()
    form_b = FormB(
        project_id=project.id,
        date=date.today(),
        meeting_id=meeting.id,
        submitted_at=datetime.now(timezone.utc),
        application_data={},
    )
    db.add(form_b)
    db.commit()
    db.refresh(form_b)
    db.close()

    res = client.post(
        f"/iaec/form-b/{form_b.id}/send-meeting-invitation",
        headers=iaec_auth_headers,
    )
    assert res.status_code == 400
    assert "email" in res.json()["detail"].lower()


def test_meeting_invitation_uses_linked_investigator_email(client, iaec_auth_headers, monkeypatch):
    from database.database import SessionLocal
    from database.lmcpafm_models import FormBInvestigator
    from models.user import User

    db = SessionLocal()
    meeting = _meeting(meeting_number="6", minutes="m")
    project = IAECProject(
        title="Linked PI Email",
        investigator_name="Dr Linked",
        principal_investigator="Dr Linked",
        protocol_number="LMCP/IAEC/2026/6/001",
    )
    user = User(
        name="Dr Linked",
        email="linked.pi@lmcp.ac.in",
        password_hash="hash",
        status=True,
    )
    db.add_all([meeting, project, user])
    db.flush()
    form_b = FormB(
        project_id=project.id,
        date=date.today(),
        meeting_id=meeting.id,
        submitted_at=datetime.now(timezone.utc),
        application_data={},
    )
    db.add(form_b)
    db.flush()
    db.add(
        FormBInvestigator(
            form_b_id=form_b.id,
            name="Dr Linked",
            project_role="principal_investigator",
            user_id=user.id,
            investigator_profile_user_id=user.id,
        )
    )
    db.commit()
    db.refresh(form_b)
    db.close()

    monkeypatch.setenv("IAEC_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("IAEC_SENDER_EMAIL", "iaec@lmcp.ac.in")
    monkeypatch.setattr(
        "crud.formb_email._send_email_with_attachment",
        lambda *args, **kwargs: None,
    )

    res = client.post(
        f"/iaec/form-b/{form_b.id}/send-meeting-invitation",
        headers=iaec_auth_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["queued"] is True


def test_meeting_invitation_resolves_email_from_pi_name(client, iaec_auth_headers, monkeypatch):
    from database.database import SessionLocal
    from models.user import User

    db = SessionLocal()
    meeting = _meeting(meeting_number="7", minutes="m")
    user = User(
        name="Dr Name Match",
        email="name.match@lmcp.ac.in",
        password_hash="hash",
        status=True,
    )
    project = IAECProject(
        title="Name Match Project",
        investigator_name="Dr Name Match",
        principal_investigator="Dr Name Match",
        protocol_number="LMCP/IAEC/2026/7/001",
    )
    db.add_all([meeting, user, project])
    db.flush()
    form_b = FormB(
        project_id=project.id,
        date=date.today(),
        meeting_id=meeting.id,
        submitted_at=datetime.now(timezone.utc),
        application_data={
            "step1": {
                "principal_investigator": "Dr Name Match",
            }
        },
    )
    db.add(form_b)
    db.commit()
    db.refresh(form_b)
    db.close()

    monkeypatch.setenv("IAEC_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("IAEC_SENDER_EMAIL", "iaec@lmcp.ac.in")
    monkeypatch.setattr(
        "crud.formb_email._send_email_with_attachment",
        lambda *args, **kwargs: None,
    )

    res = client.post(
        f"/iaec/form-b/{form_b.id}/send-meeting-invitation",
        headers=iaec_auth_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["queued"] is True


def test_meeting_invitation_queues_when_ready(client, iaec_auth_headers, monkeypatch):
    from database.database import SessionLocal

    db = SessionLocal()
    _meeting, form_b = _seed_invitation_ready_form_b(db)
    db.close()

    monkeypatch.setenv("IAEC_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("IAEC_SENDER_EMAIL", "iaec@lmcp.ac.in")
    monkeypatch.setattr(
        "crud.formb_email._send_email_with_attachment",
        lambda *args, **kwargs: None,
    )

    res = client.post(
        f"/iaec/form-b/{form_b.id}/send-meeting-invitation",
        headers=iaec_auth_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["queued"] is True


def test_meeting_invitation_sync_returns_sent_to(client, iaec_auth_headers, monkeypatch):
    from database.database import SessionLocal

    db = SessionLocal()
    _meeting, form_b = _seed_invitation_ready_form_b(db)
    db.close()

    monkeypatch.setenv("IAEC_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("IAEC_SENDER_EMAIL", "iaec@lmcp.ac.in")
    monkeypatch.setattr(
        "crud.formb_email._send_email_with_attachment",
        lambda *args, **kwargs: None,
    )

    res = client.post(
        f"/iaec/form-b/{form_b.id}/send-meeting-invitation/sync",
        headers=iaec_auth_headers,
    )
    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["ok"] is True
    assert payload["sent_to"] == "pi@lmcp.ac.in"
    assert payload["protocol_number"] == "LMCP/IAEC/2026/4/001"


def test_meeting_invitation_sync_assigns_protocol_number(client, iaec_auth_headers, monkeypatch):
    from database.database import SessionLocal

    db = SessionLocal()
    _meeting, form_b = _seed_invitation_ready_form_b(db)
    db.close()

    monkeypatch.setenv("IAEC_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("IAEC_SENDER_EMAIL", "iaec@lmcp.ac.in")
    monkeypatch.setattr(
        "crud.formb_email._send_email_with_attachment",
        lambda *args, **kwargs: None,
    )

    res = client.post(
        f"/iaec/form-b/{form_b.id}/send-meeting-invitation/sync",
        headers=iaec_auth_headers,
    )
    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["protocol_number"] == "LMCP/IAEC/2026/4/001"

    db = SessionLocal()
    project = db.query(IAECProject).filter(IAECProject.id == form_b.project_id).first()
    db.close()
    assert project.protocol_number == "LMCP/IAEC/2026/4/001"


def test_meeting_invitation_without_protocol_number(client, iaec_auth_headers, monkeypatch):
    from database.database import SessionLocal

    db = SessionLocal()
    meeting = _meeting(meeting_number="8", minutes="m")
    project = IAECProject(
        title="Pre-meeting Invite",
        investigator_name="Dr Pre Meeting",
        principal_investigator="Dr Pre Meeting",
    )
    db.add_all([meeting, project])
    db.flush()
    form_b = FormB(
        project_id=project.id,
        date=date.today(),
        meeting_id=meeting.id,
        submitted_at=datetime.now(timezone.utc),
        application_data={
            "step1": {
                "contact_email": "pre.meeting@lmcp.ac.in",
                "principal_investigator": "Dr Pre Meeting",
            }
        },
    )
    db.add(form_b)
    db.commit()
    db.refresh(form_b)
    db.close()

    monkeypatch.setenv("IAEC_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("IAEC_SENDER_EMAIL", "iaec@lmcp.ac.in")
    monkeypatch.setattr(
        "crud.formb_email._send_email_with_attachment",
        lambda *args, **kwargs: None,
    )

    res = client.post(
        f"/iaec/form-b/{form_b.id}/send-meeting-invitation",
        headers=iaec_auth_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["queued"] is True


def test_meeting_invitation_email_includes_schedule(client, iaec_auth_headers, monkeypatch):
    from crud.formb_email import _build_meeting_invitation_email_body, build_form_b_meeting_invitation_context
    from database.database import SessionLocal

    db = SessionLocal()
    _meeting, form_b = _seed_invitation_ready_form_b(db)
    context = build_form_b_meeting_invitation_context(db, form_b.id)
    body = _build_meeting_invitation_email_body(context)
    db.close()

    assert "10:30" in body
    assert "IAEC Conference Room" in body
    assert "23/07/2026" in body


def test_meeting_iaec_review_pack_email(client, iaec_auth_headers, monkeypatch):
    from database.database import SessionLocal

    db = SessionLocal()
    meeting, form_b = _seed_invitation_ready_form_b(db)
    db.close()

    sent: dict = {}

    def fake_send(to_emails, subject, body, attachments):
        sent["to"] = to_emails
        sent["subject"] = subject
        sent["attachments"] = attachments

    monkeypatch.setenv("IAEC_SMTP_HOST", "smtp.test")
    monkeypatch.setenv("IAEC_SENDER_EMAIL", "iaec@lmcp.ac.in")
    monkeypatch.setenv("IAEC_MEMBER_EMAILS", "member1@lmcp.ac.in,member2@lmcp.ac.in")
    monkeypatch.setattr("crud.formb_email._send_email_with_attachments", fake_send)

    res = client.post(
        f"/iaec/meeting/{meeting.id}/send-member-review-packs/sync",
        headers=iaec_auth_headers,
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["protocol_count"] == 1
    assert data["attachment_count"] == 1
    assert data["email_count"] == 1
    assert "member1@lmcp.ac.in" in data["sent_to"]
    assert len(sent["attachments"]) == 1
    assert sent["attachments"][0][1] == "IAEC_Meeting_4_Review_Pack.zip"
    with zipfile.ZipFile(BytesIO(sent["attachments"][0][0])) as zf:
        names = zf.namelist()
        assert "00_Meeting_Review_Agenda.pdf" in names
        assert any(name.startswith("01_FormB_") and name.endswith(".pdf") for name in names)
        for name in names:
            assert zf.read(name).startswith(b"%PDF")


def test_submitted_protocols_zip_download_and_email_excludes_drafts(
    client, iaec_auth_headers, monkeypatch
):
    from database.database import SessionLocal

    db = SessionLocal()
    meeting, submitted_fb = _seed_invitation_ready_form_b(db)
    draft_project = IAECProject(
        title="Incomplete Student Draft",
        investigator_name="Student Draft",
        principal_investigator="Student Draft",
    )
    db.add(draft_project)
    db.flush()
    draft_fb = FormB(
        project_id=draft_project.id,
        date=date.today(),
        submitted_at=None,
        application_data={"step1": {"principal_investigator": "Student Draft"}},
    )
    db.add(draft_fb)
    db.commit()
    db.refresh(draft_fb)
    submitted_id = submitted_fb.id
    draft_id = draft_fb.id
    meeting_id = meeting.id
    db.close()

    # Add IAEC member with email via UI endpoint
    member_res = client.post(
        "/iaec/members",
        json={
            "full_name": "Dr. Committee Nominee",
            "designation": "CPCSEA Main Nominee",
            "email": "nominee@cpcsea.org",
            "display_order": 1,
        },
        headers=iaec_auth_headers,
    )
    assert member_res.status_code == 200, member_res.text
    assert member_res.json()["email"] == "nominee@cpcsea.org"

    emails_res = client.get("/iaec/member-emails", headers=iaec_auth_headers)
    assert emails_res.status_code == 200, emails_res.text
    assert "nominee@cpcsea.org" in emails_res.json()["emails"]

    # Download ZIP of all submitted protocols (must exclude draft)
    dl_res = client.get("/iaec/submitted-protocols/zip/download", headers=iaec_auth_headers)
    assert dl_res.status_code == 200, dl_res.text
    assert dl_res.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(BytesIO(dl_res.content)) as zf:
        names = zf.namelist()
        assert "00_Submitted_Protocols_Index.pdf" in names
        assert any(f"FormB_{submitted_id}_" in name for name in names)
        assert not any(f"FormB_{draft_id}_" in name for name in names)

    # Meeting review pack ZIP download also works
    mtg_dl_res = client.get(
        f"/iaec/meeting/{meeting_id}/review-pack-zip/download",
        headers=iaec_auth_headers,
    )
    assert mtg_dl_res.status_code == 200, mtg_dl_res.text
    with zipfile.ZipFile(BytesIO(mtg_dl_res.content)) as zf:
        assert "00_Meeting_Review_Agenda.pdf" in zf.namelist()

    # Explicitly requesting a draft in send-zip must fail with 400
    monkeypatch.setenv("IAEC_SMTP_HOST", "smtp.test")
    monkeypatch.setenv("IAEC_SENDER_EMAIL", "iaec@lmcp.ac.in")
    draft_err = client.post(
        "/iaec/submitted-protocols/send-zip/sync",
        json={"form_b_ids": [draft_id]},
        headers=iaec_auth_headers,
    )
    assert draft_err.status_code == 400
    assert "draft" in draft_err.json()["detail"].lower()

    # Send ZIP of all submitted protocols to IAEC members
    sent_calls: list[dict] = []

    def fake_send(to_emails, subject, body, attachments):
        sent_calls.append(
            {
                "to": to_emails,
                "subject": subject,
                "body": body,
                "attachments": attachments,
            }
        )

    monkeypatch.setattr("crud.formb_email._send_email_with_attachments", fake_send)
    send_res = client.post(
        "/iaec/submitted-protocols/send-zip/sync",
        json={"note": "Please review ahead of the meeting."},
        headers=iaec_auth_headers,
    )
    assert send_res.status_code == 200, send_res.text
    payload = send_res.json()
    assert payload["protocol_count"] >= 1
    assert payload["email_count"] == 1
    assert "nominee@cpcsea.org" in payload["sent_to"]
    assert len(sent_calls) == 1
    assert sent_calls[0]["attachments"][0][1].endswith(".zip")
    assert "Please review ahead of the meeting." in sent_calls[0]["body"]
    with zipfile.ZipFile(BytesIO(sent_calls[0]["attachments"][0][0])) as zf:
        sent_names = zf.namelist()
        assert "00_Submitted_Protocols_Index.pdf" in sent_names
        assert any(f"FormB_{submitted_id}_" in name for name in sent_names)
        assert not any(f"FormB_{draft_id}_" in name for name in sent_names)

    queued_res = client.post(
        "/iaec/submitted-protocols/send-zip",
        json={"note": "Please review ahead of the meeting."},
        headers=iaec_auth_headers,
    )
    assert queued_res.status_code == 200, queued_res.text
    assert queued_res.json()["queued"] is True
    assert queued_res.json()["protocol_count"] >= 1
    assert len(sent_calls) == 2
    status_res = client.get(
        "/iaec/submitted-protocols/send-zip/status",
        headers=iaec_auth_headers,
    )
    assert status_res.status_code == 200, status_res.text
    assert status_res.json()["state"] == "sent"


def test_pack_entries_into_zips_splits_large_batches():
    import random
    from crud.formb_email import _pack_entries_into_zips

    rng = random.Random(42)
    chunk_a = rng.randbytes(4000)
    chunk_b = rng.randbytes(4000)
    chunk_c = rng.randbytes(4000)

    parts = _pack_entries_into_zips(
        ("00_Index.pdf", b"%PDF-index"),
        [
            ("01_A.pdf", chunk_a, "Proto A"),
            ("02_B.pdf", chunk_b, "Proto B"),
            ("03_C.pdf", chunk_c, "Proto C"),
        ],
        base_name="IAEC_Submitted_Protocols",
        max_bytes=5500,
    )
    assert len(parts) >= 2
    seen_files: set[str] = set()
    for idx, (zip_bytes, filename, labels) in enumerate(parts, start=1):
        assert filename == f"IAEC_Submitted_Protocols_Part_{idx}_of_{len(parts)}.zip"
        assert len(labels) >= 1
        with zipfile.ZipFile(BytesIO(zip_bytes)) as zf:
            seen_files.update(zf.namelist())
    assert {"00_Index.pdf", "01_A.pdf", "02_B.pdf", "03_C.pdf"}.issubset(seen_files)


def test_meeting_summary_pdf_download(client, iaec_auth_headers):
    from database.database import SessionLocal

    db = SessionLocal()
    meeting, _form_b = _seed_invitation_ready_form_b(db)
    db.close()

    res = client.get(
        f"/iaec/meeting/{meeting.id}/summary/download",
        headers=iaec_auth_headers,
    )
    assert res.status_code == 200, res.text
    assert res.headers["content-type"] == "application/pdf"
    assert res.content.startswith(b"%PDF")

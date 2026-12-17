from uuid import uuid4

from database.database import SessionLocal
from database.lmcpafm_models import FormBInvestigator, Species, Strain
from models.user import User
from tests.formb_payloads import (
    step1_body,
    study_plan_body,
    upload_required_form_b_attachments,
    wizard_steps_after_step1,
)


def _certify_investigator(email: str) -> None:
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email).first()
        assert user is not None
        user.is_certified_animal_handler = True
        user.admin_provisioned = True
        db.commit()


def _register_and_login(client, monkeypatch, faculty: bool = True, *, certified: bool | None = None):
    monkeypatch.setenv("LMCP_INSTITUTIONAL_EMAIL_DOMAINS", "lmcp.ac.in")
    suffix = uuid4().hex[:8]
    payload = {
        "name": "Dr. Policy Test",
        "email": f"policy_{suffix}@lmcp.ac.in",
        "password": "StrongPass@123",
    }
    client.post("/auth/register-investigator", json=payload)
    login_res = client.post(
        "/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    client.put(
        "/investigator-profile/me",
        json={
            "institution_name": "LMCP",
            "department": "Pharmacology",
            "designation": "Assistant Professor",
            "qualification": "PhD",
            "is_lmcp_faculty": faculty,
        },
        headers=headers,
    )
    should_certify = certified if certified is not None else faculty
    if should_certify:
        _certify_investigator(payload["email"])
    return headers, payload


def _start_and_complete_wizard(client, headers, payload):
    start_res = client.post("/formb/start", headers=headers)
    form_b_id = start_res.json()["id"]
    client.post("/formb/step-1", json=step1_body(form_b_id, payload), headers=headers)

    suffix = uuid4().hex[:4]
    species_name = f"Rat-{suffix}"
    strain_name = f"Wistar-{suffix}"
    species_id = None
    strain_id = None
    with SessionLocal() as db:
        species = Species(name=species_name)
        db.add(species)
        db.flush()
        strain = Strain(name=strain_name, species_id=species.id)
        db.add(strain)
        db.commit()
        species_id = species.id
        strain_id = strain.id

    for path, body in wizard_steps_after_step1(form_b_id):
        res = client.post(path, json=body, headers=headers)
        assert res.status_code == 200, res.text
        if path == "/formb/step-2":
            plan_res = client.put(
                f"/formb/{form_b_id}/study-plan",
                json=study_plan_body(form_b_id, species_id=species_id, strain_id=strain_id),
                headers=headers,
            )
            assert plan_res.status_code == 200, plan_res.text
    return form_b_id


def test_submit_requires_certified_animal_handler(client, monkeypatch):
    headers, payload = _register_and_login(
        client, monkeypatch, faculty=True, certified=False
    )
    form_b_id = _start_and_complete_wizard(client, headers, payload)
    upload_required_form_b_attachments(client, headers, form_b_id)

    submit_res = client.post("/formb/submit", json={"form_b_id": form_b_id}, headers=headers)
    assert submit_res.status_code == 400
    detail = submit_res.json()["detail"].lower()
    assert "administrator" in detail or "pharmacology" in detail or "certified" in detail


def test_submit_requires_lmcp_faculty(client, monkeypatch):
    headers, payload = _register_and_login(client, monkeypatch, faculty=False)
    form_b_id = _start_and_complete_wizard(client, headers, payload)

    submit_res = client.post("/formb/submit", json={"form_b_id": form_b_id}, headers=headers)
    assert submit_res.status_code == 400
    assert "faculty" in submit_res.json()["detail"].lower()


def test_student_investigator_gets_limited_permissions(client, monkeypatch):
    headers, payload = _register_and_login(client, monkeypatch, faculty=True)
    start_res = client.post("/formb/start", headers=headers)
    form_b_id = start_res.json()["id"]

    add_res = client.post(
        "/formb/investigators",
        json={
            "form_b_id": form_b_id,
            "name": "Student Helper",
            "project_role": "student_contributor",
            "investigator_type": "student",
        },
        headers=headers,
    )
    assert add_res.status_code == 200, add_res.text
    student = add_res.json()
    assert student["can_view_status"] is False
    assert student["can_view_approval_letters"] is False
    assert student["can_submit_form_b"] is False
    assert student["can_edit_forms"] is True


def test_investigator_projects_are_membership_scoped(client, monkeypatch):
    headers, payload = _register_and_login(client, monkeypatch, faculty=True)
    form_b_id = _start_and_complete_wizard(client, headers, payload)
    upload_required_form_b_attachments(client, headers, form_b_id)
    submit_res = client.post("/formb/submit", json={"form_b_id": form_b_id}, headers=headers)
    assert submit_res.status_code == 200, submit_res.text

    me_res = client.get("/users/me", headers=headers)
    investigator_id = me_res.json()["id"]

    projects_res = client.get(f"/iaec/project/investigator/{investigator_id}", headers=headers)
    assert projects_res.status_code == 200, projects_res.text
    projects = projects_res.json()
    assert len(projects) >= 1
    assert projects[0]["title"] == "Pain study"


def test_form_b_application_pdf_download(client, monkeypatch):
    headers, payload = _register_and_login(client, monkeypatch, faculty=True)
    form_b_id = _start_and_complete_wizard(client, headers, payload)

    pdf_res = client.get(f"/formb/{form_b_id}/application.pdf", headers=headers)
    assert pdf_res.status_code == 200, pdf_res.text
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF")

    from crud.formb_application_pdf import render_cpcsea_form_b_application_pdf
    from database.database import SessionLocal
    from database.lmcpafm_models import FormB

    with SessionLocal() as db:
        form_b = db.query(FormB).filter(FormB.id == form_b_id).first()
        pdf_bytes = render_cpcsea_form_b_application_pdf(db, form_b.project_id)
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 8000
    import re

    count_match = re.search(rb"/Count\s+(\d+)", pdf_bytes)
    assert count_match is not None
    assert int(count_match.group(1)) >= 3


def test_start_form_b_reuses_unsubmitted_pi_draft(client, monkeypatch):
    headers, _payload = _register_and_login(client, monkeypatch, faculty=True)

    first_res = client.post("/formb/start", headers=headers)
    assert first_res.status_code == 200, first_res.text
    first_id = first_res.json()["id"]

    second_res = client.post("/formb/start", headers=headers)
    assert second_res.status_code == 200, second_res.text
    assert second_res.json()["id"] == first_id

    forced_res = client.post("/formb/start?force_new=true", headers=headers)
    assert forced_res.status_code == 200, forced_res.text
    assert forced_res.json()["id"] != first_id


def test_submitted_form_b_pdfs_include_linked_faculty_guide(client, monkeypatch):
    from io import BytesIO
    from pypdf import PdfReader

    from crud.formb_application_pdf import render_cpcsea_form_b_application_pdf
    from crud.formb_documents import render_study_plan_annexure_pdf
    from crud.formb_iaec_review_checklist_pdf import render_iaec_form_b_review_checklist_pdf
    from database.lmcpafm_models import FormB

    student_headers, student_payload = _register_and_login(
        client, monkeypatch, faculty=False, certified=False
    )
    faculty_headers, faculty_payload = _register_and_login(
        client, monkeypatch, faculty=True, certified=True
    )
    with SessionLocal() as db:
        faculty_user = db.query(User).filter(User.email == faculty_payload["email"]).first()
        assert faculty_user is not None
        faculty_user.name = "Dr. Meera Guide"
        db.commit()
        faculty_user_id = faculty_user.id

    form_b_id = _start_and_complete_wizard(client, student_headers, student_payload)
    upload_required_form_b_attachments(client, student_headers, form_b_id)
    add_res = client.post(
        "/formb/investigators",
        json={
            "form_b_id": form_b_id,
            "name": "Dr. Meera Guide",
            "project_role": "co_investigator",
            "investigator_type": "faculty",
        },
        headers=student_headers,
    )
    assert add_res.status_code == 200, add_res.text
    inv_id = add_res.json()["id"]

    link_res = client.patch(
        f"/formb/{form_b_id}/investigators/{inv_id}",
        json={"user_id": faculty_user_id},
        headers=student_headers,
    )
    assert link_res.status_code == 200, link_res.text

    submit_res = client.post("/formb/submit", json={"form_b_id": form_b_id}, headers=faculty_headers)
    assert submit_res.status_code == 200, submit_res.text

    def _extract(pdf_bytes: bytes) -> str:
        reader = PdfReader(BytesIO(pdf_bytes))
        raw = "\n".join(page.extract_text() or "" for page in reader.pages)
        return " ".join(raw.split())

    with SessionLocal() as db:
        form_b = db.query(FormB).filter(FormB.id == form_b_id).first()
        assert form_b is not None
        app_text = _extract(render_cpcsea_form_b_application_pdf(db, form_b.project_id))
        annex_text = _extract(render_study_plan_annexure_pdf(db, form_b.id))
        checklist_text = _extract(render_iaec_form_b_review_checklist_pdf(db, form_b.project_id))

    for text in (app_text, annex_text, checklist_text):
        assert "Dr. Meera Guide" in text
        assert faculty_payload["email"] not in text
        assert "Certified Animal Handler" not in text


def test_linked_faculty_co_investigator_can_submit_even_when_added_as_investigator(client, monkeypatch):
    """External applicant adds LMCP faculty with type='investigator' -> faculty can still submit."""
    external_headers, external_payload = _register_and_login(
        client, monkeypatch, faculty=False, certified=False
    )
    faculty_headers, faculty_payload = _register_and_login(
        client, monkeypatch, faculty=True, certified=True
    )
    with SessionLocal() as db:
        faculty_user = db.query(User).filter(User.email == faculty_payload["email"]).first()
        assert faculty_user is not None
        faculty_user_id = faculty_user.id

    form_b_id = _start_and_complete_wizard(client, external_headers, external_payload)
    upload_required_form_b_attachments(client, external_headers, form_b_id)

    add_res = client.post(
        "/formb/investigators",
        json={
            "form_b_id": form_b_id,
            "name": "Dr. External Co-Inv",
            "project_role": "co_investigator",
            "investigator_type": "investigator",
        },
        headers=external_headers,
    )
    assert add_res.status_code == 200, add_res.text
    inv_id = add_res.json()["id"]
    assert add_res.json()["can_submit_form_b"] is False

    link_res = client.patch(
        f"/formb/{form_b_id}/investigators/{inv_id}",
        json={"user_id": faculty_user_id},
        headers=external_headers,
    )
    assert link_res.status_code == 200, link_res.text
    assert link_res.json()["investigator_type"] == "faculty"
    assert link_res.json()["can_submit_form_b"] is True

    # Also simulate an existing draft created before this fix (linked, but type='investigator' & can_submit=False).
    with SessionLocal() as db:
        row = db.query(FormBInvestigator).filter(FormBInvestigator.id == inv_id).first()
        assert row is not None
        row.investigator_type = "investigator"
        row.can_submit_form_b = False
        row.can_view_approval_letters = False
        db.commit()

    submit_res = client.post("/formb/submit", json={"form_b_id": form_b_id}, headers=faculty_headers)
    assert submit_res.status_code == 200, submit_res.text

    with SessionLocal() as db:
        row = db.query(FormBInvestigator).filter(FormBInvestigator.id == inv_id).first()
        assert row is not None
        assert row.investigator_type == "faculty"
        assert row.can_submit_form_b is True
        assert row.can_view_approval_letters is True

from database.database import SessionLocal
from database.lmcpafm_models import IAECProject


def _seed_project() -> int:
    db = SessionLocal()
    project = IAECProject(
        title="Original title",
        investigator_name="Dr. Gaurang Shah",
        principal_investigator="Dr. Gaurang Shah",
        protocol_number="LMCP/IAEC/2026/8/025",
        purpose="Original purpose",
        status="submitted",
        objective="Original objective",
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    project_id = project.id
    db.close()
    return project_id


def test_iaec_can_update_project_metadata(client, iaec_auth_headers):
    project_id = _seed_project()
    res = client.put(
        f"/iaec/project/{project_id}",
        json={
            "title": "Updated PCOS protocol",
            "investigator_name": "Dr. Gaurang Shah",
            "principal_investigator": "Dr. Gaurang Shah",
            "protocol_number": "LMCP/IAEC/2026/8/025",
            "purpose": "Updated purpose",
            "status": "submitted",
            "objective": "Updated objective",
        },
        headers=iaec_auth_headers,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["id"] == project_id
    assert body["title"] == "Updated PCOS protocol"
    assert body["purpose"] == "Updated purpose"
    assert body["objective"] == "Updated objective"
    assert body["protocol_number"] == "LMCP/IAEC/2026/8/025"


def test_project_update_requires_iaec_role(client, staff_auth_headers):
    project_id = _seed_project()
    res = client.put(
        f"/iaec/project/{project_id}",
        json={
            "title": "Should not update",
            "investigator_name": "Dr. Gaurang Shah",
        },
        headers=staff_auth_headers,
    )
    assert res.status_code == 403

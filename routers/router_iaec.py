from dependencies.auth import get_current_user, require_any_role, require_iaec, user_role_names

import smtplib
from fastapi import APIRouter, BackgroundTasks, Body, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from database.database import get_db
from database.lmcpafm_models import ExperimentGroup as ExperimentGroupModel, IAECMeeting
from crud import crud_iaec
from crud.exceptions import CRUDNotFoundError, CRUDValidationError, CRUDDatabaseError
from crud.formb_internal import (
    assign_form_b_meeting as assign_form_b_meeting_crud,
    finalize_form_b_protocol_approval as finalize_form_b_protocol_approval_crud,
    form_b_to_protocol_read,
    form_b_to_record_read,
    generate_form_b_protocol_number as generate_form_b_protocol_number_crud,
    get_form_b_by_id,
    get_meeting_certificate_data,
    get_meeting_form_b_summary,
    list_form_b_with_meeting,
    upsert_form_b_meeting_decision as upsert_form_b_meeting_decision_crud,
)
from crud.formb_documents import (
    build_project_certificate_data,
    render_meeting_summary_pdf,
    render_project_certificate_pdf,
)
from crud.formb_email import (
    build_submitted_protocols_zip,
    queue_form_b_meeting_invitation_email,
    queue_meeting_iaec_review_pack_email,
    _set_zip_email_status,
    get_submitted_zip_email_status,
    queue_submitted_protocols_zip_email,
    resolve_iaec_committee_recipient_emails,
    send_form_b_meeting_invitation_email,
    send_meeting_iaec_review_pack_email,
    send_submitted_protocols_zip_email,
    validate_form_b_meeting_invitation_ready,
    validate_meeting_iaec_review_pack_ready,
    validate_submitted_protocols_zip_email_ready,
)
from crud.experiment_group_assignment import assign_animals_to_group, get_group_assignment_summary
from crud.experiment_group_management import delete_experiment_group, update_experiment_group
from crud.experiment_group_planning import get_experiment_planning_status
from crud.project_signed_certificate import (
    read_signed_certificate_bytes,
    upload_signed_certificate,
)
from crud.project_workspace import get_project_workspace, user_can_access_workspace
from crud.formb_membership import (
    user_can_edit_project,
    user_can_view_approval_letter,
    user_can_view_project,
)
from models.user import User
from schemas.schemas_iaec import (
    IAECProjectCreate,
    IAECProject,
    InvestigatorProjectSummary,
    ExperimentGroupCreate,
    ExperimentGroup,
    ExperimentGroupUpdate,
    ExperimentGroupResyncResult,
    ExperimentGroupAssignAnimals,
    ExperimentGroupAssignmentSummary,
    ExperimentPlanningStatus,
    ProjectWorkspaceRead,
    AnimalExperimentCreate,
    AnimalExperiment,
    IAECMeetingCreate,
    IAECMeetingRead,
    IAECMeetingUpdate,
    IAECMemberCreate,
    IAECMemberRead,
    IAECMemberUpdate,
    IAECMeetingAttendanceEntry,
    IAECMeetingAttendanceRead,
)
from schemas.schemas_formb import (
    FormBRecordRead,
    FormBMeetingAssign,
    FormBProtocolRead,
    FormBFinalizeApprovalRead,
    FormBWithMeetingRead,
    FormBMeetingDecisionUpsert,
    FormBMeetingDecisionRead,
    FormBMeetingSummaryRead,
    FormBMeetingCertificateRead,
    FormBInvitationSendRead,
    MeetingIaecReviewPackSendRead,
    SubmittedProtocolsZipEmailRequest,
)

router = APIRouter(prefix="/iaec", tags=["IAEC"])

PRIVILEGED_IAEC_ROLES = {"iaec", "admin", "staff"}


def _privileged_roles(user: User) -> set[str]:
    return set(user_role_names(user))


def _ensure_project_view(db: Session, user: User, project_id: int) -> None:
    if not _privileged_roles(user).isdisjoint(PRIVILEGED_IAEC_ROLES):
        return
    if not user_can_view_project(db, user.id, project_id):
        raise HTTPException(status_code=403, detail="Forbidden")


def _ensure_experiment_group_edit(db: Session, user: User, project_id: int) -> None:
    if not _privileged_roles(user).isdisjoint(PRIVILEGED_IAEC_ROLES):
        return
    from crud.formb_membership import user_can_plan_experiment_groups

    if not user_can_plan_experiment_groups(db, user.id, project_id):
        raise HTTPException(status_code=403, detail="Forbidden")


def _get_group_or_404(db: Session, group_id: int) -> ExperimentGroupModel:
    group = db.query(ExperimentGroupModel).filter(ExperimentGroupModel.id == group_id).first()
    if group is None:
        raise HTTPException(status_code=404, detail="Experiment group not found.")
    return group


@router.post("/project", response_model=IAECProject)
def create_project(
    project: IAECProjectCreate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_any_role("iaec", "admin")),
):
    raise HTTPException(
        status_code=403,
        detail=(
            "Manual IAEC project creation is disabled. Investigators must submit "
            "Form B; projects are created automatically from the wizard."
        ),
    )


@router.get("/project", response_model=list[IAECProject])
def get_projects(
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_any_role("iaec", "admin", "staff")),
):
    return crud_iaec.get_projects(db)


@router.get(
    "/project/investigator/{investigator_id}",
    response_model=list[InvestigatorProjectSummary],
)
def get_investigator_projects(
    investigator_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("investigator", "iaec", "admin", "staff")),
):
    if (
        set(user_role_names(current_user)).isdisjoint({"iaec", "admin", "staff"})
        and current_user.id != investigator_id
    ):
        raise HTTPException(status_code=403, detail="Forbidden")
    return crud_iaec.get_investigator_project_summaries(db, investigator_id)


@router.get("/project/{project_id}", response_model=IAECProject)
def get_project(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = crud_iaec.get_project(db, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")

    roles = set(user_role_names(current_user))
    if roles.isdisjoint({"iaec", "admin", "staff"}):
        if not user_can_view_project(db, current_user.id, project_id):
            raise HTTPException(status_code=403, detail="Forbidden")

    return project


@router.put("/project/{project_id}", response_model=IAECProject)
def update_project(
    project_id: int,
    project: IAECProjectCreate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_any_role("iaec", "admin")),
):
    try:
        return crud_iaec.update_project(db, project_id, project)
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except CRUDDatabaseError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/group", response_model=ExperimentGroup)
def create_group(
    group: ExperimentGroupCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("investigator", "iaec", "admin", "staff")),
):
    _ensure_experiment_group_edit(db, current_user, group.project_id)
    try:
        return crud_iaec.create_group(db, group)
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except CRUDDatabaseError:
        raise HTTPException(status_code=500, detail="Database error")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/group/{project_id}", response_model=list[ExperimentGroup])
def get_groups(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("investigator", "iaec", "admin", "staff")),
):
    _ensure_project_view(db, current_user, project_id)
    return crud_iaec.get_groups_by_project(db, project_id)


@router.patch("/group/{group_id}", response_model=ExperimentGroup)
def update_group(
    group_id: int,
    payload: ExperimentGroupUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("investigator", "iaec", "admin", "staff")),
):
    group = _get_group_or_404(db, group_id)
    _ensure_experiment_group_edit(db, current_user, group.project_id)
    if payload.name is None and payload.planned_animal_count is None:
        raise HTTPException(status_code=400, detail="Provide a group name and/or planned animal count.")
    try:
        return update_experiment_group(
            db,
            group_id,
            name=payload.name,
            planned_animal_count=payload.planned_animal_count,
        )
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except CRUDDatabaseError:
        raise HTTPException(status_code=500, detail="Database error") from None


@router.delete("/group/{group_id}")
def delete_group(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("investigator", "iaec", "admin", "staff")),
):
    group = _get_group_or_404(db, group_id)
    _ensure_experiment_group_edit(db, current_user, group.project_id)
    try:
        delete_experiment_group(db, group_id)
        return {"ok": True}
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except CRUDDatabaseError:
        raise HTTPException(status_code=500, detail="Database error") from None


@router.post("/project/{project_id}/resync-experiment-groups", response_model=ExperimentGroupResyncResult)
def resync_experiment_groups(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("investigator", "iaec", "admin", "staff")),
):
    _ensure_experiment_group_edit(db, current_user, project_id)
    from crud.experiment_group_planning import assert_project_approved_for_planning
    from crud.formb_study_plan import resync_experiment_groups_from_study_plan

    try:
        assert_project_approved_for_planning(db, project_id)
        result = resync_experiment_groups_from_study_plan(db, project_id)
        db.commit()
        return result
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except CRUDDatabaseError:
        raise HTTPException(status_code=500, detail="Database error") from None


@router.get("/project/{project_id}/experiment-planning", response_model=ExperimentPlanningStatus)
def get_project_experiment_planning(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("investigator", "iaec", "admin", "staff")),
):
    _ensure_project_view(db, current_user, project_id)
    try:
        return get_experiment_planning_status(db, project_id)
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/project/{project_id}/workspace", response_model=ProjectWorkspaceRead)
def get_project_workspace_view(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("investigator", "iaec", "admin", "staff")),
):
    privileged = not _privileged_roles(current_user).isdisjoint(PRIVILEGED_IAEC_ROLES)
    if not user_can_access_workspace(db, current_user, project_id, privileged):
        raise HTTPException(status_code=403, detail="Forbidden")
    try:
        workspace = get_project_workspace(db, current_user, project_id, privileged=privileged)
        return {
            **workspace,
            "investigators": [
                {
                    "id": row.id,
                    "form_b_id": row.form_b_id,
                    "name": row.name,
                    "project_role": row.project_role,
                    "user_id": row.user_id,
                    "investigator_profile_user_id": row.investigator_profile_user_id,
                    "investigator_type": row.investigator_type,
                    "can_view_status": row.can_view_status,
                    "can_view_approval_letters": row.can_view_approval_letters,
                    "can_edit_forms": row.can_edit_forms,
                    "can_submit_form_b": row.can_submit_form_b,
                    "is_linked": row.user_id is not None,
                }
                for row in workspace["investigators"]
            ],
            "requisitions": [
                {
                    "id": req.id,
                    "protocol_id": req.protocol_id,
                    "date": req.date,
                    "purpose": req.purpose,
                    "requester_name": req.requester_name,
                    "status": req.status or "active",
                    "item_count": len(req.items or []),
                    "requested_total": sum(item.requested_count for item in (req.items or [])),
                }
                for req in workspace["requisitions"]
            ],
            "allocations": [
                {
                    "id": alloc.id,
                    "requisition_id": alloc.requisition_id,
                    "date": alloc.date,
                    "allocated_by": alloc.allocated_by,
                    "item_count": len(alloc.items or []),
                }
                for alloc in workspace["allocations"]
            ],
            "experiments": [
                {
                    "id": exp.id,
                    "protocol_id": exp.protocol_id,
                    "allocation_id": exp.allocation_id,
                    "experiment_group_id": exp.experiment_group_id,
                    "date": exp.date,
                    "performed_by": exp.performed_by,
                    "purpose": exp.purpose,
                    "procedure": exp.procedure,
                    "animal_count": len(exp.animals or []),
                }
                for exp in workspace["experiments"]
            ],
        }
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/experiment", response_model=AnimalExperiment)
def create_experiment(
    exp: AnimalExperimentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("investigator", "iaec", "admin", "staff")),
):
    group = _get_group_or_404(db, exp.group_id)
    _ensure_experiment_group_edit(db, current_user, group.project_id)
    try:
        return crud_iaec.create_experiment(db, exp)
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except CRUDDatabaseError:
        raise HTTPException(status_code=500, detail="Database error")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/group/{group_id}/assignment", response_model=ExperimentGroupAssignmentSummary)
def read_group_assignment(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("investigator", "iaec", "admin", "staff")),
):
    group = _get_group_or_404(db, group_id)
    _ensure_project_view(db, current_user, group.project_id)
    try:
        return get_group_assignment_summary(db, group_id)
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/group/{group_id}/assign-animals", response_model=ExperimentGroupAssignmentSummary)
def assign_group_animals(
    group_id: int,
    payload: ExperimentGroupAssignAnimals,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("investigator", "iaec", "admin", "staff")),
):
    group = _get_group_or_404(db, group_id)
    _ensure_experiment_group_edit(db, current_user, group.project_id)
    try:
        return assign_animals_to_group(db, group_id, payload.animal_ids)
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/experiment/{group_id}", response_model=list[AnimalExperiment])
def get_experiments(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("investigator", "iaec", "admin", "staff")),
):
    group = _get_group_or_404(db, group_id)
    _ensure_project_view(db, current_user, group.project_id)
    return crud_iaec.get_experiments_by_group(db, group_id)


@router.get("/meeting", response_model=list[IAECMeetingRead])
def list_meetings(
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    return (
        db.query(IAECMeeting)
        .order_by(IAECMeeting.date.desc(), IAECMeeting.id.desc())
        .all()
    )


@router.post("/meeting", response_model=IAECMeetingRead)
def create_meeting(
    payload: IAECMeetingCreate,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    meeting = IAECMeeting(
        date=payload.date,
        meeting_number=payload.meeting_number,
        meeting_time=payload.meeting_time.strip(),
        venue=payload.venue.strip(),
        minutes=payload.minutes,
        minutes_item1="",
        minutes_item2=payload.minutes or "",
    )
    db.add(meeting)
    db.commit()
    db.refresh(meeting)
    return meeting


@router.patch("/meeting/{meeting_id}", response_model=IAECMeetingRead)
def update_meeting(
    meeting_id: int,
    payload: IAECMeetingUpdate,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    meeting = db.query(IAECMeeting).filter(IAECMeeting.id == meeting_id).first()
    if meeting is None:
        raise HTTPException(status_code=404, detail="Meeting not found.")
    if payload.minutes is not None:
        meeting.minutes = payload.minutes
    if payload.minutes_item1 is not None:
        meeting.minutes_item1 = payload.minutes_item1
    if payload.minutes_item2 is not None:
        meeting.minutes_item2 = payload.minutes_item2
    if payload.agenda_discussions is not None:
        from crud.iaec_meeting_minutes import normalize_agenda_discussions

        meeting.agenda_discussions = normalize_agenda_discussions(payload.agenda_discussions)
    db.commit()
    db.refresh(meeting)
    return meeting


@router.get("/members", response_model=list[IAECMemberRead])
def list_iaec_members(
    active_only: bool = False,
    db: Session = Depends(get_db),
    _user=Depends(require_any_role("iaec", "admin")),
):
    from crud.iaec_members import list_iaec_members as list_members

    return list_members(db, active_only=active_only)


@router.get("/member-emails")
def get_iaec_member_emails(
    db: Session = Depends(get_db),
    _user=Depends(require_any_role("iaec", "admin")),
):
    return {"emails": resolve_iaec_committee_recipient_emails(db)}


@router.post("/members", response_model=IAECMemberRead)
def create_iaec_member(
    payload: IAECMemberCreate,
    db: Session = Depends(get_db),
    _user=Depends(require_any_role("iaec", "admin")),
):
    from crud.iaec_members import create_iaec_member as create_member
    from crud.exceptions import CRUDValidationError

    try:
        return create_member(
            db,
            full_name=payload.full_name,
            designation=payload.designation,
            email=payload.email,
            display_order=payload.display_order,
            user_id=payload.user_id,
        )
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/members/{member_id}", response_model=IAECMemberRead)
def update_iaec_member(
    member_id: int,
    payload: IAECMemberUpdate,
    db: Session = Depends(get_db),
    _user=Depends(require_any_role("iaec", "admin")),
):
    from crud.iaec_members import update_iaec_member as update_member
    from crud.exceptions import CRUDNotFoundError, CRUDValidationError

    try:
        return update_member(
            db,
            member_id,
            full_name=payload.full_name,
            designation=payload.designation,
            email=payload.email,
            email_provided="email" in payload.model_fields_set,
            display_order=payload.display_order,
            active=payload.active,
            user_id=payload.user_id,
        )
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/meeting/{meeting_id}/attendance", response_model=list[IAECMeetingAttendanceRead])
def read_meeting_attendance(
    meeting_id: int,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    from crud.iaec_members import get_meeting_attendance
    from crud.exceptions import CRUDNotFoundError

    try:
        return get_meeting_attendance(db, meeting_id)
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/meeting/{meeting_id}/attendance", response_model=list[IAECMeetingAttendanceRead])
def save_meeting_attendance(
    meeting_id: int,
    payload: list[IAECMeetingAttendanceEntry],
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    from crud.iaec_members import save_meeting_attendance as save_attendance
    from crud.exceptions import CRUDNotFoundError, CRUDValidationError

    try:
        return save_attendance(
            db,
            meeting_id,
            [entry.model_dump() for entry in payload],
        )
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/meeting/{meeting_id}/attendance-sheet/download")
def download_meeting_attendance_sheet(
    meeting_id: int,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    from fastapi.responses import Response
    from crud.iaec_meeting_documents import (
        meeting_file_stem,
        render_meeting_attendance_sheet_pdf,
    )

    try:
        pdf_bytes = render_meeting_attendance_sheet_pdf(db, meeting_id)
        meeting = db.query(IAECMeeting).filter(IAECMeeting.id == meeting_id).first()
        stem = meeting_file_stem(meeting) if meeting else f"IAEC_Meeting_{meeting_id}"
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{stem}_Attendance_Sheet.pdf"'
            },
        )
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/meeting/{meeting_id}/agenda/download")
def download_meeting_agenda_pdf(
    meeting_id: int,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    from fastapi.responses import Response
    from crud.iaec_meeting_documents import meeting_file_stem, render_meeting_agenda_pdf

    try:
        pdf_bytes = render_meeting_agenda_pdf(db, meeting_id)
        meeting = db.query(IAECMeeting).filter(IAECMeeting.id == meeting_id).first()
        stem = meeting_file_stem(meeting) if meeting else f"IAEC_Meeting_{meeting_id}"
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{stem}_Agenda.pdf"'},
        )
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/meeting/{meeting_id}/form-b-summary/xlsx")
def download_meeting_form_b_excel(
    meeting_id: int,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    from fastapi.responses import Response
    from crud.iaec_meeting_excel import render_meeting_form_b_excel

    try:
        xlsx_bytes, filename = render_meeting_form_b_excel(db, meeting_id)
        return Response(
            content=xlsx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/meeting/{meeting_id}/schedule-v/download")
def download_schedule_v_pdf(
    meeting_id: int,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    from fastapi.responses import Response
    from crud.iaec_schedule_v_pdf import render_schedule_v_pdf

    try:
        pdf_bytes = render_schedule_v_pdf(db, meeting_id)
        meeting = db.query(IAECMeeting).filter(IAECMeeting.id == meeting_id).first()
        label = meeting.meeting_number if meeting and meeting.meeting_number else meeting_id
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="IAEC_Schedule_V_Meeting_{label}.pdf"'
            },
        )
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/form-b-with-meeting", response_model=list[FormBWithMeetingRead])
def read_form_b_with_meeting(
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    return list_form_b_with_meeting(db)


@router.get("/form-b/{form_b_id}", response_model=FormBRecordRead)
def read_form_b_record(
    form_b_id: int,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    try:
        form_b = get_form_b_by_id(db, form_b_id)
        return form_b_to_record_read(db, form_b)
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.patch("/form-b/{form_b_id}/meeting", response_model=FormBRecordRead)
def assign_form_b_meeting(
    form_b_id: int,
    payload: FormBMeetingAssign,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    try:
        return assign_form_b_meeting_crud(db, form_b_id, payload.meeting_id)
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CRUDDatabaseError:
        raise HTTPException(status_code=500, detail="Database error")


@router.post("/form-b/{form_b_id}/protocol-number", response_model=FormBProtocolRead)
def generate_form_b_protocol_number(
    form_b_id: int,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    try:
        form_b, _protocol_number = generate_form_b_protocol_number_crud(db, form_b_id)
        return form_b_to_protocol_read(db, form_b)
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except CRUDDatabaseError:
        raise HTTPException(status_code=500, detail="Database error")


@router.post("/form-b/{form_b_id}/finalize-approval", response_model=FormBFinalizeApprovalRead)
def finalize_form_b_approval(
    form_b_id: int,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    from database.lmcpafm_models import IAECProject

    try:
        form_b, protocol_number = finalize_form_b_protocol_approval_crud(db, form_b_id)
        project = db.query(IAECProject).filter(IAECProject.id == form_b.project_id).first()
        if project is None:
            raise CRUDNotFoundError("Linked IAEC project not found")
        return {
            "form_b_id": form_b.id,
            "project_id": project.id,
            "protocol_number": protocol_number,
            "project_status": project.status or "approved",
        }
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except CRUDDatabaseError:
        raise HTTPException(status_code=500, detail="Database error")


@router.post("/form-b/{form_b_id}/send-meeting-invitation")
def send_form_b_meeting_invitation(
    form_b_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    try:
        validate_form_b_meeting_invitation_ready(db, form_b_id)
        queue_form_b_meeting_invitation_email(background_tasks, form_b_id)
        return {"ok": True, "queued": True}
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/form-b/{form_b_id}/send-meeting-invitation/sync", response_model=FormBInvitationSendRead)
def send_form_b_meeting_invitation_sync(
    form_b_id: int,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    try:
        result = send_form_b_meeting_invitation_email(db, form_b_id)
        return {"ok": True, **result}
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except smtplib.SMTPException as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Email delivery failed: {exc}",
        ) from exc


@router.post("/meeting/{meeting_id}/send-member-review-packs")
def send_meeting_iaec_review_packs(
    meeting_id: int,
    background_tasks: BackgroundTasks,
    payload: SubmittedProtocolsZipEmailRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    try:
        meeting = validate_meeting_iaec_review_pack_ready(
            db,
            meeting_id,
            recipient_emails=payload.recipient_emails if payload else None,
        )
        rows = validate_submitted_protocols_zip_email_ready(
            db,
            meeting_id=meeting.id,
            recipient_emails=payload.recipient_emails if payload else None,
        )
        queue_meeting_iaec_review_pack_email(
            background_tasks,
            meeting_id,
            recipient_emails=payload.recipient_emails if payload else None,
            custom_note=payload.note if payload else None,
        )
        return {
            "ok": True,
            "queued": True,
            "sent_to": rows["sent_to"],
            "protocol_count": rows["protocol_count"],
        }
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post(
    "/meeting/{meeting_id}/send-member-review-packs/sync",
    response_model=MeetingIaecReviewPackSendRead,
)
def send_meeting_iaec_review_packs_sync(
    meeting_id: int,
    payload: SubmittedProtocolsZipEmailRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    try:
        result = send_meeting_iaec_review_pack_email(
            db,
            meeting_id,
            recipient_emails=payload.recipient_emails if payload else None,
            custom_note=payload.note if payload else None,
        )
        return {"ok": True, **result}
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except smtplib.SMTPException as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Email delivery failed: {exc}",
        ) from exc


@router.get("/meeting/{meeting_id}/review-pack-zip/download")
def download_meeting_review_pack_zip(
    meeting_id: int,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    from fastapi.responses import Response

    try:
        zip_bytes, filename, _labels = build_submitted_protocols_zip(db, meeting_id=meeting_id)
        return Response(
            content=zip_bytes,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/submitted-protocols/zip/download")
def download_submitted_protocols_zip(
    form_b_ids: str | None = Query(
        default=None,
        description="Optional comma-separated submitted Form B IDs (omit for all submitted protocols).",
    ),
    meeting_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    from fastapi.responses import Response

    parsed_ids: list[int] | None = None
    if form_b_ids:
        try:
            parsed_ids = [int(part.strip()) for part in form_b_ids.split(",") if part.strip()]
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="form_b_ids must be comma-separated integers.") from exc

    try:
        zip_bytes, filename, _labels = build_submitted_protocols_zip(
            db,
            form_b_ids=parsed_ids,
            meeting_id=meeting_id,
        )
        return Response(
            content=zip_bytes,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/submitted-protocols/send-zip/status")
def read_submitted_protocols_zip_status(
    _user=Depends(require_iaec),
):
    return get_submitted_zip_email_status()


@router.post(
    "/submitted-protocols/send-zip",
    response_model=MeetingIaecReviewPackSendRead,
)
def queue_submitted_protocols_zip(
    background_tasks: BackgroundTasks,
    payload: SubmittedProtocolsZipEmailRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    try:
        ready = validate_submitted_protocols_zip_email_ready(
            db,
            form_b_ids=payload.form_b_ids if payload else None,
            meeting_id=payload.meeting_id if payload else None,
            recipient_emails=payload.recipient_emails if payload else None,
        )
        queue_submitted_protocols_zip_email(
            background_tasks,
            form_b_ids=payload.form_b_ids if payload else None,
            meeting_id=payload.meeting_id if payload else None,
            recipient_emails=ready["sent_to"],
            custom_subject=payload.subject if payload else None,
            custom_note=payload.note if payload else None,
        )
        _set_zip_email_status(
            state="queued",
            message="ZIP email queued. Building protocol PDFs and sending through Gmail.",
            sent_to=ready["sent_to"],
            protocol_count=ready["protocol_count"],
            email_count=0,
        )
        return {
            "ok": True,
            "queued": True,
            "sent_to": ready["sent_to"],
            "protocol_count": ready["protocol_count"],
        }
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post(
    "/submitted-protocols/send-zip/sync",
    response_model=MeetingIaecReviewPackSendRead,
)
def send_submitted_protocols_zip_sync(
    payload: SubmittedProtocolsZipEmailRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    try:
        result = send_submitted_protocols_zip_email(
            db,
            form_b_ids=payload.form_b_ids if payload else None,
            meeting_id=payload.meeting_id if payload else None,
            recipient_emails=payload.recipient_emails if payload else None,
            custom_subject=payload.subject if payload else None,
            custom_note=payload.note if payload else None,
        )
        return {"ok": True, **result}
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except smtplib.SMTPException as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Email delivery failed: {exc}",
        ) from exc


@router.put("/form-b/{form_b_id}/decision", response_model=FormBMeetingDecisionRead)
def upsert_form_b_meeting_decision(
    form_b_id: int,
    payload: FormBMeetingDecisionUpsert,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    try:
        return upsert_form_b_meeting_decision_crud(
            db,
            form_b_id,
            payload.meeting_id,
            payload.decision.value,
            payload.approved_animal_count,
            payload.remarks,
        )
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except CRUDDatabaseError:
        raise HTTPException(status_code=500, detail="Database error")


@router.get("/meeting/{meeting_id}/form-b-summary", response_model=list[FormBMeetingSummaryRead])
def read_meeting_form_b_summary(
    meeting_id: int,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    try:
        return get_meeting_form_b_summary(db, meeting_id)
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/meeting/{meeting_id}/certificate-data", response_model=list[FormBMeetingCertificateRead])
def read_meeting_certificate_data(
    meeting_id: int,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    try:
        rows = get_meeting_certificate_data(db, meeting_id)
        return [
            {
                **row,
                "decision": row["decision"],
            }
            for row in rows
        ]
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/meeting/{meeting_id}/details")
def read_meeting_details(
    meeting_id: int,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    try:
        return crud_iaec.get_meeting_details(db, meeting_id)
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/meeting/{meeting_id}/summary/download")
def download_meeting_summary_pdf(
    meeting_id: int,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    from fastapi.responses import Response

    try:
        pdf_bytes = render_meeting_summary_pdf(db, meeting_id)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="meeting_{meeting_id}_summary.pdf"'},
        )
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/project/{project_id}/form-b")
def read_project_form_b(
    project_id: int,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    from database.lmcpafm_models import FormB

    form_b = db.query(FormB).filter(FormB.project_id == project_id).first()
    if form_b is None:
        raise HTTPException(status_code=404, detail="Form B not found for project")
    return form_b_to_record_read(db, form_b)


@router.get("/project/{project_id}/form-b/review-pack/download")
def download_form_b_iaec_review_pack(
    project_id: int,
    db: Session = Depends(get_db),
    _user=Depends(require_iaec),
):
    from fastapi.responses import Response

    from crud.formb_pdf_bundle import render_form_b_complete_pdf

    try:
        pdf_bytes = render_form_b_complete_pdf(db, project_id, include_iaec_checklist=True)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="IAEC_Form_B_Review_Project_{project_id}.pdf"'
                )
            },
        )
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/project/{project_id}/certificate")
def read_project_certificate(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    roles = set(user_role_names(current_user))
    if roles.isdisjoint({"iaec", "admin", "staff"}):
        if not user_can_view_approval_letter(db, current_user.id, project_id):
            raise HTTPException(status_code=403, detail="Forbidden")
    try:
        return build_project_certificate_data(db, project_id)
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/project/{project_id}/certificate/download")
def download_project_certificate(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from fastapi.responses import Response

    roles = set(user_role_names(current_user))
    if roles.isdisjoint({"iaec", "admin", "staff"}):
        if not user_can_view_approval_letter(db, current_user.id, project_id):
            raise HTTPException(status_code=403, detail="Forbidden")
    try:
        pdf_bytes = render_project_certificate_pdf(db, project_id)
        cert = build_project_certificate_data(db, project_id)
        filename_prefix = "IAEC_Final_Certificate" if cert.get("is_final") else "IAEC_Provisional_Approval"
        protocol = cert.get("lmcp_iaec_id") or project_id
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename_prefix}_{protocol}.pdf"'
            },
        )
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/project/{project_id}/certificate/signed")
async def upload_project_signed_certificate(
    project_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("iaec", "admin", "staff")),
):
    content = await file.read()
    try:
        return upload_signed_certificate(
            db,
            current_user,
            project_id,
            file.filename or "signed_certificate.pdf",
            file.content_type,
            content,
        )
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/project/{project_id}/certificate/signed/download")
def download_project_signed_certificate(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from fastapi.responses import Response

    roles = set(user_role_names(current_user))
    if roles.isdisjoint({"iaec", "admin", "staff"}):
        if not user_can_view_approval_letter(db, current_user.id, project_id):
            raise HTTPException(status_code=403, detail="Forbidden")
    try:
        content, filename, content_type = read_signed_certificate_bytes(db, project_id)
        return Response(
            content=content,
            media_type=content_type or "application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except CRUDNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CRUDValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

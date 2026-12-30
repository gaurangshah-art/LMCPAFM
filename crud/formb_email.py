from __future__ import annotations

from datetime import date
from io import BytesIO
import logging
import os
import re
import smtplib
from types import SimpleNamespace
import zipfile

from email.message import EmailMessage
from sqlalchemy import func
from sqlalchemy.orm import Session

from crud.exceptions import CRUDNotFoundError, CRUDValidationError
from crud.formb_documents import render_form_b_application_pdf
from crud.formb_internal import (
    ensure_form_b_protocol_number_for_invitation,
    get_form_b_by_id,
    get_meeting_form_b_summary,
)
from crud.formb_pdf_bundle import render_form_b_complete_pdf
from crud.iaec_meeting_review_checklist_pdf import (
    render_iaec_meeting_review_agenda_pdf,
    render_submitted_protocols_index_pdf,
)
from crud.iaec_members import list_iaec_members
from database.database import SessionLocal
from database.lmcpafm_models import FormB, FormBInvestigator, IAECMeeting, IAECProject
from models.investigator_profile import InvestigatorProfile
from models.user import User
from utils.date_format import format_display_date
from utils.pdf_merge import merge_pdf_documents

logger = logging.getLogger(__name__)

# Gmail rejects messages over ~25 MB after base64 encoding. Keep each ZIP well below that.
DEFAULT_MAX_ZIP_EMAIL_MB = 10
SMTP_SEND_TIMEOUT_SECONDS = 300

_zip_email_status: dict = {
    "state": "idle",
    "message": "",
    "sent_to": [],
    "protocol_count": 0,
    "email_count": 0,
}


def _build_meeting_invitation_email_subject(context) -> str:
    if context.protocol_number:
        return f"IAEC Meeting Invitation – Protocol {context.protocol_number}"
    return f"IAEC Meeting Invitation – {context.title}"


def _build_meeting_invitation_email_body(context) -> str:
    google_form_url = os.getenv("IAEC_PPT_GOOGLE_FORM_URL", "").strip()
    support_contact = os.getenv("IAEC_SUPPORT_CONTACT", "").strip()

    lines = [
        f"Dear {context.principal_investigator},",
        "",
    ]

    if context.protocol_number:
        lines.extend([
            f"Your Form B submission for project '{context.title}' has been assigned protocol number '{context.protocol_number}'.",
            "Please find attached the Form B PDF with protocol number.",
        ])
    else:
        lines.extend([
            f"Your Form B submission for project '{context.title}' has been scheduled for IAEC review.",
            "Please find attached your submitted Form B PDF.",
        ])

    lines.append("You are invited to participate in the IAEC meeting and present the protocol.")

    if context.meeting_date:
        lines.extend([
            "",
            "Meeting details:",
            f"- Date: {format_display_date(context.meeting_date)}",
        ])
        if context.meeting_time:
            lines.append(f"- Time: {context.meeting_time}")
        if context.meeting_venue:
            lines.append(f"- Venue: {context.meeting_venue}")
        if context.meeting_number:
            lines.append(f"- Meeting number: {context.meeting_number}")

    if google_form_url:
        lines.extend([
            "",
            "Please upload a short PPT presentation before the meeting using the Google Form below:",
            google_form_url,
        ])

    if support_contact:
        lines.extend([
            "",
            f"For any clarification, please contact: {support_contact}",
        ])

    lines.extend([
        "",
        "Regards,",
        "IAEC Office",
    ])
    return "\n".join(lines)


def _send_email_with_attachments(
    to_emails: list[str],
    subject: str,
    body: str,
    attachments: list[tuple[bytes, str]],
) -> None:
    recipients = [email.strip() for email in to_emails if email and email.strip()]
    if not recipients:
        raise CRUDValidationError("No recipient email addresses provided.")
    if not attachments:
        raise CRUDValidationError("No attachments provided.")

    smtp_host = os.getenv("IAEC_SMTP_HOST")
    smtp_port = int(os.getenv("IAEC_SMTP_PORT", "587"))
    smtp_username = os.getenv("IAEC_SMTP_USERNAME")
    smtp_password = os.getenv("IAEC_SMTP_PASSWORD")
    smtp_use_tls = os.getenv("IAEC_SMTP_USE_TLS", "true").lower() == "true"
    sender_email = os.getenv("IAEC_SENDER_EMAIL")
    sender_name = os.getenv("IAEC_SENDER_NAME", "IAEC Office")

    if not smtp_host or not sender_email:
        raise CRUDValidationError("Email settings are not configured.")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"{sender_name} <{sender_email}>"
    msg["To"] = ", ".join(recipients)
    msg.set_content(body)

    for attachment_bytes, attachment_filename in attachments:
        lower_name = attachment_filename.lower()
        if lower_name.endswith(".zip"):
            maintype, subtype = "application", "zip"
        elif lower_name.endswith(".pdf"):
            maintype, subtype = "application", "pdf"
        else:
            maintype, subtype = "application", "octet-stream"
        msg.add_attachment(
            attachment_bytes,
            maintype=maintype,
            subtype=subtype,
            filename=attachment_filename,
        )

    attachment_bytes_total = sum(len(payload) for payload, _name in attachments)
    logger.info(
        "Sending email to %s with subject %r (%s attachment(s), %.2f MB raw)",
        ", ".join(recipients),
        subject,
        len(attachments),
        attachment_bytes_total / (1024 * 1024),
    )
    with smtplib.SMTP(smtp_host, smtp_port, timeout=SMTP_SEND_TIMEOUT_SECONDS) as server:
        if smtp_use_tls:
            server.starttls()
        if smtp_username and smtp_password:
            server.login(smtp_username, smtp_password)
        server.send_message(msg, to_addrs=recipients)
    logger.info(
        "Sent email to %s with subject %r (%s attachment(s))",
        ", ".join(recipients),
        subject,
        len(attachments),
    )


def _send_email_with_attachment(
    to_email: str,
    subject: str,
    body: str,
    attachment_bytes: bytes,
    attachment_filename: str,
) -> None:
    _send_email_with_attachments(
        [to_email],
        subject,
        body,
        [(attachment_bytes, attachment_filename)],
    )


def _email_for_user_id(db: Session, user_id: int | None) -> str | None:
    if not user_id:
        return None

    profile = db.query(InvestigatorProfile).filter(InvestigatorProfile.user_id == user_id).first()
    if profile and profile.institutional_email and profile.institutional_email.strip():
        return profile.institutional_email.strip()

    user = db.query(User).filter(User.id == user_id).first()
    if user and user.email and user.email.strip():
        return user.email.strip()

    return None


def _step1_contact_email(step1: dict) -> str | None:
    for key in ("contact_email", "email"):
        value = (step1.get(key) or "").strip()
        if value:
            return value
    return None


def _is_principal_investigator_role(role: str | None) -> bool:
    normalized = (role or "").strip().lower().replace(" ", "_")
    return normalized in {"principal_investigator", "pi"}


def _email_for_name(db: Session, name: str | None) -> str | None:
    cleaned = (name or "").strip()
    if not cleaned:
        return None

    user = db.query(User).filter(func.lower(User.name) == cleaned.lower()).first()
    if user is None:
        return None
    return _email_for_user_id(db, user.id)


def _email_for_investigator_row(db: Session, investigator: FormBInvestigator) -> str | None:
    for user_id in (investigator.investigator_profile_user_id, investigator.user_id):
        resolved = _email_for_user_id(db, user_id)
        if resolved:
            return resolved

    return _email_for_name(db, investigator.name)


def resolve_principal_investigator_email(
    db: Session,
    form_b_id: int,
    step1: dict,
    project: IAECProject | None = None,
) -> str | None:
    email = _step1_contact_email(step1)
    if email:
        return email

    investigators = (
        db.query(FormBInvestigator)
        .filter(FormBInvestigator.form_b_id == form_b_id)
        .order_by(FormBInvestigator.id.asc())
        .all()
    )
    prioritized = sorted(
        investigators,
        key=lambda row: (
            0 if _is_principal_investigator_role(row.project_role) else 1,
            0 if row.can_submit_form_b else 1,
            row.id,
        ),
    )
    for investigator in prioritized:
        resolved = _email_for_investigator_row(db, investigator)
        if resolved:
            return resolved

    for name in (
        step1.get("principal_investigator"),
        project.principal_investigator if project else None,
        project.investigator_name if project else None,
    ):
        resolved = _email_for_name(db, name)
        if resolved:
            return resolved

    return None


def _resolve_principal_investigator_email(db: Session, form_b_id: int, step1: dict) -> str | None:
    form_b = get_form_b_by_id(db, form_b_id)
    project = db.query(IAECProject).filter(IAECProject.id == form_b.project_id).first()
    return resolve_principal_investigator_email(db, form_b_id, step1, project)


def build_form_b_meeting_invitation_context(db: Session, form_b_id: int):
    form_b = get_form_b_by_id(db, form_b_id)
    project = db.query(IAECProject).filter(IAECProject.id == form_b.project_id).first()
    if project is None:
        raise CRUDNotFoundError("Linked project not found")

    step1 = (form_b.application_data or {}).get("step1") or {}
    pi_email = _resolve_principal_investigator_email(db, form_b.id, step1)
    protocol_number = (project.protocol_number or "").strip() or None

    meeting = None
    if form_b.meeting_id:
        meeting = db.query(IAECMeeting).filter(IAECMeeting.id == form_b.meeting_id).first()

    return SimpleNamespace(
        form_b_id=form_b.id,
        project_id=project.id,
        principal_investigator=step1.get("principal_investigator")
        or project.principal_investigator
        or project.investigator_name,
        title=project.title,
        protocol_number=protocol_number,
        principal_investigator_email=pi_email,
        meeting_id=form_b.meeting_id,
        meeting_date=meeting.date if meeting else None,
        meeting_number=meeting.meeting_number if meeting else None,
        meeting_time=meeting.meeting_time if meeting else None,
        meeting_venue=meeting.venue if meeting else None,
    )


def validate_form_b_meeting_invitation_ready(db: Session, form_b_id: int):
    form_b = get_form_b_by_id(db, form_b_id)
    if form_b.submitted_at is None:
        raise CRUDValidationError(
            "Only fully submitted Form B applications can receive meeting invitations."
        )

    context = build_form_b_meeting_invitation_context(db, form_b_id)

    if not context.principal_investigator_email:
        raise CRUDValidationError(
            "Principal investigator email is missing. Open Form B Step 1, confirm the contact email, "
            "click Save and continue, and ensure the principal investigator is linked to a user account."
        )
    if not context.meeting_id:
        raise CRUDValidationError("Form B is not assigned to a meeting.")
    if not os.getenv("IAEC_SMTP_HOST") or not os.getenv("IAEC_SENDER_EMAIL"):
        raise CRUDValidationError(
            "Email settings are not configured. Set IAEC_SMTP_HOST and IAEC_SENDER_EMAIL in the backend environment."
        )

    return context


def _invitation_attachment_filename(context) -> str:
    if context.protocol_number:
        return f"form_b_{context.protocol_number.replace('/', '_')}.pdf"
    return f"form_b_{context.form_b_id}.pdf"


def send_form_b_meeting_invitation_email(db: Session, form_b_id: int) -> dict[str, str]:
    validate_form_b_meeting_invitation_ready(db, form_b_id)
    protocol_number = ensure_form_b_protocol_number_for_invitation(db, form_b_id)
    context = build_form_b_meeting_invitation_context(db, form_b_id)

    pdf_bytes = render_form_b_application_pdf(db, context.project_id)
    subject = _build_meeting_invitation_email_subject(context)
    body = _build_meeting_invitation_email_body(context)

    _send_email_with_attachment(
        to_email=context.principal_investigator_email,
        subject=subject,
        body=body,
        attachment_bytes=pdf_bytes,
        attachment_filename=_invitation_attachment_filename(context),
    )
    logger.info(
        "Meeting invitation sent for Form B #%s to %s (protocol %s)",
        form_b_id,
        context.principal_investigator_email,
        protocol_number,
    )
    return {
        "sent_to": context.principal_investigator_email,
        "protocol_number": protocol_number,
    }


def _send_invitation_background(form_b_id: int) -> None:
    db = SessionLocal()
    try:
        send_form_b_meeting_invitation_email(db, form_b_id)
    except Exception:
        logger.exception("Failed to send IAEC meeting invitation for Form B #%s", form_b_id)
        raise
    finally:
        db.close()


def queue_form_b_meeting_invitation_email(background_tasks, form_b_id: int) -> None:
    background_tasks.add_task(_send_invitation_background, form_b_id)


def resolve_iaec_committee_recipient_emails(db: Session) -> list[str]:
    """Emails for IAEC members (member email, linked user accounts, and optional IAEC_MEMBER_EMAILS env)."""
    seen: set[str] = set()
    ordered: list[str] = []

    def _add(raw_email: str | None) -> None:
        email = (raw_email or "").strip()
        if email and email.lower() not in seen:
            seen.add(email.lower())
            ordered.append(email)

    for member in list_iaec_members(db, active_only=True):
        _add(getattr(member, "email", None))
        if member.user_id:
            _add(_email_for_user_id(db, member.user_id))

    extra = os.getenv("IAEC_MEMBER_EMAILS", "")
    for part in extra.replace(";", ",").split(","):
        _add(part)

    return ordered


def _max_zip_email_bytes() -> int:
    raw = os.getenv("IAEC_EMAIL_MAX_ATTACHMENT_MB", str(DEFAULT_MAX_ZIP_EMAIL_MB)).strip()
    try:
        mb = float(raw)
        if mb <= 0:
            mb = float(DEFAULT_MAX_ZIP_EMAIL_MB)
    except ValueError:
        mb = float(DEFAULT_MAX_ZIP_EMAIL_MB)
    return int(mb * 1024 * 1024)


def _safe_zip_slug(text: str, max_len: int = 48) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", (text or "").strip()).strip("_")
    if not cleaned:
        return "Protocol"
    return cleaned[:max_len].rstrip("_") or "Protocol"


def _build_zip_bytes(entries: list[tuple[str, bytes]]) -> bytes:
    buf = BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for arcname, payload in entries:
            zf.writestr(arcname, payload)
    return buf.getvalue()


def _pack_entries_into_zips(
    index_entry: tuple[str, bytes] | None,
    protocol_entries: list[tuple[str, bytes, str]],
    *,
    base_name: str,
    max_bytes: int | None = None,
) -> list[tuple[bytes, str, list[str]]]:
    """Pack index + protocol PDFs into one ZIP, or auto-split into Part 1..N ZIPs if over max_bytes.

    Each element in protocol_entries is (arcname, pdf_bytes, display_label).
    Returns list of (zip_bytes, zip_filename, included_protocol_labels).
    """
    limit = max_bytes if max_bytes is not None else _max_zip_email_bytes()
    all_entries: list[tuple[str, bytes]] = []
    if index_entry is not None:
        all_entries.append(index_entry)
    all_entries.extend((arcname, pdf_bytes) for arcname, pdf_bytes, _ in protocol_entries)

    single_zip = _build_zip_bytes(all_entries)
    all_labels = [label for _, _, label in protocol_entries]
    if len(single_zip) <= limit or len(protocol_entries) <= 1:
        return [(single_zip, f"{base_name}.zip", all_labels)]

    # Split across multiple ZIPs so each email stays within SMTP attachment size limits.
    chunks: list[tuple[list[tuple[str, bytes]], list[str]]] = []
    current_files: list[tuple[str, bytes]] = [index_entry] if index_entry is not None else []
    current_labels: list[str] = []

    for arcname, pdf_bytes, label in protocol_entries:
        candidate_files = [*current_files, (arcname, pdf_bytes)]
        candidate_zip = _build_zip_bytes(candidate_files)
        if current_labels and len(candidate_zip) > limit:
            chunks.append((current_files, current_labels))
            current_files = [(arcname, pdf_bytes)]
            current_labels = [label]
        else:
            current_files = candidate_files
            current_labels.append(label)

    if current_labels:
        chunks.append((current_files, current_labels))

    total_parts = len(chunks)
    if total_parts == 1:
        return [(_build_zip_bytes(chunks[0][0]), f"{base_name}.zip", chunks[0][1])]

    return [
        (
            _build_zip_bytes(files),
            f"{base_name}_Part_{idx}_of_{total_parts}.zip",
            labels,
        )
        for idx, (files, labels) in enumerate(chunks, start=1)
    ]


def _normalize_explicit_recipients(recipient_emails: list[str] | None) -> list[str]:
    if not recipient_emails:
        return []
    seen: set[str] = set()
    ordered: list[str] = []
    for raw in recipient_emails:
        for part in str(raw or "").replace(";", ",").split(","):
            email = part.strip()
            if not email:
                continue
            if "@" not in email or "." not in email.split("@", 1)[-1]:
                raise CRUDValidationError(f"Invalid recipient email address: {email}")
            if email.lower() not in seen:
                seen.add(email.lower())
                ordered.append(email)
    return ordered


def _load_submitted_protocol_rows(
    db: Session,
    *,
    form_b_ids: list[int] | None = None,
    meeting_id: int | None = None,
) -> list[dict]:
    """Return metadata dicts strictly for submitted Form B records (never drafts)."""
    if meeting_id is not None:
        meeting = db.query(IAECMeeting).filter(IAECMeeting.id == meeting_id).first()
        if meeting is None:
            raise CRUDNotFoundError("Meeting not found.")
        rows = get_meeting_form_b_summary(db, meeting_id)
        if not rows:
            raise CRUDValidationError("Assign at least one submitted Form B to this meeting first.")
        unsubmitted = []
        filtered: list[dict] = []
        requested = set(form_b_ids) if form_b_ids else None
        for row in rows:
            if requested is not None and row["form_b_id"] not in requested:
                continue
            form_b = db.query(FormB).filter(FormB.id == row["form_b_id"]).first()
            if form_b is None or form_b.submitted_at is None:
                unsubmitted.append(row.get("project_title") or f"Form B #{row['form_b_id']}")
                continue
            filtered.append({**row, "submitted_at": form_b.submitted_at})
        if unsubmitted:
            raise CRUDValidationError(
                "All assigned Form B records must be fully submitted before creating the review pack. "
                f"Pending: {', '.join(unsubmitted)}"
            )
        if not filtered:
            raise CRUDValidationError("No submitted Form B protocols matched the selection.")
        return filtered

    query = (
        db.query(FormB, IAECProject)
        .join(IAECProject, IAECProject.id == FormB.project_id)
        .filter(FormB.submitted_at.isnot(None))
        .order_by(FormB.submitted_at.desc(), FormB.id.desc())
    )
    if form_b_ids:
        unique_ids = list(dict.fromkeys(int(fid) for fid in form_b_ids))
        draft_check = (
            db.query(FormB, IAECProject)
            .join(IAECProject, IAECProject.id == FormB.project_id)
            .filter(FormB.id.in_(unique_ids), FormB.submitted_at.is_(None))
            .all()
        )
        if draft_check:
            names = [proj.title or f"Form B #{fb.id}" for fb, proj in draft_check]
            raise CRUDValidationError(
                f"Incomplete drafts cannot be emailed to IAEC members: {', '.join(names)}"
            )
        query = query.filter(FormB.id.in_(unique_ids))

    pairs = query.all()
    if not pairs:
        raise CRUDValidationError("No submitted Form B protocols found.")

    results: list[dict] = []
    for form_b, project in pairs:
        results.append(
            {
                "form_b_id": form_b.id,
                "project_id": project.id,
                "project_title": project.title,
                "investigator_name": project.investigator_name,
                "protocol_number": project.protocol_number,
                "submitted_at": form_b.submitted_at,
                "meeting_id": form_b.meeting_id,
            }
        )
    return results


def _build_protocol_pdf_entries(
    db: Session,
    rows: list[dict],
) -> list[tuple[str, bytes, str]]:
    entries: list[tuple[str, bytes, str]] = []
    for idx, row in enumerate(rows, start=1):
        label = row.get("protocol_number") or row.get("project_title") or f"Form B #{row['form_b_id']}"
        slug = _safe_zip_slug(str(row.get("protocol_number") or row.get("project_title") or f"FormB_{row['form_b_id']}"))
        arcname = f"{idx:02d}_FormB_{row['form_b_id']}_{slug}.pdf"
        pdf_bytes = render_form_b_complete_pdf(db, row["project_id"], include_iaec_checklist=True)
        entries.append((arcname, pdf_bytes, str(label)))
    return entries


def build_submitted_protocols_zip(
    db: Session,
    *,
    form_b_ids: list[int] | None = None,
    meeting_id: int | None = None,
) -> tuple[bytes, str, list[str]]:
    """Build a single ZIP containing an index/agenda PDF + one complete PDF per submitted protocol."""
    rows = _load_submitted_protocol_rows(db, form_b_ids=form_b_ids, meeting_id=meeting_id)
    if meeting_id is not None:
        meeting = db.query(IAECMeeting).filter(IAECMeeting.id == meeting_id).first()
        meeting_label = (meeting.meeting_number or str(meeting.id)).replace("/", "_") if meeting else str(meeting_id)
        index_entry = (
            "00_Meeting_Review_Agenda.pdf",
            render_iaec_meeting_review_agenda_pdf(db, meeting_id),
        )
        filename = f"IAEC_Meeting_{meeting_label}_Review_Pack.zip"
    else:
        today_label = format_display_date(date.today())
        index_entry = (
            "00_Submitted_Protocols_Index.pdf",
            render_submitted_protocols_index_pdf(db, rows, generated_label=today_label),
        )
        filename = f"IAEC_Submitted_Protocols_{date.today().isoformat()}.zip"

    protocol_entries = _build_protocol_pdf_entries(db, rows)
    all_files = [index_entry, *((arc, data) for arc, data, _ in protocol_entries)]
    labels = [label for _, _, label in protocol_entries]
    return _build_zip_bytes(all_files), filename, labels


def _build_meeting_iaec_review_pack_subject(
    meeting: IAECMeeting,
    *,
    part_index: int = 1,
    total_parts: int = 1,
) -> str:
    label = (meeting.meeting_number or str(meeting.id)).strip()
    date_text = format_display_date(meeting.date)
    part_suffix = f" [Part {part_index}/{total_parts}]" if total_parts > 1 else ""
    return f"IAEC meeting {label} — Form B review packs ZIP ({date_text}){part_suffix}"


def _build_meeting_iaec_review_pack_body(
    meeting: IAECMeeting,
    protocol_labels: list[str],
    *,
    part_index: int = 1,
    total_parts: int = 1,
    custom_note: str | None = None,
) -> str:
    lines = [
        "Dear IAEC member,",
        "",
        "Please find attached the ZIP archive of submitted Form B protocols scheduled for the upcoming IAEC meeting.",
    ]
    if total_parts > 1:
        lines.append(
            f"(This is Part {part_index} of {total_parts}, split automatically so every attachment stays within email size limits.)"
        )
    if custom_note and custom_note.strip():
        lines.extend(["", custom_note.strip()])
    lines.extend([
        "",
        "Meeting details:",
        f"- Date: {format_display_date(meeting.date)}",
    ])
    if meeting.meeting_time:
        lines.append(f"- Time: {meeting.meeting_time}")
    if meeting.venue:
        lines.append(f"- Venue: {meeting.venue}")
    if meeting.meeting_number:
        lines.append(f"- Meeting number: {meeting.meeting_number}")
    lines.extend([
        "",
        "Files inside the attached ZIP:",
    ])
    if part_index == 1:
        lines.append("0. 00_Meeting_Review_Agenda.pdf (review agenda & checklist summary)")
    for index, label in enumerate(protocol_labels, start=1):
        lines.append(f"{index}. {label} (IAEC checklist + Form B application + Annexure I + funding proof)")
    lines.extend([
        "",
        "Regards,",
        "IAEC Office",
    ])
    return "\n".join(lines)


def _build_submitted_zip_email_subject(
    protocol_count: int,
    *,
    custom_subject: str | None = None,
    part_index: int = 1,
    total_parts: int = 1,
) -> str:
    base = (custom_subject or "").strip() or (
        f"IAEC Review — Submitted Form B Protocols ZIP ({protocol_count} protocol(s), {format_display_date(date.today())})"
    )
    if total_parts > 1:
        return f"{base} [Part {part_index}/{total_parts}]"
    return base


def _build_submitted_zip_email_body(
    protocol_labels: list[str],
    *,
    part_index: int = 1,
    total_parts: int = 1,
    custom_note: str | None = None,
) -> str:
    lines = [
        "Dear IAEC member,",
        "",
        "Please find attached the ZIP archive containing all submitted Form B protocols for IAEC review (incomplete drafts are excluded).",
    ]
    if total_parts > 1:
        lines.append(
            f"(This is Part {part_index} of {total_parts}, split automatically so every attachment stays within email size limits.)"
        )
    if custom_note and custom_note.strip():
        lines.extend(["", custom_note.strip()])
    lines.extend([
        "",
        "Files inside the attached ZIP:",
    ])
    if part_index == 1:
        lines.append("0. 00_Submitted_Protocols_Index.pdf (summary table of all submitted protocols)")
    for index, label in enumerate(protocol_labels, start=1):
        lines.append(f"{index}. {label} (IAEC checklist + Form B application + Annexure I + funding proof)")
    lines.extend([
        "",
        "Regards,",
        "IAEC Office",
    ])
    return "\n".join(lines)


def validate_meeting_iaec_review_pack_ready(
    db: Session,
    meeting_id: int,
    *,
    recipient_emails: list[str] | None = None,
) -> IAECMeeting:
    meeting = db.query(IAECMeeting).filter(IAECMeeting.id == meeting_id).first()
    if meeting is None:
        raise CRUDNotFoundError("Meeting not found.")

    _load_submitted_protocol_rows(db, meeting_id=meeting_id)

    recipients = _normalize_explicit_recipients(recipient_emails) or resolve_iaec_committee_recipient_emails(db)
    if not recipients:
        raise CRUDValidationError(
            "No IAEC member email addresses found. Add emails on the IAEC Members page, "
            "link IAEC members to user accounts, or set IAEC_MEMBER_EMAILS in the backend environment."
        )
    if not os.getenv("IAEC_SMTP_HOST") or not os.getenv("IAEC_SENDER_EMAIL"):
        raise CRUDValidationError(
            "Email settings are not configured. Set IAEC_SMTP_HOST and IAEC_SENDER_EMAIL in the backend environment."
        )
    return meeting


def send_meeting_iaec_review_pack_email(
    db: Session,
    meeting_id: int,
    *,
    recipient_emails: list[str] | None = None,
    custom_note: str | None = None,
) -> dict:
    meeting = validate_meeting_iaec_review_pack_ready(
        db,
        meeting_id,
        recipient_emails=recipient_emails,
    )
    rows = _load_submitted_protocol_rows(db, meeting_id=meeting_id)
    recipients = _normalize_explicit_recipients(recipient_emails) or resolve_iaec_committee_recipient_emails(db)

    meeting_label = (meeting.meeting_number or str(meeting.id)).replace("/", "_")
    index_entry = (
        "00_Meeting_Review_Agenda.pdf",
        render_iaec_meeting_review_agenda_pdf(db, meeting_id),
    )
    protocol_entries = _build_protocol_pdf_entries(db, rows)
    zip_parts = _pack_entries_into_zips(
        index_entry,
        protocol_entries,
        base_name=f"IAEC_Meeting_{meeting_label}_Review_Pack",
    )

    total_parts = len(zip_parts)
    total_bytes = 0
    for part_idx, (zip_bytes, zip_filename, part_labels) in enumerate(zip_parts, start=1):
        total_bytes += len(zip_bytes)
        subject = _build_meeting_iaec_review_pack_subject(
            meeting,
            part_index=part_idx,
            total_parts=total_parts,
        )
        body = _build_meeting_iaec_review_pack_body(
            meeting,
            part_labels,
            part_index=part_idx,
            total_parts=total_parts,
            custom_note=custom_note,
        )
        _send_email_with_attachments(recipients, subject, body, [(zip_bytes, zip_filename)])

    all_labels = [label for _, _, label in protocol_entries]
    return {
        "sent_to": recipients,
        "attachment_count": total_parts,
        "email_count": total_parts,
        "protocol_count": len(rows),
        "protocols": all_labels,
        "total_bytes": total_bytes,
    }


def validate_submitted_protocols_zip_email_ready(
    db: Session,
    *,
    form_b_ids: list[int] | None = None,
    meeting_id: int | None = None,
    recipient_emails: list[str] | None = None,
) -> dict:
    """Validate recipients, SMTP, and submitted-only selection before queueing a ZIP email."""
    if meeting_id is not None and not form_b_ids:
        validate_meeting_iaec_review_pack_ready(
            db,
            meeting_id,
            recipient_emails=recipient_emails,
        )
        rows = _load_submitted_protocol_rows(db, meeting_id=meeting_id)
        recipients = _normalize_explicit_recipients(recipient_emails) or resolve_iaec_committee_recipient_emails(db)
        return {
            "protocol_count": len(rows),
            "sent_to": recipients,
        }

    rows = _load_submitted_protocol_rows(db, form_b_ids=form_b_ids, meeting_id=meeting_id)
    recipients = _normalize_explicit_recipients(recipient_emails) or resolve_iaec_committee_recipient_emails(db)
    if not recipients:
        raise CRUDValidationError(
            "No IAEC member email addresses found. Add emails on the IAEC Members page, "
            "enter recipient emails before sending, or set IAEC_MEMBER_EMAILS in the backend environment."
        )
    if not os.getenv("IAEC_SMTP_HOST") or not os.getenv("IAEC_SENDER_EMAIL"):
        raise CRUDValidationError(
            "Email settings are not configured. Set IAEC_SMTP_HOST and IAEC_SENDER_EMAIL in the backend environment."
        )
    return {
        "protocol_count": len(rows),
        "sent_to": recipients,
    }


def send_submitted_protocols_zip_email(
    db: Session,
    *,
    form_b_ids: list[int] | None = None,
    meeting_id: int | None = None,
    recipient_emails: list[str] | None = None,
    custom_subject: str | None = None,
    custom_note: str | None = None,
) -> dict:
    """Create ZIP(s) of submitted Form B protocols (never drafts) and email them to IAEC members."""
    if meeting_id is not None and not form_b_ids and not custom_subject:
        return send_meeting_iaec_review_pack_email(
            db,
            meeting_id,
            recipient_emails=recipient_emails,
            custom_note=custom_note,
        )

    rows = _load_submitted_protocol_rows(db, form_b_ids=form_b_ids, meeting_id=meeting_id)
    recipients = _normalize_explicit_recipients(recipient_emails) or resolve_iaec_committee_recipient_emails(db)
    if not recipients:
        raise CRUDValidationError(
            "No IAEC member email addresses found. Add emails on the IAEC Members page, "
            "enter recipient emails before sending, or set IAEC_MEMBER_EMAILS in the backend environment."
        )
    if not os.getenv("IAEC_SMTP_HOST") or not os.getenv("IAEC_SENDER_EMAIL"):
        raise CRUDValidationError(
            "Email settings are not configured. Set IAEC_SMTP_HOST and IAEC_SENDER_EMAIL in the backend environment."
        )

    today_label = format_display_date(date.today())
    index_entry = (
        "00_Submitted_Protocols_Index.pdf",
        render_submitted_protocols_index_pdf(db, rows, generated_label=today_label),
    )
    protocol_entries = _build_protocol_pdf_entries(db, rows)
    zip_parts = _pack_entries_into_zips(
        index_entry,
        protocol_entries,
        base_name=f"IAEC_Submitted_Protocols_{date.today().isoformat()}",
    )

    total_parts = len(zip_parts)
    total_bytes = 0
    for part_idx, (zip_bytes, zip_filename, part_labels) in enumerate(zip_parts, start=1):
        total_bytes += len(zip_bytes)
        subject = _build_submitted_zip_email_subject(
            len(rows),
            custom_subject=custom_subject,
            part_index=part_idx,
            total_parts=total_parts,
        )
        body = _build_submitted_zip_email_body(
            part_labels,
            part_index=part_idx,
            total_parts=total_parts,
            custom_note=custom_note,
        )
        _send_email_with_attachments(recipients, subject, body, [(zip_bytes, zip_filename)])

    all_labels = [label for _, _, label in protocol_entries]
    return {
        "sent_to": recipients,
        "attachment_count": total_parts,
        "email_count": total_parts,
        "protocol_count": len(rows),
        "protocols": all_labels,
        "total_bytes": total_bytes,
    }


def _send_meeting_review_pack_background(
    meeting_id: int,
    recipient_emails: list[str] | None = None,
    custom_note: str | None = None,
) -> None:
    db = SessionLocal()
    try:
        send_meeting_iaec_review_pack_email(
            db,
            meeting_id,
            recipient_emails=recipient_emails,
            custom_note=custom_note,
        )
    except Exception:
        logger.exception("Failed to send IAEC meeting review packs for meeting #%s", meeting_id)
        raise
    finally:
        db.close()


def queue_meeting_iaec_review_pack_email(
    background_tasks,
    meeting_id: int,
    *,
    recipient_emails: list[str] | None = None,
    custom_note: str | None = None,
) -> None:
    background_tasks.add_task(
        _send_meeting_review_pack_background,
        meeting_id,
        recipient_emails,
        custom_note,
    )


def _send_submitted_protocols_zip_background(
    form_b_ids: list[int] | None = None,
    meeting_id: int | None = None,
    recipient_emails: list[str] | None = None,
    custom_subject: str | None = None,
    custom_note: str | None = None,
) -> None:
    db = SessionLocal()
    try:
        _set_zip_email_status(
            state="sending",
            message="Building submitted Form B PDFs and sending the ZIP email.",
        )
        result = send_submitted_protocols_zip_email(
            db,
            form_b_ids=form_b_ids,
            meeting_id=meeting_id,
            recipient_emails=recipient_emails,
            custom_subject=custom_subject,
            custom_note=custom_note,
        )
        _set_zip_email_status(
            state="sent",
            message=(
                f"ZIP email sent to {', '.join(result.get('sent_to') or [])} "
                f"({result.get('email_count')} email(s), {result.get('protocol_count')} protocol(s))."
            ),
            sent_to=result.get("sent_to") or [],
            protocol_count=result.get("protocol_count") or 0,
            email_count=result.get("email_count") or 0,
        )
        logger.info(
            "Queued submitted-protocol ZIP email finished: %s protocol(s) to %s",
            result.get("protocol_count"),
            ", ".join(result.get("sent_to") or []),
        )
    except Exception as exc:
        _set_zip_email_status(
            state="failed",
            message=f"ZIP email failed: {exc}",
        )
        logger.exception("Failed to send submitted Form B protocol ZIP email")
    finally:
        db.close()


def get_submitted_zip_email_status() -> dict:
    return dict(_zip_email_status)


def _set_zip_email_status(**updates) -> None:
    _zip_email_status.update(updates)


def queue_submitted_protocols_zip_email(
    background_tasks,
    *,
    form_b_ids: list[int] | None = None,
    meeting_id: int | None = None,
    recipient_emails: list[str] | None = None,
    custom_subject: str | None = None,
    custom_note: str | None = None,
) -> None:
    _set_zip_email_status(
        state="queued",
        message="ZIP email queued. Building protocol PDFs and sending through Gmail.",
        sent_to=recipient_emails or [],
        protocol_count=0,
        email_count=0,
    )
    background_tasks.add_task(
        _send_submitted_protocols_zip_background,
        form_b_ids,
        meeting_id,
        recipient_emails,
        custom_subject,
        custom_note,
    )

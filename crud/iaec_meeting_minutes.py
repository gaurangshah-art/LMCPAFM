"""Build IAEC meeting agenda items and store discussion for each item."""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from crud.formb_internal import get_meeting_form_b_summary
from crud.iaec_meeting_documents import format_form_b_investigators
from crud.iaec_schedule_v_pdf import _default_item1_text, _proposed_animal_count
from database.lmcpafm_models import IAECMeeting

_AGENDA_PREFIX_RE = re.compile(r"^(\d+[\.\)\:]\s+|[-*•]\s+)")


def split_agenda_points(text: str | None) -> list[str]:
    points: list[str] = []
    for raw in (text or "").splitlines():
        line = _AGENDA_PREFIX_RE.sub("", raw.strip()).strip()
        if line:
            points.append(line)
    if not points and (text or "").strip():
        points.append((text or "").strip())
    return points


def normalize_agenda_discussions(raw: object) -> dict:
    data = raw if isinstance(raw, dict) else {}
    item2_raw = data.get("item2") or {}
    if isinstance(item2_raw, list):
        item2 = {str(index): str(value or "") for index, value in enumerate(item2_raw)}
    elif isinstance(item2_raw, dict):
        item2 = {str(key): str(value or "") for key, value in item2_raw.items()}
    else:
        item2 = {}
    protocols_raw = data.get("protocols") or {}
    protocols = (
        {str(key): str(value or "") for key, value in protocols_raw.items()}
        if isinstance(protocols_raw, dict)
        else {}
    )
    return {
        "item1": str(data.get("item1") or ""),
        "item2": item2,
        "protocols": protocols,
    }


def _item2_discussion(discussions: dict, point: str, index: int) -> str:
    item2 = discussions.get("item2") or {}
    if point in item2:
        return str(item2.get(point) or "")
    return str(item2.get(str(index)) or "")


def build_meeting_agenda_minutes(db: Session, meeting: IAECMeeting) -> list[dict]:
    discussions = normalize_agenda_discussions(getattr(meeting, "agenda_discussions", None))
    item1_agenda = (meeting.minutes_item1 or "").strip() or _default_item1_text(db, meeting)
    item2_text = (meeting.minutes_item2 or meeting.minutes or "").strip() or "Other agenda items, if any."
    items: list[dict] = [
        {
            "key": "item1",
            "section": "item1",
            "number": "1",
            "title": "Confirmation of previous minutes",
            "agenda": item1_agenda,
            "discussion": discussions["item1"],
        }
    ]
    for index, point in enumerate(split_agenda_points(item2_text)):
        items.append(
            {
                "key": f"item2:{point}",
                "section": "item2",
                "number": f"2.{index + 1}",
                "title": point,
                "agenda": point,
                "discussion": _item2_discussion(discussions, point, index),
            }
        )
    for index, row in enumerate(get_meeting_form_b_summary(db, meeting.id), start=1):
        protocol = row.get("protocol_number") or "Pending"
        title = row.get("project_title") or ""
        form_b_id = str(row["form_b_id"])
        items.append(
            {
                "key": f"protocol:{form_b_id}",
                "section": "item3",
                "number": f"3.{index}",
                "title": f"{protocol} — {title}".strip(" —"),
                "agenda": title,
                "discussion": discussions["protocols"].get(form_b_id, ""),
                "form_b_id": row["form_b_id"],
                "protocol_number": protocol,
                "decision": row.get("decision"),
                "decision_remarks": row.get("decision_remarks"),
            }
        )
    return items


def _approved_animal_count(row: dict, requested: int | None) -> int | None:
    if row.get("approved_animal_count") is not None:
        return int(row["approved_animal_count"])
    decision = (row.get("decision") or "").strip().lower()
    if decision in {"approved", "approved_with_revisions"}:
        return requested
    if decision == "rejected":
        return 0
    return None


def build_meeting_approval_table(db: Session, meeting_id: int) -> list[dict]:
    rows: list[dict] = []
    for row in get_meeting_form_b_summary(db, meeting_id):
        requested = _proposed_animal_count(
            db, row["form_b_id"], row.get("animal_requirements") or []
        )
        approved = _approved_animal_count(row, requested)
        rows.append(
            {
                "project_id": row.get("protocol_number") or "Pending",
                "project_title": row.get("project_title") or "",
                "investigators": format_form_b_investigators(
                    db, row["form_b_id"], row.get("investigator_name")
                ),
                "animals_requested": requested,
                "animals_approved": approved,
                "remarks": (row.get("decision_remarks") or "").strip(),
                "decision": row.get("decision"),
                "form_b_id": row["form_b_id"],
            }
        )
    return rows


def discussions_from_agenda_items(items: list[dict]) -> dict:
    payload = {"item1": "", "item2": {}, "protocols": {}}
    for item in items:
        discussion = str(item.get("discussion") or "")
        section = item.get("section")
        if section == "item1":
            payload["item1"] = discussion
        elif section == "item2":
            payload["item2"][str(item.get("agenda") or item.get("title") or "")] = discussion
        elif section == "item3" and item.get("form_b_id") is not None:
            payload["protocols"][str(item["form_b_id"])] = discussion
    return payload

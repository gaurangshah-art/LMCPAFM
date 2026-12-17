"""Pre-submit checklist for investigators (plain-language, no side effects)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from crud.exceptions import CRUDValidationError
from crud.formb_attachments import has_form_b_attachment
from crud.formb_membership import (
    form_b_has_admin_provisioned_investigator,
    form_b_has_certified_animal_handler,
    form_b_has_lmcp_faculty,
    get_member_form_b,
)
from crud.formb_study_plan import validate_study_plan_exists
from crud.formb_wizard import STEP_KEYS
from models.user import User


def _item(
    item_id: str,
    label: str,
    ok: bool,
    *,
    detail: str = "",
    fix_route: str,
) -> dict:
    return {
        "id": item_id,
        "label": label,
        "ok": ok,
        "detail": detail,
        "fix_route": fix_route,
    }


def build_form_b_submit_checklist(db: Session, user: User, form_b_id: int) -> dict:
    form_b = get_member_form_b(db, user, form_b_id)
    application_data = form_b.application_data or {}
    items: list[dict] = []

    step1 = application_data.get("step1") or {}
    email = (step1.get("contact_email") or "").strip()
    pi_name = (step1.get("principal_investigator") or "").strip()
    items.append(
        _item(
            "step1",
            "Step 1 — principal investigator and contact email",
            bool(email and pi_name),
            detail="Open Step 1 and save contact details." if not (email and pi_name) else "",
            fix_route="/form-b/step-1",
        )
    )

    step2 = application_data.get("step2") or {}
    title = (step2.get("title") or "").strip()
    items.append(
        _item(
            "step2",
            "Step 2 — project title and details saved",
            bool(title),
            detail="Enter the project title and save Step 2." if not title else "",
            fix_route="/form-b/step-2",
        )
    )

    funding_ok = has_form_b_attachment(db, form_b.id, "funding_proof")
    items.append(
        _item(
            "funding_proof",
            "Step 2 — funding proof PDF uploaded",
            funding_ok,
            detail="Upload your undertaking / funding proof on Step 2.",
            fix_route="/form-b/step-2",
        )
    )

    faculty_row = form_b_has_lmcp_faculty(db, form_b)
    items.append(
        _item(
            "lmcp_faculty",
            "Step 2 — LMCP faculty listed on the team",
            faculty_row,
            detail="Add your guide as faculty on Step 2 (investigator type: faculty).",
            fix_route="/form-b/step-2",
        )
    )

    admin_linked = form_b_has_admin_provisioned_investigator(db, form_b)
    items.append(
        _item(
            "admin_faculty_link",
            "Step 2 — guide's LMCP login linked (search email)",
            admin_linked,
            detail="On Step 2, search your guide's @lmcp.ac.in email and click Link — typed names alone are not enough.",
            fix_route="/form-b/step-2",
        )
    )

    certified = form_b_has_certified_animal_handler(db, form_b)
    items.append(
        _item(
            "certified_faculty",
            "Step 2 — certified animal-handling faculty linked",
            certified,
            detail="Link a certified faculty member (administrator-created account) using email search on Step 2.",
            fix_route="/form-b/step-2",
        )
    )

    step2b = application_data.get("step2b") or {}
    study_saved = step2b.get("completed") is True
    study_detail = ""
    study_ok = study_saved
    if not study_saved:
        study_detail = (
            "Complete Step 2b: fill study objective and groups, finish animal rationale, "
            "and use Continue on each page so the plan is saved."
        )
    else:
        try:
            validate_study_plan_exists(db, form_b.id)
        except CRUDValidationError as exc:
            study_ok = False
            study_detail = str(exc)

    items.append(
        _item(
            "study_plan",
            "Step 2b — study plan (Annexure I) complete",
            study_ok,
            detail=study_detail,
            fix_route="/form-b/step-2b/groups",
        )
    )

    step_labels = {
        "step3": ("Step 3 — animal justification", "/form-b/step-2b/rationale"),
        "step4": ("Step 4 — procedures", "/form-b/step-4"),
        "step5": ("Step 5 — housing and care", "/form-b/step-5"),
        "step6": ("Step 6 — personnel and training", "/form-b/step-6"),
        "step7": ("Step 7 — hazards and declarations", "/form-b/step-7"),
    }
    for key in STEP_KEYS:
        if key == "step1" or key == "step2":
            continue
        label, route = step_labels.get(key, (key, "/form-b/review"))
        present = key in application_data and application_data.get(key) is not None
        items.append(
            _item(
                key,
                f"{label} saved",
                present,
                detail=f"Open {label.split('—')[0].strip()} and save before submit." if not present else "",
                fix_route=route,
            )
        )

    ready = all(row["ok"] for row in items)
    pending = [row["label"] for row in items if not row["ok"]]
    return {
        "form_b_id": form_b.id,
        "ready": ready,
        "pending_count": len(pending),
        "items": items,
    }
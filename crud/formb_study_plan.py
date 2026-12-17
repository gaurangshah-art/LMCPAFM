from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session, joinedload

from crud.exceptions import CRUDValidationError
from crud.formb_membership import get_editable_form_b, get_member_form_b
from database.lmcpafm_models import (
    ExperimentGroup,
    FormB,
    FormBGroupDosing,
    FormBGroupEndpoint,
    FormBGroupFate,
    FormBStudyGroup,
    FormBStudyPhase,
    IAECProject,
    Species,
    Strain,
)
from models.user import User
from pydantic import ValidationError
from schemas.schemas_formb_study_plan import (
    FATE_TYPES,
    GROUP_ROLES,
    SCHEDULE_TYPES,
    STUDY_PHASE_CODES,
    FormBStudyPlanAnimalRationale,
    FormBStudyPlanDraftSave,
    FormBStudyPlanSave,
)
from utils.institution import (
    get_animal_housing_location,
    get_cpcsea_registration_number,
    get_establishment_address,
    get_establishment_name,
)

STEP2B_KEY = "step2b"


def _parse_duration_from_notes(notes: str | None) -> str:
    if not notes:
        return ""
    for part in notes.split(";"):
        cleaned = part.strip()
        if cleaned.lower().startswith("duration:"):
            return cleaned.split(":", 1)[1].strip()
    return ""


def get_study_plan_total_animals(db: Session, form_b_id: int) -> int | None:
    phases = (
        db.query(FormBStudyPhase)
        .filter(FormBStudyPhase.form_b_id == form_b_id)
        .all()
    )
    if not phases:
        return None
    total = sum(phase.animal_cap for phase in phases)
    return total if total > 0 else None


def _sync_step3_from_study_plan(db: Session, form_b: FormB, payload) -> None:
    from crud.formb_wizard import _sync_animal_requirements

    rationale = payload.animal_rationale
    total_animals = sum(phase.animal_cap for phase in payload.phases)
    breakup_total = sum(int(entry.get("count", 0)) for entry in rationale.year_wise_breakup)
    if breakup_total != total_animals:
        raise CRUDValidationError(
            f"Year-wise animal counts ({breakup_total}) must equal the study plan total "
            f"({total_animals})."
        )

    from utils.species_strain_names import resolve_species_strain_labels

    aggregates: dict[tuple[str, str], dict] = {}
    for phase in payload.phases:
        for group in phase.groups:
            species_name, strain_name = resolve_species_strain_labels(
                species_id=group.species_id,
                strain_id=group.strain_id,
                species_other=group.species_other,
                strain_other=group.strain_other,
                db=db,
            )
            key = (species_name.casefold(), strain_name.casefold())
            if key not in aggregates:
                aggregates[key] = {
                    "species": species_name,
                    "strain": strain_name,
                    "sex": group.sex,
                    "age": group.age,
                    "weight": group.weight_range,
                    "number_required": 0,
                }
            aggregates[key]["number_required"] += group.animal_count

    requirements: list[dict] = []
    for aggregate in aggregates.values():
        row_total = aggregate["number_required"]
        if len(rationale.year_wise_breakup) == 1:
            year_rows = [
                {
                    "year": str(rationale.year_wise_breakup[0]["year"]),
                    "count": row_total,
                }
            ]
        else:
            remaining = row_total
            year_rows = []
            for index, entry in enumerate(rationale.year_wise_breakup):
                if index == len(rationale.year_wise_breakup) - 1:
                    count = remaining
                else:
                    share = int(round(row_total * (int(entry["count"]) / total_animals)))
                    count = min(share, remaining)
                remaining -= count
                year_rows.append({"year": str(entry["year"]), "count": count})

        requirements.append(
            {
                **aggregate,
                "source": rationale.animal_source,
                "justification": rationale.number_justification,
                "days_housed": rationale.days_housed,
                "breeder_name": rationale.breeder_name,
                "breeder_address": rationale.breeder_address,
                "breeder_registration_number": rationale.breeder_registration_number,
                "year_wise_breakup": year_rows,
            }
        )

    step3_data = {
        "why_animal_necessary": rationale.why_animal_necessary.strip(),
        "in_vitro_study_details": rationale.in_vitro_study_details.strip(),
        "why_species_selected": rationale.why_species_selected.strip(),
        "why_number_essential": rationale.why_number_essential.strip(),
        "similar_experiments_in_establishment": rationale.similar_experiments_in_establishment.strip(),
        "justify_new_experiment": rationale.justify_new_experiment.strip(),
        "similar_experiments_elsewhere": rationale.similar_experiments_elsewhere.strip(),
        "requirements": requirements,
    }

    application_data = dict(form_b.application_data or {})
    application_data["step3"] = step3_data
    form_b.application_data = application_data
    _sync_animal_requirements(db, form_b, step3_data)


def _endpoint_rows_to_dicts(rows) -> list[dict]:
    return [
        {
            "parameter_code": row.parameter_code,
            "parameter_name": row.parameter_name,
            "schedule_type": row.schedule_type,
            "schedule_detail": row.schedule_detail,
            "method": row.method,
            "notes": row.notes,
        }
        for row in rows
    ]


def _phase_endpoints_from_groups(phase: FormBStudyPhase) -> list[dict]:
    for group in phase.groups:
        if group.endpoints:
            return _endpoint_rows_to_dicts(group.endpoints)
    return []


def _step4_procedure_fallback(application_data: dict) -> dict[str, str]:
    step4 = application_data.get("step4") or {}
    if not isinstance(step4, dict):
        return {}
    return {
        "blood_withdrawal_volume": (step4.get("blood_withdrawal_volumes") or "").strip(),
        "blood_withdrawal_site": (step4.get("blood_withdrawal_sites") or "").strip(),
        "surgical_procedure": (step4.get("surgical_procedures") or "").strip(),
    }


def _extract_phase_procedures(phases) -> dict[str, dict[str, str]]:
    return {
        str(phase.sequence_order): {
            "blood_withdrawal_volume": (phase.blood_withdrawal_volume or "").strip(),
            "blood_withdrawal_site": (phase.blood_withdrawal_site or "").strip(),
            "surgical_procedure": (phase.surgical_procedure or "").strip(),
        }
        for phase in phases
    }


def _apply_phase_procedures(
    phase_dicts: list[dict],
    step2b: dict,
    application_data: dict | None = None,
) -> None:
    procedures = step2b.get("phase_procedures") or {}
    fallback = _step4_procedure_fallback(application_data or {}) if application_data else {}
    for phase in phase_dicts:
        proc = procedures.get(str(phase["sequence_order"]), {})
        volume = (proc.get("blood_withdrawal_volume") or "").strip()
        site = (proc.get("blood_withdrawal_site") or "").strip()
        surgery = (proc.get("surgical_procedure") or "").strip()
        if not volume and fallback.get("blood_withdrawal_volume"):
            volume = fallback["blood_withdrawal_volume"]
        if not site and fallback.get("blood_withdrawal_site"):
            site = fallback["blood_withdrawal_site"]
        if not surgery and fallback.get("surgical_procedure"):
            surgery = fallback["surgical_procedure"]
        phase["blood_withdrawal_volume"] = volume
        phase["blood_withdrawal_site"] = site
        phase["surgical_procedure"] = surgery


def _phase_to_dict(phase: FormBStudyPhase) -> dict:
    return {
        "id": phase.id,
        "phase_code": phase.phase_code,
        "phase_name": phase.phase_name,
        "sequence_order": phase.sequence_order,
        "objective": phase.objective,
        "planned_start_date": phase.planned_start_date.isoformat() if phase.planned_start_date else None,
        "planned_duration_weeks": phase.planned_duration_weeks,
        "animal_cap": phase.animal_cap,
        "contingency_note": phase.contingency_note,
        "depends_on_phase_id": phase.depends_on_phase_id,
        "reuse_animals_allowed": phase.reuse_animals_allowed,
        "endpoints": _phase_endpoints_from_groups(phase),
        "groups": [_group_to_dict(group) for group in phase.groups],
    }


def _group_to_dict(group: FormBStudyGroup) -> dict:
    return {
        "id": group.id,
        "group_code": group.group_code,
        "group_name": group.group_name,
        "role": group.role,
        "animal_count": group.animal_count,
        "species_id": group.species_id,
        "species_name": group.species.name if group.species else group.species_other,
        "species_other": group.species_other,
        "strain_id": group.strain_id,
        "strain_name": group.strain.name if group.strain else group.strain_other,
        "strain_other": group.strain_other,
        "sex": group.sex,
        "age": group.age,
        "weight_range": group.weight_range,
        "feeding_diet": group.feeding_diet,
        "housing_notes": group.housing_notes,
        "treatment_summary": group.treatment_summary,
        "dosing": [
            {
                "agent_name": row.agent_name,
                "dose": row.dose,
                "route": row.route,
                "frequency": row.frequency,
                "duration": _parse_duration_from_notes(row.notes),
                "start_day": row.start_day,
                "end_day": row.end_day,
                "volume": row.volume,
                "notes": row.notes,
            }
            for row in group.dosing_entries
        ],
        "fates": [
            {
                "fate_type": row.fate_type,
                "count": row.count,
                "method_or_destination": row.method_or_destination,
                "timing": row.timing,
            }
            for row in group.fates
        ],
    }


def get_study_plan(db: Session, user: User, form_b_id: int) -> dict:
    form_b = get_member_form_b(db, user, form_b_id)
    phases = (
        db.query(FormBStudyPhase)
        .options(
            joinedload(FormBStudyPhase.groups).joinedload(FormBStudyGroup.species),
            joinedload(FormBStudyPhase.groups).joinedload(FormBStudyGroup.strain),
            joinedload(FormBStudyPhase.groups).joinedload(FormBStudyGroup.dosing_entries),
            joinedload(FormBStudyPhase.groups).joinedload(FormBStudyGroup.endpoints),
            joinedload(FormBStudyPhase.groups).joinedload(FormBStudyGroup.fates),
        )
        .filter(FormBStudyPhase.form_b_id == form_b.id)
        .order_by(FormBStudyPhase.sequence_order.asc(), FormBStudyPhase.id.asc())
        .all()
    )
    application_data = form_b.application_data or {}
    step2b = application_data.get(STEP2B_KEY) or {}
    phase_dicts = [_phase_to_dict(phase) for phase in phases]
    _apply_phase_procedures(phase_dicts, step2b, application_data)
    group_count = sum(len(phase.groups) for phase in phases)
    total_animals = sum(phase.animal_cap for phase in phases)
    return {
        "form_b_id": form_b.id,
        "design_rationale": step2b.get("design_rationale") or "",
        "phases": phase_dicts,
        "total_animals": total_animals,
        "phase_count": len(phases),
        "group_count": group_count,
        "animal_rationale": step2b.get("animal_rationale")
        or _animal_rationale_from_step3(application_data.get("step3")),
        "project_species_strain": step2b.get("project_species_strain"),
        "hazard_profile": step2b.get("hazard_profile"),
    }


def _animal_rationale_from_step3(step3: dict | None) -> dict | None:
    if not isinstance(step3, dict):
        return None
    requirements = step3.get("requirements") or []
    first = requirements[0] if requirements else {}
    year_rows = first.get("year_wise_breakup") or [{"year": "", "count": 0}]
    return {
        "why_animal_necessary": step3.get("why_animal_necessary") or "",
        "in_vitro_study_details": step3.get("in_vitro_study_details") or "",
        "why_species_selected": step3.get("why_species_selected") or "",
        "why_number_essential": step3.get("why_number_essential") or "",
        "similar_experiments_in_establishment": step3.get("similar_experiments_in_establishment") or "",
        "justify_new_experiment": step3.get("justify_new_experiment") or "",
        "similar_experiments_elsewhere": step3.get("similar_experiments_elsewhere") or "",
        "animal_source": first.get("source") or "",
        "days_housed": first.get("days_housed") or 0,
        "number_justification": first.get("justification") or "",
        "year_wise_breakup": year_rows,
        "breeder_name": first.get("breeder_name") or "",
        "breeder_address": first.get("breeder_address") or "",
        "breeder_registration_number": first.get("breeder_registration_number") or "",
    }


def _validate_species_strain_group(db: Session, group) -> None:
    from utils.species_strain_names import resolve_species_strain_labels

    try:
        resolve_species_strain_labels(
            species_id=group.species_id,
            strain_id=group.strain_id,
            species_other=getattr(group, "species_other", None),
            strain_other=getattr(group, "strain_other", None),
            db=db,
        )
    except ValueError as exc:
        raise CRUDValidationError(str(exc)) from exc


def validate_study_plan_draft_payload(db: Session, form_b_id: int, payload: FormBStudyPlanSave) -> None:
    """Save progress while the investigator is still on Step 2b (relaxed group rules)."""
    if not payload.phases:
        raise CRUDValidationError("Add at least one study phase.")

    for phase in payload.phases:
        name = phase.phase_name.strip() or f"Phase {phase.sequence_order}"
        if not (phase.objective or "").strip():
            raise CRUDValidationError(
                f"Phase '{name}' needs an objective in Step 2b "
                "(Study objective — not the Step 2 project objectives field)."
            )
        if not phase.planned_start_date:
            raise CRUDValidationError(f"Phase '{name}' needs a planned start date.")
        if not phase.planned_duration_weeks or phase.planned_duration_weeks <= 0:
            raise CRUDValidationError(f"Phase '{name}' needs a planned duration in weeks.")
        if not phase.groups:
            raise CRUDValidationError(f"Phase '{name}' needs at least one group.")
        if not phase.endpoints:
            raise CRUDValidationError(f"Phase '{name}': add at least one study evaluation parameter.")
        for endpoint in phase.endpoints:
            if not endpoint.parameter_name.strip():
                raise CRUDValidationError(
                    f"Phase '{name}': every evaluation parameter needs a name."
                )
            if not endpoint.schedule_detail.strip():
                raise CRUDValidationError(
                    f"Phase '{name}': enter frequency/timing for '{endpoint.parameter_name}'."
                )
        if not (phase.blood_withdrawal_volume or "").strip():
            raise CRUDValidationError(
                f"Phase '{name}': enter amount of blood to be withdrawn (or 'Not applicable')."
            )
        if not (phase.blood_withdrawal_site or "").strip():
            raise CRUDValidationError(
                f"Phase '{name}': enter site of blood withdrawal (or 'Not applicable')."
            )
        if not (phase.surgical_procedure or "").strip():
            raise CRUDValidationError(
                f"Phase '{name}': describe any surgical procedure (or 'None')."
            )


def validate_study_plan_payload(db: Session, form_b_id: int, payload: FormBStudyPlanSave) -> None:
    if not payload.phases:
        raise CRUDValidationError("Add at least one study phase.")

    phase_total = 0
    for phase in payload.phases:
        if not (phase.objective or "").strip():
            raise CRUDValidationError(
                f"Phase '{phase.phase_name}' needs an objective in Step 2b "
                "(Study objective — not Step 2 project objectives)."
            )
        if phase.phase_code not in STUDY_PHASE_CODES:
            raise CRUDValidationError(f"Invalid phase code: {phase.phase_code}")
        if phase.animal_cap <= 0:
            raise CRUDValidationError(f"Phase '{phase.phase_name}' must have animal cap greater than zero.")
        if not phase.groups:
            raise CRUDValidationError(f"Phase '{phase.phase_name}' must include at least one experimental group.")

        group_total = sum(group.animal_count for group in phase.groups)
        if group_total != phase.animal_cap:
            raise CRUDValidationError(
                f"Phase '{phase.phase_name}': group animal counts ({group_total}) "
                f"must equal phase animal cap ({phase.animal_cap})."
            )

        for group in phase.groups:
            if group.role not in GROUP_ROLES:
                raise CRUDValidationError(f"Invalid group role '{group.role}' in phase '{phase.phase_name}'.")
            _validate_species_strain_group(db, group)

            fate_total = sum(fate.count for fate in group.fates)
            if fate_total != group.animal_count:
                raise CRUDValidationError(
                    f"Group '{group.group_name}': fate counts ({fate_total}) "
                    f"must equal group animal count ({group.animal_count})."
                )
            for fate in group.fates:
                if fate.fate_type not in FATE_TYPES:
                    raise CRUDValidationError(
                        f"Invalid fate type '{fate.fate_type}' in group '{group.group_name}'."
                    )

        if not phase.endpoints:
            raise CRUDValidationError(
                f"Phase '{phase.phase_name}': add at least one study evaluation parameter."
            )

        for endpoint in phase.endpoints:
            if not endpoint.parameter_name.strip():
                raise CRUDValidationError(
                    f"Phase '{phase.phase_name}': every study evaluation parameter needs a name."
                )
            if not endpoint.schedule_detail.strip():
                raise CRUDValidationError(
                    f"Phase '{phase.phase_name}': enter frequency/schedule for "
                    f"'{endpoint.parameter_name}'."
                )
            if endpoint.schedule_type not in SCHEDULE_TYPES:
                raise CRUDValidationError(
                    f"Invalid schedule type '{endpoint.schedule_type}' in phase '{phase.phase_name}'."
                )

        if not phase.blood_withdrawal_volume.strip():
            raise CRUDValidationError(
                f"Phase '{phase.phase_name}': enter amount of blood to be withdrawn "
                "(or 'Not applicable')."
            )
        if not phase.blood_withdrawal_site.strip():
            raise CRUDValidationError(
                f"Phase '{phase.phase_name}': enter site of blood withdrawal "
                "(or 'Not applicable')."
            )
        if not phase.surgical_procedure.strip():
            raise CRUDValidationError(
                f"Phase '{phase.phase_name}': describe any surgical procedure "
                "(or 'None' / 'Not applicable')."
            )

        phase_total += phase.animal_cap

    sequence_orders = {phase.sequence_order for phase in payload.phases}
    order_to_depends = {
        phase.sequence_order: phase.depends_on_sequence_order for phase in payload.phases
    }
    for sequence_order, depends_on in order_to_depends.items():
        if depends_on is None:
            continue
        if depends_on >= sequence_order:
            raise CRUDValidationError(
                "A phase can only depend on an earlier phase (lower sequence order)."
            )
        if depends_on not in sequence_orders:
            raise CRUDValidationError(
                f"Phase order {sequence_order} depends on missing phase order {depends_on}."
            )


def _placeholder_animal_rationale_for_draft(total_animals: int) -> FormBStudyPlanAnimalRationale:
    pending = "Complete on Step 2b — Animal justification (next page after Study groups)."
    count = max(total_animals, 1)
    return FormBStudyPlanAnimalRationale(
        why_animal_necessary=pending,
        in_vitro_study_details=pending,
        why_species_selected=pending,
        why_number_essential=pending,
        similar_experiments_in_establishment="No",
        justify_new_experiment="",
        similar_experiments_elsewhere="No",
        animal_source=get_animal_housing_location(),
        days_housed=1,
        number_justification=pending,
        year_wise_breakup=[{"year": "Year 1", "count": count}],
        breeder_name=get_establishment_name(),
        breeder_address=get_establishment_address(),
        breeder_registration_number=get_cpcsea_registration_number(),
    )


def _is_placeholder_animal_rationale(rationale: FormBStudyPlanAnimalRationale) -> bool:
    return rationale.why_animal_necessary.strip().startswith("Complete on Step 2b")


def _coerce_saved_animal_rationale(raw: object) -> FormBStudyPlanAnimalRationale | None:
    if not raw or not isinstance(raw, dict):
        return None
    try:
        return FormBStudyPlanAnimalRationale.model_validate(raw)
    except ValidationError:
        return None


def build_study_plan_save_for_draft(db: Session, draft: FormBStudyPlanDraftSave) -> FormBStudyPlanSave:
    total_animals = sum(phase.animal_cap for phase in draft.phases)
    rationale = draft.animal_rationale
    if rationale is None:
        form_b = db.query(FormB).filter(FormB.id == draft.form_b_id).first()
        step2b = (form_b.application_data or {}).get(STEP2B_KEY) if form_b else {}
        rationale = _coerce_saved_animal_rationale(
            step2b.get("animal_rationale") if isinstance(step2b, dict) else None,
        )
    if rationale is None:
        rationale = _placeholder_animal_rationale_for_draft(total_animals)

    return FormBStudyPlanSave(
        form_b_id=draft.form_b_id,
        design_rationale=(draft.design_rationale or "").strip() or "Preclinical study plan",
        phases=draft.phases,
        animal_rationale=rationale,
        project_species_strain=draft.project_species_strain,
        hazard_profile=draft.hazard_profile,
    )


def _delete_existing_phases(db: Session, form_b_id: int) -> None:
    existing = (
        db.query(FormBStudyPhase)
        .filter(FormBStudyPhase.form_b_id == form_b_id)
        .all()
    )
    for phase in existing:
        db.delete(phase)
    db.flush()


def save_study_plan(db: Session, user: User, payload: FormBStudyPlanSave, *, draft: bool = False) -> dict:
    form_b = get_editable_form_b(db, user, payload.form_b_id)
    if draft:
        validate_study_plan_draft_payload(db, form_b.id, payload)
    else:
        validate_study_plan_payload(db, form_b.id, payload)
    _delete_existing_phases(db, form_b.id)

    phase_by_sequence: dict[int, FormBStudyPhase] = {}
    for phase_entry in sorted(payload.phases, key=lambda item: item.sequence_order):
        phase = FormBStudyPhase(
            form_b_id=form_b.id,
            phase_code=phase_entry.phase_code,
            phase_name=phase_entry.phase_name.strip(),
            sequence_order=phase_entry.sequence_order,
            objective=(phase_entry.objective or "").strip() or None,
            planned_start_date=phase_entry.planned_start_date,
            planned_duration_weeks=phase_entry.planned_duration_weeks,
            animal_cap=phase_entry.animal_cap,
            contingency_note=(phase_entry.contingency_note or "").strip() or None,
            reuse_animals_allowed=phase_entry.reuse_animals_allowed,
        )
        db.add(phase)
        db.flush()
        phase_by_sequence[phase_entry.sequence_order] = phase

        for group_entry in phase_entry.groups:
            group = FormBStudyGroup(
                phase_id=phase.id,
                group_code=group_entry.group_code.strip(),
                group_name=group_entry.group_name.strip(),
                role=group_entry.role,
                animal_count=group_entry.animal_count,
                species_id=group_entry.species_id,
                strain_id=group_entry.strain_id,
                species_other=(group_entry.species_other or "").strip() or None,
                strain_other=(group_entry.strain_other or "").strip() or None,
                sex=(group_entry.sex or "").strip() or None,
                age=(group_entry.age or "").strip() or None,
                weight_range=(group_entry.weight_range or "").strip() or None,
                feeding_diet=(group_entry.feeding_diet or "").strip() or None,
                housing_notes=(group_entry.housing_notes or "").strip() or None,
                treatment_summary=(group_entry.treatment_summary or "").strip() or None,
            )
            db.add(group)
            db.flush()

            for dosing_entry in group_entry.dosing:
                duration = dosing_entry.duration.strip()
                notes = (dosing_entry.notes or "").strip() or None
                if duration and (not notes or "Duration:" not in notes):
                    notes = f"Duration: {duration}" + (f"; {notes}" if notes else "")
                db.add(
                    FormBGroupDosing(
                        study_group_id=group.id,
                        agent_name=dosing_entry.agent_name.strip(),
                        dose=dosing_entry.dose.strip(),
                        route=(dosing_entry.route or "").strip(),
                        frequency=(dosing_entry.frequency or "").strip(),
                        start_day=dosing_entry.start_day,
                        end_day=dosing_entry.end_day,
                        volume=(dosing_entry.volume or "").strip() or None,
                        notes=notes,
                    )
                )

            for endpoint_entry in phase_entry.endpoints:
                db.add(
                    FormBGroupEndpoint(
                        study_group_id=group.id,
                        parameter_code=endpoint_entry.parameter_code.strip(),
                        parameter_name=endpoint_entry.parameter_name.strip(),
                        schedule_type=endpoint_entry.schedule_type,
                        schedule_detail=endpoint_entry.schedule_detail.strip(),
                        method=(endpoint_entry.method or "").strip() or None,
                        notes=(endpoint_entry.notes or "").strip() or None,
                    )
                )

            for fate_entry in group_entry.fates:
                db.add(
                    FormBGroupFate(
                        study_group_id=group.id,
                        fate_type=fate_entry.fate_type,
                        count=fate_entry.count,
                        method_or_destination=(fate_entry.method_or_destination or "").strip() or None,
                        timing=(fate_entry.timing or "").strip() or None,
                    )
                )

    for phase_entry in payload.phases:
        if phase_entry.depends_on_sequence_order is None:
            continue
        phase = phase_by_sequence[phase_entry.sequence_order]
        depends_on = phase_by_sequence.get(phase_entry.depends_on_sequence_order)
        if depends_on is not None:
            phase.depends_on_phase_id = depends_on.id

    application_data = dict(form_b.application_data or {})
    animal_rationale_data = payload.animal_rationale.model_dump()
    if draft and _is_placeholder_animal_rationale(payload.animal_rationale):
        prior = ((form_b.application_data or {}).get(STEP2B_KEY) or {}).get("animal_rationale")
        if prior:
            animal_rationale_data = prior

    step2b_payload = {
        "completed": not draft,
        "design_rationale": (payload.design_rationale or "").strip(),
        "phase_count": len(payload.phases),
        "total_animals": sum(phase.animal_cap for phase in payload.phases),
        "animal_rationale": animal_rationale_data,
        "phase_procedures": _extract_phase_procedures(payload.phases),
    }
    if payload.project_species_strain is not None:
        step2b_payload["project_species_strain"] = payload.project_species_strain.model_dump()
    if payload.hazard_profile is not None:
        step2b_payload["hazard_profile"] = payload.hazard_profile.model_dump()
    application_data[STEP2B_KEY] = step2b_payload
    form_b.application_data = application_data
    if not draft:
        _sync_step3_from_study_plan(db, form_b, payload)

    db.commit()
    db.refresh(form_b)
    return get_study_plan(db, user, form_b.id)


def has_complete_study_plan(db: Session, form_b_id: int) -> bool:
    try:
        validate_study_plan_exists(db, form_b_id)
        return True
    except CRUDValidationError:
        return False


def build_study_plan_save_payload(db: Session, form_b_id: int) -> "FormBStudyPlanSave | None":
    from schemas.schemas_formb_study_plan import FormBStudyPlanSave

    form_b = db.query(FormB).filter(FormB.id == form_b_id).first()
    if form_b is None:
        return None

    phases = (
        db.query(FormBStudyPhase)
        .options(
            joinedload(FormBStudyPhase.groups).joinedload(FormBStudyGroup.fates),
            joinedload(FormBStudyPhase.groups).joinedload(FormBStudyGroup.dosing_entries),
            joinedload(FormBStudyPhase.groups).joinedload(FormBStudyGroup.endpoints),
        )
        .filter(FormBStudyPhase.form_b_id == form_b_id)
        .order_by(FormBStudyPhase.sequence_order.asc())
        .all()
    )
    if not phases:
        return None

    application_data = form_b.application_data or {}
    step2b = application_data.get(STEP2B_KEY) or {}
    design_rationale = (step2b.get("design_rationale") or "").strip()
    if not design_rationale:
        return None

    try:
        payload = _study_plan_save_from_phases(
            db,
            form_b_id=form_b_id,
            phases=phases,
            application_data=application_data,
            design_rationale=design_rationale,
        )
    except CRUDValidationError:
        return None
    return payload


def _study_plan_save_from_phases(
    db: Session,
    *,
    form_b_id: int,
    phases: list[FormBStudyPhase],
    application_data: dict,
    design_rationale: str,
) -> "FormBStudyPlanSave":
    from schemas.schemas_formb_study_plan import (
        FormBGroupDosingEntry,
        FormBGroupEndpointEntry,
        FormBGroupFateEntry,
        FormBStudyGroupEntry,
        FormBStudyPhaseEntry,
        FormBStudyPlanAnimalRationale,
        FormBStudyPlanSave,
    )

    step2b = application_data.get(STEP2B_KEY) or {}
    payload_phases = []

    animal_rationale_data = step2b.get("animal_rationale") or _animal_rationale_from_step3(
        application_data.get("step3")
    )
    if not animal_rationale_data:
        raise CRUDValidationError(
            "Complete the animal use rationale in Step 2b before continuing."
        )
    animal_rationale = FormBStudyPlanAnimalRationale.model_validate(animal_rationale_data)

    for phase in phases:
        depends_on_sequence = None
        if phase.depends_on_phase_id is not None:
            parent = next((p for p in phases if p.id == phase.depends_on_phase_id), None)
            if parent is not None:
                depends_on_sequence = parent.sequence_order

        endpoint_source = next((group for group in phase.groups if group.endpoints), None)
        phase_proc = (step2b.get("phase_procedures") or {}).get(str(phase.sequence_order), {})
        payload_phases.append(
            FormBStudyPhaseEntry(
                phase_code=phase.phase_code,
                phase_name=phase.phase_name,
                sequence_order=phase.sequence_order,
                objective=phase.objective,
                planned_start_date=phase.planned_start_date,
                planned_duration_weeks=phase.planned_duration_weeks,
                animal_cap=phase.animal_cap,
                contingency_note=phase.contingency_note,
                depends_on_sequence_order=depends_on_sequence,
                reuse_animals_allowed=phase.reuse_animals_allowed,
                blood_withdrawal_volume=phase_proc.get("blood_withdrawal_volume") or "",
                blood_withdrawal_site=phase_proc.get("blood_withdrawal_site") or "",
                surgical_procedure=phase_proc.get("surgical_procedure") or "",
                endpoints=[
                    FormBGroupEndpointEntry(
                        parameter_code=row.parameter_code,
                        parameter_name=row.parameter_name,
                        schedule_type=row.schedule_type,
                        schedule_detail=row.schedule_detail,
                        method=row.method,
                        notes=row.notes,
                    )
                    for row in (endpoint_source.endpoints if endpoint_source else [])
                ],
                groups=[
                    FormBStudyGroupEntry(
                        group_code=group.group_code,
                        group_name=group.group_name,
                        role=group.role,
                        animal_count=group.animal_count,
                        species_id=group.species_id,
                        strain_id=group.strain_id,
                        species_other=group.species_other,
                        strain_other=group.strain_other,
                        sex=group.sex,
                        age=group.age,
                        weight_range=group.weight_range,
                        feeding_diet=group.feeding_diet,
                        housing_notes=group.housing_notes,
                        treatment_summary=group.treatment_summary,
                        dosing=[
                            FormBGroupDosingEntry(
                                agent_name=row.agent_name,
                                dose=row.dose,
                                route=row.route,
                                frequency=row.frequency,
                                duration=_parse_duration_from_notes(row.notes) or "Not specified",
                                start_day=row.start_day,
                                end_day=row.end_day,
                                volume=row.volume,
                                notes=row.notes,
                            )
                            for row in group.dosing_entries
                        ],
                        fates=[
                            FormBGroupFateEntry(
                                fate_type=fate.fate_type,
                                count=fate.count,
                                method_or_destination=fate.method_or_destination,
                                timing=fate.timing,
                            )
                            for fate in group.fates
                        ],
                    )
                    for group in phase.groups
                ],
            )
        )

    payload = FormBStudyPlanSave(
        form_b_id=form_b_id,
        design_rationale=design_rationale,
        phases=payload_phases,
        animal_rationale=animal_rationale,
    )
    return payload


def validate_study_plan_exists(db: Session, form_b_id: int) -> None:
    form_b = db.query(FormB).filter(FormB.id == form_b_id).first()
    if form_b is None:
        raise CRUDValidationError("Form B not found.")

    phases = (
        db.query(FormBStudyPhase)
        .options(
            joinedload(FormBStudyPhase.groups).joinedload(FormBStudyGroup.fates),
            joinedload(FormBStudyPhase.groups).joinedload(FormBStudyGroup.dosing_entries),
            joinedload(FormBStudyPhase.groups).joinedload(FormBStudyGroup.endpoints),
        )
        .filter(FormBStudyPhase.form_b_id == form_b_id)
        .order_by(FormBStudyPhase.sequence_order.asc())
        .all()
    )
    if not phases:
        raise CRUDValidationError(
            "Complete the experimental study plan (Annexure I) before continuing."
        )

    application_data = form_b.application_data or {}
    step2b = application_data.get(STEP2B_KEY) or {}
    design_rationale = (step2b.get("design_rationale") or "").strip()
    if not design_rationale:
        raise CRUDValidationError(
            "Complete the experimental study plan (Annexure I) before continuing."
        )

    payload = _study_plan_save_from_phases(
        db,
        form_b_id=form_b_id,
        phases=phases,
        application_data=application_data,
        design_rationale=design_rationale,
    )
    validate_study_plan_payload(db, form_b_id, payload)


def sync_experiment_groups_from_study_plan(db: Session, project_id: int) -> int:
    form_b = db.query(FormB).filter(FormB.project_id == project_id).first()
    if form_b is None:
        return 0

    phases = (
        db.query(FormBStudyPhase)
        .options(joinedload(FormBStudyPhase.groups))
        .filter(FormBStudyPhase.form_b_id == form_b.id)
        .order_by(FormBStudyPhase.sequence_order.asc())
        .all()
    )
    if not phases:
        return 0

    created = 0
    for phase in phases:
        for group in phase.groups:
            existing = (
                db.query(ExperimentGroup)
                .filter(
                    ExperimentGroup.project_id == project_id,
                    ExperimentGroup.form_b_study_group_id == group.id,
                )
                .first()
            )
            if existing is not None:
                existing.name = f"{phase.phase_name} – {group.group_name}"
                existing.planned_animal_count = group.animal_count
                continue

            db.add(
                ExperimentGroup(
                    project_id=project_id,
                    name=f"{phase.phase_name} – {group.group_name}",
                    planned_animal_count=group.animal_count,
                    form_b_study_group_id=group.id,
                )
            )
            created += 1

    db.flush()
    return created


def resync_experiment_groups_from_study_plan(db: Session, project_id: int) -> dict:
    from crud.experiment_group_management import group_has_blocking_dependencies
    from crud.experiment_group_planning import validate_group_planned_count

    form_b = db.query(FormB).filter(FormB.project_id == project_id).first()
    if form_b is None:
        return {"created": 0, "updated": 0, "skipped": []}

    phases = (
        db.query(FormBStudyPhase)
        .options(joinedload(FormBStudyPhase.groups))
        .filter(FormBStudyPhase.form_b_id == form_b.id)
        .order_by(FormBStudyPhase.sequence_order.asc())
        .all()
    )
    if not phases:
        return {"created": 0, "updated": 0, "skipped": []}

    created = 0
    updated = 0
    skipped: list[dict] = []

    for phase in phases:
        for group in phase.groups:
            target_name = f"{phase.phase_name} – {group.group_name}"
            existing = (
                db.query(ExperimentGroup)
                .filter(
                    ExperimentGroup.project_id == project_id,
                    ExperimentGroup.form_b_study_group_id == group.id,
                )
                .first()
            )
            if existing is None:
                validate_group_planned_count(db, project_id, group.animal_count)
                db.add(
                    ExperimentGroup(
                        project_id=project_id,
                        name=target_name,
                        planned_animal_count=group.animal_count,
                        form_b_study_group_id=group.id,
                    )
                )
                created += 1
                continue

            blocked, reason = group_has_blocking_dependencies(db, existing.id)
            if blocked:
                skipped.append(
                    {
                        "group_id": existing.id,
                        "name": existing.name,
                        "reason": reason,
                    }
                )
                continue

            validate_group_planned_count(
                db,
                project_id,
                group.animal_count,
                exclude_group_id=existing.id,
            )
            existing.name = target_name
            existing.planned_animal_count = group.animal_count
            updated += 1

    db.flush()
    return {"created": created, "updated": updated, "skipped": skipped}


def compute_animal_summary(phases: list[dict]) -> dict:
    total_used = 0
    sacrificed = 0
    rehabilitated = 0
    reused = 0
    other = 0

    for phase in phases:
        for group in phase.get("groups", []):
            total_used += group.get("animal_count", 0)
            for fate in group.get("fates", []):
                count = fate.get("count", 0)
                fate_type = fate.get("fate_type", "")
                if fate_type in {"sacrifice", "euthanasia"}:
                    sacrificed += count
                elif fate_type == "rehabilitation":
                    rehabilitated += count
                elif fate_type == "reuse":
                    reused += count
                elif fate_type == "other":
                    other += count

    return {
        "total_used": total_used,
        "sacrificed": sacrificed,
        "rehabilitated": rehabilitated,
        "reused": reused,
        "other": other,
    }


def load_study_plan_for_pdf(db: Session, form_b_id: int) -> dict:
    form_b = db.query(FormB).filter(FormB.id == form_b_id).first()
    if form_b is None:
        raise CRUDValidationError("Form B not found")

    project = db.query(IAECProject).filter(IAECProject.id == form_b.project_id).first()
    phases = (
        db.query(FormBStudyPhase)
        .options(
            joinedload(FormBStudyPhase.groups).joinedload(FormBStudyGroup.species),
            joinedload(FormBStudyPhase.groups).joinedload(FormBStudyGroup.strain),
            joinedload(FormBStudyPhase.groups).joinedload(FormBStudyGroup.dosing_entries),
            joinedload(FormBStudyPhase.groups).joinedload(FormBStudyGroup.endpoints),
            joinedload(FormBStudyPhase.groups).joinedload(FormBStudyGroup.fates),
        )
        .filter(FormBStudyPhase.form_b_id == form_b.id)
        .order_by(FormBStudyPhase.sequence_order.asc())
        .all()
    )
    application_data = form_b.application_data or {}
    step2 = application_data.get("step2") or {}
    step2b = application_data.get(STEP2B_KEY) or {}
    phase_dicts = [_phase_to_dict(phase) for phase in phases]
    _apply_phase_procedures(phase_dicts, step2b, application_data)
    return {
        "project_title": project.title if project else "",
        "principal_investigator": project.principal_investigator if project else "",
        "proposed_start_date": step2.get("proposed_start_date"),
        "proposed_completion_date": step2.get("proposed_completion_date"),
        "summary": (step2.get("summary") or "").strip(),
        "objectives": (step2.get("objectives") or "").strip(),
        "expected_outcomes": (step2.get("expected_outcomes") or "").strip(),
        "design_rationale": step2b.get("design_rationale") or "",
        "phases": phase_dicts,
        "total_animals": sum(phase.animal_cap for phase in phases),
        "animal_summary": compute_animal_summary(phase_dicts),
    }

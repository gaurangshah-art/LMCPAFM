from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field, model_validator


STUDY_PHASE_CODES = frozenset({"main", "pilot", "pivotal", "dose_finding", "extension", "other"})
GROUP_ROLES = frozenset({"control", "sham", "treatment", "baseline", "other"})
FATE_TYPES = frozenset({"sacrifice", "euthanasia", "rehabilitation", "reuse", "other"})
SCHEDULE_TYPES = frozenset({"single", "recurring", "window"})


TREATMENT_GROUP_ROLES = frozenset({"treatment", "sham"})


class FormBGroupDosingEntry(BaseModel):
    agent_name: str = Field(..., min_length=1, max_length=200)
    dose: str = Field(..., min_length=1, max_length=200)
    route: str = Field(..., min_length=1, max_length=100)
    frequency: str = Field(..., min_length=1, max_length=100)
    duration: str = Field(..., min_length=1, max_length=200)
    start_day: int | None = Field(None, ge=0)
    end_day: int | None = Field(None, ge=0)
    volume: str | None = Field(None, max_length=100)
    notes: str | None = Field(None, max_length=5000)


class FormBGroupEndpointEntry(BaseModel):
    parameter_code: str = Field(..., max_length=100)
    parameter_name: str = Field(..., max_length=200)
    schedule_type: str = Field("single", max_length=50)
    schedule_detail: str = Field(..., max_length=200)
    method: str | None = Field(None, max_length=200)
    notes: str | None = Field(None, max_length=5000)


class FormBGroupFateEntry(BaseModel):
    fate_type: str = Field(..., max_length=50)
    count: int = Field(..., ge=0)
    method_or_destination: str | None = Field(None, max_length=500)
    timing: str | None = Field(None, max_length=200)


class FormBStudyGroupEntry(BaseModel):
    group_code: str = Field(..., min_length=1, max_length=50)
    group_name: str = Field(..., min_length=1, max_length=200)
    role: str = Field("other", max_length=50)
    animal_count: int = Field(..., ge=1)
    species_id: int | None = Field(None, ge=1)
    strain_id: int | None = Field(None, ge=1)
    species_other: str | None = Field(None, max_length=200)
    strain_other: str | None = Field(None, max_length=200)
    sex: str = Field(..., min_length=1, max_length=50)
    age: str = Field(..., min_length=1, max_length=100)
    weight_range: str = Field(..., min_length=1, max_length=100)
    feeding_diet: str = Field(..., min_length=1, max_length=200)
    housing_notes: str | None = Field(None, max_length=5000)
    treatment_summary: str | None = Field(None, max_length=5000)
    dosing: list[FormBGroupDosingEntry] = Field(default_factory=list)
    fates: list[FormBGroupFateEntry] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_treatment_group_details(self):
        species_other = (self.species_other or "").strip()
        strain_other = (self.strain_other or "").strip()
        has_species_id = self.species_id is not None
        has_strain_id = self.strain_id is not None
        if species_other and has_species_id:
            raise ValueError("Use either a listed species or Other, not both.")
        if not species_other and not has_species_id:
            raise ValueError("Species is required (select from list or choose Other).")
        if species_other and not strain_other:
            raise ValueError("Strain is required when species is Other.")
        if has_species_id and not has_strain_id and not strain_other:
            raise ValueError("Strain is required (select from list or choose Other).")
        if has_strain_id and strain_other:
            raise ValueError("Use either a listed strain or Other, not both.")

        if self.role not in GROUP_ROLES:
            raise ValueError(f"Invalid group role '{self.role}'.")
        if self.role in TREATMENT_GROUP_ROLES or self.role == "control":
            if self.role in TREATMENT_GROUP_ROLES and not self.dosing:
                raise ValueError(
                    f"Group '{self.group_name}' requires treatment details (drug, dose, route, frequency, duration)."
                )
            for dose in self.dosing:
                if not dose.duration.strip():
                    raise ValueError(
                        f"Group '{self.group_name}': treatment duration is required."
                    )
        if not self.fates:
            self.fates = [
                FormBGroupFateEntry(
                    fate_type="sacrifice",
                    count=self.animal_count,
                    method_or_destination="As per IAEC-approved protocol",
                    timing="End of phase",
                )
            ]
        return self


class FormBStudyPhaseEntry(BaseModel):
    phase_code: str = Field("main", max_length=50)
    phase_name: str = Field(..., min_length=1, max_length=200)
    sequence_order: int = Field(..., ge=1)
    objective: str = Field(..., min_length=1, max_length=5000)
    planned_start_date: date
    planned_duration_weeks: int = Field(..., ge=1)
    animal_cap: int = Field(..., ge=1)
    contingency_note: str | None = Field(None, max_length=5000)
    depends_on_sequence_order: int | None = Field(None, ge=1)
    reuse_animals_allowed: bool = False
    endpoints: list[FormBGroupEndpointEntry] = Field(default_factory=list)
    blood_withdrawal_volume: str = Field("", max_length=5000)
    blood_withdrawal_site: str = Field("", max_length=5000)
    surgical_procedure: str = Field("", max_length=5000)
    groups: list[FormBStudyGroupEntry] = Field(..., min_length=1)


class FormBStudyPlanAnimalRationale(BaseModel):
    why_animal_necessary: str = Field(..., min_length=1, max_length=5000)
    in_vitro_study_details: str = Field(..., min_length=1, max_length=5000)
    why_species_selected: str = Field(..., min_length=1, max_length=5000)
    why_number_essential: str = Field(..., min_length=1, max_length=5000)
    similar_experiments_in_establishment: str = Field(..., min_length=1, max_length=5000)
    justify_new_experiment: str = Field("", max_length=5000)
    similar_experiments_elsewhere: str = Field(..., min_length=1, max_length=5000)
    animal_source: str = Field(..., min_length=1, max_length=200)
    days_housed: int = Field(..., ge=1)
    number_justification: str = Field(..., min_length=1, max_length=5000)
    year_wise_breakup: list[dict] = Field(..., min_length=1)
    breeder_name: str = Field(..., min_length=1, max_length=500)
    breeder_address: str = Field(..., min_length=1, max_length=1000)
    breeder_registration_number: str = Field(..., min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_conditional_justification(self):
        prior = self.similar_experiments_in_establishment.strip().lower()
        if prior.startswith("yes") and not self.justify_new_experiment.strip():
            raise ValueError(
                "Justify why a new experiment is required when similar work was done in your establishment."
            )
        return self


class FormBStudyPlanHazardProfile(BaseModel):
    """Declared on study plan; Step 7 hazardous-agent section can inherit when unset."""

    uses_special_hazards: str = Field(
        "none",
        pattern="^(none|yes)$",
        description="none = no radionuclides, infectious agents, rDNA, or other IAEC-regulated hazards",
    )


class FormBProjectSpeciesStrain(BaseModel):
    enabled: bool = True
    species_id: int | None = Field(None, ge=1)
    strain_id: int | None = Field(None, ge=1)
    species_other: str | None = Field(None, max_length=200)
    strain_other: str | None = Field(None, max_length=200)
    sex: str = Field("Both", max_length=50)
    age: str = Field("8-10 weeks", max_length=100)
    weight_range: str = Field("200-250 g", max_length=100)
    feeding_diet: str = Field("Standard pellet diet", max_length=200)


class FormBStudyPlanSave(BaseModel):
    form_b_id: int
    design_rationale: str = Field(..., min_length=1, max_length=5000)
    phases: list[FormBStudyPhaseEntry] = Field(..., min_length=1)
    animal_rationale: FormBStudyPlanAnimalRationale
    project_species_strain: FormBProjectSpeciesStrain | None = None
    hazard_profile: FormBStudyPlanHazardProfile | None = None

    @model_validator(mode="after")
    def validate_unique_phase_order(self):
        orders = [phase.sequence_order for phase in self.phases]
        if len(orders) != len(set(orders)):
            raise ValueError("Each study phase must have a unique sequence order.")
        return self


class FormBStudyPlanDraftSave(BaseModel):
    """Step 2b progress save — animal justification may be filled on a later wizard page."""

    form_b_id: int
    design_rationale: str = Field("Preclinical study plan", min_length=1, max_length=5000)
    phases: list[FormBStudyPhaseEntry] = Field(..., min_length=1)
    animal_rationale: FormBStudyPlanAnimalRationale | None = None
    project_species_strain: FormBProjectSpeciesStrain | None = None
    hazard_profile: FormBStudyPlanHazardProfile | None = None

    @model_validator(mode="before")
    @classmethod
    def ignore_incomplete_animal_rationale(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        rat = data.get("animal_rationale")
        if isinstance(rat, dict) and not str(rat.get("why_animal_necessary") or "").strip():
            data = {**data, "animal_rationale": None}
        return data

    @model_validator(mode="after")
    def validate_unique_phase_order(self):
        orders = [phase.sequence_order for phase in self.phases]
        if len(orders) != len(set(orders)):
            raise ValueError("Each study phase must have a unique sequence order.")
        return self


class FormBStudyPlanRead(BaseModel):
    form_b_id: int
    design_rationale: str = ""
    phases: list[dict] = Field(default_factory=list)
    total_animals: int = 0
    phase_count: int = 0
    group_count: int = 0
    animal_rationale: dict | None = None
    project_species_strain: FormBProjectSpeciesStrain | None = None
    hazard_profile: FormBStudyPlanHazardProfile | None = None

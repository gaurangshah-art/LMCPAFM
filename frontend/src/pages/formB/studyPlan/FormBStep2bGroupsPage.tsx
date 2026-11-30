import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { FormBProjectSpeciesStrainSection } from "../../../components/formB/FormBProjectSpeciesStrainSection";
import { FormRequiredLegend } from "../../../components/common/FormRequiredLegend";
import { WizardActionBar } from "../../../components/common/WizardActionBar";
import { FormBWizardPageHeader } from "../../../components/formB/FormBWizardPageHeader";
import { FormBStudyPlanGroupEditor } from "./FormBStudyPlanGroupEditor";
import { FormBStudyPlanPhaseFields } from "./FormBStudyPlanPhaseFields";
import {
  studyPlanGroupsIssueIndexes,
  studyPlanPhaseIssueIndexes,
} from "./formBStudyPlanValidation";
import { studyPlanStepUrl, useFormBStudyPlan } from "./FormBStudyPlanContext";

export function FormBStep2bGroupsPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const {
    formBId,
    submitted,
    loading,
    validationRef,
    validationError,
    errorMessage,
    showValidationError,
    clearValidationError,
    phases,
    projectSpeciesStrain,
    handleProjectSpeciesStrainChange,
    speciesOptions,
    ensureStrainsLoaded,
    strainsForSpecies,
    strainsLoading,
    addGroup,
    validateGroups,
    validatePhases,
    trySaveProgress,
    savePhaseProgressToServer,
    saveDraftNow,
  } = useFormBStudyPlan();

  const phaseParam = Number(searchParams.get("phase") ?? "1");
  const initialIndex = Number.isFinite(phaseParam) && phaseParam > 0 ? phaseParam - 1 : 0;
  const [activePhaseIndex, setActivePhaseIndex] = useState(() =>
    Math.min(initialIndex, Math.max(phases.length - 1, 0)),
  );

  const phaseIssueIndexes = useMemo(() => studyPlanPhaseIssueIndexes(phases), [phases]);
  const groupIssueIndexes = useMemo(
    () => studyPlanGroupsIssueIndexes(phases, projectSpeciesStrain),
    [phases, projectSpeciesStrain],
  );

  useEffect(() => {
    setActivePhaseIndex((current) => Math.min(current, Math.max(phases.length - 1, 0)));
  }, [phases.length]);

  useEffect(() => {
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.set("phase", String(activePhaseIndex + 1));
        return next;
      },
      { replace: true },
    );
  }, [activePhaseIndex, setSearchParams]);

  const activePhase = phases[activePhaseIndex];

  async function continueToRationale() {
    clearValidationError();
    saveDraftNow();

    const phaseError = validatePhases();
    if (phaseError) {
      const target = phaseIssueIndexes[0] ?? 0;
      setActivePhaseIndex(target);
      const tabsNeedingWork = phaseIssueIndexes.map((i) => phases[i]?.phase_name || `Phase ${i + 1}`);
      const phaseHint =
        phases.length === 1
          ? "Complete the Study details section above your groups."
          : tabsNeedingWork.length > 1
            ? `Also check tabs: ${tabsNeedingWork.join(", ")}.`
            : "Complete the phase details section on this tab.";
      showValidationError([phaseError, phaseHint].join(" "));
      window.requestAnimationFrame(() => {
        document.getElementById("formb-phase-details")?.scrollIntoView({
          behavior: "smooth",
          block: "start",
        });
      });
      return;
    }

    const progressSave = await savePhaseProgressToServer();
    if (!progressSave.ok) {
      showValidationError(progressSave.message ?? "Could not save study plan.");
      return;
    }

    const groupError = validateGroups();
    if (groupError) {
      const target = groupIssueIndexes[0] ?? activePhaseIndex;
      setActivePhaseIndex(target);
      showValidationError(groupError);
      return;
    }

    const progress = await trySaveProgress({ requireRationale: false, validate: "complete" });
    if (!progress.saved && progress.message) {
      showValidationError(progress.message);
      return;
    }
    navigate(studyPlanStepUrl("rationale", formBId));
  }

  function phaseTabLabel(index: number): string {
    const phase = phases[index];
    const name = phase?.phase_name?.trim() || `Phase ${index + 1}`;
    const needsPhase = phaseIssueIndexes.includes(index);
    const needsGroups = groupIssueIndexes.includes(index);
    if (needsPhase) return `${name} — needs phase details`;
    if (needsGroups) return `${name} — check groups`;
    return `${name} (${phase?.groups.length ?? 0} groups)`;
  }

  return (
    <div className="page-card">
      <FormBWizardPageHeader
        stepId="step-2b-groups"
        formBId={formBId}
        submitted={submitted}
        title="Form B – Step 2b (2 of 3): Study groups"
        subtitle={
          phases.length === 1
            ? "Complete study details and groups below, then continue."
            : "For each tab: complete phase details, then groups. Tabs marked “needs phase details” must be fixed before you continue."
        }
      />

      <FormRequiredLegend />

      {!formBId && <p className="error-text">Form B ID not found. Please complete Step 1 first.</p>}

      {formBId && activePhase && (
        <>
          <FormBProjectSpeciesStrainSection
            value={projectSpeciesStrain}
            speciesOptions={speciesOptions}
            ensureStrainsLoaded={ensureStrainsLoaded}
            strainsForSpecies={strainsForSpecies}
            strainsLoading={strainsLoading}
            onChange={handleProjectSpeciesStrainChange}
          />

          {phases.length > 1 && (
            <div className="quick-nav-grid dashboard-quick-actions" role="tablist" aria-label="Study phases">
              {phases.map((phase, index) => (
                <button
                  key={`phase-tab-${phase.sequence_order}`}
                  type="button"
                  role="tab"
                  aria-selected={index === activePhaseIndex}
                  className={
                    index === activePhaseIndex
                      ? "btn"
                      : `btn btn-secondary${
                          phaseIssueIndexes.includes(index) || groupIssueIndexes.includes(index)
                            ? " study-plan-tab--attention"
                            : ""
                        }`
                  }
                  onClick={() => setActivePhaseIndex(index)}
                >
                  {phaseTabLabel(index)}
                </button>
              ))}
            </div>
          )}

          <section className="page-section" style={{ marginTop: "1rem" }}>
            <h3>
              {phases.length === 1
                ? "Groups and dosing"
                : `Phase ${activePhase.sequence_order}: ${activePhase.phase_name || "Untitled"}`}
            </h3>
            <p className="field-help">
              Phase total: {activePhase.animal_cap} animals across {activePhase.groups.length}{" "}
              group(s).
            </p>

            <FormBStudyPlanPhaseFields
              phaseIndex={activePhaseIndex}
              sectionId="formb-phase-details"
              singlePhase={phases.length === 1}
            />

            {activePhase.groups.map((group, groupIndex) => (
              <FormBStudyPlanGroupEditor
                key={`phase-${activePhaseIndex}-group-${groupIndex}`}
                phaseIndex={activePhaseIndex}
                groupIndex={groupIndex}
                group={group}
              />
            ))}

            <button
              type="button"
              className="btn-secondary"
              onClick={() => addGroup(activePhaseIndex)}
            >
              + Add group to this phase
            </button>
          </section>

          <WizardActionBar validationError={validationError ?? errorMessage} actionRef={validationRef}>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => navigate(studyPlanStepUrl("plan", formBId))}
            >
              ← Back to plan
            </button>
            <button type="button" className="btn" onClick={() => void continueToRationale()} disabled={loading}>
              Continue to animal rationale →
            </button>
          </WizardActionBar>
        </>
      )}
    </div>
  );
}
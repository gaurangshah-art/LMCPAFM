import { useNavigate } from "react-router-dom";
import { FormRequiredLegend } from "../../../components/common/FormRequiredLegend";
import { WizardActionBar } from "../../../components/common/WizardActionBar";
import { FormBProjectSpeciesStrainSection } from "../../../components/formB/FormBProjectSpeciesStrainSection";
import { FormBWizardPageHeader } from "../../../components/formB/FormBWizardPageHeader";
import { FormBStudyPlanPhaseFields } from "./FormBStudyPlanPhaseFields";
import { studyPlanStepUrl, useFormBStudyPlan } from "./FormBStudyPlanContext";

export function FormBStep2bPlanPage() {
  const navigate = useNavigate();
  const {
    formBId,
    submitted,
    loading,
    validationRef,
    validationError,
    errorMessage,
    showValidationError,
    phases,
    projectSpeciesStrain,
    handleProjectSpeciesStrainChange,
    speciesOptions,
    ensureStrainsLoaded,
    strainsForSpecies,
    strainsLoading,
    totalAnimals,
    animalSummary,
    designRationale,
    setDesignRationale,
    addPhase,
    validatePhases,
    trySaveProgress,
    saveDraftNow,
    previewAnnexurePdf,
  } = useFormBStudyPlan();

  async function continueToGroups() {
    const phaseError = validatePhases();
    if (phaseError) {
      showValidationError(phaseError);
      return;
    }
    saveDraftNow();
    void trySaveProgress({ requireRationale: false, validate: "complete" });
    navigate(studyPlanStepUrl("groups", formBId));
  }

  return (
    <div className="page-card">
      <FormBWizardPageHeader
        stepId="step-2b"
        formBId={formBId}
        submitted={submitted}
        title="Form B – Step 2b (1 of 3): Study plan"
        subtitle="Phases and parameters only — groups and justification are on the next pages."
      />

      <FormRequiredLegend />

      {!formBId && <p className="error-text">Form B ID not found. Please complete Step 1 first.</p>}

      {formBId && (
        <>
          <div className="summary-card" style={{ marginBottom: "1rem" }}>
            <h4>Animals in plan (from groups)</h4>
            <p>{totalAnimals}</p>
            <p className="field-help">
              Sacrificed/euthanized: {animalSummary.sacrificed} · Rehabilitated:{" "}
              {animalSummary.rehabilitated}
            </p>
          </div>

          <label className="full-width page-section">
            Overall design rationale (how phases fit together)
            <textarea
              value={designRationale}
              onChange={(e) => setDesignRationale(e.target.value)}
              rows={3}
              placeholder="e.g. Pilot dose-finding, then pivotal efficacy with the chosen dose."
            />
          </label>

          <FormBProjectSpeciesStrainSection
            value={projectSpeciesStrain}
            speciesOptions={speciesOptions}
            ensureStrainsLoaded={ensureStrainsLoaded}
            strainsForSpecies={strainsForSpecies}
            strainsLoading={strainsLoading}
            onChange={handleProjectSpeciesStrainChange}
          />

          {phases.map((phase, phaseIndex) => (
            <section key={`phase-${phase.sequence_order}`} className="page-section" style={{ marginTop: "1rem" }}>
              <h3>
                Phase {phase.sequence_order}: {phase.phase_name || "Untitled"}
              </h3>
              <p className="field-help">
                {phase.groups.length} group(s), {phase.animal_cap} animals — edit groups on the next
                page.
              </p>
              <FormBStudyPlanPhaseFields phaseIndex={phaseIndex} />
            </section>
          ))}

          <div className="wizard-actions" style={{ marginTop: "1rem" }}>
            <button type="button" className="btn-secondary" onClick={addPhase}>
              + Add phase
            </button>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => void previewAnnexurePdf()}
              disabled={loading}
            >
              Preview Annexure I PDF
            </button>
          </div>

          <WizardActionBar validationError={validationError ?? errorMessage} actionRef={validationRef}>
            <button type="button" className="btn-secondary" onClick={() => navigate("/form-b/step-2")}>
              ← Back
            </button>
            <button type="button" className="btn" onClick={() => void continueToGroups()} disabled={loading}>
              Continue to study groups →
            </button>
          </WizardActionBar>
        </>
      )}
    </div>
  );
}

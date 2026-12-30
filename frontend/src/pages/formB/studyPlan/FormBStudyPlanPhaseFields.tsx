import { ENDPOINT_SCHEDULE_TYPES } from "../../../constants/formBStudyPlan";
import { RequiredMark } from "../../../components/common/RequiredMark";
import { PHASE_CODES } from "./formBStudyPlanModel";
import { useFormBStudyPlan } from "./FormBStudyPlanContext";

interface FormBStudyPlanPhaseFieldsProps {
  phaseIndex: number;
  sectionId?: string;
  /** When the plan has only one phase, use simpler labels (most LMCP projects). */
  singlePhase?: boolean;
}

/** Phase metadata, endpoints, and blood/surgery — editable on plan or groups pages. */
export function FormBStudyPlanPhaseFields({
  phaseIndex,
  sectionId,
  singlePhase = false,
}: FormBStudyPlanPhaseFieldsProps) {
  const {
    phases,
    updatePhase,
    updateEndpoint,
    addEndpoint,
    removeEndpoint,
  } = useFormBStudyPlan();

  const phase = phases[phaseIndex];
  if (!phase) {
    return null;
  }

  return (
    <section
      id={sectionId}
      className="page-section nested-section"
      style={{ marginTop: "0.75rem" }}
    >
      <h4>{singlePhase ? "Study details" : "Phase details"}</h4>
      <p className="field-help">
        {singlePhase
          ? "Required for IAEC (objective, dates, endpoints, procedures)."
          : "Required for IAEC. You can edit these here or on the study plan page."}
      </p>
      <div className="form-grid">
        <label>
          {singlePhase ? "Study type" : "Phase type"}
          <select
            value={phase.phase_code}
            onChange={(e) => updatePhase(phaseIndex, { phase_code: e.target.value })}
          >
            {PHASE_CODES.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          {singlePhase ? "Short label (for PDF)" : "Phase name"}
          <input
            value={phase.phase_name}
            onChange={(e) => updatePhase(phaseIndex, { phase_name: e.target.value })}
          />
        </label>
        <label className="full-width">
          {singlePhase ? "Study objective" : "Phase objective"}
          <RequiredMark />
          <textarea
            value={phase.objective ?? ""}
            onChange={(e) => updatePhase(phaseIndex, { objective: e.target.value })}
            rows={2}
            placeholder="Brief objective for this phase (Step 2b only — not Step 2 project objectives)"
          />
        </label>
        <label>
          Planned start
          <input
            type="date"
            value={phase.planned_start_date ?? ""}
            onChange={(e) =>
              updatePhase(phaseIndex, { planned_start_date: e.target.value || null })
            }
          />
        </label>
        <label>
          Duration (weeks)
          <input
            type="number"
            min={1}
            value={phase.planned_duration_weeks ?? ""}
            onChange={(e) =>
              updatePhase(phaseIndex, {
                planned_duration_weeks: e.target.value ? Number(e.target.value) : null,
              })
            }
          />
        </label>
      </div>

      <div className="page-section nested-section" style={{ marginTop: "0.75rem" }}>
        <h4>Evaluation parameters (all groups in this phase)</h4>
        <table className="data-table compact-table">
          <thead>
            <tr>
              <th>Parameter</th>
              <th>Frequency type</th>
              <th>Frequency / schedule</th>
              <th>Method (optional)</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {phase.endpoints.map((endpoint, endpointIndex) => (
              <tr key={`endpoint-${phaseIndex}-${endpointIndex}`}>
                <td>
                  <input
                    value={endpoint.parameter_name}
                    onChange={(e) =>
                      updateEndpoint(phaseIndex, endpointIndex, {
                        parameter_name: e.target.value,
                      })
                    }
                  />
                </td>
                <td>
                  <select
                    value={endpoint.schedule_type}
                    onChange={(e) =>
                      updateEndpoint(phaseIndex, endpointIndex, {
                        schedule_type: e.target.value,
                      })
                    }
                  >
                    {ENDPOINT_SCHEDULE_TYPES.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </td>
                <td>
                  <input
                    value={endpoint.schedule_detail}
                    onChange={(e) =>
                      updateEndpoint(phaseIndex, endpointIndex, {
                        schedule_detail: e.target.value,
                      })
                    }
                  />
                </td>
                <td>
                  <input
                    value={endpoint.method ?? ""}
                    onChange={(e) =>
                      updateEndpoint(phaseIndex, endpointIndex, { method: e.target.value })
                    }
                  />
                </td>
                <td>
                  <button
                    type="button"
                    className="btn-link danger"
                    onClick={() => removeEndpoint(phaseIndex, endpointIndex)}
                    disabled={phase.endpoints.length <= 1}
                  >
                    Remove
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <button type="button" className="btn-secondary" onClick={() => addEndpoint(phaseIndex)}>
          + Add parameter
        </button>
      </div>

      <div className="page-section nested-section" style={{ marginTop: "0.75rem" }}>
        <h4>Blood withdrawal & surgery</h4>
        <p className="field-help">Use &quot;Not applicable&quot; / &quot;None&quot; if unchanged.</p>
        <div className="form-grid">
          <label className="full-width">
            Amount of blood to be withdrawn
            <input
              value={phase.blood_withdrawal_volume ?? ""}
              onChange={(e) =>
                updatePhase(phaseIndex, { blood_withdrawal_volume: e.target.value })
              }
            />
          </label>
          <label className="full-width">
            Site of blood withdrawal
            <input
              value={phase.blood_withdrawal_site ?? ""}
              onChange={(e) =>
                updatePhase(phaseIndex, { blood_withdrawal_site: e.target.value })
              }
            />
          </label>
          <label className="full-width">
            Surgical procedure, if any
            <textarea
              value={phase.surgical_procedure ?? ""}
              onChange={(e) =>
                updatePhase(phaseIndex, { surgical_procedure: e.target.value })
              }
              rows={2}
            />
          </label>
        </div>
      </div>
    </section>
  );
}
import { Link } from "react-router-dom";
import type { FormBSubmitChecklistData } from "../../api/formbApi";

interface FormBSubmitChecklistProps {
  formBId: number;
  checklist: FormBSubmitChecklistData | null;
  loading?: boolean;
}

export function FormBSubmitChecklist({ formBId, checklist, loading }: FormBSubmitChecklistProps) {
  if (loading) {
    return <p className="field-help">Checking what is left before submit…</p>;
  }
  if (!checklist) {
    return null;
  }

  return (
    <section className="dashboard-section form-b-submit-checklist" aria-labelledby="submit-checklist-heading">
      <h3 id="submit-checklist-heading">
        {checklist.ready ? "Ready to submit" : `${checklist.pending_count} item(s) still needed`}
      </h3>
      {checklist.ready ? (
        <p className="field-help">
          All required sections are complete. Review the attachments below, then submit to IAEC.
        </p>
      ) : (
        <p className="field-help">
          Fix each item below (most delays are Step 2 faculty links and Step 2b study objective). Use the
          links to jump to the right page.
        </p>
      )}
      <ul className="form-b-submit-checklist__list">
        {checklist.items.map((item) => (
          <li
            key={item.id}
            className={
              item.ok
                ? "form-b-submit-checklist__row form-b-submit-checklist__row--ok"
                : "form-b-submit-checklist__row form-b-submit-checklist__row--pending"
            }
          >
            <span className="form-b-submit-checklist__status" aria-hidden>
              {item.ok ? "✓" : "○"}
            </span>
            <div className="form-b-submit-checklist__body">
              <strong>{item.label}</strong>
              {!item.ok && item.detail ? <p className="field-help">{item.detail}</p> : null}
              {!item.ok ? (
                <Link
                  to={`${item.fix_route}?formBId=${formBId}`}
                  className="form-b-submit-checklist__fix-link"
                >
                  Go fix →
                </Link>
              ) : null}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
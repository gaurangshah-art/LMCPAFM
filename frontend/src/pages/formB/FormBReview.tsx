import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { getApiErrorMessage } from "../../api/errors";
import {
  downloadFormBAttachment,
  downloadFormBApplicationPdf,
  getFormBReview,
  getFormBSubmitChecklist,
  listFormBAttachments,
  submitFormB,
  type FormBAttachmentRecord,
  type FormBReviewData,
  type FormBSubmitChecklistData,
} from "../../api/formbApi";
import { LoadingState } from "../../components/common/LoadingState";
import { ErrorAlert } from "../../components/common/ErrorAlert";
import { FormBSubmitChecklist } from "../../components/formB/FormBSubmitChecklist";
import { FormBWizardPageHeader } from "../../components/formB/FormBWizardPageHeader";
import { useFormBEditRouteGuard } from "../../hooks/useFormBEditRouteGuard";
import { useResolvedFormBId } from "../../hooks/useResolvedFormBId";

function readStepTitle(step2: Record<string, unknown> | null | undefined): string {
  if (!step2) return "—";
  const title = String(step2.title ?? "").trim();
  return title || "—";
}

function readPiName(step1: Record<string, unknown> | null | undefined): string {
  if (!step1) return "—";
  return String(step1.principal_investigator ?? "").trim() || "—";
}

export function FormBReview() {
  const navigate = useNavigate();
  const { formBId, validating: resolvingFormB, submitted } = useResolvedFormBId();
  useFormBEditRouteGuard(formBId, submitted, resolvingFormB);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [reviewData, setReviewData] = useState<FormBReviewData | null>(null);
  const [checklist, setChecklist] = useState<FormBSubmitChecklistData | null>(null);
  const [attachments, setAttachments] = useState<FormBAttachmentRecord[]>([]);
  const [pdfLoading, setPdfLoading] = useState(false);

  useEffect(() => {
    if (!formBId) {
      setLoading(false);
      return;
    }

    let cancelled = false;

    (async () => {
      try {
        const [data, attachmentRows, checklistData] = await Promise.all([
          getFormBReview(formBId),
          listFormBAttachments(formBId),
          getFormBSubmitChecklist(formBId),
        ]);
        if (!cancelled) {
          setReviewData(data);
          setAttachments(attachmentRows);
          setChecklist(checklistData);
        }
      } catch (error) {
        if (!cancelled) {
          setErrorMessage(getApiErrorMessage(error));
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [formBId]);

  async function handleSubmit() {
    if (!formBId || !checklist?.ready) return;

    if (
      !window.confirm(
        "Submit Form B to IAEC? After submit you cannot edit these wizard steps (only IAEC can guide amendments).",
      )
    ) {
      return;
    }

    setSubmitting(true);
    setErrorMessage(null);
    try {
      await submitFormB(formBId);
      navigate("/investigator-dashboard", { replace: true });
    } catch (error) {
      setErrorMessage(getApiErrorMessage(error));
      try {
        const fresh = await getFormBSubmitChecklist(formBId);
        setChecklist(fresh);
      } catch {
        /* ignore */
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function handlePreviewPdf() {
    if (!formBId) return;
    setPdfLoading(true);
    setErrorMessage(null);
    try {
      await downloadFormBApplicationPdf(formBId);
    } catch (error) {
      setErrorMessage(getApiErrorMessage(error));
    } finally {
      setPdfLoading(false);
    }
  }

  if (!formBId) {
    return (
      <div className="page-card">
        <p className="error-text">Form B ID not found. Please complete previous steps.</p>
      </div>
    );
  }

  if (loading || resolvingFormB) {
    return <LoadingState label="Loading review…" />;
  }

  if (!reviewData) {
    return <ErrorAlert message={errorMessage ?? "Failed to load review data."} />;
  }

  const fundingAttached = attachments.some((a) => a.category === "funding_proof");

  return (
    <div className="page-card">
      <FormBWizardPageHeader
        stepId="review"
        formBId={formBId}
        submitted={submitted}
        title="Form B – Review and submit"
        subtitle="Fix any remaining items below, preview the PDF, then submit so IAEC can schedule your protocol."
      />

      {errorMessage ? <ErrorAlert message={errorMessage} /> : null}

      <FormBSubmitChecklist formBId={formBId} checklist={checklist} />

      <div className="summary-card dashboard-section">
        <h3>Summary</h3>
        <p>
          <strong>Form B ID:</strong> {formBId}
        </p>
        <p>
          <strong>Project title:</strong> {readStepTitle(reviewData.step2)}
        </p>
        <p>
          <strong>Principal investigator:</strong> {readPiName(reviewData.step1)}
        </p>
        <p>
          <strong>Study plan saved:</strong>{" "}
          {reviewData.step2b && (reviewData.step2b as Record<string, unknown>).completed === true
            ? "Yes"
            : "Not yet — complete Step 2b"}
        </p>
      </div>

      <div className="dashboard-section">
        <h3>Attachments</h3>
        {fundingAttached ? (
          <p className="field-help">Funding proof and other uploads for this Form B:</p>
        ) : (
          <p className="error-text">Funding proof not uploaded yet — go to Step 2.</p>
        )}
        {attachments.length === 0 ? (
          <p>No files uploaded yet.</p>
        ) : (
          <ul>
            {attachments.map((attachment) => (
              <li key={attachment.id}>
                <strong>{attachment.category.replace(/_/g, " ")}:</strong>{" "}
                {attachment.original_filename}{" "}
                <button
                  type="button"
                  className="btn-secondary btn-small"
                  onClick={() =>
                    void downloadFormBAttachment(
                      formBId,
                      attachment.id,
                      attachment.original_filename,
                    )
                  }
                >
                  Download
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="wizard-actions">
        <button type="button" className="btn-secondary" onClick={() => navigate("/form-b/step-7")}>
          ← Back to Step 7
        </button>
        <button
          type="button"
          className="btn-secondary"
          onClick={() => void handlePreviewPdf()}
          disabled={pdfLoading}
        >
          {pdfLoading ? "Preparing PDF…" : "Preview full Form B PDF"}
        </button>
        <button
          type="button"
          className="btn"
          onClick={() => void handleSubmit()}
          disabled={submitting || !checklist?.ready}
          title={checklist?.ready ? undefined : "Complete all checklist items first"}
        >
          {submitting ? "Submitting…" : "Submit to IAEC"}
        </button>
      </div>
    </div>
  );
}
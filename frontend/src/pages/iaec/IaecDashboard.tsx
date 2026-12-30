import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  assignFormBMeeting,
  downloadMeetingAgendaPdf,
  downloadMeetingAttendanceSheet,
  downloadMeetingFormBExcel,
  downloadMeetingSummaryPdf,
  downloadSubmittedProtocolsZip,
  finalizeFormBApproval,
  generateFormBProtocolNumber,
  getFormBWithMeeting,
  getIaecMemberEmails,
  getMeetings,
  getSubmittedProtocolsZipEmailStatus,
  sendFormBMeetingInvitation,
  sendSubmittedProtocolsZipEmail,
  upsertFormBMeetingDecision,
} from "../../api/iaecApi";
import type {
  FormBMeetingDecisionValue,
  FormBWithMeeting,
  IAECMeetingRecord,
} from "../../api/types";
import { getApiErrorMessage } from "../../api/errors";
import { DataTable, type TableColumn } from "../../components/tables/DataTable";
import { formatDisplayDate } from "../../utils/dateFormat";
import { ResourcesEntryPanel } from "../../components/common/ResourcesEntryPanel";

const APPROVED_DECISIONS = ["approved", "approved_with_revisions", "animal_count_amended"];

function isApprovedDecision(decision: string | null | undefined): decision is string {
  return Boolean(decision && APPROVED_DECISIONS.includes(decision));
}

function isProjectApproved(status: string | null | undefined): boolean {
  return (status || "").trim().toLowerCase() === "approved";
}

function canFinalizeApproval(row: FormBWithMeeting): boolean {
  return Boolean(
    row.is_submitted &&
      row.meeting_id &&
      row.protocol_number &&
      isApprovedDecision(row.decision) &&
      !isProjectApproved(row.project_status),
  );
}

export function IaecDashboard() {
  const navigate = useNavigate();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [formBRows, setFormBRows] = useState<FormBWithMeeting[]>([]);
  const [meetings, setMeetings] = useState<IAECMeetingRecord[]>([]);
  const [decisionRow, setDecisionRow] = useState<FormBWithMeeting | null>(null);
  const [decisionValue, setDecisionValue] = useState<FormBMeetingDecisionValue>("approved");
  const [approvedAnimalCount, setApprovedAnimalCount] = useState("");
  const [decisionRemarks, setDecisionRemarks] = useState("");
  const [decisionError, setDecisionError] = useState<string | null>(null);
  const [isSavingDecision, setIsSavingDecision] = useState(false);
  const [sendingInvitationId, setSendingInvitationId] = useState<number | null>(null);
  const [finalizingApprovalId, setFinalizingApprovalId] = useState<number | null>(null);
  const [downloadingMeetingId, setDownloadingMeetingId] = useState<number | null>(null);
  const [downloadingMeetingDoc, setDownloadingMeetingDoc] = useState<string | null>(null);
  const [selectedSubmittedIds, setSelectedSubmittedIds] = useState<number[]>([]);
  const [downloadingSubmittedZip, setDownloadingSubmittedZip] = useState(false);
  const [zipModalOpen, setZipModalOpen] = useState(false);
  const [zipRecipientText, setZipRecipientText] = useState("");
  const [zipSubject, setZipSubject] = useState("");
  const [zipNote, setZipNote] = useState("");
  const [zipSending, setZipSending] = useState(false);
  const [zipError, setZipError] = useState<string | null>(null);
  const [zipStatusMessage, setZipStatusMessage] = useState<string | null>(null);

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [forms, meetingRows] = await Promise.all([getFormBWithMeeting(), getMeetings()]);
      setFormBRows(forms);
      setMeetings(meetingRows);
    } catch (err) {
      setError(getApiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  function openDecisionPanel(row: FormBWithMeeting) {
    setDecisionError(null);
    setDecisionRow(row);
    setDecisionValue(
      (row.decision as FormBMeetingDecisionValue | null) ?? "approved",
    );
    setApprovedAnimalCount(
      row.approved_animal_count != null ? String(row.approved_animal_count) : "",
    );
    setDecisionRemarks(row.decision_remarks ?? "");
  }

  function closeDecisionPanel() {
    setDecisionRow(null);
    setDecisionError(null);
    setApprovedAnimalCount("");
    setDecisionRemarks("");
  }

  async function handleAssignMeeting(row: FormBWithMeeting, meetingId: string) {
    if (!meetingId) return;
    try {
      await assignFormBMeeting(row.form_b_id, Number(meetingId));
      await loadDashboard();
    } catch (err) {
      alert(getApiErrorMessage(err));
    }
  }

  async function handleGenerateProtocol(formBId: number) {
    if (!window.confirm("Generate LMCP/IAEC protocol number for this approved Form B?")) return;
    try {
      const result = await generateFormBProtocolNumber(formBId);
      alert(`Protocol number generated: ${result.protocol_number}`);
      await loadDashboard();
    } catch (err) {
      alert(getApiErrorMessage(err));
    }
  }

  async function handleFinalizeApproval(row: FormBWithMeeting) {
    if (
      !window.confirm(
        `Finalize IAEC approval for "${row.project_title}"?\n\nThis sets the project to approved and copies experiment groups from Annexure I so the investigator can plan groups and request animals.`,
      )
    ) {
      return;
    }

    setFinalizingApprovalId(row.form_b_id);
    try {
      const result = await finalizeFormBApproval(row.form_b_id);
      alert(
        `Approval finalized.\nProtocol: ${result.protocol_number}\nProject status: ${result.project_status}`,
      );
      await loadDashboard();
    } catch (err) {
      alert(getApiErrorMessage(err));
    } finally {
      setFinalizingApprovalId(null);
    }
  }

  async function handleSendInvitation(formBId: number) {
    if (!window.confirm("Send meeting invitation email to the principal investigator?")) return;

    setSendingInvitationId(formBId);
    try {
      const result = await sendFormBMeetingInvitation(formBId);
      alert(
        `Meeting invitation sent to ${result.sent_to}.\nProtocol number: ${result.protocol_number}`,
      );
      await loadDashboard();
    } catch (err) {
      alert(getApiErrorMessage(err));
    } finally {
      setSendingInvitationId(null);
    }
  }

  function triggerBlobDownload(blob: Blob, filename: string) {
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute("download", filename);
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  }

  async function handleDownloadMeetingSummary(meetingId: number, meetingLabel: string) {
    setDownloadingMeetingId(meetingId);
    try {
      const blob = await downloadMeetingSummaryPdf(meetingId);
      triggerBlobDownload(blob, `IAEC_Meeting_Summary_${meetingLabel.replace(/\s+/g, "_")}.pdf`);
    } catch (err) {
      alert(getApiErrorMessage(err));
    } finally {
      setDownloadingMeetingId(null);
    }
  }

  async function handleDownloadMeetingDocument(
    meetingId: number,
    meetingLabel: string,
    kind: "attendance" | "agenda" | "excel",
  ) {
    const key = `${meetingId}:${kind}`;
    setDownloadingMeetingDoc(key);
    try {
      const safeLabel = meetingLabel.replace(/\s+/g, "_");
      if (kind === "attendance") {
        const blob = await downloadMeetingAttendanceSheet(meetingId);
        triggerBlobDownload(blob, `IAEC_Meeting_${safeLabel}_Attendance_Sheet.pdf`);
      } else if (kind === "agenda") {
        const blob = await downloadMeetingAgendaPdf(meetingId);
        triggerBlobDownload(blob, `IAEC_Meeting_${safeLabel}_Agenda.pdf`);
      } else {
        const blob = await downloadMeetingFormBExcel(meetingId);
        triggerBlobDownload(blob, `IAEC_Meeting_${safeLabel}_FormB_Summary.xlsx`);
      }
    } catch (err) {
      alert(getApiErrorMessage(err));
    } finally {
      setDownloadingMeetingDoc(null);
    }
  }

  async function handleSaveDecision() {
    if (!decisionRow || decisionRow.meeting_id == null) return;

    if (decisionValue === "animal_count_amended") {
      const count = Number(approvedAnimalCount);
      if (!Number.isFinite(count) || count <= 0) {
        setDecisionError("Enter a valid approved animal count.");
        return;
      }
    }

    setIsSavingDecision(true);
    setDecisionError(null);
    try {
      await upsertFormBMeetingDecision(decisionRow.form_b_id, {
        meeting_id: decisionRow.meeting_id,
        decision: decisionValue,
        approved_animal_count:
          decisionValue === "animal_count_amended" ? Number(approvedAnimalCount) : null,
        remarks: decisionRemarks.trim() || null,
      });
      closeDecisionPanel();
      await loadDashboard();
    } catch (err) {
      setDecisionError(getApiErrorMessage(err));
    } finally {
      setIsSavingDecision(false);
    }
  }

  const submittedRows = useMemo(
    () => formBRows.filter((row) => row.is_submitted !== false && row.submitted_at),
    [formBRows],
  );
  const draftRows = useMemo(
    () => formBRows.filter((row) => !row.is_submitted && !row.submitted_at),
    [formBRows],
  );

  const selectedSubmittedSet = useMemo(() => new Set(selectedSubmittedIds), [selectedSubmittedIds]);
  const effectiveZipFormBIds = useMemo(() => {
    const validSubmittedIds = new Set(submittedRows.map((row) => row.form_b_id));
    return selectedSubmittedIds.filter((id) => validSubmittedIds.has(id));
  }, [selectedSubmittedIds, submittedRows]);

  const zipTargetCount =
    effectiveZipFormBIds.length > 0 ? effectiveZipFormBIds.length : submittedRows.length;

  function toggleSubmittedSelection(formBId: number) {
    setSelectedSubmittedIds((prev) =>
      prev.includes(formBId) ? prev.filter((id) => id !== formBId) : [...prev, formBId],
    );
  }

  async function handleDownloadSubmittedZip() {
    if (submittedRows.length === 0) return;
    setDownloadingSubmittedZip(true);
    setZipStatusMessage(null);
    try {
      const targetIds = effectiveZipFormBIds.length > 0 ? effectiveZipFormBIds : undefined;
      const blob = await downloadSubmittedProtocolsZip(targetIds);
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `IAEC_Submitted_Protocols_${new Date().toISOString().slice(0, 10)}.zip`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
      setZipStatusMessage(
        `Downloaded ZIP containing ${zipTargetCount} submitted Form B protocol(s) (drafts excluded).`,
      );
    } catch (err) {
      alert(getApiErrorMessage(err));
    } finally {
      setDownloadingSubmittedZip(false);
    }
  }

  async function openEmailZipModal() {
    setZipError(null);
    setZipModalOpen(true);
    try {
      const emails = await getIaecMemberEmails();
      setZipRecipientText(emails.join(", "));
    } catch {
      // Keep existing field value; user can still type recipient emails manually.
    }
  }

  async function pollSubmittedZipEmailStatus() {
    for (let attempt = 0; attempt < 72; attempt += 1) {
      await new Promise((resolve) => window.setTimeout(resolve, 5000));
      try {
        const status = await getSubmittedProtocolsZipEmailStatus();
        if (status.message) {
          setZipStatusMessage(status.message);
        }
        if (status.state === "sent" || status.state === "failed") {
          window.alert(status.message || `ZIP email ${status.state}.`);
          return;
        }
      } catch {
        // Keep polling; the background send may still be running.
      }
    }
    setZipStatusMessage(
      "ZIP email is still running or the status could not be confirmed. Check the IAEC mailbox Sent folder before sending again.",
    );
  }

  async function handleSendSubmittedZipEmail() {
    const parsedRecipients = zipRecipientText
      .replace(/;/g, ",")
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean);
    if (parsedRecipients.length === 0) {
      setZipError(
        "Enter at least one IAEC member email address, or add emails on the IAEC Members page.",
      );
      return;
    }

    setZipSending(true);
    setZipError(null);
    try {
      const result = await sendSubmittedProtocolsZipEmail({
        form_b_ids: effectiveZipFormBIds.length > 0 ? effectiveZipFormBIds : undefined,
        recipient_emails: parsedRecipients,
        subject: zipSubject.trim() || undefined,
        note: zipNote.trim() || undefined,
      });
      setZipModalOpen(false);
      setZipSubject("");
      setZipNote("");
      const queuedMessage = `ZIP email queued for ${result.sent_to.join(", ")} — ${result.protocol_count} submitted protocol(s). Building the PDFs can take a few minutes.`;
      setZipStatusMessage(queuedMessage);
      window.alert(queuedMessage);
      void pollSubmittedZipEmailStatus();
    } catch (err) {
      setZipError(getApiErrorMessage(err));
    } finally {
      setZipSending(false);
    }
  }

  const reviewColumns = useMemo<TableColumn<FormBWithMeeting>[]>(
    () => [
      {
        header: "Select",
        cell: (row) => (
          <input
            type="checkbox"
            aria-label={`Select Form B #${row.form_b_id}`}
            checked={selectedSubmittedSet.has(row.form_b_id)}
            onChange={() => toggleSubmittedSelection(row.form_b_id)}
          />
        ),
      },
      { header: "Form B ID", cell: (row) => row.form_b_id },
      { header: "Project", cell: (row) => row.project_title },
      { header: "Form B date", cell: (row) => formatDisplayDate(row.form_b_date) },
      {
        header: "Meeting",
        cell: (row) =>
          row.meeting_id
            ? `${formatDisplayDate(row.meeting_date)} (#${row.meeting_number ?? row.meeting_id})`
            : "Not assigned",
      },
      { header: "Protocol", cell: (row) => row.protocol_number ?? "—" },
      { header: "Project status", cell: (row) => row.project_status ?? "draft" },
      { header: "Decision", cell: (row) => row.decision ?? "Not recorded" },
      {
        header: "Actions",
        cell: (row) => (
          <div className="table-actions">
            {!row.is_submitted ? (
              <span className="muted-text">Submit Form B first</span>
            ) : !row.meeting_id ? (
              <select
                defaultValue=""
                onChange={(e) => {
                  void handleAssignMeeting(row, e.target.value);
                  e.target.value = "";
                }}
              >
                <option value="">Assign meeting…</option>
                {meetings.map((m) => (
                  <option key={m.id} value={m.id}>
                    {formatDisplayDate(m.date)} / {m.meeting_number ?? `Meeting ${m.id}`}
                  </option>
                ))}
              </select>
            ) : null}
            {row.is_submitted && row.meeting_id ? (
              <button type="button" className="btn btn-sm" onClick={() => openDecisionPanel(row)}>
                {row.decision ? "Edit decision" : "Record decision"}
              </button>
            ) : null}
            {row.is_submitted && row.meeting_id && !row.protocol_number && isApprovedDecision(row.decision) ? (
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => void handleGenerateProtocol(row.form_b_id)}
              >
                Generate protocol
              </button>
            ) : null}
            {canFinalizeApproval(row) ? (
              <button
                type="button"
                className="btn btn-sm"
                disabled={finalizingApprovalId === row.form_b_id}
                onClick={() => void handleFinalizeApproval(row)}
              >
                {finalizingApprovalId === row.form_b_id ? "Finalizing…" : "Finalize approval"}
              </button>
            ) : null}
            {row.is_submitted && row.meeting_id ? (
              <button
                type="button"
                className="btn btn-sm"
                disabled={sendingInvitationId === row.form_b_id}
                onClick={() => void handleSendInvitation(row.form_b_id)}
              >
                {sendingInvitationId === row.form_b_id ? "Sending…" : "Send invitation"}
              </button>
            ) : null}
          </div>
        ),
      },
    ],
    [meetings, sendingInvitationId, finalizingApprovalId, selectedSubmittedSet],
  );

  return (
    <div className="page-card">
      <header className="section-header">
        <h2>IAEC Dashboard</h2>
        <p>
          Assign Form B submissions to meetings, send invitations, record decisions, finalize
          approval after a meeting decision, and generate protocol numbers when needed.
        </p>
      </header>

      <ResourcesEntryPanel />

      {loading && <p>Loading…</p>}
      {error && <p className="error-text">{error}</p>}

      {!loading && !error && (
        <>
          <section className="dashboard-section">
            <div className="section-toolbar">
              <h3>Submitted Form B (IAEC review queue — {submittedRows.length})</h3>
              <button
                type="button"
                className="btn"
                disabled={submittedRows.length === 0}
                onClick={() => void openEmailZipModal()}
              >
                Email ZIP to IAEC members ({effectiveZipFormBIds.length > 0 ? `${zipTargetCount} selected` : `All ${zipTargetCount}`})
              </button>
              <button
                type="button"
                className="btn-secondary"
                disabled={submittedRows.length === 0 || downloadingSubmittedZip}
                onClick={() => void handleDownloadSubmittedZip()}
              >
                {downloadingSubmittedZip
                  ? "Preparing ZIP…"
                  : `Download ZIP (${effectiveZipFormBIds.length > 0 ? `${zipTargetCount} selected` : `All ${zipTargetCount}`})`}
              </button>
              {submittedRows.length > 0 ? (
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() =>
                    setSelectedSubmittedIds(
                      effectiveZipFormBIds.length === submittedRows.length
                        ? []
                        : submittedRows.map((r) => r.form_b_id),
                    )
                  }
                >
                  {effectiveZipFormBIds.length === submittedRows.length ? "Clear selection" : "Select all"}
                </button>
              ) : null}
              <button type="button" className="btn-secondary" onClick={() => navigate("/iaec/meetings/new")}>
                + New meeting
              </button>
              <button type="button" className="btn-secondary" onClick={() => navigate("/iaec/members")}>
                IAEC members
              </button>
            </div>
            {zipStatusMessage ? <p className="muted-text">{zipStatusMessage}</p> : null}
            <DataTable
              columns={reviewColumns}
              rows={submittedRows}
              emptyText="No submitted Form B applications yet."
            />
          </section>

          <section className="dashboard-section">
            <h3>Incomplete drafts (investigator workspace only)</h3>
            <p className="muted-text">
              Drafts are visible for reference but cannot be assigned to meetings or receive IAEC
              decisions until the investigator submits the complete Form B.
            </p>
            <DataTable
              columns={[
                { header: "Form B ID", cell: (row) => row.form_b_id },
                { header: "Project", cell: (row) => row.project_title },
                { header: "Form B date", cell: (row) => formatDisplayDate(row.form_b_date) },
                { header: "Status", cell: () => "Draft / incomplete" },
              ]}
              rows={draftRows}
              emptyText="No incomplete drafts."
            />
          </section>

          <section className="dashboard-section">
            <h3>IAEC meetings</h3>
            <p className="field-help">
              For each meeting, download the attendance sheet, meeting agenda, and Excel summary of
              assigned Form B applications.
            </p>
            {meetings.length === 0 ? (
              <p>No meetings yet.</p>
            ) : (
              meetings.map((m) => (
                <div key={m.id} className="dashboard-card">
                  <p>
                    <strong>Meeting #{m.meeting_number ?? m.id}</strong> — {formatDisplayDate(m.date)}
                  </p>
                  <div className="table-actions">
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => navigate(`/iaec/meetings/${m.id}`)}
                    >
                      View meeting
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm btn-secondary"
                      disabled={downloadingMeetingDoc === `${m.id}:attendance`}
                      onClick={() =>
                        void handleDownloadMeetingDocument(
                          m.id,
                          String(m.meeting_number ?? m.id),
                          "attendance",
                        )
                      }
                    >
                      {downloadingMeetingDoc === `${m.id}:attendance`
                        ? "Preparing…"
                        : "Attendance sheet"}
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm btn-secondary"
                      disabled={downloadingMeetingDoc === `${m.id}:agenda`}
                      onClick={() =>
                        void handleDownloadMeetingDocument(
                          m.id,
                          String(m.meeting_number ?? m.id),
                          "agenda",
                        )
                      }
                    >
                      {downloadingMeetingDoc === `${m.id}:agenda` ? "Preparing…" : "Meeting agenda"}
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm btn-secondary"
                      disabled={downloadingMeetingDoc === `${m.id}:excel`}
                      onClick={() =>
                        void handleDownloadMeetingDocument(
                          m.id,
                          String(m.meeting_number ?? m.id),
                          "excel",
                        )
                      }
                    >
                      {downloadingMeetingDoc === `${m.id}:excel`
                        ? "Preparing…"
                        : "Excel summary"}
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm btn-secondary"
                      disabled={downloadingMeetingId === m.id}
                      onClick={() =>
                        void handleDownloadMeetingSummary(
                          m.id,
                          String(m.meeting_number ?? m.id),
                        )
                      }
                    >
                      {downloadingMeetingId === m.id ? "Downloading…" : "Download summary PDF"}
                    </button>
                  </div>
                </div>
              ))
            )}
          </section>
        </>
      )}

      {zipModalOpen ? (
        <div className="modal-overlay" onClick={() => !zipSending && setZipModalOpen(false)}>
          <div
            className="modal-panel"
            role="dialog"
            aria-labelledby="email-zip-title"
            onClick={(event) => event.stopPropagation()}
          >
            <header className="modal-header">
              <div>
                <h3 id="email-zip-title">Email submitted Form B ZIP to IAEC members</h3>
                <p>
                  Includes {zipTargetCount} submitted protocol(s) + index PDF. Incomplete drafts are
                  automatically excluded. Large ZIPs (&gt;18 MB) are automatically split into
                  multiple Part emails.
                </p>
              </div>
              <button
                type="button"
                className="btn-secondary btn-small"
                disabled={zipSending}
                onClick={() => setZipModalOpen(false)}
              >
                Close
              </button>
            </header>

            <div className="modal-body form-grid">
              <label className="full-width">
                IAEC member email addresses (comma-separated)
                <textarea
                  rows={3}
                  value={zipRecipientText}
                  onChange={(e) => setZipRecipientText(e.target.value)}
                  placeholder="chair@lmcp.ac.in, nominee@example.org, vet@example.org"
                />
                <span className="field-help">
                  Pre-filled from{" "}
                  <button
                    type="button"
                    className="btn-link"
                    onClick={() => navigate("/iaec/members")}
                  >
                    IAEC members
                  </button>{" "}
                  (and <code>IAEC_MEMBER_EMAILS</code>). You can edit the list for this send.
                </span>
              </label>
              <label className="full-width">
                Subject (optional)
                <input
                  value={zipSubject}
                  onChange={(e) => setZipSubject(e.target.value)}
                  placeholder="Leave blank for automatic IAEC subject with count and date"
                />
              </label>
              <label className="full-width">
                Note for IAEC members (optional)
                <textarea
                  rows={3}
                  value={zipNote}
                  onChange={(e) => setZipNote(e.target.value)}
                  placeholder="e.g. Please review before Tuesday's IAEC meeting at 11:00 AM."
                />
              </label>
              {zipError ? <p className="error-text full-width">{zipError}</p> : null}
              <div className="modal-actions full-width">
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={zipSending}
                  onClick={() => setZipModalOpen(false)}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="btn"
                  disabled={zipSending}
                  onClick={() => void handleSendSubmittedZipEmail()}
                >
                  {zipSending ? "Creating ZIP & emailing…" : `Send ZIP (${zipTargetCount} protocol(s))`}
                </button>
              </div>
            </div>
          </div>
        </div>
      ) : null}

      {decisionRow ? (
        <div className="modal-overlay" onClick={closeDecisionPanel}>
          <div
            className="modal-panel"
            role="dialog"
            aria-labelledby="record-decision-title"
            onClick={(event) => event.stopPropagation()}
          >
            <header className="modal-header">
              <div>
                <h3 id="record-decision-title">
                  {decisionRow.decision ? "Edit decision" : "Record decision"} — Form B #
                  {decisionRow.form_b_id}
                </h3>
                <p>
                  {decisionRow.project_title} · Meeting{" "}
                  {decisionRow.meeting_number ?? decisionRow.meeting_id}
                </p>
              </div>
              <button type="button" className="btn-secondary btn-small" onClick={closeDecisionPanel}>
                Close
              </button>
            </header>

            <div className="modal-body form-grid">
              <label>
                Decision
                <select
                  value={decisionValue}
                  onChange={(e) => setDecisionValue(e.target.value as FormBMeetingDecisionValue)}
                >
                  <option value="approved">Approved</option>
                  <option value="approved_with_revisions">Approved with revisions</option>
                  <option value="rejected">Rejected</option>
                  <option value="animal_count_amended">Animal count amended</option>
                </select>
              </label>
              {decisionValue === "animal_count_amended" ? (
                <label>
                  Approved animal count
                  <input
                    type="number"
                    min={1}
                    value={approvedAnimalCount}
                    onChange={(e) => setApprovedAnimalCount(e.target.value)}
                  />
                </label>
              ) : null}
              <label className="full-width">
                Remarks
                <textarea
                  rows={3}
                  value={decisionRemarks}
                  onChange={(e) => setDecisionRemarks(e.target.value)}
                />
              </label>
              {decisionError ? (
                <p className="error-text full-width">{decisionError}</p>
              ) : null}
              <div className="modal-actions full-width">
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={closeDecisionPanel}
                  disabled={isSavingDecision}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={() => void handleSaveDecision()}
                  disabled={isSavingDecision}
                >
                  {isSavingDecision ? "Saving…" : "Save decision"}
                </button>
              </div>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}

import { useEffect, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { apiClient } from "../../api/client";
import {
  downloadMeetingReviewPackZip,
  downloadScheduleVPdf,
  finalizeFormBApproval,
  saveMeetingAttendance,
  sendFormBMeetingInvitation,
  sendMeetingIaecReviewPacks,
  updateMeeting,
} from "../../api/iaecApi";
import { formatDisplayDate } from "../../utils/dateFormat";
import { getApiErrorMessage } from "../../api/errors";
import type {
  IAECAgendaDiscussions,
  IAECMeetingAgendaItem,
  IAECMeetingAttendanceRecord,
} from "../../api/types";

const APPROVED_DECISIONS = ["approved", "approved_with_revisions", "animal_count_amended"];

function isApprovedDecision(decision: string | null | undefined): boolean {
  return Boolean(decision && APPROVED_DECISIONS.includes(decision));
}

function isProjectApproved(status: string | null | undefined): boolean {
  return (status || "").trim().toLowerCase() === "approved";
}

interface MeetingDetailsResponse {
  meeting: {
    id: number;
    date: string;
    meeting_number?: string | null;
    meeting_time?: string | null;
    venue?: string | null;
    minutes: string;
    minutes_item1?: string;
    minutes_item2?: string;
    agenda_discussions?: IAECAgendaDiscussions | null;
  };
  assigned_projects: Array<{
    project_id: number;
    form_b_id: number;
    title: string;
    investigator_name: string;
    status?: string | null;
    protocol_number?: string | null;
    decision?: string | null;
    decision_remarks?: string | null;
  }>;
  attendance: IAECMeetingAttendanceRecord[];
  agenda_items?: IAECMeetingAgendaItem[];
  approval_table?: Array<{
    project_id: string;
    project_title: string;
    investigators: string;
    animals_requested: number | null;
    animals_approved: number | null;
    remarks: string;
  }>;
}

const EMPTY_DISCUSSIONS: IAECAgendaDiscussions = { item1: "", item2: {}, protocols: {} };

function splitAgendaPoints(text: string): string[] {
  const points = text
    .split(/\r?\n/)
    .map((line) => line.trim().replace(/^(\d+[.):]\s+|[-*•]\s+)/, "").trim())
    .filter(Boolean);
  if (points.length > 0) return points;
  return text.trim() ? [text.trim()] : [];
}

export function IaecMeetingDetails() {
  const { meetingId } = useParams();
  const navigate = useNavigate();

  const [loading, setLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [meeting, setMeeting] = useState<MeetingDetailsResponse["meeting"] | null>(null);
  const [assignedProjects, setAssignedProjects] = useState<
    MeetingDetailsResponse["assigned_projects"]
  >([]);
  const [approvalTable, setApprovalTable] = useState<
    NonNullable<MeetingDetailsResponse["approval_table"]>
  >([]);
  const [attendance, setAttendance] = useState<IAECMeetingAttendanceRecord[]>([]);
  const [minutesItem1, setMinutesItem1] = useState("");
  const [minutesItem2, setMinutesItem2] = useState("");
  const [item1Agenda, setItem1Agenda] = useState("");
  const [discussions, setDiscussions] = useState<IAECAgendaDiscussions>(EMPTY_DISCUSSIONS);
  const [savingMinutes, setSavingMinutes] = useState(false);
  const [savingAttendance, setSavingAttendance] = useState(false);
  const [downloadingScheduleV, setDownloadingScheduleV] = useState(false);
  const [downloadingZip, setDownloadingZip] = useState(false);
  const [sendingMemberPacks, setSendingMemberPacks] = useState(false);
  const [sendingInvitationId, setSendingInvitationId] = useState<number | null>(null);
  const [finalizingApprovalId, setFinalizingApprovalId] = useState<number | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);

  async function loadMeetingDetails() {
    if (!meetingId) return;
    try {
      const { data } = await apiClient.get<MeetingDetailsResponse>(
        `/iaec/meeting/${meetingId}/details`,
      );
      setMeeting(data.meeting);
      setAssignedProjects(data.assigned_projects);
      setApprovalTable(data.approval_table ?? []);
      setAttendance(data.attendance ?? []);
      setMinutesItem1(data.meeting.minutes_item1 ?? "");
      setMinutesItem2(data.meeting.minutes_item2 ?? data.meeting.minutes ?? "");
      const loadedItem1 = data.agenda_items?.find((item) => item.section === "item1");
      setItem1Agenda(loadedItem1?.agenda || data.meeting.minutes_item1 || "");
      setDiscussions({
        item1: data.meeting.agenda_discussions?.item1 ?? loadedItem1?.discussion ?? "",
        item2: data.meeting.agenda_discussions?.item2 ?? {},
        protocols: data.meeting.agenda_discussions?.protocols ?? {},
      });
    } catch (error) {
      setErrorMessage(getApiErrorMessage(error));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadMeetingDetails();
  }, [meetingId]);

  async function handleSaveMinutes() {
    if (!meetingId) return;
    setSavingMinutes(true);
    setActionMessage(null);
    try {
      await updateMeeting(Number(meetingId), {
        minutes_item1: minutesItem1,
        minutes_item2: minutesItem2,
        minutes: minutesItem2,
        agenda_discussions: discussions,
      });
      setActionMessage("Agenda and discussion saved.");
      await loadMeetingDetails();
    } catch (error) {
      setActionMessage(getApiErrorMessage(error));
    } finally {
      setSavingMinutes(false);
    }
  }

  async function handleSaveAttendance() {
    if (!meetingId) return;
    setSavingAttendance(true);
    setActionMessage(null);
    try {
      const saved = await saveMeetingAttendance(
        Number(meetingId),
        attendance.map((row) => ({ member_id: row.member_id, present: row.present })),
      );
      setAttendance(saved);
      setActionMessage("Attendance saved.");
    } catch (error) {
      setActionMessage(getApiErrorMessage(error));
    } finally {
      setSavingAttendance(false);
    }
  }

  async function handleDownloadScheduleV() {
    if (!meetingId) return;
    setDownloadingScheduleV(true);
    setActionMessage(null);
    try {
      const blob = await downloadScheduleVPdf(Number(meetingId));
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `IAEC_Schedule_V_Meeting_${meeting?.meeting_number ?? meetingId}.pdf`;
      link.click();
      window.URL.revokeObjectURL(url);
      setActionMessage("Schedule V PDF downloaded — collect signatures, then upload to CPCSEA.");
    } catch (error) {
      setActionMessage(getApiErrorMessage(error));
    } finally {
      setDownloadingScheduleV(false);
    }
  }

  async function handleDownloadReviewPackZip() {
    if (!meetingId) return;
    setDownloadingZip(true);
    setActionMessage(null);
    try {
      const blob = await downloadMeetingReviewPackZip(Number(meetingId));
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `IAEC_Meeting_${meeting?.meeting_number ?? meetingId}_Review_Pack.zip`;
      link.click();
      window.URL.revokeObjectURL(url);
      setActionMessage("Meeting review pack ZIP downloaded.");
    } catch (error) {
      setActionMessage(getApiErrorMessage(error));
    } finally {
      setDownloadingZip(false);
    }
  }

  async function handleEmailIaecReviewPacks() {
    if (!meetingId) return;
    if (
      !window.confirm(
        "Create a ZIP of the meeting agenda plus all submitted Form B review packs assigned to this meeting and email it to all IAEC members?",
      )
    ) {
      return;
    }
    setSendingMemberPacks(true);
    setActionMessage(null);
    try {
      const result = await sendMeetingIaecReviewPacks(Number(meetingId));
      const queuedMessage = `Review pack ZIP email queued for ${result.sent_to.join(", ")} — ${result.protocol_count} submitted protocol(s). Building the PDFs can take a few minutes.`;
      setActionMessage(queuedMessage);
      window.alert(queuedMessage);
    } catch (error) {
      setActionMessage(getApiErrorMessage(error));
    } finally {
      setSendingMemberPacks(false);
    }
  }

  async function handleSendInvitation(formBId: number, projectTitle: string) {
    if (!window.confirm(`Send meeting invitation email for "${projectTitle}"?`)) return;

    setSendingInvitationId(formBId);
    setActionMessage(null);
    try {
      const result = await sendFormBMeetingInvitation(formBId);
      setActionMessage(
        `Invitation sent to ${result.sent_to}. Protocol number: ${result.protocol_number}`,
      );
      await loadMeetingDetails();
    } catch (error) {
      setActionMessage(getApiErrorMessage(error));
    } finally {
      setSendingInvitationId(null);
    }
  }

  async function handleFinalizeApproval(formBId: number, projectTitle: string) {
    if (
      !window.confirm(
        `Finalize IAEC approval for "${projectTitle}"? The investigator will be able to plan experiment groups and request animals.`,
      )
    ) {
      return;
    }

    setFinalizingApprovalId(formBId);
    setActionMessage(null);
    try {
      const result = await finalizeFormBApproval(formBId);
      setActionMessage(
        `Approval finalized for ${projectTitle}. Protocol ${result.protocol_number}; project status ${result.project_status}.`,
      );
      await loadMeetingDetails();
    } catch (error) {
      setActionMessage(getApiErrorMessage(error));
    } finally {
      setFinalizingApprovalId(null);
    }
  }

  if (loading) {
    return (
      <div className="page-card">
        <p>Loading meeting details...</p>
      </div>
    );
  }

  if (!meeting) {
    return (
      <div className="page-card">
        <p className="error-text">{errorMessage ?? "Failed to load meeting."}</p>
      </div>
    );
  }

  return (
    <div className="page-card">
      <header className="section-header">
        <h2>IAEC Meeting Details</h2>
        <p>
          Meeting {meeting.meeting_number || meeting.id} on {formatDisplayDate(meeting.date)}
          {meeting.meeting_time ? ` at ${meeting.meeting_time}` : ""}
          {meeting.venue ? ` — ${meeting.venue}` : ""}
        </p>
      </header>

      {errorMessage ? <p className="error-text">{errorMessage}</p> : null}
      {actionMessage ? <p className="muted-text">{actionMessage}</p> : null}

      <section className="dashboard-section">
        <h3>Schedule V minutes (same-day draft)</h3>
        <p className="field-help">
          Keep the agenda text, add discussion for each agenda item, confirm attendance, record
          protocol decisions, then download the PDF for signatures. Upload the signed copy to
          CPCSEA within 15 days.
        </p>
        <label className="full-width">
          Item 1 — Confirmation of previous minutes
          <textarea
            rows={3}
            value={minutesItem1}
            onChange={(e) => setMinutesItem1(e.target.value)}
            placeholder="Leave blank to auto-generate from the prior meeting on export."
          />
        </label>
        <label className="full-width">
          Item 2 — Other agenda
          <textarea
            rows={5}
            value={minutesItem2}
            onChange={(e) => setMinutesItem2(e.target.value)}
            placeholder="Enter one agenda point per line."
          />
        </label>

        <div className="agenda-minutes">
          <h4>Discussion for each agenda item</h4>
          <article className="agenda-minutes-item">
            <h5>Item 1 — Confirmation of previous minutes</h5>
            <p className="muted-text">{minutesItem1.trim() || item1Agenda}</p>
            <label>
              Discussion
              <textarea
                rows={3}
                value={discussions.item1}
                onChange={(e) =>
                  setDiscussions((prev) => ({ ...prev, item1: e.target.value }))
                }
                placeholder="Record the committee discussion and confirmation."
              />
            </label>
          </article>
          {splitAgendaPoints(minutesItem2).map((point, index) => (
            <article className="agenda-minutes-item" key={`item2-${point}`}>
              <h5>
                Item 2.{index + 1} — {point}
              </h5>
              <label>
                Discussion
                <textarea
                  rows={3}
                  value={discussions.item2[point] ?? ""}
                  onChange={(e) =>
                    setDiscussions((prev) => ({
                      ...prev,
                      item2: { ...prev.item2, [point]: e.target.value },
                    }))
                  }
                  placeholder="Record the discussion and decision for this agenda point."
                />
              </label>
            </article>
          ))}
          {assignedProjects.map((project, index) => (
            <article className="agenda-minutes-item" key={`protocol-${project.form_b_id}`}>
              <h5>
                Item 3.{index + 1} — {project.protocol_number || "Pending"} — {project.title}
              </h5>
              <p className="muted-text">
                Investigator: {project.investigator_name}
                {project.decision ? ` · Decision: ${project.decision.replace(/_/g, " ")}` : ""}
                {project.decision_remarks ? ` · Remarks: ${project.decision_remarks}` : ""}
              </p>
              <label>
                Discussion
                <textarea
                  rows={3}
                  value={discussions.protocols[String(project.form_b_id)] ?? ""}
                  onChange={(e) =>
                    setDiscussions((prev) => ({
                      ...prev,
                      protocols: {
                        ...prev.protocols,
                        [String(project.form_b_id)]: e.target.value,
                      },
                    }))
                  }
                  placeholder="Record the committee discussion for this protocol."
                />
              </label>
            </article>
          ))}
        </div>

        <div className="wizard-actions">
          <button
            type="button"
            className="btn-secondary"
            disabled={savingMinutes}
            onClick={() => void handleSaveMinutes()}
          >
            {savingMinutes ? "Saving…" : "Save agenda and discussion"}
          </button>
          <button
            type="button"
            className="btn-primary"
            disabled={downloadingScheduleV}
            onClick={() => void handleDownloadScheduleV()}
          >
            {downloadingScheduleV ? "Preparing PDF…" : "Download Schedule V PDF"}
          </button>
        </div>
      </section>

      <section className="dashboard-section">
        <h3>Attendance</h3>
        {attendance.length === 0 ? (
          <p>
            No IAEC members configured.{" "}
            <button type="button" className="btn-link" onClick={() => navigate("/iaec/members")}>
              Add IAEC members
            </button>{" "}
            before exporting Schedule V.
          </p>
        ) : (
          <>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Present</th>
                  <th>Name</th>
                  <th>Designation</th>
                </tr>
              </thead>
              <tbody>
                {attendance.map((row) => (
                  <tr key={row.member_id}>
                    <td>
                      <input
                        type="checkbox"
                        checked={row.present}
                        onChange={(e) =>
                          setAttendance((prev) =>
                            prev.map((item) =>
                              item.member_id === row.member_id
                                ? { ...item, present: e.target.checked }
                                : item,
                            ),
                          )
                        }
                      />
                    </td>
                    <td>{row.full_name}</td>
                    <td>{row.designation}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <button
              type="button"
              className="btn-secondary"
              disabled={savingAttendance}
              onClick={() => void handleSaveAttendance()}
            >
              {savingAttendance ? "Saving…" : "Save attendance"}
            </button>
          </>
        )}
      </section>

      <section className="dashboard-section">
        <h3>Project approval table (Item 3)</h3>
        <p className="field-help">
          This table is printed in the Schedule V minutes. Project ID is the IAEC protocol number.
        </p>
        {approvalTable.length === 0 ? (
          <p>No Form B protocols assigned to this meeting.</p>
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th>Project ID</th>
                <th>Project Title</th>
                <th>Name of Investigators</th>
                <th>No. of animals requested</th>
                <th>No. of animals approved by the IAEC</th>
                <th>Remarks</th>
              </tr>
            </thead>
            <tbody>
              {approvalTable.map((row) => (
                <tr key={row.project_id}>
                  <td>{row.project_id}</td>
                  <td>{row.project_title}</td>
                  <td>{row.investigators}</td>
                  <td>{row.animals_requested ?? "—"}</td>
                  <td>{row.animals_approved ?? "—"}</td>
                  <td>{row.remarks || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="dashboard-section">
        <h3>Assigned Form B Projects (Item 3)</h3>
        <p className="field-help">
          Before the meeting, use <strong>Email IAEC review packs (ZIP)</strong> to email committee
          members a ZIP containing the meeting agenda plus one numbered PDF per submitted protocol
          (automatically split across emails if over 18 MB). Use <strong>Send invitation</strong>{" "}
          per row to notify the principal investigator separately.
        </p>
        {assignedProjects.length === 0 ? (
          <p>No Form B protocols assigned to this meeting.</p>
        ) : (
          <>
          <div className="wizard-actions" style={{ marginBottom: "1rem" }}>
            <button
              type="button"
              className="btn-primary"
              disabled={sendingMemberPacks}
              onClick={() => void handleEmailIaecReviewPacks()}
            >
              {sendingMemberPacks ? "Zipping & sending…" : "Email IAEC review packs (ZIP)"}
            </button>
            <button
              type="button"
              className="btn-secondary"
              disabled={downloadingZip}
              onClick={() => void handleDownloadReviewPackZip()}
            >
              {downloadingZip ? "Preparing ZIP…" : "Download review pack ZIP"}
            </button>
          </div>
          <table className="data-table">
            <thead>
              <tr>
                <th>Project</th>
                <th>Investigator</th>
                <th>Status</th>
                <th>Protocol</th>
                <th>Decision</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {assignedProjects.map((project) => (
                <tr key={project.form_b_id}>
                  <td>{project.title}</td>
                  <td>{project.investigator_name}</td>
                  <td>{project.status || "-"}</td>
                  <td>{project.protocol_number || "Pending"}</td>
                  <td>{project.decision || "Pending"}</td>
                  <td>
                    <div className="table-actions">
                      <button
                        type="button"
                        className="btn-small"
                        onClick={() => navigate(`/iaec/project/${project.project_id}/review`)}
                      >
                        Review
                      </button>
                      <button
                        type="button"
                        className="btn-small"
                        disabled={sendingInvitationId === project.form_b_id}
                        onClick={() => void handleSendInvitation(project.form_b_id, project.title)}
                      >
                        {sendingInvitationId === project.form_b_id ? "Sending…" : "Send invitation"}
                      </button>
                      {project.protocol_number &&
                      isApprovedDecision(project.decision) &&
                      !isProjectApproved(project.status) ? (
                        <button
                          type="button"
                          className="btn-small"
                          disabled={finalizingApprovalId === project.form_b_id}
                          onClick={() =>
                            void handleFinalizeApproval(project.form_b_id, project.title)
                          }
                        >
                          {finalizingApprovalId === project.form_b_id
                            ? "Finalizing…"
                            : "Finalize approval"}
                        </button>
                      ) : null}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </>
        )}
      </section>

      <div className="wizard-actions">
        <button type="button" className="btn-secondary" onClick={() => navigate("/iaec-dashboard")}>
          Back to Dashboard
        </button>
        <button type="button" className="btn-secondary" onClick={() => navigate("/iaec/members")}>
          Manage IAEC members
        </button>
      </div>
    </div>
  );
}

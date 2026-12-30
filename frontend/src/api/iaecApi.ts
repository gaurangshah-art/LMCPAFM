import { apiClient } from "./client";
import type {
  IAECProject,
  IAECProjectCreate,
  InvestigatorProjectSummary,
  ExperimentGroup,
  ExperimentGroupCreate,
  ExperimentGroupUpdate,
  ExperimentPlanningStatus,
  ProjectWorkspace,
  ExperimentGroupAssignmentSummary,
  AnimalExperiment,
  AnimalExperimentCreate,
  IAECMeetingRecord,
  IAECMeetingCreate,
  IAECMemberRecord,
  IAECMeetingAttendanceRecord,
  FormBWithMeeting,
  FormBFinalizeApprovalResult,
  FormBMeetingDecisionUpsert,
  IAECApprovalCertificate,
} from "./types";

export async function createProject(payload: IAECProjectCreate): Promise<IAECProject> {
  const { data } = await apiClient.post<IAECProject>("/iaec/project", payload);
  return data;
}

export async function getProjects(): Promise<IAECProject[]> {
  const { data } = await apiClient.get<IAECProject[]>("/iaec/project");
  return data;
}

// ⭐ Investigator dashboard summaries (Form B + project metadata)
export async function getInvestigatorProjectSummaries(
  investigatorId: number,
): Promise<InvestigatorProjectSummary[]> {
  const { data } = await apiClient.get<InvestigatorProjectSummary[]>(
    `/iaec/project/investigator/${investigatorId}`,
  );
  return data;
}

/** @deprecated Use getInvestigatorProjectSummaries for dashboard views. */
export async function getProjectsByInvestigator(
  investigatorId: number,
): Promise<InvestigatorProjectSummary[]> {
  return getInvestigatorProjectSummaries(investigatorId);
}

export async function getProjectCertificate(projectId: number): Promise<IAECApprovalCertificate> {
  const { data } = await apiClient.get<IAECApprovalCertificate>(
    `/iaec/project/${projectId}/certificate`,
  );
  return data;
}

export async function downloadProjectCertificate(projectId: number): Promise<void> {
  const response = await apiClient.get(`/iaec/project/${projectId}/certificate/download`, {
    responseType: "blob",
  });
  const blobUrl = window.URL.createObjectURL(response.data);
  const link = document.createElement("a");
  link.href = blobUrl;
  link.download = `iaec_certificate_${projectId}.pdf`;
  link.click();
  window.URL.revokeObjectURL(blobUrl);
}

export async function uploadSignedProjectCertificate(
  projectId: number,
  file: File,
): Promise<import("./types").ProjectSignedCertificate> {
  const body = new FormData();
  body.append("file", file);
  const { data } = await apiClient.post(`/iaec/project/${projectId}/certificate/signed`, body, {
    timeout: 120000,
  });
  return data;
}

export async function downloadSignedProjectCertificate(
  projectId: number,
  filename: string,
): Promise<void> {
  const response = await apiClient.get(`/iaec/project/${projectId}/certificate/signed/download`, {
    responseType: "blob",
  });
  const blobUrl = window.URL.createObjectURL(response.data);
  const link = document.createElement("a");
  link.href = blobUrl;
  link.download = filename;
  link.click();
  window.URL.revokeObjectURL(blobUrl);
}

export async function createGroup(payload: ExperimentGroupCreate): Promise<ExperimentGroup> {
  const { data } = await apiClient.post<ExperimentGroup>("/iaec/group", payload);
  return data;
}

export async function resyncExperimentGroups(
  projectId: number,
): Promise<import("./types").ExperimentGroupResyncResult> {
  const { data } = await apiClient.post<import("./types").ExperimentGroupResyncResult>(
    `/iaec/project/${projectId}/resync-experiment-groups`,
  );
  return data;
}

export async function getGroupsByProject(projectId: number): Promise<ExperimentGroup[]> {
  const { data } = await apiClient.get<ExperimentGroup[]>(`/iaec/group/${projectId}`);
  return data;
}

export async function getExperimentPlanningStatus(
  projectId: number,
): Promise<ExperimentPlanningStatus> {
  const { data } = await apiClient.get<ExperimentPlanningStatus>(
    `/iaec/project/${projectId}/experiment-planning`,
  );
  return data;
}

export async function getProjectWorkspace(projectId: number): Promise<ProjectWorkspace> {
  const { data } = await apiClient.get<ProjectWorkspace>(`/iaec/project/${projectId}/workspace`);
  return data;
}

export async function assignGroupAnimals(
  groupId: number,
  animalIds: number[],
): Promise<ExperimentGroupAssignmentSummary> {
  const { data } = await apiClient.post<ExperimentGroupAssignmentSummary>(
    `/iaec/group/${groupId}/assign-animals`,
    { animal_ids: animalIds },
  );
  return data;
}

export async function downloadGroupCageLabels(groupId: number): Promise<void> {
  const response = await apiClient.get(`/facility/labels/groups/${groupId}/cages/download`, {
    responseType: "blob",
  });
  const blob = new Blob([response.data], { type: "application/pdf" });
  const url = window.URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `group_cage_labels_${groupId}.pdf`;
  link.click();
  window.URL.revokeObjectURL(url);
}

export async function createIAECExperiment(payload: AnimalExperimentCreate): Promise<AnimalExperiment> {
  const { data } = await apiClient.post<AnimalExperiment>("/iaec/experiment", payload);
  return data;
}

export async function getIAECExperimentsByGroup(groupId: number): Promise<AnimalExperiment[]> {
  const { data } = await apiClient.get<AnimalExperiment[]>(`/iaec/experiment/${groupId}`);
  return data;
}

// -----------------------------
// IAEC PROJECT — FULL CRUD
// -----------------------------

export async function getProjectById(projectId: number): Promise<IAECProject> {
  const { data } = await apiClient.get<IAECProject>(`/iaec/project/${projectId}`);
  return data;
}

export async function updateProject(
  projectId: number,
  payload: Partial<IAECProjectCreate>
): Promise<IAECProject> {
  const { data } = await apiClient.put<IAECProject>(`/iaec/project/${projectId}`, payload);
  return data;
}

export async function deleteProject(projectId: number): Promise<void> {
  await apiClient.delete(`/iaec/project/${projectId}`);
}

// -----------------------------
// IAEC PROJECT — APPROVAL FLOW
// -----------------------------

export async function approveProject(projectId: number): Promise<IAECProject> {
  const { data } = await apiClient.post<IAECProject>(`/iaec/project/${projectId}/approve`);
  return data;
}

export async function rejectProject(projectId: number, reason: string): Promise<IAECProject> {
  const { data } = await apiClient.post<IAECProject>(`/iaec/project/${projectId}/reject`, {
    reason,
  });
  return data;
}

// -----------------------------
// IAEC PROJECT — COMMENTS
// -----------------------------

export async function addProjectComment(
  projectId: number,
  comment: string
): Promise<IAECProject> {
  const { data } = await apiClient.post<IAECProject>(`/iaec/project/${projectId}/comment`, {
    comment,
  });
  return data;
}

// -----------------------------
// EXPERIMENT GROUP — FULL CRUD
// -----------------------------

export async function updateGroup(
  groupId: number,
  payload: ExperimentGroupUpdate,
): Promise<ExperimentGroup> {
  const { data } = await apiClient.patch<ExperimentGroup>(`/iaec/group/${groupId}`, payload);
  return data;
}

export async function deleteGroup(groupId: number): Promise<void> {
  await apiClient.delete(`/iaec/group/${groupId}`);
}

// -----------------------------
// ANIMAL EXPERIMENT — FULL CRUD
// -----------------------------

export async function updateIAECExperiment(
  experimentId: number,
  payload: Partial<AnimalExperimentCreate>
): Promise<AnimalExperiment> {
  const { data } = await apiClient.put<AnimalExperiment>(
    `/iaec/experiment/${experimentId}`,
    payload
  );
  return data;
}

export async function deleteIAECExperiment(experimentId: number): Promise<void> {
  await apiClient.delete(`/iaec/experiment/${experimentId}`);
}

// -----------------------------
// IAEC MEETINGS
// -----------------------------

export async function getMeetings(): Promise<IAECMeetingRecord[]> {
  const { data } = await apiClient.get<IAECMeetingRecord[]>("/iaec/meeting");
  return data;
}

export async function createMeeting(payload: IAECMeetingCreate): Promise<IAECMeetingRecord> {
  const { data } = await apiClient.post<IAECMeetingRecord>("/iaec/meeting", payload);
  return data;
}

// -----------------------------
// FORM B — IAEC MEETING WORKFLOW
// -----------------------------

export async function getFormBWithMeeting(): Promise<FormBWithMeeting[]> {
  const { data } = await apiClient.get<FormBWithMeeting[]>("/iaec/form-b-with-meeting");
  return data;
}

export async function assignFormBMeeting(
  formBId: number,
  meetingId: number | null
): Promise<void> {
  await apiClient.patch(`/iaec/form-b/${formBId}/meeting`, { meeting_id: meetingId });
}

export async function generateFormBProtocolNumber(formBId: number): Promise<{ protocol_number: string }> {
  const { data } = await apiClient.post<{ protocol_number: string }>(
    `/iaec/form-b/${formBId}/protocol-number`
  );
  return data;
}

export async function finalizeFormBApproval(formBId: number): Promise<FormBFinalizeApprovalResult> {
  const { data } = await apiClient.post<FormBFinalizeApprovalResult>(
    `/iaec/form-b/${formBId}/finalize-approval`,
  );
  return data;
}

export async function upsertFormBMeetingDecision(
  formBId: number,
  payload: FormBMeetingDecisionUpsert
): Promise<void> {
  await apiClient.put(`/iaec/form-b/${formBId}/decision`, payload);
}

export async function sendFormBMeetingInvitation(
  formBId: number,
): Promise<{ ok: boolean; sent_to: string; protocol_number: string }> {
  const { data } = await apiClient.post<{ ok: boolean; sent_to: string; protocol_number: string }>(
    `/iaec/form-b/${formBId}/send-meeting-invitation/sync`,
    undefined,
    { timeout: 120000 },
  );
  return data;
}

export async function downloadMeetingSummaryPdf(meetingId: number): Promise<Blob> {
  const { data } = await apiClient.get(`/iaec/meeting/${meetingId}/summary/download`, {
    responseType: "blob",
  });
  return data;
}

export async function downloadMeetingAttendanceSheet(meetingId: number): Promise<Blob> {
  const { data } = await apiClient.get(`/iaec/meeting/${meetingId}/attendance-sheet/download`, {
    responseType: "blob",
  });
  return data;
}

export async function downloadMeetingAgendaPdf(meetingId: number): Promise<Blob> {
  const { data } = await apiClient.get(`/iaec/meeting/${meetingId}/agenda/download`, {
    responseType: "blob",
  });
  return data;
}

export async function downloadMeetingFormBExcel(meetingId: number): Promise<Blob> {
  const { data } = await apiClient.get(`/iaec/meeting/${meetingId}/form-b-summary/xlsx`, {
    responseType: "blob",
  });
  return data;
}

export async function downloadScheduleVPdf(meetingId: number): Promise<Blob> {
  const { data } = await apiClient.get(`/iaec/meeting/${meetingId}/schedule-v/download`, {
    responseType: "blob",
  });
  return data;
}

export interface IaecReviewPackSendResult {
  ok: boolean;
  queued?: boolean;
  sent_to: string[];
  attachment_count: number;
  email_count?: number;
  protocol_count: number;
  protocols: string[];
  total_bytes?: number;
}

export async function sendMeetingIaecReviewPacks(
  meetingId: number,
  payload?: { recipient_emails?: string[]; note?: string },
): Promise<IaecReviewPackSendResult> {
  const { data } = await apiClient.post<IaecReviewPackSendResult>(
    `/iaec/meeting/${meetingId}/send-member-review-packs`,
    payload ?? {},
    { timeout: 30000 },
  );
  return data;
}

export async function downloadMeetingReviewPackZip(meetingId: number): Promise<Blob> {
  const { data } = await apiClient.get(`/iaec/meeting/${meetingId}/review-pack-zip/download`, {
    responseType: "blob",
    timeout: 300000,
  });
  return data;
}

export async function downloadSubmittedProtocolsZip(formBIds?: number[]): Promise<Blob> {
  const params =
    formBIds && formBIds.length > 0 ? { form_b_ids: formBIds.join(",") } : undefined;
  const { data } = await apiClient.get("/iaec/submitted-protocols/zip/download", {
    params,
    responseType: "blob",
    timeout: 300000,
  });
  return data;
}

export async function sendSubmittedProtocolsZipEmail(payload?: {
  form_b_ids?: number[];
  meeting_id?: number;
  recipient_emails?: string[];
  subject?: string;
  note?: string;
}): Promise<IaecReviewPackSendResult> {
  const { data } = await apiClient.post<IaecReviewPackSendResult>(
    "/iaec/submitted-protocols/send-zip",
    payload ?? {},
    { timeout: 30000 },
  );
  return data;
}

export async function getSubmittedProtocolsZipEmailStatus(): Promise<{
  state: string;
  message: string;
  sent_to: string[];
  protocol_count: number;
  email_count: number;
}> {
  const { data } = await apiClient.get<{
    state: string;
    message: string;
    sent_to: string[];
    protocol_count: number;
    email_count: number;
  }>("/iaec/submitted-protocols/send-zip/status");
  return data;
}

export async function getIaecMemberEmails(): Promise<string[]> {
  const { data } = await apiClient.get<{ emails: string[] }>("/iaec/member-emails");
  return data.emails ?? [];
}

export async function downloadFormBReviewPackPdf(projectId: number): Promise<Blob> {
  const { data } = await apiClient.get(
    `/iaec/project/${projectId}/form-b/review-pack/download`,
    { responseType: "blob" },
  );
  return data;
}

export async function updateMeeting(
  meetingId: number,
  payload: {
    minutes?: string;
    minutes_item1?: string;
    minutes_item2?: string;
    agenda_discussions?: IAECMeetingRecord["agenda_discussions"];
  },
): Promise<IAECMeetingRecord> {
  const { data } = await apiClient.patch<IAECMeetingRecord>(
    `/iaec/meeting/${meetingId}`,
    payload,
  );
  return data;
}

export async function saveMeetingAttendance(
  meetingId: number,
  entries: Array<{ member_id: number; present: boolean }>,
): Promise<IAECMeetingAttendanceRecord[]> {
  const { data } = await apiClient.put<IAECMeetingAttendanceRecord[]>(
    `/iaec/meeting/${meetingId}/attendance`,
    entries,
  );
  return data;
}

export async function getIaecMembers(activeOnly = false): Promise<IAECMemberRecord[]> {
  const { data } = await apiClient.get<IAECMemberRecord[]>("/iaec/members", {
    params: { active_only: activeOnly },
  });
  return data;
}

export async function createIaecMember(payload: {
  full_name: string;
  designation: string;
  email?: string | null;
  display_order?: number;
}): Promise<IAECMemberRecord> {
  const { data } = await apiClient.post<IAECMemberRecord>("/iaec/members", payload);
  return data;
}

export async function updateIaecMember(
  memberId: number,
  payload: Partial<{
    full_name: string;
    designation: string;
    email: string | null;
    display_order: number;
    active: boolean;
  }>,
): Promise<IAECMemberRecord> {
  const { data } = await apiClient.patch<IAECMemberRecord>(
    `/iaec/members/${memberId}`,
    payload,
  );
  return data;
}

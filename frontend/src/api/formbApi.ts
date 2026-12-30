import { apiClient } from "./client";
import {
  clearStoredFormBId,
  readStoredFormBId,
  storeFormBId,
  FORM_B_ID_STORAGE_KEY,
} from "../utils/formBStorage";

export { clearStoredFormBId, readStoredFormBId, storeFormBId, FORM_B_ID_STORAGE_KEY };

export interface FormBDetails {
  id: number;
  protocol_number: string | null;
  title: string;
  principal_investigator: string | null;
  purpose: string | null;
  approval_date: string | null;
}

export async function getFormBDetails(protocolId: number): Promise<FormBDetails> {
  const { data } = await apiClient.get<{
    id: number;
    protocol_number?: string | null;
    title: string;
    principal_investigator?: string | null;
    purpose?: string | null;
    approval_date?: string | null;
  }>(`/iaec/project/${protocolId}`);

  return {
    id: data.id,
    protocol_number: data.protocol_number ?? null,
    title: data.title,
    principal_investigator: data.principal_investigator ?? null,
    purpose: data.purpose ?? null,
    approval_date: data.approval_date ?? null,
  };
}

export interface FormBStep1Autofill {
  establishment_name: string | null;
  establishment_address: string | null;
  registration_number: string | null;
  registration_date: string | null;
  animal_housing_location: string | null;
  experiment_location: string | null;
  principal_investigator: string;
  designation: string | null;
  department: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  qualifications: string | null;
  experience: string | null;
  profile_complete: boolean;
}

export interface FormBStartResponse {
  id: number;
  project_id: number;
}

export interface FormBCopySource {
  form_b_id: number;
  project_id: number;
  title: string;
  protocol_number?: string | null;
  submitted_at?: string | null;
  status?: string | null;
}

export interface FormBCopyResult extends FormBStartResponse {
  source_form_b_id: number;
  source_protocol_number?: string | null;
  attachments_not_copied: boolean;
  funding_proof_not_copied: boolean;
}

export interface FormBStep1Payload {
  form_b_id: number;
  principal_investigator: string;
  designation: string;
  department: string;
  contact_email: string;
  contact_phone: string;
  qualifications: string;
  experience: string;
  research_type: string;
}

export interface FormBStep2Payload {
  form_b_id: number;
  title: string;
  duration_months: number;
  proposed_start_date: string;
  proposed_completion_date: string;
  funding_agency: string;
  funding_address: string;
  funding_proof_references: string[];
  summary: string;
  objectives: string;
  expected_outcomes: string;
  study_plan_annexure_reference: string;
}

export interface FormBYearWiseCountEntry {
  year: string;
  count: number;
}

export interface FormBAnimalRequirementEntry {
  species: string;
  strain: string;
  sex: string;
  age: string;
  weight: string;
  number_required: number;
  source: string;
  justification: string;
  year_wise_breakup: FormBYearWiseCountEntry[];
  days_housed: number;
  breeder_name: string;
  breeder_address: string;
  breeder_registration_number: string;
}

export interface FormBStep3Payload {
  form_b_id: number;
  why_animal_necessary: string;
  in_vitro_study_details: string;
  why_species_selected: string;
  why_number_essential: string;
  similar_experiments_in_establishment: string;
  justify_new_experiment: string;
  similar_experiments_elsewhere: string;
  requirements: FormBAnimalRequirementEntry[];
}

export interface FormBStep4Payload {
  form_b_id: number;
  procedure_description: string;
  injection_substances: string;
  injection_doses: string;
  injection_sites: string;
  injection_volumes: string;
  blood_withdrawal_volumes: string;
  blood_withdrawal_sites: string;
  radiation_dosage_schedule: string;
  compound_nce_details: string;
  pain_category: string;
  anaesthesia: string;
  analgesia: string;
  prohibit_analgesic_anesthetic: string;
  prohibit_analgesic_justification: string;
  survival_surgery: string;
  surgical_procedures: string;
  surgical_personnel: string;
  post_operative_care: string;
  repeat_surgery_justification: string;
  euthanasia_method: string;
  alternatives_considered: string;
  rationale_3rs: string;
}

export interface FormBStep5Payload {
  form_b_id: number;
  housing_conditions: string;
  special_requirements: string;
  feeding: string;
  environmental_enrichment: string;
  animal_transportation_methods: string;
  scope_for_reuse: string;
  rehabilitation_details: string;
  carcass_disposal_method: string;
}

export interface FormBAuthorizedPersonnelEntry {
  name: string;
  designation: string;
  department: string;
  telephone: string;
  email: string;
  experience: string;
}

export interface FormBStep6Payload {
  form_b_id: number;
  authorized_personnel: FormBAuthorizedPersonnelEntry[];
  training_level: string;
  training_details: string;
  competency_certification: string;
}

export interface FormBStep7Payload {
  form_b_id: number;
  hazardous_agents_used: string;
  hazardous_agent_details: string;
  aerb_approval_reference: string;
  ibsc_approval_reference: string;
  rcgm_approval_reference: string;
  other_hazardous_reference: string;
  cpcsea_adherence: string;
  iaec_history: string;
  safety_measures: string;
  endpoint_criteria: string;
  declaration_not_duplicative: boolean;
  declaration_qualified: boolean;
  declaration_no_alternative: boolean;
  declaration_iaec_approval_for_changes: boolean;
  declaration_scientific_review: boolean;
  declaration_hazardous_certificates: boolean;
  declaration_form_d_records: boolean;
  declaration_no_start_before_approval: boolean;
  declaration_rehabilitation: boolean;
  declaration_signature_name: string;
  declaration_date: string;
  declaration_place: string;
}

export type FormBAttachmentCategory =
  | "funding_proof"
  | "study_plan_annexure"
  | "aerb_certificate"
  | "ibsc_certificate"
  | "rcgm_certificate"
  | "other_hazardous_certificate";

export interface FormBAttachmentRecord {
  id: number;
  form_b_id: number;
  category: FormBAttachmentCategory;
  original_filename: string;
  content_type: string | null;
  file_size: number;
  uploaded_at: string;
}

export async function listFormBAttachments(formBId: number): Promise<FormBAttachmentRecord[]> {
  const { data } = await apiClient.get<FormBAttachmentRecord[]>(`/formb/${formBId}/attachments`);
  return data;
}

export async function uploadFormBAttachment(
  formBId: number,
  category: FormBAttachmentCategory,
  file: File,
): Promise<FormBAttachmentRecord> {
  const body = new FormData();
  body.append("file", file);
  const { data } = await apiClient.post<FormBAttachmentRecord>(
    `/formb/${formBId}/attachments?category=${encodeURIComponent(category)}`,
    body,
    {
      timeout: 120000,
    },
  );
  return data;
}

export async function deleteFormBAttachment(formBId: number, attachmentId: number): Promise<void> {
  await apiClient.delete(`/formb/${formBId}/attachments/${attachmentId}`);
}

export async function downloadFormBAttachment(
  formBId: number,
  attachmentId: number,
  filename: string,
): Promise<void> {
  const response = await apiClient.get(`/formb/${formBId}/attachments/${attachmentId}`, {
    responseType: "blob",
  });
  const blobUrl = window.URL.createObjectURL(response.data);
  const link = document.createElement("a");
  link.href = blobUrl;
  link.download = filename;
  link.click();
  window.URL.revokeObjectURL(blobUrl);
}

export interface FormBReviewData {
  form_b_id: number;
  submitted: boolean;
  step1?: Record<string, unknown> | null;
  step2?: Record<string, unknown> | null;
  step2b?: Record<string, unknown> | null;
  step3?: Record<string, unknown> | null;
  step4?: Record<string, unknown> | null;
  step5?: Record<string, unknown> | null;
  step6?: Record<string, unknown> | null;
  step7?: Record<string, unknown> | null;
}

export interface FormBSubmitChecklistItem {
  id: string;
  label: string;
  ok: boolean;
  detail: string;
  fix_route: string;
}

export interface FormBSubmitChecklistData {
  form_b_id: number;
  ready: boolean;
  pending_count: number;
  items: FormBSubmitChecklistItem[];
}

export async function getFormBSubmitChecklist(formBId: number): Promise<FormBSubmitChecklistData> {
  const { data } = await apiClient.get<FormBSubmitChecklistData>(`/formb/${formBId}/submit-checklist`);
  return data;
}

export interface FormBGroupDosingEntry {
  agent_name: string;
  dose: string;
  route: string;
  frequency: string;
  duration: string;
  start_day?: number | null;
  end_day?: number | null;
  volume?: string | null;
  notes?: string | null;
}

export interface FormBGroupEndpointEntry {
  parameter_code: string;
  parameter_name: string;
  schedule_type: string;
  schedule_detail: string;
  method?: string | null;
  notes?: string | null;
}

export interface FormBGroupFateEntry {
  fate_type: string;
  count: number;
  method_or_destination?: string | null;
  timing?: string | null;
}

export interface FormBStudyGroupEntry {
  group_code: string;
  group_name: string;
  role: string;
  animal_count: number;
  species_id?: number | null;
  strain_id?: number | null;
  species_other?: string | null;
  strain_other?: string | null;
  sex?: string | null;
  age?: string | null;
  weight_range?: string | null;
  feeding_diet?: string | null;
  housing_notes?: string | null;
  treatment_summary?: string | null;
  dosing: FormBGroupDosingEntry[];
  fates: FormBGroupFateEntry[];
}

export interface FormBStudyPhaseEntry {
  phase_code: string;
  phase_name: string;
  sequence_order: number;
  objective?: string | null;
  planned_start_date?: string | null;
  planned_duration_weeks?: number | null;
  animal_cap: number;
  contingency_note?: string | null;
  depends_on_sequence_order?: number | null;
  reuse_animals_allowed: boolean;
  endpoints: FormBGroupEndpointEntry[];
  blood_withdrawal_volume?: string;
  blood_withdrawal_site?: string;
  surgical_procedure?: string;
  groups: FormBStudyGroupEntry[];
}

export interface FormBProjectSpeciesStrainPayload {
  enabled: boolean;
  species_id?: number | null;
  strain_id?: number | null;
  species_other?: string | null;
  strain_other?: string | null;
}

export interface FormBStudyPlanHazardProfilePayload {
  uses_special_hazards: "none" | "yes";
}

export interface FormBStudyPlanPayload {
  form_b_id: number;
  design_rationale: string;
  phases: FormBStudyPhaseEntry[];
  animal_rationale?: Record<string, unknown>;
  project_species_strain?: FormBProjectSpeciesStrainPayload | null;
  hazard_profile?: FormBStudyPlanHazardProfilePayload | null;
}

export interface FormBStudyPlanRead {
  form_b_id: number;
  design_rationale: string;
  phases: FormBStudyPhaseEntry[];
  total_animals: number;
  phase_count: number;
  group_count: number;
  animal_rationale?: Record<string, unknown> | null;
  project_species_strain?: FormBProjectSpeciesStrainPayload | null;
  hazard_profile?: FormBStudyPlanHazardProfilePayload | null;
}

export async function getFormBStudyPlan(formBId: number): Promise<FormBStudyPlanRead> {
  const { data } = await apiClient.get<FormBStudyPlanRead>(`/formb/${formBId}/study-plan`);
  return data;
}

export async function saveFormBStudyPlan(
  payload: FormBStudyPlanPayload,
  options?: { draft?: boolean },
): Promise<FormBStudyPlanRead> {
  const { data } = await apiClient.put<FormBStudyPlanRead>(
    `/formb/${payload.form_b_id}/study-plan`,
    payload,
    { params: options?.draft ? { draft: true } : undefined },
  );
  return data;
}

export async function previewStudyPlanAnnexurePdf(formBId: number): Promise<void> {
  const response = await apiClient.get(`/formb/${formBId}/study-plan/annexure.pdf`, {
    responseType: "blob",
  });
  const blobUrl = window.URL.createObjectURL(response.data);
  const link = document.createElement("a");
  link.href = blobUrl;
  link.download = `form_b_${formBId}_annexure_i.pdf`;
  link.click();
  window.URL.revokeObjectURL(blobUrl);
}

export async function getFormBStep1Autofill(): Promise<FormBStep1Autofill> {
  const { data } = await apiClient.get<FormBStep1Autofill>("/formb/autofill/step-1");
  return data;
}

export async function startFormB(forceNew = false): Promise<FormBStartResponse> {
  const { data } = await apiClient.post<FormBStartResponse>("/formb/start", undefined, {
    params: forceNew ? { force_new: true } : undefined,
  });
  return data;
}

export async function getFormBCopySources(): Promise<FormBCopySource[]> {
  const { data } = await apiClient.get<FormBCopySource[]>("/formb/copy-sources");
  return data;
}

export async function copyFormBFromSource(sourceFormBId: number): Promise<FormBCopyResult> {
  const { data } = await apiClient.post<FormBCopyResult>("/formb/copy", {
    source_form_b_id: sourceFormBId,
  });
  return data;
}

export async function saveFormBStep1(payload: FormBStep1Payload): Promise<void> {
  await apiClient.post("/formb/step-1", payload);
}

async function saveFormBStep<T extends { form_b_id: number }>(
  step: string,
  payload: T,
): Promise<void> {
  await apiClient.post(`/formb/${step}`, payload);
}

export async function saveFormBStep2(payload: FormBStep2Payload): Promise<void> {
  await saveFormBStep("step-2", payload);
}

export async function saveFormBStep3(payload: FormBStep3Payload): Promise<void> {
  await saveFormBStep("step-3", payload);
}

export async function saveFormBStep4(payload: FormBStep4Payload): Promise<void> {
  await saveFormBStep("step-4", payload);
}

export async function saveFormBStep5(payload: FormBStep5Payload): Promise<void> {
  await saveFormBStep("step-5", payload);
}

export async function saveFormBStep6(payload: FormBStep6Payload): Promise<void> {
  await saveFormBStep("step-6", payload);
}

export async function saveFormBStep7(payload: FormBStep7Payload): Promise<void> {
  await saveFormBStep("step-7", payload);
}

export async function getFormBReview(formBId: number): Promise<FormBReviewData> {
  const { data } = await apiClient.get<FormBReviewData>(`/formb/${formBId}/review`);
  return data;
}

export async function downloadFormBApplicationPdf(formBId: number): Promise<void> {
  const response = await apiClient.get(`/formb/${formBId}/application.pdf`, {
    responseType: "blob",
    timeout: 120_000,
  });
  const blobUrl = window.URL.createObjectURL(response.data);
  const link = document.createElement("a");
  link.href = blobUrl;
  link.download = `form_b_${formBId}.pdf`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.URL.revokeObjectURL(blobUrl);
}

export async function submitFormB(formBId: number): Promise<void> {
  await apiClient.post("/formb/submit", { form_b_id: formBId });
  clearStoredFormBId();
}

export interface FormBInvestigatorRecord {
  id: number;
  form_b_id: number;
  name: string;
  project_role: string;
  user_id?: number | null;
  investigator_profile_user_id?: number | null;
  investigator_type?: string | null;
  can_view_status: boolean;
  can_view_approval_letters: boolean;
  can_edit_forms: boolean;
  can_submit_form_b: boolean;
}

export interface FormBInvestigatorPayload {
  form_b_id: number;
  name: string;
  project_role: string;
  user_id?: number | null;
  investigator_type?: string | null;
  can_view_status?: boolean;
  can_view_approval_letters?: boolean;
  can_edit_forms?: boolean;
  can_submit_form_b?: boolean;
}

export interface InvestigatorUserSearchResult {
  id: number;
  name: string;
  email: string;
}

export async function listFormBInvestigators(formBId: number): Promise<FormBInvestigatorRecord[]> {
  const { data } = await apiClient.get<FormBInvestigatorRecord[]>(`/formb/${formBId}/investigators`);
  return data;
}

export async function addFormBInvestigator(payload: FormBInvestigatorPayload): Promise<FormBInvestigatorRecord> {
  const { data } = await apiClient.post<FormBInvestigatorRecord>("/formb/investigators", payload);
  return data;
}

export async function removeFormBInvestigator(formBId: number, investigatorId: number): Promise<void> {
  await apiClient.delete(`/formb/${formBId}/investigators/${investigatorId}`);
}

export async function searchInvestigatorUsers(query: string): Promise<InvestigatorUserSearchResult[]> {
  const { data } = await apiClient.get<InvestigatorUserSearchResult[]>("/formb/investigator-users/search", {
    params: { q: query },
  });
  return data;
}

export async function linkFormBInvestigator(
  formBId: number,
  investigatorId: number,
  userId: number,
): Promise<FormBInvestigatorRecord> {
  const { data } = await apiClient.patch<FormBInvestigatorRecord>(
    `/formb/${formBId}/investigators/${investigatorId}`,
    { user_id: userId },
  );
  return data;
}

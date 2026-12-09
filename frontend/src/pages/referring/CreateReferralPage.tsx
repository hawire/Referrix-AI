import { useCallback, useEffect, useMemo, useState, type ChangeEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  BotMessageSquare,
  Building2,
  CheckCircle2,
  ClipboardCheck,
  FileText,
  FileUp,
  Info,
  RefreshCw,
  Save,
  Search,
  Send,
  ShieldCheck,
  X,
} from 'lucide-react';
import { useAuth } from '../../auth/AuthContext';
import {
  downloadDocumentBlob,
  generateDraftDocument,
  listDraftDocuments,
  matchHospitalsForReferral,
  selectDraftDestination,
  submitReferral,
} from '../../api/coordination';
import { extractApiErrorMessage } from '../../api/errors';
import { fetchReferralDraftDetail } from '../../api/extraction';
import {
  createManualReferralDraft,
  extractDocumentIntoReferralDraft,
  fetchActiveReferralSpecialties,
  updateManualReferralDraft,
  type ManualReferralDraftPayload,
  type ReferralSpecialtyOption,
} from '../../api/manualReferrals';
import { FeedbackBanner } from '../../components/common/FeedbackBanner';
import { HospitalMatchingList } from '../../components/coordination/HospitalMatchingList';
import type {
  HospitalMatchCandidate,
  HospitalMatchResponse,
  ReferralDocumentList,
} from '../../types/coordination';
import type {
  ExtractedFieldNode,
  ReferralDraftDetail,
  UrgencyTier,
} from '../../types/extraction';

interface ManualFormState {
  hospital_id: string;
  patient_full_name: string;
  patient_id: string;
  age: string;
  date_of_birth: string;
  sex: string;
  phone_number: string;
  address: string;
  chief_complaint: string;
  presenting_symptoms_text: string;
  symptom_duration: string;
  symptom_onset: string;
  relevant_medical_history_text: string;
  relevant_surgical_history_text: string;
  examination_findings: string;
  clinical_observations: string;
  working_diagnosis: string;
  blood_pressure: string;
  heart_rate: string;
  respiratory_rate: string;
  temperature: string;
  oxygen_saturation: string;
  weight: string;
  height: string;
  laboratory_results_text: string;
  imaging_results_text: string;
  other_investigations_text: string;
  current_medications_text: string;
  known_allergies_text: string;
  treatment_already_provided: string;
  referring_clinician: string;
  referral_reason: string;
  requested_specialty: string;
  requested_department: string;
  requested_service: string;
  required_procedures_text: string;
  required_equipment_text: string;
  urgency_level: UrgencyTier | '';
  relevant_clinical_context: string;
}

const INITIAL_FORM_STATE: ManualFormState = {
  hospital_id: '',
  patient_full_name: '',
  patient_id: '',
  age: '',
  date_of_birth: '',
  sex: '',
  phone_number: '',
  address: '',
  chief_complaint: '',
  presenting_symptoms_text: '',
  symptom_duration: '',
  symptom_onset: '',
  relevant_medical_history_text: '',
  relevant_surgical_history_text: '',
  examination_findings: '',
  clinical_observations: '',
  working_diagnosis: '',
  blood_pressure: '',
  heart_rate: '',
  respiratory_rate: '',
  temperature: '',
  oxygen_saturation: '',
  weight: '',
  height: '',
  laboratory_results_text: '',
  imaging_results_text: '',
  other_investigations_text: '',
  current_medications_text: '',
  known_allergies_text: '',
  treatment_already_provided: '',
  referring_clinician: '',
  referral_reason: '',
  requested_specialty: '',
  requested_department: '',
  requested_service: '',
  required_procedures_text: '',
  required_equipment_text: '',
  urgency_level: 'URGENT',
  relevant_clinical_context: '',
};

function nodeToText(node?: ExtractedFieldNode): string {
  if (!node || node.value === null || node.value === undefined) {
    return '';
  }
  if (Array.isArray(node.value)) {
    return node.value.join(', ');
  }
  if (typeof node.value === 'object') {
    return node.value.original_text || `${node.value.value} ${node.value.unit ?? ''}`.trim();
  }
  return String(node.value);
}

function splitCommaList(raw: string): string[] | null {
  const items = raw
    .split(/[,\n]+/)
    .map((s) => s.trim())
    .filter(Boolean);
  return items.length > 0 ? items : [];
}

function optStr(raw: string): string | null {
  const cleaned = raw.trim();
  return cleaned.length > 0 ? cleaned : null;
}

function hydrateFormFromDraft(draft: ReferralDraftDetail): ManualFormState {
  const sd = draft.structured_data;
  const pid = sd.patient_identification;
  const clin = sd.clinical_presentation;
  const vit = sd.vital_signs;
  const inv = sd.investigations_and_treatment;
  const det = sd.referral_details;

  return {
    hospital_id: draft.referring_hospital_id,
    patient_full_name: nodeToText(pid.patient_full_name),
    patient_id: nodeToText(pid.patient_id),
    age: nodeToText(pid.age),
    date_of_birth: nodeToText(pid.date_of_birth),
    sex: nodeToText(pid.sex),
    phone_number: nodeToText(pid.phone_number),
    address: nodeToText(pid.address),
    chief_complaint: nodeToText(clin.chief_complaint),
    presenting_symptoms_text: nodeToText(clin.presenting_symptoms),
    symptom_duration: nodeToText(clin.symptom_duration),
    symptom_onset: nodeToText(clin.symptom_onset),
    relevant_medical_history_text: nodeToText(clin.relevant_medical_history),
    relevant_surgical_history_text: nodeToText(clin.relevant_surgical_history),
    examination_findings: nodeToText(clin.examination_findings),
    clinical_observations: nodeToText(clin.clinical_observations),
    working_diagnosis: nodeToText(clin.working_diagnosis),
    blood_pressure: nodeToText(vit.blood_pressure),
    heart_rate: nodeToText(vit.heart_rate),
    respiratory_rate: nodeToText(vit.respiratory_rate),
    temperature: nodeToText(vit.temperature),
    oxygen_saturation: nodeToText(vit.oxygen_saturation),
    weight: nodeToText(vit.weight),
    height: nodeToText(vit.height),
    laboratory_results_text: nodeToText(inv.laboratory_results),
    imaging_results_text: nodeToText(inv.imaging_results),
    other_investigations_text: nodeToText(inv.other_investigations),
    current_medications_text: nodeToText(inv.current_medications),
    known_allergies_text: nodeToText(inv.known_allergies),
    treatment_already_provided: nodeToText(inv.treatment_already_provided),
    referring_clinician: nodeToText(det.referring_clinician),
    referral_reason: nodeToText(det.referral_reason),
    requested_specialty: nodeToText(det.requested_specialty) || draft.required_specialty_name || '',
    requested_department: nodeToText(det.requested_department),
    requested_service: nodeToText(det.requested_service),
    required_procedures_text: nodeToText(det.required_procedures),
    required_equipment_text: nodeToText(det.required_equipment),
    urgency_level: (nodeToText(det.urgency_level) as UrgencyTier) || '',
    relevant_clinical_context: nodeToText(det.relevant_clinical_context),
  };
}

function readFileAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = typeof reader.result === 'string' ? reader.result : '';
      const base64 = result.includes(',') ? result.split(',', 2)[1] : result;
      resolve(base64);
    };
    reader.onerror = () => reject(new Error('Unable to read the selected file.'));
    reader.readAsDataURL(file);
  });
}

export function CreateReferralPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialDraftId = searchParams.get('draftId');

  const activeReferringAssignments = useMemo(
    () =>
      (user?.liaison_assignments ?? []).filter(
        (a) => a.is_active && a.liaison_role === 'REFERRING'
      ),
    [user]
  );

  const defaultHospitalId = useMemo(() => {
    const primary = activeReferringAssignments.find((a) => a.is_primary);
    return primary?.hospital_id ?? activeReferringAssignments[0]?.hospital_id ?? user?.primary_hospital_id ?? '';
  }, [activeReferringAssignments, user]);

  const [form, setForm] = useState<ManualFormState>(() => ({
    ...INITIAL_FORM_STATE,
    hospital_id: defaultHospitalId,
  }));
  const [specialties, setSpecialties] = useState<ReferralSpecialtyOption[]>([]);
  const [customSpecialtyMode, setCustomSpecialtyMode] = useState(false);

  const [draft, setDraft] = useState<ReferralDraftDetail | null>(null);
  const [loadingDraft, setLoadingDraft] = useState(Boolean(initialDraftId));
  const [savingDraft, setSavingDraft] = useState(false);
  const [feedback, setFeedback] = useState<{ variant: 'success' | 'error'; message: string } | null>(
    null
  );

  // Optional document upload + AI extraction state (strictly non-blocking)
  const [showDocumentUpload, setShowDocumentUpload] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [extractingDoc, setExtractingDoc] = useState(false);
  const [docExtractionSummary, setDocExtractionSummary] = useState<string | null>(null);
  const [docQuestions, setDocQuestions] = useState<string[]>([]);
  const [docError, setDocError] = useState<string | null>(null);

  // Hospital matching & confirmation state
  const [matchResult, setMatchResult] = useState<HospitalMatchResponse | null>(null);
  const [matchingLoading, setMatchingLoading] = useState(false);
  const [selectingHospitalId, setSelectingHospitalId] = useState<string | null>(null);
  const [selectedCandidate, setSelectedCandidate] = useState<HospitalMatchCandidate | null>(null);

  // Review, A4 PDF & Submission state
  const [reviewOpen, setReviewOpen] = useState(false);
  const [confirmInformation, setConfirmInformation] = useState(false);
  const [submissionNotes, setSubmissionNotes] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [docList, setDocList] = useState<ReferralDocumentList | null>(null);
  const [generatingPdf, setGeneratingPdf] = useState(false);

  useEffect(() => {
    if (!form.hospital_id && defaultHospitalId) {
      setForm((prev) => ({ ...prev, hospital_id: defaultHospitalId }));
    }
  }, [defaultHospitalId, form.hospital_id]);

  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const list = await fetchActiveReferralSpecialties();
        if (active && Array.isArray(list)) {
          setSpecialties(list);
        }
      } catch {
        // Non-blocking: user can still type custom specialty if specialty list fails
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!initialDraftId) {
      return;
    }
    let active = true;
    setLoadingDraft(true);
    void (async () => {
      try {
        const loaded = await fetchReferralDraftDetail(initialDraftId);
        if (!active) {
          return;
        }
        setDraft(loaded);
        setForm(hydrateFormFromDraft(loaded));
        const existingDocs = await listDraftDocuments(loaded.id).catch(() => null);
        if (active && existingDocs) {
          setDocList(existingDocs);
        }
      } catch (err) {
        if (active) {
          setFeedback({
            variant: 'error',
            message: extractApiErrorMessage(err, 'Unable to load saved referral draft.'),
          });
        }
      } finally {
        if (active) {
          setLoadingDraft(false);
        }
      }
    })();
    return () => {
      active = false;
    };
  }, [initialDraftId]);

  const currentHospitalSummary = useMemo(() => {
    const match = activeReferringAssignments.find((a) => a.hospital_id === form.hospital_id);
    return match?.hospital ?? user?.primary_hospital ?? null;
  }, [activeReferringAssignments, form.hospital_id, user]);

  const setField = useCallback(<K extends keyof ManualFormState>(key: K, value: ManualFormState[K]) => {
    setForm((prev) => ({ ...prev, [key]: value }));
  }, []);

  const buildPayload = useCallback((): ManualReferralDraftPayload => {
    return {
      hospital_id: form.hospital_id || null,
      patient_full_name: optStr(form.patient_full_name),
      patient_id: optStr(form.patient_id),
      age: optStr(form.age),
      date_of_birth: optStr(form.date_of_birth),
      sex: optStr(form.sex),
      phone_number: optStr(form.phone_number),
      address: optStr(form.address),
      chief_complaint: optStr(form.chief_complaint),
      presenting_symptoms: splitCommaList(form.presenting_symptoms_text),
      symptom_duration: optStr(form.symptom_duration),
      symptom_onset: optStr(form.symptom_onset),
      relevant_medical_history: splitCommaList(form.relevant_medical_history_text),
      relevant_surgical_history: splitCommaList(form.relevant_surgical_history_text),
      examination_findings: optStr(form.examination_findings),
      clinical_observations: optStr(form.clinical_observations),
      working_diagnosis: optStr(form.working_diagnosis),
      blood_pressure: optStr(form.blood_pressure),
      heart_rate: optStr(form.heart_rate),
      respiratory_rate: optStr(form.respiratory_rate),
      temperature: optStr(form.temperature),
      oxygen_saturation: optStr(form.oxygen_saturation),
      weight: optStr(form.weight),
      height: optStr(form.height),
      laboratory_results: splitCommaList(form.laboratory_results_text),
      imaging_results: splitCommaList(form.imaging_results_text),
      other_investigations: splitCommaList(form.other_investigations_text),
      current_medications: splitCommaList(form.current_medications_text),
      known_allergies: splitCommaList(form.known_allergies_text),
      treatment_already_provided: optStr(form.treatment_already_provided),
      referring_clinician: optStr(form.referring_clinician),
      referral_reason: optStr(form.referral_reason),
      requested_specialty: optStr(form.requested_specialty),
      requested_department: optStr(form.requested_department),
      requested_service: optStr(form.requested_service),
      required_procedures: splitCommaList(form.required_procedures_text),
      required_equipment: splitCommaList(form.required_equipment_text),
      urgency_level: form.urgency_level || null,
      relevant_clinical_context: optStr(form.relevant_clinical_context),
      destination_hospital_id: draft?.destination_hospital_id ?? null,
    };
  }, [draft?.destination_hospital_id, form]);

  const persistDraft = useCallback(async (): Promise<ReferralDraftDetail | null> => {
    setSavingDraft(true);
    setFeedback(null);
    try {
      const payload = buildPayload();
      const saved = draft
        ? await updateManualReferralDraft(draft.id, payload)
        : await createManualReferralDraft(payload);
      setDraft(saved);
      setSearchParams({ draftId: saved.id }, { replace: true });
      return saved;
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to save referral draft.'),
      });
      return null;
    } finally {
      setSavingDraft(false);
    }
  }, [buildPayload, draft, setSearchParams]);

  const handleSaveDraft = async () => {
    const saved = await persistDraft();
    if (saved) {
      setFeedback({
        variant: 'success',
        message: 'Referral draft saved safely. You can continue editing, match hospitals, or review before submitting.',
      });
    }
  };

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    setSelectedFile(e.target.files?.[0] ?? null);
    setDocError(null);
  };

  const handleExtractDocument = async () => {
    if (!selectedFile) {
      setDocError('Select a referral paper or clinical document (.txt, .pdf, .docx, .md, .csv) first.');
      return;
    }
    setExtractingDoc(true);
    setDocError(null);
    setDocExtractionSummary(null);
    setDocQuestions([]);
    try {
      const contentBase64 = await readFileAsBase64(selectedFile);
      const res = await extractDocumentIntoReferralDraft({
        filename: selectedFile.name,
        mime_type: selectedFile.type || null,
        content_base64: contentBase64,
        draft_id: draft?.id ?? null,
        hospital_id: form.hospital_id || null,
      });
      setDraft(res.draft);
      setForm(hydrateFormFromDraft(res.draft));
      setSearchParams({ draftId: res.draft.id }, { replace: true });
      setDocExtractionSummary(res.extracted_summary);
      setDocQuestions(res.clarification_questions);
      if (res.recommended_hospitals) {
        setMatchResult(res.recommended_hospitals);
      }
      setFeedback({
        variant: 'success',
        message: `Optional AI extraction populated fields from "${res.filename}". Review and verify every field below before submitting.`,
      });
    } catch (err) {
      const msg = extractApiErrorMessage(
        err,
        'Optional AI document processing failed or is unconfigured.'
      );
      setDocError(
        `${msg} Manual referral creation remains fully available — continue filling or editing the form below.`
      );
    } finally {
      setExtractingDoc(false);
    }
  };

  const handleFindSuitableHospitals = async () => {
    setMatchingLoading(true);
    setFeedback(null);
    try {
      const saved = await persistDraft();
      if (!saved) {
        return;
      }
      const res = await matchHospitalsForReferral({
        draft_id: saved.id,
        include_unsuitable: true,
      });
      setMatchResult(res);
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to evaluate suitable receiving hospitals.'),
      });
    } finally {
      setMatchingLoading(false);
    }
  };

  const handleSelectHospital = async (candidate: HospitalMatchCandidate) => {
    if (!draft) {
      return;
    }
    setSelectingHospitalId(candidate.hospital.id);
    setFeedback(null);
    try {
      await selectDraftDestination(draft.id, candidate.hospital.id);
      setSelectedCandidate(candidate);
      setDraft((prev) =>
        prev ? { ...prev, destination_hospital_id: candidate.hospital.id } : prev
      );
      setFeedback({
        variant: 'success',
        message: `Destination confirmed as ${candidate.hospital.name} (${candidate.hospital.code}). Review and submit when ready.`,
      });
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to confirm destination hospital.'),
      });
    } finally {
      setSelectingHospitalId(null);
    }
  };

  const validateRequiredFormFields = (): string | null => {
    const missing: string[] = [];
    if (!form.patient_full_name.trim() && !form.patient_id.trim()) {
      missing.push('Patient Full Name or Patient ID');
    }
    if (!form.chief_complaint.trim()) {
      missing.push('Presenting Complaint');
    }
    if (!form.requested_specialty.trim()) {
      missing.push('Required Medical Specialty');
    }
    if (!form.urgency_level) {
      missing.push('Urgency Level');
    }
    if (!form.referral_reason.trim()) {
      missing.push('Referral Reason');
    }
    if (missing.length > 0) {
      return `Complete required fields before reviewing/submitting: ${missing.join(', ')}.`;
    }
    return null;
  };

  const handleOpenReview = async () => {
    const validationErr = validateRequiredFormFields();
    if (validationErr) {
      setFeedback({ variant: 'error', message: validationErr });
      return;
    }
    const saved = await persistDraft();
    if (!saved) {
      return;
    }
    if (!saved.destination_hospital_id) {
      setFeedback({
        variant: 'error',
        message: 'Select and confirm a receiving hospital using "Find Suitable Hospitals" before submitting.',
      });
      return;
    }
    setReviewOpen(true);
  };

  const handleGeneratePdf = async () => {
    if (!draft) {
      return;
    }
    setGeneratingPdf(true);
    try {
      await generateDraftDocument(draft.id);
      const updated = await listDraftDocuments(draft.id);
      setDocList(updated);
      setFeedback({
        variant: 'success',
        message: 'Institutional A4 PDF referral packet generated and attached to this draft.',
      });
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Failed to generate A4 PDF packet.'),
      });
    } finally {
      setGeneratingPdf(false);
    }
  };

  const handleDownloadPdf = async () => {
    const currentDoc = docList?.items.find((d) => d.is_current);
    if (!currentDoc) {
      return;
    }
    try {
      const blob = await downloadDocumentBlob(currentDoc.id, false);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `referrix-referral-${currentDoc.reference_number}-v${currentDoc.version}.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to download A4 PDF packet.'),
      });
    }
  };

  const handleSubmitReferral = async () => {
    const validationErr = validateRequiredFormFields();
    if (validationErr) {
      setFeedback({ variant: 'error', message: validationErr });
      return;
    }
    if (!confirmInformation) {
      setFeedback({
        variant: 'error',
        message: 'Check the confirmation box confirming you reviewed all details and the selected destination.',
      });
      return;
    }
    setSubmitting(true);
    setFeedback(null);
    try {
      const saved = await persistDraft();
      if (!saved || !saved.destination_hospital_id) {
        return;
      }
      const created = await submitReferral({
        draft_id: saved.id,
        destination_hospital_id: saved.destination_hospital_id,
        confirm_information: true,
        match_score: selectedCandidate?.match_score ?? undefined,
        match_rationale: selectedCandidate
          ? {
              tier: selectedCandidate.availability_tier,
              reasons: selectedCandidate.match_reasons,
              warnings: selectedCandidate.warnings,
            }
          : undefined,
        submission_notes: submissionNotes.trim() || undefined,
      });
      navigate(`/referrals/${created.id}`, { replace: true });
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to submit referral.'),
      });
    } finally {
      setSubmitting(false);
    }
  };

  const matchedDestinationSummary = useMemo(() => {
    if (selectedCandidate) {
      return `${selectedCandidate.hospital.name} (${selectedCandidate.hospital.code})`;
    }
    if (draft?.destination_hospital_id && matchResult) {
      const found = matchResult.candidates.find(
        (c) => c.hospital.id === draft.destination_hospital_id
      );
      if (found) {
        return `${found.hospital.name} (${found.hospital.code})`;
      }
    }
    return draft?.destination_hospital_id ? draft.destination_hospital_id : 'Not yet selected';
  }, [draft?.destination_hospital_id, matchResult, selectedCandidate]);

  const specialtyInCatalog = specialties.some(
    (s) => s.name.toLowerCase() === form.requested_specialty.trim().toLowerCase()
  );

  if (loadingDraft) {
    return (
      <div className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600 shadow-sm">
        <RefreshCw className="h-4 w-4 animate-spin text-clinical-700" aria-hidden="true" />
        <span>Loading saved referral draft...</span>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header & Mode Choice */}
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <ClipboardCheck className="h-5 w-5 text-clinical-700" aria-hidden="true" />
              <h1 className="text-xl font-semibold text-slate-900">Create Patient Referral</h1>
            </div>
            <p className="mt-1 text-xs text-slate-600">
              Complete a structured referral form directly without requiring the AI chatbot, or optionally extract from a clinical document.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-300 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-900">
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-700" aria-hidden="true" />
              Create Referral Manually
            </span>
            <Link
              to="/referring/assistant"
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 transition-colors hover:border-clinical-600 hover:text-clinical-800"
            >
              <BotMessageSquare className="h-3.5 w-3.5 text-clinical-700" aria-hidden="true" />
              Create Referral with AI Assistant (Optional)
            </Link>
            <button
              type="button"
              onClick={() => setShowDocumentUpload((prev) => !prev)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-clinical-600/40 bg-clinical-50 px-3 py-1.5 text-xs font-semibold text-clinical-900 hover:bg-clinical-100"
            >
              <FileUp className="h-3.5 w-3.5 text-clinical-700" aria-hidden="true" />
              {showDocumentUpload ? 'Hide Document Upload' : 'Upload Referral Paper (Optional AI)'}
            </button>
          </div>
        </div>

        {/* Referring Hospital Security Scope Bar */}
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-xs">
          <div className="flex items-center gap-2 text-slate-700">
            <ShieldCheck className="h-4 w-4 text-clinical-700" aria-hidden="true" />
            <span>
              <span className="font-semibold text-slate-900">Referring Hospital (Locked to Assignment):</span>{' '}
              {currentHospitalSummary
                ? `${currentHospitalSummary.name} (${currentHospitalSummary.code})`
                : 'Assigned Referring Facility'}
            </span>
          </div>
          {activeReferringAssignments.length > 1 && (
            <div className="flex items-center gap-2">
              <label htmlFor="manual-referring-hospital" className="font-medium text-slate-600">
                Active Facility
              </label>
              <select
                id="manual-referring-hospital"
                value={form.hospital_id}
                onChange={(e) => setField('hospital_id', e.target.value)}
                disabled={Boolean(draft)}
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800 disabled:bg-slate-100"
              >
                {activeReferringAssignments.map((a) => (
                  <option key={a.id} value={a.hospital_id}>
                    {a.hospital?.name ?? a.hospital_id} ({a.hospital?.code ?? 'HOSP'})
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        {feedback && (
          <div className="mt-4">
            <FeedbackBanner
              variant={feedback.variant}
              message={feedback.message}
              onDismiss={() => setFeedback(null)}
            />
          </div>
        )}
      </section>

      {/* Optional AI Clinical Document Upload Section */}
      {showDocumentUpload && (
        <section className="rounded-xl border border-clinical-200 bg-clinical-50/40 p-6 shadow-sm">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Optional AI Clinical Document Processing
              </h2>
              <p className="mt-0.5 text-xs text-slate-600">
                Upload a referral letter or clinical summary (.txt, .pdf, .docx, .md, .csv) to pre-fill form fields. AI never diagnoses or submits automatically — all extracted entries require liaison verification.
              </p>
            </div>
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-3">
            <input
              type="file"
              aria-label="Upload referral clinical document"
              accept=".txt,.md,.csv,.json,.docx,.pdf"
              onChange={handleFileChange}
              className="block max-w-sm text-xs text-slate-700 file:mr-3 file:rounded-lg file:border file:border-slate-300 file:bg-white file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-slate-700 hover:file:bg-slate-50"
            />
            <button
              type="button"
              disabled={extractingDoc}
              onClick={() => void handleExtractDocument()}
              className="inline-flex items-center gap-2 rounded-lg bg-clinical-700 px-4 py-2 text-xs font-semibold text-white hover:bg-clinical-800 disabled:opacity-60"
            >
              <FileUp className="h-3.5 w-3.5" aria-hidden="true" />
              {extractingDoc ? 'Extracting Document...' : 'Extract Document & Pre-Fill Form'}
            </button>
          </div>

          {docError && (
            <div className="mt-3 flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
              <span>{docError}</span>
            </div>
          )}

          {docExtractionSummary && (
            <div className="mt-4 space-y-2 rounded-lg border border-slate-200 bg-white p-4 text-xs">
              <p className="font-semibold text-slate-900">Extracted Document Summary</p>
              <p className="text-slate-700">{docExtractionSummary}</p>
              {docQuestions.length > 0 && (
                <div className="mt-2 rounded border border-amber-200 bg-amber-50/80 p-2.5">
                  <p className="font-semibold text-amber-900">Missing / Needs Verification:</p>
                  <ul className="mt-1 list-disc pl-4 text-amber-800">
                    {docQuestions.map((q) => (
                      <li key={q}>{q}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {/* Multi-Section Manual Referral Form */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void handleOpenReview();
        }}
        className="space-y-6"
      >
        {/* 1. Patient Information */}
        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="border-b border-slate-100 pb-3">
            <h2 className="text-base font-semibold text-slate-900">1. Patient Information</h2>
            <p className="mt-0.5 text-xs text-slate-500">
              Provide patient full name or identifier <span className="font-semibold text-rose-600">*</span> and demographic context.
            </p>
          </div>

          <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <label htmlFor="patient-full-name" className="block text-xs font-medium text-slate-700">
                Patient Full Name <span className="text-rose-600">*</span>
              </label>
              <input
                id="patient-full-name"
                type="text"
                value={form.patient_full_name}
                onChange={(e) => setField('patient_full_name', e.target.value)}
                placeholder="e.g. Abebe Kebede"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="patient-identifier" className="block text-xs font-medium text-slate-700">
                Patient Identifier / MRN
              </label>
              <input
                id="patient-identifier"
                type="text"
                value={form.patient_id}
                onChange={(e) => setField('patient_id', e.target.value)}
                placeholder="e.g. MRN-2026-0142"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="patient-age" className="block text-xs font-medium text-slate-700">
                Age
              </label>
              <input
                id="patient-age"
                type="text"
                value={form.age}
                onChange={(e) => setField('age', e.target.value)}
                placeholder="e.g. 52 years"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="patient-sex" className="block text-xs font-medium text-slate-700">
                Sex
              </label>
              <select
                id="patient-sex"
                value={form.sex}
                onChange={(e) => setField('sex', e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              >
                <option value="">Select sex</option>
                <option value="MALE">Male</option>
                <option value="FEMALE">Female</option>
                <option value="OTHER">Other</option>
                <option value="UNKNOWN">Unknown</option>
              </select>
            </div>

            <div>
              <label htmlFor="patient-phone" className="block text-xs font-medium text-slate-700">
                Contact Information (if available)
              </label>
              <input
                id="patient-phone"
                type="text"
                value={form.phone_number}
                onChange={(e) => setField('phone_number', e.target.value)}
                placeholder="e.g. +251 911 000 111"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="patient-dob" className="block text-xs font-medium text-slate-700">
                Date of Birth (YYYY-MM-DD)
              </label>
              <input
                id="patient-dob"
                type="text"
                value={form.date_of_birth}
                onChange={(e) => setField('date_of_birth', e.target.value)}
                placeholder="e.g. 1974-05-12"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>

            <div className="sm:col-span-2 lg:col-span-3">
              <label htmlFor="patient-location" className="block text-xs font-medium text-slate-700">
                Patient Location / Address
              </label>
              <input
                id="patient-location"
                type="text"
                value={form.address}
                onChange={(e) => setField('address', e.target.value)}
                placeholder="e.g. Gondar Zone / Kebele 04, Amhara Region"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>
          </div>
        </section>

        {/* 2. Clinical Information */}
        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="border-b border-slate-100 pb-3">
            <h2 className="text-base font-semibold text-slate-900">2. Clinical Information</h2>
            <p className="mt-0.5 text-xs text-slate-500">
              Document presenting clinical status, clinician-entered preliminary diagnosis, vital signs, and specialty requirements.
            </p>
          </div>

          <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="lg:col-span-2">
              <label htmlFor="chief-complaint" className="block text-xs font-medium text-slate-700">
                Presenting Complaint <span className="text-rose-600">*</span>
              </label>
              <textarea
                id="chief-complaint"
                rows={2}
                value={form.chief_complaint}
                onChange={(e) => setField('chief_complaint', e.target.value)}
                placeholder="Primary presenting complaint and clinical summary..."
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="presenting-symptoms" className="block text-xs font-medium text-slate-700">
                Symptoms (comma-separated)
              </label>
              <input
                id="presenting-symptoms"
                type="text"
                value={form.presenting_symptoms_text}
                onChange={(e) => setField('presenting_symptoms_text', e.target.value)}
                placeholder="e.g. Chest pain, Diaphoresis, Dyspnea"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="medical-history" className="block text-xs font-medium text-slate-700">
                Medical History (comma-separated)
              </label>
              <input
                id="medical-history"
                type="text"
                value={form.relevant_medical_history_text}
                onChange={(e) => setField('relevant_medical_history_text', e.target.value)}
                placeholder="e.g. Hypertension, Type 2 Diabetes"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="symptom-duration" className="block text-xs font-medium text-slate-700">
                Symptom Duration
              </label>
              <input
                id="symptom-duration"
                type="text"
                value={form.symptom_duration}
                onChange={(e) => setField('symptom_duration', e.target.value)}
                placeholder="e.g. 3 hours"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="known-allergies" className="block text-xs font-medium text-slate-700">
                Known Allergies (comma-separated)
              </label>
              <input
                id="known-allergies"
                type="text"
                value={form.known_allergies_text}
                onChange={(e) => setField('known_allergies_text', e.target.value)}
                placeholder="e.g. Penicillin, or No known drug allergies"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>

            <div className="lg:col-span-2">
              <label htmlFor="examination-findings" className="block text-xs font-medium text-slate-700">
                Relevant Examination Findings
              </label>
              <textarea
                id="examination-findings"
                rows={2}
                value={form.examination_findings}
                onChange={(e) => setField('examination_findings', e.target.value)}
                placeholder="Relevant physical examination findings..."
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>

            {/* Vital Signs Subgrid */}
            <div className="lg:col-span-2 rounded-lg border border-slate-200 bg-slate-50/70 p-4">
              <p className="text-xs font-semibold text-slate-800">Vital Signs</p>
              <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
                <div>
                  <label htmlFor="vital-bp" className="block text-[11px] font-medium text-slate-600">
                    Blood Pressure
                  </label>
                  <input
                    id="vital-bp"
                    type="text"
                    value={form.blood_pressure}
                    onChange={(e) => setField('blood_pressure', e.target.value)}
                    placeholder="150/95"
                    className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                  />
                </div>
                <div>
                  <label htmlFor="vital-hr" className="block text-[11px] font-medium text-slate-600">
                    Heart Rate (bpm)
                  </label>
                  <input
                    id="vital-hr"
                    type="text"
                    value={form.heart_rate}
                    onChange={(e) => setField('heart_rate', e.target.value)}
                    placeholder="96"
                    className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                  />
                </div>
                <div>
                  <label htmlFor="vital-rr" className="block text-[11px] font-medium text-slate-600">
                    Resp. Rate (/min)
                  </label>
                  <input
                    id="vital-rr"
                    type="text"
                    value={form.respiratory_rate}
                    onChange={(e) => setField('respiratory_rate', e.target.value)}
                    placeholder="22"
                    className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                  />
                </div>
                <div>
                  <label htmlFor="vital-temp" className="block text-[11px] font-medium text-slate-600">
                    Temp (C/F)
                  </label>
                  <input
                    id="vital-temp"
                    type="text"
                    value={form.temperature}
                    onChange={(e) => setField('temperature', e.target.value)}
                    placeholder="37.2 C"
                    className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                  />
                </div>
                <div>
                  <label htmlFor="vital-spo2" className="block text-[11px] font-medium text-slate-600">
                    SpO2 (%)
                  </label>
                  <input
                    id="vital-spo2"
                    type="text"
                    value={form.oxygen_saturation}
                    onChange={(e) => setField('oxygen_saturation', e.target.value)}
                    placeholder="94"
                    className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                  />
                </div>
                <div>
                  <label htmlFor="vital-weight" className="block text-[11px] font-medium text-slate-600">
                    Weight (kg)
                  </label>
                  <input
                    id="vital-weight"
                    type="text"
                    value={form.weight}
                    onChange={(e) => setField('weight', e.target.value)}
                    placeholder="72"
                    className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                  />
                </div>
              </div>
            </div>

            <div className="lg:col-span-2">
              <label htmlFor="working-diagnosis" className="block text-xs font-medium text-slate-700">
                Preliminary Diagnosis or Suspected Condition (Entered by Referring Clinician)
              </label>
              <input
                id="working-diagnosis"
                type="text"
                value={form.working_diagnosis}
                onChange={(e) => setField('working_diagnosis', e.target.value)}
                placeholder="Clinician-entered suspected condition (e.g. Suspected Acute Coronary Syndrome)"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="required-specialty" className="block text-xs font-medium text-slate-700">
                Required Medical Specialty <span className="text-rose-600">*</span>
              </label>
              {specialties.length > 0 && !customSpecialtyMode ? (
                <div className="mt-1 flex gap-2">
                  <select
                    id="required-specialty"
                    value={specialtyInCatalog ? form.requested_specialty : form.requested_specialty ? '__custom__' : ''}
                    onChange={(e) => {
                      if (e.target.value === '__custom__') {
                        setCustomSpecialtyMode(true);
                      } else {
                        setField('requested_specialty', e.target.value);
                      }
                    }}
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
                  >
                    <option value="">Select specialty</option>
                    {specialties.map((spec) => (
                      <option key={spec.id} value={spec.name}>
                        {spec.name}
                      </option>
                    ))}
                    <option value="__custom__">Other (specify manually)...</option>
                  </select>
                </div>
              ) : (
                <div className="mt-1 flex gap-2">
                  <input
                    id="required-specialty"
                    type="text"
                    value={form.requested_specialty}
                    onChange={(e) => setField('requested_specialty', e.target.value)}
                    placeholder="e.g. Cardiology"
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
                  />
                  {specialties.length > 0 && (
                    <button
                      type="button"
                      onClick={() => setCustomSpecialtyMode(false)}
                      className="shrink-0 rounded-lg border border-slate-300 px-2.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                    >
                      Catalog
                    </button>
                  )}
                </div>
              )}
            </div>

            <div>
              <label htmlFor="urgency-level" className="block text-xs font-medium text-slate-700">
                Urgency Level <span className="text-rose-600">*</span>
              </label>
              <select
                id="urgency-level"
                value={form.urgency_level}
                onChange={(e) => setField('urgency_level', e.target.value as UrgencyTier | '')}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              >
                <option value="">Select urgency</option>
                <option value="ROUTINE">ROUTINE</option>
                <option value="URGENT">URGENT</option>
                <option value="EMERGENCY">EMERGENCY</option>
                <option value="CRITICAL">CRITICAL</option>
              </select>
            </div>

            <div>
              <label htmlFor="required-procedures" className="block text-xs font-medium text-slate-700">
                Required Procedures or Treatment (comma-separated)
              </label>
              <input
                id="required-procedures"
                type="text"
                value={form.required_procedures_text}
                onChange={(e) => setField('required_procedures_text', e.target.value)}
                placeholder="e.g. Cardiac catheterization, Thrombolysis"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="required-equipment" className="block text-xs font-medium text-slate-700">
                Required Equipment or Medical Capabilities (comma-separated)
              </label>
              <input
                id="required-equipment"
                type="text"
                value={form.required_equipment_text}
                onChange={(e) => setField('required_equipment_text', e.target.value)}
                placeholder="e.g. Cardiac ICU Beds, Cath Lab, CT Scanner"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="lab-results" className="block text-xs font-medium text-slate-700">
                Laboratory / Imaging Results (comma-separated)
              </label>
              <input
                id="lab-results"
                type="text"
                value={form.laboratory_results_text}
                onChange={(e) => setField('laboratory_results_text', e.target.value)}
                placeholder="e.g. Troponin elevated, ECG ST elevation"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="treatment-provided" className="block text-xs font-medium text-slate-700">
                Treatment Already Provided / Current Medications
              </label>
              <input
                id="treatment-provided"
                type="text"
                value={form.treatment_already_provided}
                onChange={(e) => setField('treatment_already_provided', e.target.value)}
                placeholder="e.g. IV fluids, Aspirin 300 mg loading dose"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>

            <div className="lg:col-span-2">
              <label htmlFor="additional-clinical-notes" className="block text-xs font-medium text-slate-700">
                Additional Clinical Notes
              </label>
              <textarea
                id="additional-clinical-notes"
                rows={2}
                value={form.clinical_observations}
                onChange={(e) => setField('clinical_observations', e.target.value)}
                placeholder="Ongoing clinical monitoring observations or stabilization details..."
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>
          </div>
        </section>

        {/* 3. Referral Information */}
        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="border-b border-slate-100 pb-3">
            <h2 className="text-base font-semibold text-slate-900">3. Referral Information</h2>
            <p className="mt-0.5 text-xs text-slate-500">
              Confirm referring facility origin, clinician contact, referral reason, and requested receiving specialty.
            </p>
          </div>

          <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="referring-hospital-readonly" className="block text-xs font-medium text-slate-700">
                Referring Hospital (Auto-assigned)
              </label>
              <input
                id="referring-hospital-readonly"
                type="text"
                readOnly
                value={
                  currentHospitalSummary
                    ? `${currentHospitalSummary.name} (${currentHospitalSummary.code})`
                    : 'Assigned Referring Hospital'
                }
                className="mt-1 w-full rounded-lg border border-slate-200 bg-slate-100 px-3 py-2 text-sm text-slate-700"
              />
            </div>

            <div>
              <label htmlFor="referring-clinician" className="block text-xs font-medium text-slate-700">
                Referring Clinician
              </label>
              <input
                id="referring-clinician"
                type="text"
                value={form.referring_clinician}
                onChange={(e) => setField('referring_clinician', e.target.value)}
                placeholder="e.g. Dr. Dawit Tadesse (Emergency Physician)"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="requested-receiving-specialty" className="block text-xs font-medium text-slate-700">
                Requested Receiving Specialty <span className="text-rose-600">*</span>
              </label>
              <input
                id="requested-receiving-specialty"
                type="text"
                value={form.requested_specialty}
                onChange={(e) => setField('requested_specialty', e.target.value)}
                placeholder="Synced with Required Medical Specialty"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="requested-department" className="block text-xs font-medium text-slate-700">
                Requested Department / Unit
              </label>
              <input
                id="requested-department"
                type="text"
                value={form.requested_department}
                onChange={(e) => setField('requested_department', e.target.value)}
                placeholder="e.g. Adult Cardiology / CCU"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>

            <div className="sm:col-span-2">
              <label htmlFor="referral-reason" className="block text-xs font-medium text-slate-700">
                Referral Reason <span className="text-rose-600">*</span>
              </label>
              <textarea
                id="referral-reason"
                rows={2}
                value={form.referral_reason}
                onChange={(e) => setField('referral_reason', e.target.value)}
                placeholder="Reason specialty transfer / consultation is requested..."
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>

            <div className="sm:col-span-2">
              <label htmlFor="additional-referral-notes" className="block text-xs font-medium text-slate-700">
                Additional Referral Notes
              </label>
              <textarea
                id="additional-referral-notes"
                rows={2}
                value={form.relevant_clinical_context}
                onChange={(e) => setField('relevant_clinical_context', e.target.value)}
                placeholder="Transport readiness, escort requirements, or coordination context..."
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none"
              />
            </div>
          </div>
        </section>

        {/* 4. Hospital Recommendation & Selection */}
        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-3">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                4. Receiving Hospital Recommendation
              </h2>
              <p className="mt-0.5 text-xs text-slate-500">
                Match registered hospitals by verified specialties, departments, equipment, services, and capacity. Confirm your destination before submitting.
              </p>
            </div>
            <button
              type="button"
              disabled={matchingLoading || savingDraft}
              onClick={() => void handleFindSuitableHospitals()}
              className="inline-flex items-center gap-2 rounded-lg bg-clinical-700 px-4 py-2 text-xs font-semibold text-white hover:bg-clinical-800 disabled:opacity-60"
            >
              <Search className="h-3.5 w-3.5" aria-hidden="true" />
              {matchingLoading ? 'Searching Hospitals...' : 'Find Suitable Hospitals'}
            </button>
          </div>

          <div className="mt-4 flex items-center gap-2 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900">
            <Info className="h-4 w-4 shrink-0 text-sky-700" aria-hidden="true" />
            <span>
              Selected Receiving Hospital: <strong className="font-semibold">{matchedDestinationSummary}</strong>
            </span>
          </div>

          {matchResult && (
            <div className="mt-4">
              <HospitalMatchingList
                matchResult={matchResult}
                selectedHospitalId={draft?.destination_hospital_id}
                selectingHospitalId={selectingHospitalId}
                onSelectHospital={(cand) => void handleSelectHospital(cand)}
              />
            </div>
          )}
        </section>

        {/* 5. Form Actions Bar */}
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <button
              type="button"
              onClick={() => navigate('/referring')}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
              Cancel
            </button>

            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                disabled={savingDraft}
                onClick={() => void handleSaveDraft()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-60"
              >
                <Save className="h-3.5 w-3.5 text-clinical-700" aria-hidden="true" />
                {savingDraft ? 'Saving Draft...' : 'Save Draft'}
              </button>

              <button
                type="button"
                disabled={savingDraft || matchingLoading}
                onClick={() => void handleOpenReview()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-clinical-600 bg-clinical-50 px-4 py-2 text-xs font-semibold text-clinical-900 hover:bg-clinical-100 disabled:opacity-60"
              >
                <Building2 className="h-3.5 w-3.5 text-clinical-700" aria-hidden="true" />
                Review Referral
              </button>

              <button
                type="submit"
                disabled={savingDraft || submitting}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-60"
              >
                <Send className="h-3.5 w-3.5" aria-hidden="true" />
                Submit Referral
              </button>
            </div>
          </div>
        </section>
      </form>

      {/* Review & Final Confirmation Panel */}
      {reviewOpen && draft && (
        <section
          aria-label="Review and confirm referral submission"
          className="rounded-xl border-2 border-clinical-600 bg-white p-6 shadow-md"
        >
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-200 pb-3">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Review Referral Before Submission
              </h2>
              <p className="mt-0.5 text-xs text-slate-500">
                Verify clinical details, destination hospital, and optional A4 PDF packet prior to final submission.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setReviewOpen(false)}
              className="rounded-lg p-1 text-slate-500 hover:bg-slate-100"
              aria-label="Close review panel"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <dl className="mt-4 grid grid-cols-1 gap-3 text-xs sm:grid-cols-2 lg:grid-cols-3">
            <div className="rounded-lg bg-slate-50 p-3">
              <dt className="font-semibold text-slate-500">Patient</dt>
              <dd className="mt-1 font-medium text-slate-900">
                {form.patient_full_name || form.patient_id}
                {form.age ? ` · ${form.age}` : ''}
                {form.sex ? ` · ${form.sex}` : ''}
              </dd>
            </div>
            <div className="rounded-lg bg-slate-50 p-3">
              <dt className="font-semibold text-slate-500">Referring Hospital</dt>
              <dd className="mt-1 font-medium text-slate-900">
                {currentHospitalSummary
                  ? `${currentHospitalSummary.name} (${currentHospitalSummary.code})`
                  : draft.referring_hospital_id}
              </dd>
            </div>
            <div className="rounded-lg bg-slate-50 p-3">
              <dt className="font-semibold text-slate-500">Destination Hospital</dt>
              <dd className="mt-1 font-medium text-slate-900">{matchedDestinationSummary}</dd>
            </div>
            <div className="rounded-lg bg-slate-50 p-3">
              <dt className="font-semibold text-slate-500">Specialty &amp; Urgency</dt>
              <dd className="mt-1 font-medium text-slate-900">
                {form.requested_specialty} · {form.urgency_level}
              </dd>
            </div>
            <div className="rounded-lg bg-slate-50 p-3 sm:col-span-2">
              <dt className="font-semibold text-slate-500">Presenting Complaint &amp; Reason</dt>
              <dd className="mt-1 text-slate-800">
                {form.chief_complaint} — {form.referral_reason}
              </dd>
            </div>
          </dl>

          {/* Optional A4 PDF Generation in Review */}
          <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-4">
            <button
              type="button"
              disabled={generatingPdf}
              onClick={() => void handleGeneratePdf()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50"
            >
              <FileText className="h-3.5 w-3.5 text-clinical-700" aria-hidden="true" />
              {generatingPdf ? 'Generating PDF...' : 'Generate A4 Referral PDF'}
            </button>
            {docList?.items.some((d) => d.is_current) && (
              <button
                type="button"
                onClick={() => void handleDownloadPdf()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-100"
              >
                Download Current A4 PDF
              </button>
            )}
          </div>

          <div className="mt-4 space-y-3 border-t border-slate-200 pt-4">
            <div>
              <label htmlFor="review-submission-notes" className="block text-xs font-medium text-slate-700">
                Submission Handover Notes (optional)
              </label>
              <textarea
                id="review-submission-notes"
                rows={2}
                value={submissionNotes}
                onChange={(e) => setSubmissionNotes(e.target.value)}
                placeholder="Notes for the receiving hospital liaison..."
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs text-slate-900"
              />
            </div>

            <label className="flex items-start gap-2.5 text-xs text-slate-800">
              <input
                type="checkbox"
                checked={confirmInformation}
                onChange={(e) => setConfirmInformation(e.target.checked)}
                className="mt-0.5 h-4 w-4 rounded border-slate-300 text-clinical-700"
              />
              <span>
                I confirm I have reviewed the patient details, clinical findings, and destination hospital selection (
                <strong>{matchedDestinationSummary}</strong>) and authorize formal referral submission.
              </span>
            </label>

            <div className="flex flex-wrap justify-end gap-2">
              <button
                type="button"
                onClick={() => setReviewOpen(false)}
                className="rounded-lg border border-slate-300 px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Back to Edit
              </button>
              <button
                type="button"
                disabled={submitting || !confirmInformation}
                onClick={() => void handleSubmitReferral()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-60"
              >
                <Send className="h-3.5 w-3.5" aria-hidden="true" />
                {submitting ? 'Submitting Referral...' : 'Confirm & Submit Referral'}
              </button>
            </div>
          </div>
        </section>
      )}
    </div>
  );
}

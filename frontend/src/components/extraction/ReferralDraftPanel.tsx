import { useEffect, useState, type FormEvent } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  FileSearch,
  RefreshCw,
  Save,
  ShieldAlert,
} from 'lucide-react';
import { reextractReferralDraft, updateReferralDraft } from '../../api/extraction';
import { extractApiErrorMessage } from '../../api/errors';
import type {
  ExtractedFieldNode,
  FieldPatchItem,
  ReferralDraftDetail,
  VitalMeasurementValue,
} from '../../types/extraction';
import { ConfirmDialog } from '../common/ConfirmDialog';
import { FeedbackBanner } from '../common/FeedbackBanner';
import { DraftWorkflowPanel } from '../coordination/DraftWorkflowPanel';
import { DraftStatusBadge, FieldStatusBadge } from './FieldStatusBadge';

type SectionKey = keyof ReferralDraftDetail['structured_data'];

interface FieldSpec {
  path: string;
  section: SectionKey;
  key: string;
  label: string;
  kind: 'text' | 'textarea' | 'list' | 'select' | 'vital' | 'readonly';
  unitHint?: string;
  placeholder?: string;
  options?: Array<{ value: string; label: string }>;
}

const SECTION_DEFINITIONS: Array<{ title: string; fields: FieldSpec[] }> = [
  {
    title: '1. Patient Information',
    fields: [
      { path: 'patient_identification.patient_full_name', section: 'patient_identification', key: 'patient_full_name', label: 'Patient Full Name', kind: 'text', placeholder: 'Only if explicitly supplied' },
      { path: 'patient_identification.patient_id', section: 'patient_identification', key: 'patient_id', label: 'Patient ID', kind: 'text', placeholder: 'Chart or institutional reference' },
      { path: 'patient_identification.age', section: 'patient_identification', key: 'age', label: 'Age', kind: 'text', placeholder: 'e.g. 45 years' },
      { path: 'patient_identification.date_of_birth', section: 'patient_identification', key: 'date_of_birth', label: 'Date of Birth', kind: 'text', placeholder: 'YYYY-MM-DD' },
      {
        path: 'patient_identification.sex',
        section: 'patient_identification',
        key: 'sex',
        label: 'Sex',
        kind: 'select',
        options: [
          { value: '', label: 'Unspecified' },
          { value: 'MALE', label: 'Male' },
          { value: 'FEMALE', label: 'Female' },
          { value: 'OTHER', label: 'Other' },
          { value: 'UNKNOWN', label: 'Unknown' },
        ],
      },
      { path: 'patient_identification.phone_number', section: 'patient_identification', key: 'phone_number', label: 'Phone Number', kind: 'text', placeholder: '+251...' },
      { path: 'patient_identification.address', section: 'patient_identification', key: 'address', label: 'Address', kind: 'text' },
    ],
  },
  {
    title: '2. Clinical Presentation',
    fields: [
      { path: 'clinical_presentation.chief_complaint', section: 'clinical_presentation', key: 'chief_complaint', label: 'Chief Complaint', kind: 'textarea' },
      { path: 'clinical_presentation.presenting_symptoms', section: 'clinical_presentation', key: 'presenting_symptoms', label: 'Presenting Symptoms', kind: 'list', placeholder: 'Comma-separated symptoms' },
      { path: 'clinical_presentation.symptom_duration', section: 'clinical_presentation', key: 'symptom_duration', label: 'Symptom Duration', kind: 'text' },
      { path: 'clinical_presentation.symptom_onset', section: 'clinical_presentation', key: 'symptom_onset', label: 'Symptom Onset', kind: 'text' },
      { path: 'clinical_presentation.examination_findings', section: 'clinical_presentation', key: 'examination_findings', label: 'Examination Findings', kind: 'textarea' },
      { path: 'clinical_presentation.clinical_observations', section: 'clinical_presentation', key: 'clinical_observations', label: 'Clinical Observations', kind: 'textarea' },
    ],
  },
  {
    title: '3. Vital Signs',
    fields: [
      { path: 'vital_signs.blood_pressure', section: 'vital_signs', key: 'blood_pressure', label: 'Blood Pressure', kind: 'vital', unitHint: 'mmHg', placeholder: 'e.g. 150/95' },
      { path: 'vital_signs.heart_rate', section: 'vital_signs', key: 'heart_rate', label: 'Heart Rate', kind: 'vital', unitHint: 'bpm', placeholder: 'e.g. 98' },
      { path: 'vital_signs.respiratory_rate', section: 'vital_signs', key: 'respiratory_rate', label: 'Respiratory Rate', kind: 'vital', unitHint: 'breaths/min', placeholder: 'e.g. 22' },
      { path: 'vital_signs.temperature', section: 'vital_signs', key: 'temperature', label: 'Temperature', kind: 'vital', unitHint: 'C / F', placeholder: 'e.g. 37.2 C' },
      { path: 'vital_signs.oxygen_saturation', section: 'vital_signs', key: 'oxygen_saturation', label: 'Oxygen Saturation (SpO2)', kind: 'vital', unitHint: '%', placeholder: 'e.g. 95' },
      { path: 'vital_signs.weight', section: 'vital_signs', key: 'weight', label: 'Weight', kind: 'vital', unitHint: 'kg', placeholder: 'e.g. 72' },
      { path: 'vital_signs.height', section: 'vital_signs', key: 'height', label: 'Height', kind: 'vital', unitHint: 'cm', placeholder: 'e.g. 175' },
    ],
  },
  {
    title: '4. Medical History',
    fields: [
      { path: 'clinical_presentation.relevant_medical_history', section: 'clinical_presentation', key: 'relevant_medical_history', label: 'Relevant Medical History', kind: 'list', placeholder: 'Comma-separated conditions' },
      { path: 'clinical_presentation.relevant_surgical_history', section: 'clinical_presentation', key: 'relevant_surgical_history', label: 'Relevant Surgical History', kind: 'list', placeholder: 'Comma-separated procedures' },
      { path: 'investigations_and_treatment.known_allergies', section: 'investigations_and_treatment', key: 'known_allergies', label: 'Known Allergies', kind: 'list', placeholder: 'Comma-separated allergies' },
    ],
  },
  {
    title: '5. Investigations and Medications',
    fields: [
      { path: 'investigations_and_treatment.laboratory_results', section: 'investigations_and_treatment', key: 'laboratory_results', label: 'Laboratory Results', kind: 'list', placeholder: 'Comma-separated results' },
      { path: 'investigations_and_treatment.imaging_results', section: 'investigations_and_treatment', key: 'imaging_results', label: 'Imaging Results', kind: 'list', placeholder: 'Comma-separated imaging findings' },
      { path: 'investigations_and_treatment.other_investigations', section: 'investigations_and_treatment', key: 'other_investigations', label: 'Other Investigations', kind: 'list', placeholder: 'Comma-separated investigations' },
      { path: 'investigations_and_treatment.current_medications', section: 'investigations_and_treatment', key: 'current_medications', label: 'Current Medications', kind: 'list', placeholder: 'Comma-separated medications' },
      { path: 'investigations_and_treatment.treatment_already_provided', section: 'investigations_and_treatment', key: 'treatment_already_provided', label: 'Treatment Already Provided', kind: 'textarea' },
    ],
  },
  {
    title: '6. Referral Information',
    fields: [
      { path: 'referral_details.referral_reason', section: 'referral_details', key: 'referral_reason', label: 'Referral Reason', kind: 'textarea' },
      { path: 'referral_details.requested_specialty', section: 'referral_details', key: 'requested_specialty', label: 'Requested Specialty', kind: 'text' },
      { path: 'referral_details.requested_department', section: 'referral_details', key: 'requested_department', label: 'Requested Department', kind: 'text' },
      { path: 'referral_details.requested_service', section: 'referral_details', key: 'requested_service', label: 'Requested Service', kind: 'text' },
      {
        path: 'referral_details.urgency_level',
        section: 'referral_details',
        key: 'urgency_level',
        label: 'Urgency Level',
        kind: 'select',
        options: [
          { value: '', label: 'Unassigned — Select Urgency' },
          { value: 'ROUTINE', label: 'ROUTINE' },
          { value: 'URGENT', label: 'URGENT' },
          { value: 'EMERGENCY', label: 'EMERGENCY' },
          { value: 'CRITICAL', label: 'CRITICAL' },
        ],
      },
      { path: 'referral_details.relevant_clinical_context', section: 'referral_details', key: 'relevant_clinical_context', label: 'Relevant Clinical Context', kind: 'textarea' },
      { path: 'referral_details.referring_hospital_id', section: 'referral_details', key: 'referring_hospital_id', label: 'Referring Hospital (Verified Scope)', kind: 'readonly' },
      { path: 'referral_details.destination_hospital_id', section: 'referral_details', key: 'destination_hospital_id', label: 'Explicit Destination Hospital ID (Optional)', kind: 'text', placeholder: 'Leave blank unless explicitly identified' },
    ],
  },
];

function getNodeFromStructured(draft: ReferralDraftDetail, section: SectionKey, key: string): ExtractedFieldNode {
  const sec = draft.structured_data[section] as Record<string, ExtractedFieldNode>;
  return sec[key];
}

function formatNodeForInput(node: ExtractedFieldNode, kind: FieldSpec['kind']): string {
  if (node.value === null || node.value === undefined) {
    return '';
  }
  if (kind === 'vital' && typeof node.value === 'object' && !Array.isArray(node.value)) {
    return (node.value as VitalMeasurementValue).value ?? '';
  }
  if (Array.isArray(node.value)) {
    return node.value.join(', ');
  }
  return String(node.value);
}

function formatDisplayCandidateValue(val: unknown): string {
  if (val === null || val === undefined) {
    return 'Unspecified';
  }
  if (Array.isArray(val)) {
    return val.join(', ');
  }
  if (typeof val === 'object') {
    const typed = val as Partial<VitalMeasurementValue>;
    if (typed.original_text) {
      return typed.original_text;
    }
    if (typed.value) {
      return `${typed.value}${typed.unit ? ` ${typed.unit}` : ''}`;
    }
    return JSON.stringify(val);
  }
  return String(val);
}

interface ReferralDraftPanelProps {
  draft: ReferralDraftDetail;
  onDraftUpdated: (updated: ReferralDraftDetail) => void;
}

export function ReferralDraftPanel({ draft, onDraftUpdated }: ReferralDraftPanelProps) {
  const [formValues, setFormValues] = useState<Record<string, string>>({});
  const [initialValues, setInitialValues] = useState<Record<string, string>>({});
  const [markVerifiedFlags, setMarkVerifiedFlags] = useState<Record<string, boolean>>({});
  const [saving, setSaving] = useState(false);
  const [reextracting, setReextracting] = useState(false);
  const [confirmReextractOpen, setConfirmReextractOpen] = useState(false);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    const nextValues: Record<string, string> = {};
    for (const group of SECTION_DEFINITIONS) {
      for (const field of group.fields) {
        const node = getNodeFromStructured(draft, field.section, field.key);
        if (field.kind === 'readonly' && field.path === 'referral_details.referring_hospital_id') {
          nextValues[field.path] = draft.referring_hospital
            ? `${draft.referring_hospital.name} (${draft.referring_hospital.code})`
            : formatNodeForInput(node, field.kind);
        } else {
          nextValues[field.path] = formatNodeForInput(node, field.kind);
        }
      }
    }
    setFormValues(nextValues);
    setInitialValues(nextValues);
    setMarkVerifiedFlags({});
  }, [draft]);

  const handleSave = async (event: FormEvent) => {
    event.preventDefault();
    if (saving || reextracting) {
      return;
    }
    setErrorMsg(null);
    setSuccessMsg(null);

    const updates: FieldPatchItem[] = [];
    for (const group of SECTION_DEFINITIONS) {
      for (const field of group.fields) {
        if (field.kind === 'readonly') {
          continue;
        }
        const currentRaw = formValues[field.path] ?? '';
        const originalRaw = initialValues[field.path] ?? '';
        const valueChanged = currentRaw.trim() !== originalRaw.trim();
        const verifyChecked = Boolean(markVerifiedFlags[field.path]);
        const node = getNodeFromStructured(draft, field.section, field.key);

        if (!valueChanged && !verifyChecked) {
          continue;
        }

        if (valueChanged) {
          const trimmed = currentRaw.trim();
          let parsedValue: unknown = trimmed ? trimmed : null;
          if (field.kind === 'list') {
            const parts = trimmed
              .split(',')
              .map((p) => p.trim())
              .filter(Boolean);
            parsedValue = parts.length > 0 ? parts : null;
          }
          updates.push({
            path: field.path,
            value: parsedValue,
            mark_verified: true,
            resolve_conflict: node.verification_status === 'CONFLICTING',
          });
        } else if (verifyChecked) {
          updates.push({
            path: field.path,
            mark_verified: true,
            resolve_conflict: node.verification_status === 'CONFLICTING',
          });
        }
      }
    }

    if (updates.length === 0) {
      setSuccessMsg('No draft changes or new field verifications to save.');
      return;
    }

    setSaving(true);
    try {
      const updated = await updateReferralDraft(draft.id, updates);
      onDraftUpdated(updated);
      setSuccessMsg('Referral draft changes saved and audited cleanly (draft remains unsubmitted).');
    } catch (err) {
      setErrorMsg(extractApiErrorMessage(err, 'Unable to save referral draft edits.'));
    } finally {
      setSaving(false);
    }
  };

  const handleReextract = async () => {
    setReextracting(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const refreshed = await reextractReferralDraft(draft.id);
      setConfirmReextractOpen(false);
      onDraftUpdated(refreshed);
      const preservedCount = refreshed.preserved_human_fields.length;
      setSuccessMsg(
        preservedCount > 0
          ? `Re-extraction completed. Preserved ${preservedCount} human-verified or corrected field(s).`
          : 'Re-extraction completed from updated conversation context.'
      );
    } catch (err) {
      setConfirmReextractOpen(false);
      setErrorMsg(extractApiErrorMessage(err, 'Unable to re-extract referral details.'));
    } finally {
      setReextracting(false);
    }
  };

  const humanEditsCount = draft.summary.human_verified_count + draft.summary.human_corrected_count;

  return (
    <div className="space-y-5">
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <FileSearch className="h-4 w-4 text-clinical-700" aria-hidden="true" />
              <h2 className="text-base font-semibold text-slate-900">
                Extracted Referral Draft
              </h2>
              <DraftStatusBadge status={draft.extraction_status} />
            </div>
            <p className="mt-1 text-xs text-slate-500">
              {draft.required_specialty_name
                ? `Matched Canonical Specialty: ${draft.required_specialty_name} · `
                : ''}
              {draft.last_extracted_model
                ? `Model: ${draft.last_extracted_model} · `
                : ''}
              Review, generate an A4 PDF packet, match verified hospitals, and confirm before submission.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setConfirmReextractOpen(true)}
              disabled={reextracting || saving}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 shadow-sm hover:bg-slate-50 disabled:opacity-60"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${reextracting ? 'animate-spin' : ''}`}
                aria-hidden="true"
              />
              <span>{reextracting ? 'Re-extracting...' : 'Re-extract from Conversation'}</span>
            </button>

            <button
              type="submit"
              form="referral-draft-edit-form"
              disabled={saving || reextracting}
              className="inline-flex items-center gap-1.5 rounded-lg bg-clinical-700 px-3.5 py-2 text-xs font-semibold text-white shadow-sm hover:bg-clinical-800 disabled:opacity-60"
            >
              <Save className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{saving ? 'Saving Draft...' : 'Save Draft'}</span>
            </button>
          </div>
        </div>

        <div className="mt-4 flex items-start gap-2.5 rounded-lg border border-amber-200 bg-amber-50/70 px-3.5 py-2.5 text-xs text-amber-950">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
          <p>{draft.advisory_notice}</p>
        </div>

        <div
          aria-label="Extraction summary"
          className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4"
        >
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2.5">
            <p className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
              Fields Extracted
            </p>
            <p className="mt-1 text-xl font-semibold text-slate-900">
              {draft.summary.extracted_fields_count}
            </p>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2.5">
            <p className="text-[11px] font-medium uppercase tracking-wider text-slate-500">
              Missing Fields
            </p>
            <p className="mt-1 text-xl font-semibold text-slate-800">
              {draft.summary.missing_fields_count}
            </p>
          </div>
          <div className="rounded-lg border border-amber-200 bg-amber-50/60 px-3.5 py-2.5">
            <p className="text-[11px] font-medium uppercase tracking-wider text-amber-800">
              Needs Verification
            </p>
            <p className="mt-1 text-xl font-semibold text-amber-900">
              {draft.summary.needs_verification_count}
            </p>
          </div>
          <div className="rounded-lg border border-rose-200 bg-rose-50/60 px-3.5 py-2.5">
            <p className="text-[11px] font-medium uppercase tracking-wider text-rose-800">
              Conflicting Fields
            </p>
            <p className="mt-1 text-xl font-semibold text-rose-900">
              {draft.summary.conflicting_fields_count}
            </p>
          </div>
        </div>
      </section>

      {errorMsg && (
        <FeedbackBanner variant="error" message={errorMsg} onDismiss={() => setErrorMsg(null)} />
      )}
      {successMsg && (
        <FeedbackBanner
          variant="success"
          message={successMsg}
          onDismiss={() => setSuccessMsg(null)}
        />
      )}

      {draft.conflicting_fields.length > 0 && (
        <section
          aria-label="Conflicting referral information"
          className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-xs text-rose-950 shadow-sm"
        >
          <div className="flex items-center gap-2 font-semibold">
            <AlertTriangle className="h-4 w-4 text-rose-700" aria-hidden="true" />
            <span>Conflicting Information Detected ({draft.conflicting_fields.length})</span>
          </div>
          <ul className="mt-2.5 space-y-2">
            {draft.conflicting_fields.map((conflict) => (
              <li key={conflict.field_path} className="rounded-lg border border-rose-200 bg-white p-3">
                <p className="font-semibold text-slate-900">{conflict.field_label}</p>
                <p className="mt-0.5 text-rose-800">{conflict.prompt_for_liaison}</p>
                <div className="mt-1.5 flex flex-wrap gap-2">
                  {conflict.candidates.map((cand, idx) => (
                    <span
                      key={`${conflict.field_path}-cand-${idx}`}
                      className="rounded bg-rose-50 px-2 py-1 text-[11px] text-rose-900 ring-1 ring-rose-200"
                    >
                      Candidate: <strong>{formatDisplayCandidateValue(cand.value)}</strong>{' '}
                      {cand.source_message_sequences.length > 0 &&
                        `(Msg #${cand.source_message_sequences.join(', #')})`}
                    </span>
                  ))}
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {draft.follow_up_questions.length > 0 && (
        <section className="rounded-xl border border-sky-200 bg-sky-50/70 p-4 text-xs text-sky-950">
          <p className="font-semibold">Suggested Verification &amp; Missing Information Prompts</p>
          <ul className="mt-1.5 list-disc space-y-1 pl-5 text-sky-900">
            {draft.follow_up_questions.map((question) => (
              <li key={question}>{question}</li>
            ))}
          </ul>
        </section>
      )}

      <form id="referral-draft-edit-form" onSubmit={(e) => void handleSave(e)} className="space-y-4">
        {SECTION_DEFINITIONS.map((sectionGroup) => (
          <section
            key={sectionGroup.title}
            className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
          >
            <h3 className="text-sm font-semibold text-slate-900">{sectionGroup.title}</h3>
            <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
              {sectionGroup.fields.map((field) => {
                const node = getNodeFromStructured(draft, field.section, field.key);
                const val = formValues[field.path] ?? '';
                const canMarkVerified =
                  field.kind !== 'readonly' &&
                  Boolean(val.trim()) &&
                  node.verification_status !== 'HUMAN_VERIFIED';

                const vitalOriginal =
                  field.kind === 'vital' &&
                  node.value &&
                  typeof node.value === 'object' &&
                  !Array.isArray(node.value)
                    ? (node.value as VitalMeasurementValue).original_text
                    : null;

                return (
                  <div
                    key={field.path}
                    className={`rounded-lg border p-3.5 ${
                      node.verification_status === 'CONFLICTING'
                        ? 'border-rose-200 bg-rose-50/30'
                        : 'border-slate-200 bg-slate-50/40'
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <label
                        htmlFor={field.path}
                        className="text-xs font-semibold text-slate-800"
                      >
                        {field.label}
                        {field.unitHint ? (
                          <span className="ml-1 font-normal text-slate-500">({field.unitHint})</span>
                        ) : null}
                      </label>
                      <FieldStatusBadge status={node.verification_status} />
                    </div>

                    <div className="mt-2">
                      {field.kind === 'readonly' ? (
                        <input
                          id={field.path}
                          type="text"
                          readOnly
                          value={val}
                          className="block w-full rounded-lg border border-slate-200 bg-slate-100 px-3 py-1.5 text-xs font-medium text-slate-700"
                        />
                      ) : field.kind === 'textarea' ? (
                        <textarea
                          id={field.path}
                          rows={2}
                          value={val}
                          placeholder={field.placeholder ?? 'Not reported yet'}
                          onChange={(e) =>
                            setFormValues((prev) => ({ ...prev, [field.path]: e.target.value }))
                          }
                          className="block w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-900 placeholder:text-slate-400 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
                        />
                      ) : field.kind === 'select' ? (
                        <select
                          id={field.path}
                          value={val}
                          onChange={(e) =>
                            setFormValues((prev) => ({ ...prev, [field.path]: e.target.value }))
                          }
                          className="block w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
                        >
                          {field.options?.map((opt) => (
                            <option key={opt.value} value={opt.value}>
                              {opt.label}
                            </option>
                          ))}
                        </select>
                      ) : (
                        <input
                          id={field.path}
                          type="text"
                          value={val}
                          placeholder={field.placeholder ?? 'Not reported yet'}
                          onChange={(e) =>
                            setFormValues((prev) => ({ ...prev, [field.path]: e.target.value }))
                          }
                          className="block w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-900 placeholder:text-slate-400 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
                        />
                      )}
                    </div>

                    <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
                      <div className="flex flex-wrap items-center gap-2">
                        {node.source_message_sequences.length > 0 && (
                          <span>Msg #{node.source_message_sequences.join(', #')}</span>
                        )}
                        {node.certainty && <span>Text certainty: {node.certainty}</span>}
                        {vitalOriginal && <span>Original: &ldquo;{vitalOriginal}&rdquo;</span>}
                      </div>

                      {canMarkVerified && (
                        <label className="inline-flex cursor-pointer items-center gap-1 font-medium text-slate-700">
                          <input
                            type="checkbox"
                            checked={Boolean(markVerifiedFlags[field.path])}
                            onChange={(e) =>
                              setMarkVerifiedFlags((prev) => ({
                                ...prev,
                                [field.path]: e.target.checked,
                              }))
                            }
                            className="h-3.5 w-3.5 rounded border-slate-300 text-clinical-700 focus:ring-clinical-600"
                          />
                          <CheckCircle2 className="h-3 w-3 text-emerald-700" aria-hidden="true" />
                          <span>Verify</span>
                        </label>
                      )}
                    </div>

                    {node.verification_status === 'HUMAN_CORRECTED' &&
                      node.original_ai_value !== null &&
                      node.original_ai_value !== undefined && (
                        <p className="mt-1 text-[11px] text-slate-600">
                          Original AI value: {formatDisplayCandidateValue(node.original_ai_value)}
                        </p>
                      )}

                    {node.conflict_note && (
                      <p className="mt-1 text-[11px] text-rose-700">{node.conflict_note}</p>
                    )}
                  </div>
                );
              })}
            </div>
          </section>
        ))}
      </form>

      <DraftWorkflowPanel draft={draft} onDraftUpdated={onDraftUpdated} />

      <ConfirmDialog
        isOpen={confirmReextractOpen}
        title="Re-extract Referral Information"
        description={
          humanEditsCount > 0
            ? `Re-extracting will analyze updated conversation messages while preserving all ${humanEditsCount} human-verified or human-corrected field(s).`
            : 'Re-extracting will analyze the current conversation transcript and refresh AI-extracted referral fields.'
        }
        confirmLabel="Confirm Re-extract"
        variant="primary"
        loading={reextracting}
        onConfirm={() => void handleReextract()}
        onCancel={() => setConfirmReextractOpen(false)}
      />
    </div>
  );
}

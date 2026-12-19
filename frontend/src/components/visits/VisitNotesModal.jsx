import { useEffect, useMemo, useState } from "react";
import toast from "react-hot-toast";
import api from "../../utils/api";
import Icon from "../common/Icon";
import LoadingSpinner from "../common/LoadingSpinner";
import Modal from "../common/Modal";
import VisitCard, { formatVisitDate } from "./VisitCard";

const EMPTY = { diagnosis: "", prescription: "", advice: "", follow_up_date: "", private_notes: "" };

function toForm(note) {
  if (!note) return EMPTY;
  return {
    diagnosis: note.diagnosis || "",
    prescription: note.prescription || "",
    advice: note.advice || "",
    follow_up_date: note.follow_up_date || "",
    private_notes: note.private_notes || "",
  };
}

function isoDate(date) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function inDays(days) {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return isoDate(date);
}

const FOLLOW_UPS = [
  { label: "1 week", days: 7 },
  { label: "2 weeks", days: 14 },
  { label: "1 month", days: 30 },
];

// The doctor's notes screen for one visit, with the patient's earlier visits below.
export default function VisitNotesModal({ visitId, onClose, onSaved }) {
  const [detail, setDetail] = useState(null);
  const [form, setForm] = useState(EMPTY);
  const [saved, setSaved] = useState(EMPTY);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!visitId) return undefined;
    let cancelled = false;
    setLoading(true);
    setDetail(null);
    api
      .get(`/visits/${visitId}`)
      .then(({ data }) => {
        if (cancelled) return;
        setDetail(data);
        const initial = toForm(data.visit.note);
        setForm(initial);
        setSaved(initial);
      })
      .catch((error) => {
        if (cancelled) return;
        toast.error(error?.response?.data?.error?.message || "Couldn't load this visit");
        onClose();
      })
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [visitId, onClose]);

  const dirty = useMemo(() => Object.keys(EMPTY).some((key) => form[key] !== saved[key]), [form, saved]);
  const visit = detail?.visit;
  const history = detail?.history || [];
  const canEdit = Boolean(visit?.can_edit_note);

  const set = (key) => (event) => setForm((current) => ({ ...current, [key]: event.target.value }));

  const close = () => {
    if (dirty && !window.confirm("You have unsaved notes. Close without saving?")) return;
    onClose();
  };

  const save = async (event) => {
    event.preventDefault();
    setSaving(true);
    try {
      const payload = { ...form, follow_up_date: form.follow_up_date || null };
      const { data } = await api.put(`/visits/${visitId}/note`, payload);
      const next = toForm(data.note);
      setForm(next);
      setSaved(next);
      setDetail((current) => (current ? { ...current, visit: data } : current));
      toast.success("Notes saved");
      onSaved?.(data);
    } catch (error) {
      toast.error(error?.response?.data?.error?.message || "Couldn't save the notes");
    } finally {
      setSaving(false);
    }
  };

  const title = visit ? `Visit notes: ${visit.patient_name}` : "Visit notes";

  return (
    <Modal open={Boolean(visitId)} title={title} onClose={close} wide>
      {loading || !visit ? (
        <LoadingSpinner label="Loading visit..." />
      ) : (
        <div className="visit-notes">
          <div className="visit-summary">
            <div>
              <span className="visit-summary-label">Patient</span>
              <strong>
                {visit.patient_name}
                {visit.age != null ? `, ${visit.age}` : ""}
                {visit.gender ? ` · ${visit.gender}` : ""}
              </strong>
            </div>
            <div>
              <span className="visit-summary-label">Visit</span>
              <strong>{formatVisitDate(visit.visit_date)}</strong>
            </div>
            <div className="visit-summary-wide">
              <span className="visit-summary-label">Reason for visit</span>
              <span>{visit.symptoms}</span>
            </div>
          </div>

          <form className="visit-form" onSubmit={save}>
            <div className="form-group">
              <label htmlFor="vn-diagnosis">Diagnosis</label>
              <input
                id="vn-diagnosis"
                value={form.diagnosis}
                onChange={set("diagnosis")}
                maxLength={200}
                placeholder="e.g. Viral fever"
                disabled={!canEdit}
              />
            </div>
            <div className="form-group">
              <label htmlFor="vn-prescription">Prescription</label>
              <textarea
                id="vn-prescription"
                value={form.prescription}
                onChange={set("prescription")}
                maxLength={4000}
                rows={4}
                placeholder={"One medicine per line, e.g.\nParacetamol 500 mg, 1 tablet 3 times a day, 3 days"}
                disabled={!canEdit}
              />
            </div>
            <div className="form-group">
              <label htmlFor="vn-advice">Advice for the patient</label>
              <textarea
                id="vn-advice"
                value={form.advice}
                onChange={set("advice")}
                maxLength={2000}
                rows={2}
                placeholder="e.g. Rest, drink plenty of fluids"
                disabled={!canEdit}
              />
            </div>
            <div className="form-group">
              <label htmlFor="vn-follow-up">Follow-up</label>
              <div className="visit-follow-up">
                <input
                  id="vn-follow-up"
                  type="date"
                  value={form.follow_up_date}
                  min={isoDate(new Date())}
                  onChange={set("follow_up_date")}
                  disabled={!canEdit}
                />
                {canEdit
                  ? FOLLOW_UPS.map((option) => (
                      <button
                        key={option.label}
                        type="button"
                        className="chip-btn"
                        onClick={() => setForm((current) => ({ ...current, follow_up_date: inDays(option.days) }))}
                      >
                        {option.label}
                      </button>
                    ))
                  : null}
                {canEdit && form.follow_up_date ? (
                  <button
                    type="button"
                    className="link-btn"
                    onClick={() => setForm((current) => ({ ...current, follow_up_date: "" }))}
                  >
                    None
                  </button>
                ) : null}
              </div>
            </div>
            <div className="form-group visit-private-field">
              <label htmlFor="vn-private">
                <Icon name="lock" size={14} /> Private notes <span className="visit-hint">Only you can see these</span>
              </label>
              <textarea
                id="vn-private"
                value={form.private_notes}
                onChange={set("private_notes")}
                maxLength={4000}
                rows={2}
                placeholder="Observations for your own reference"
                disabled={!canEdit}
              />
            </div>

            <div className="visit-form-actions">
              <span className="visit-hint">
                {visit.note?.updated_at
                  ? `Last saved ${new Date(`${visit.note.updated_at}Z`).toLocaleString(undefined, {
                      day: "numeric",
                      month: "short",
                      hour: "numeric",
                      minute: "2-digit",
                    })}`
                  : "The patient can see everything except your private notes."}
              </span>
              {canEdit ? (
                <button type="submit" className="primary-btn" disabled={!dirty || saving}>
                  {saving ? "Saving..." : "Save notes"}
                </button>
              ) : null}
            </div>
          </form>

          <section className="visit-history">
            <h4>
              Earlier visits <span className="visit-count">{history.length}</span>
            </h4>
            {history.length ? (
              <div className="visit-list">
                {history.map((item) => (
                  <VisitCard key={item.id} visit={item} compact />
                ))}
              </div>
            ) : (
              <p className="visit-hint">This is their first visit.</p>
            )}
          </section>
        </div>
      )}
    </Modal>
  );
}

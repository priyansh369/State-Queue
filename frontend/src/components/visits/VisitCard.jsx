// One visit as a card: when, which doctor, why, and what the doctor wrote.
// Used for the patient's "My visits" page and the doctor's "Earlier visits" list.

const STATUS_LABEL = { waiting: "In queue", completed: "Seen", cancelled: "Cancelled" };

export function formatVisitDate(value) {
  if (!value) return "";
  // The API sends naive UTC timestamps.
  const date = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(value) ? value : `${value}Z`);
  return date.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

export function formatDay(value) {
  if (!value) return "";
  const [y, m, d] = value.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

export function hasSharedNote(note) {
  return Boolean(note && (note.diagnosis || note.prescription || note.advice || note.follow_up_date));
}

export default function VisitCard({ visit, actions = null, showPatient = false, compact = false, className = "" }) {
  const note = visit.note;
  return (
    <article className={`visit-card ${compact ? "is-compact" : ""} ${className}`}>
      <header className="visit-card-head">
        <div>
          <div className="visit-card-date">{formatVisitDate(visit.visit_date)}</div>
          <div className="visit-card-doctor">
            {showPatient ? `${visit.patient_name} · ` : ""}
            {visit.doctor_name}
          </div>
        </div>
        <div className="visit-card-tags">
          {visit.priority === "emergency" ? <span className="pill pill-danger">Emergency</span> : null}
          <span className={`pill visit-status visit-status-${visit.status}`}>{STATUS_LABEL[visit.status] || visit.status}</span>
          {actions}
        </div>
      </header>

      <dl className="visit-fields">
        <div>
          <dt>Reason for visit</dt>
          <dd>{visit.symptoms}</dd>
        </div>
        {note?.diagnosis ? (
          <div>
            <dt>Diagnosis</dt>
            <dd className="visit-diagnosis">{note.diagnosis}</dd>
          </div>
        ) : null}
        {note?.prescription ? (
          <div>
            <dt>Prescription</dt>
            <dd className="visit-multiline">{note.prescription}</dd>
          </div>
        ) : null}
        {note?.advice ? (
          <div>
            <dt>Advice</dt>
            <dd className="visit-multiline">{note.advice}</dd>
          </div>
        ) : null}
        {note?.follow_up_date ? (
          <div>
            <dt>Follow-up</dt>
            <dd>{formatDay(note.follow_up_date)}</dd>
          </div>
        ) : null}
        {note?.private_notes ? (
          <div className="visit-private">
            <dt>Your private notes</dt>
            <dd className="visit-multiline">{note.private_notes}</dd>
          </div>
        ) : null}
      </dl>

      {!hasSharedNote(note) && !note?.private_notes && visit.status === "completed" ? (
        <p className="visit-card-empty">No notes were written for this visit.</p>
      ) : null}
    </article>
  );
}

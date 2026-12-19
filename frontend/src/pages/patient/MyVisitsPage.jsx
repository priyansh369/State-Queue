import { useEffect, useState } from "react";
import toast from "react-hot-toast";
import { Link } from "react-router-dom";
import Icon from "../../components/common/Icon";
import LoadingSpinner from "../../components/common/LoadingSpinner";
import VisitCard, { formatDay, hasSharedNote } from "../../components/visits/VisitCard";
import api from "../../utils/api";

function todayIso() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export default function MyVisitsPage() {
  const [visits, setVisits] = useState(null);
  const [printingId, setPrintingId] = useState(null);

  useEffect(() => {
    api
      .get("/visits/mine")
      .then(({ data }) => setVisits(data))
      .catch((error) => {
        toast.error(error?.response?.data?.error?.message || "Couldn't load your visits");
        setVisits([]);
      });
  }, []);

  // Print only the chosen visit: mark it, let React render, then open the print dialog.
  useEffect(() => {
    if (printingId == null) return undefined;
    document.body.classList.add("printing-visit");
    const done = () => {
      document.body.classList.remove("printing-visit");
      setPrintingId(null);
    };
    window.addEventListener("afterprint", done, { once: true });
    const timer = setTimeout(() => window.print(), 50);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("afterprint", done);
      document.body.classList.remove("printing-visit");
    };
  }, [printingId]);

  if (visits === null) return <LoadingSpinner label="Loading your visits..." />;

  const today = todayIso();
  const upcoming = visits
    .filter((v) => v.note?.follow_up_date && v.note.follow_up_date >= today)
    .sort((a, b) => a.note.follow_up_date.localeCompare(b.note.follow_up_date))[0];

  return (
    <div className="panel">
      <div className="row-between">
        <h2>My visits</h2>
      </div>
      <p className="page-intro">
        Every appointment you've booked, with the diagnosis, prescription and advice your doctor wrote.
      </p>

      {upcoming ? (
        <div className="follow-up-banner">
          <Icon name="book" size={18} />
          <span>
            Follow-up with <strong>{upcoming.doctor_name}</strong> on <strong>{formatDay(upcoming.note.follow_up_date)}</strong>
          </span>
          <Link className="secondary-btn" to="/patient/book">
            Book it
          </Link>
        </div>
      ) : null}

      {visits.length ? (
        <div className="visit-list">
          {visits.map((visit) => (
            <VisitCard
              key={visit.id}
              visit={visit}
              className={printingId === visit.id ? "print-target" : ""}
              showPatient={printingId === visit.id}
              actions={
                hasSharedNote(visit.note) ? (
                  <button
                    type="button"
                    className="icon-btn visit-print"
                    onClick={() => setPrintingId(visit.id)}
                    title="Print this visit"
                    aria-label="Print this visit"
                  >
                    <Icon name="printer" size={16} />
                  </button>
                ) : null
              }
            />
          ))}
        </div>
      ) : (
        <div className="card">
          <p>You haven't booked any appointments yet.</p>
          <Link className="primary-btn" to="/patient/book">
            Book an appointment
          </Link>
        </div>
      )}
    </div>
  );
}

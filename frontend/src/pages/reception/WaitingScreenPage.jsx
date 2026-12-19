import { useEffect, useMemo, useState } from "react";
import toast from "react-hot-toast";
import { Select } from "../../components/common/FormControls";
import Icon from "../../components/common/Icon";
import LoadingSpinner from "../../components/common/LoadingSpinner";
import QueueBoard from "../../components/queue/QueueBoard";
import api from "../../utils/api";

// Reception's preview of the waiting-room TV, with the link to open on the TV.
export default function WaitingScreenPage() {
  const [doctors, setDoctors] = useState(null);
  const [doctorId, setDoctorId] = useState("");

  useEffect(() => {
    api
      .get("/auth/doctors")
      .then((response) => {
        const rows = response.data || [];
        setDoctors(rows);
        if (rows.length) setDoctorId(String(rows[0].id));
      })
      .catch((error) => {
        setDoctors([]);
        toast.error(error?.response?.data?.error?.message || "Failed to load doctors");
      });
  }, []);

  const doctorOptions = useMemo(
    () => (doctors || []).map((doctor) => ({ value: String(doctor.id), label: doctor.name })),
    [doctors]
  );

  const tvLink = `${window.location.origin}/waiting-screen/${doctorId}`;
  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(tvLink);
      toast.success("Link copied. Open it on the waiting-room TV.");
    } catch {
      toast.error("Couldn't copy. Select the link and copy it instead.");
    }
  };

  if (doctors === null) return <LoadingSpinner label="Loading waiting screen..." />;

  return (
    <div className="panel">
      <div className="row-between waiting-screen-toolbar">
        <div>
          <h2>Waiting Screen</h2>
          <p className="muted">This is what patients see on the waiting-room TV. Names are shortened for privacy.</p>
        </div>
        {doctorOptions.length ? (
          <div className="waiting-screen-actions">
            <Select label="Doctor" value={doctorId} onChange={setDoctorId} options={doctorOptions} />
            <button type="button" className="secondary-btn" onClick={copyLink}>
              Copy TV link
            </button>
            <a className="primary-btn" href={tvLink} target="_blank" rel="noreferrer">
              <Icon name="screen" size={16} /> Open TV view
            </a>
          </div>
        ) : null}
      </div>

      {doctorId ? (
        <QueueBoard doctorId={doctorId} />
      ) : (
        <div className="card">
          <p>No doctors are available right now. A doctor's queue appears here once they're available.</p>
        </div>
      )}
    </div>
  );
}

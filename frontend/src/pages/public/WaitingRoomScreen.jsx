import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import QueueBoard from "../../components/queue/QueueBoard";
import api from "../../utils/api";

// Public page for the waiting-room TV: /waiting-screen/:doctorId.
// Without a doctor in the link it shows a picker, so whoever sets up the TV
// can choose the right room.
export default function WaitingRoomScreen() {
  const { doctorId } = useParams();
  const [doctors, setDoctors] = useState(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    document.body.classList.add("qb-body");
    return () => document.body.classList.remove("qb-body");
  }, []);

  useEffect(() => {
    if (doctorId) return;
    api
      .get("/auth/doctors")
      .then((response) => setDoctors(response.data || []))
      .catch(() => setFailed(true));
  }, [doctorId]);

  if (doctorId) return <QueueBoard doctorId={doctorId} tv />;

  return (
    <div className="qb qb-tv qb-picker">
      <div className="qb-message">
        <h2>Which room is this screen for?</h2>
        <p>Choose a doctor. The screen then shows their queue live, and you can bookmark the page.</p>
        {failed ? <p>Couldn't load the doctors. Check the connection and reload.</p> : null}
        {doctors && !doctors.length ? <p>No doctors have been set up yet.</p> : null}
        <div className="qb-picker-grid">
          {(doctors || []).map((doctor) => (
            <Link key={doctor.id} className="qb-picker-item" to={`/waiting-screen/${doctor.id}`}>
              {doctor.name}
              {doctor.availability_label ? <small>{doctor.availability_label}</small> : null}
            </Link>
          ))}
        </div>
      </div>
    </div>
  );
}

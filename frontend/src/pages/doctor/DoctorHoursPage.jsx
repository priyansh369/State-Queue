import ScheduleEditor from "../../components/schedule/ScheduleEditor";
import { useAuth } from "../../state/AuthContext";

export default function DoctorHoursPage() {
  const { user } = useAuth();
  return (
    <div className="panel">
      <h2>My hours</h2>
      <p className="page-intro">Set when you see patients. Bookings open and close on their own, so you don't have to switch them by hand.</p>
      <div className="card">{user?.id ? <ScheduleEditor doctorId={user.id} /> : null}</div>
    </div>
  );
}

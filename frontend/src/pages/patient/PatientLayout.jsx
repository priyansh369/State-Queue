import { Route, Routes } from "react-router-dom";
import AppShell from "../../components/layout/AppShell";
import ProfilePage from "../profile/ProfilePage";
import MyVisitsPage from "./MyVisitsPage";
import PatientDashboard from "./PatientDashboard";

export default function PatientLayout() {
  const links = [
    { to: "/patient", label: "Dashboard" },
    { to: "/patient/book", label: "Book Appointment" },
    { to: "/patient/visits", label: "My visits" },
    { to: "/patient/profile", label: "My profile" },
  ];

  return (
    <AppShell links={links}>
      <Routes>
        <Route path="/" element={<PatientDashboard />} />
        <Route path="/book" element={<PatientDashboard showBooking />} />
        <Route path="/visits" element={<MyVisitsPage />} />
        <Route path="/profile" element={<ProfilePage />} />
      </Routes>
    </AppShell>
  );
}


import { Route, Routes } from "react-router-dom";
import AppShell from "../../components/layout/AppShell";
import ProfilePage from "../profile/ProfilePage";
import DoctorDashboard from "./DoctorDashboard";
import DoctorHoursPage from "./DoctorHoursPage";

export default function DoctorLayout() {
  const links = [
    { to: "/doctor", label: "Today's Queue" },
    { to: "/doctor/hours", label: "My hours" },
    { to: "/doctor/profile", label: "My profile" },
  ];
  return (
    <AppShell links={links}>
      <Routes>
        <Route index element={<DoctorDashboard />} />
        <Route path="hours" element={<DoctorHoursPage />} />
        <Route path="profile" element={<ProfilePage />} />
      </Routes>
    </AppShell>
  );
}


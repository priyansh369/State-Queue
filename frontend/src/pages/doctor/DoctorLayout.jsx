import { Route, Routes } from "react-router-dom";
import AppShell from "../../components/layout/AppShell";
import ProfilePage from "../profile/ProfilePage";
import DoctorDashboard from "./DoctorDashboard";
import DoctorHoursPage from "./DoctorHoursPage";
import ReportsPage from "../../components/reports/ReportsPage";

export default function DoctorLayout() {
  const links = [
    { to: "/doctor", label: "Today's Queue" },
    { to: "/doctor/hours", label: "My hours" },
    { to: "/doctor/reports", label: "My reports" },
    { to: "/doctor/profile", label: "My profile" },
  ];
  return (
    <AppShell links={links}>
      <Routes>
        <Route index element={<DoctorDashboard />} />
        <Route path="hours" element={<DoctorHoursPage />} />
        <Route path="reports" element={<ReportsPage canPickDoctor={false} title="My reports" />} />
        <Route path="profile" element={<ProfilePage />} />
      </Routes>
    </AppShell>
  );
}


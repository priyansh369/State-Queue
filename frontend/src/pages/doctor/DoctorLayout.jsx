import { Route, Routes } from "react-router-dom";
import AppShell from "../../components/layout/AppShell";
import ProfilePage from "../profile/ProfilePage";
import DoctorDashboard from "./DoctorDashboard";

export default function DoctorLayout() {
  const links = [
    { to: "/doctor", label: "Today's Queue" },
    { to: "/doctor/profile", label: "My profile" },
  ];
  return (
    <AppShell links={links}>
      <Routes>
        <Route index element={<DoctorDashboard />} />
        <Route path="profile" element={<ProfilePage />} />
      </Routes>
    </AppShell>
  );
}


import { Route, Routes } from "react-router-dom";
import AppShell from "../../components/layout/AppShell";
import ProfilePage from "../profile/ProfilePage";
import AdminDashboard from "./AdminDashboard";
import ReportsPage from "../../components/reports/ReportsPage";

export default function AdminLayout() {
  const links = [
    { to: "/admin", label: "Staff & accounts" },
    { to: "/admin/reports", label: "Reports" },
    { to: "/admin/profile", label: "My profile" },
  ];
  return (
    <AppShell links={links}>
      <Routes>
        <Route index element={<AdminDashboard />} />
        <Route path="reports" element={<ReportsPage />} />
        <Route path="profile" element={<ProfilePage />} />
      </Routes>
    </AppShell>
  );
}

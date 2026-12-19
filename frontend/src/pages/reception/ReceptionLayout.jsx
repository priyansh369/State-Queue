import { Route, Routes } from "react-router-dom";
import AppShell from "../../components/layout/AppShell";
import ProfilePage from "../profile/ProfilePage";
import ReceptionDashboard from "./ReceptionDashboard";
import TokensPage from "./TokensPage";
import WaitingScreenPage from "./WaitingScreenPage";
import CheckInQrPage from "./CheckInQrPage";

export default function ReceptionLayout() {
  const links = [
    { to: "/reception", label: "Queue & Registration" },
    { to: "/reception/tokens", label: "Tokens" },
    { to: "/reception/waiting-screen", label: "Waiting Screen" },
    { to: "/reception/check-in", label: "Check-in QR" },
    { to: "/reception/profile", label: "My profile" },
  ];
  return (
    <AppShell links={links}>
      <Routes>
        <Route index element={<ReceptionDashboard />} />
        <Route path="tokens" element={<TokensPage />} />
        <Route path="waiting-screen" element={<WaitingScreenPage />} />
        <Route path="check-in" element={<CheckInQrPage />} />
        <Route path="profile" element={<ProfilePage />} />
      </Routes>
    </AppShell>
  );
}


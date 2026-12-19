import { useEffect, useState } from "react";
import toast from "react-hot-toast";
import ChangePasswordModal from "../../components/common/ChangePasswordModal";
import { TextInput } from "../../components/common/FormControls";
import Icon from "../../components/common/Icon";
import LoadingSpinner from "../../components/common/LoadingSpinner";
import { initials, ROLE_LABEL } from "../../components/layout/Sidebar";
import { useAuth } from "../../state/AuthContext";
import api from "../../utils/api";
import { parseApiDate } from "../../utils/format";

function errorMessage(error, fallback) {
  const data = error?.response?.data?.error;
  return data?.message || fallback;
}

function formatDate(value) {
  const date = parseApiDate(value);
  return date ? date.toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" }) : "-";
}

export default function ProfilePage() {
  const { user, updateUser, logout } = useAuth();
  const [profile, setProfile] = useState(null);
  const [loadError, setLoadError] = useState("");
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [saving, setSaving] = useState(false);
  const [passwordOpen, setPasswordOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);

  const signOutEverywhere = async () => {
    if (!window.confirm("Sign out on every device, including this one?")) return;
    try {
      setSigningOut(true);
      await api.post("/auth/logout-all");
      logout("Signed out on all devices");
    } catch (error) {
      toast.error(errorMessage(error, "Could not sign out other devices"));
      setSigningOut(false);
    }
  };

  const fillForm = (data) => setForm({ name: data.name, email: data.email, password: "" });

  useEffect(() => {
    let active = true;
    api
      .get("/auth/me")
      .then((res) => {
        if (!active) return;
        setProfile(res.data);
        fillForm(res.data);
        updateUser({ name: res.data.name, email: res.data.email });
      })
      .catch((error) => active && setLoadError(errorMessage(error, "Could not load your profile")));
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (loadError) {
    return (
      <div className="panel">
        <h2>My profile</h2>
        <div className="card">
          <p>{loadError}</p>
        </div>
      </div>
    );
  }
  if (!profile) return <LoadingSpinner label="Loading profile..." />;

  const emailChanged = form.email.trim().toLowerCase() !== profile.email.toLowerCase();
  const dirty = form.name.trim() !== profile.name || form.email.trim() !== profile.email;

  const save = async (event) => {
    event.preventDefault();
    try {
      setSaving(true);
      const res = await api.put("/auth/me", {
        name: form.name.trim(),
        email: form.email.trim(),
        current_password: emailChanged ? form.password : null,
      });
      setProfile(res.data);
      fillForm(res.data);
      updateUser({ name: res.data.name, email: res.data.email });
      toast.success("Profile updated");
    } catch (error) {
      toast.error(errorMessage(error, "Could not update your profile"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="panel">
      <h2>My profile</h2>

      <div className="card profile-hero">
        <span className="avatar profile-avatar">{initials(profile.name)}</span>
        <div className="profile-hero-text">
          <div className="profile-name">{profile.name}</div>
          <div className="profile-email">{profile.email}</div>
          <div className="profile-tags">
            <span className="pill">{ROLE_LABEL[profile.role] || profile.role}</span>
            {profile.role === "doctor" ? (
              <span className={`pill ${profile.is_available ? "pill-success" : "pill-danger"}`}>
                {profile.is_available ? "Available" : "Unavailable"}
              </span>
            ) : null}
          </div>
        </div>
        <div className="profile-facts">
          <div className="profile-fact">
            <span className="profile-fact-label">Member since</span>
            <span className="profile-fact-value">{formatDate(profile.created_at)}</span>
          </div>
          <div className="profile-fact">
            <span className="profile-fact-label">{profile.activity_label}</span>
            <span className="profile-fact-value">{profile.activity_count}</span>
          </div>
        </div>
      </div>

      <div className="grid-2 mt-lg">
        <div className="card">
          <h3>Personal details</h3>
          <form onSubmit={save}>
            <TextInput
              label="Full name"
              value={form.name}
              onChange={(value) => setForm((prev) => ({ ...prev, name: value }))}
              autoComplete="name"
              minLength={2}
              maxLength={120}
              required
            />
            <TextInput
              label="Email"
              type="email"
              value={form.email}
              onChange={(value) => setForm((prev) => ({ ...prev, email: value }))}
              autoComplete="email"
              required
            />
            {emailChanged ? (
              <>
                <TextInput
                  label="Current password"
                  type="password"
                  value={form.password}
                  onChange={(value) => setForm((prev) => ({ ...prev, password: value }))}
                  autoComplete="current-password"
                  required
                />
                <p className="profile-hint">You'll sign in with the new email from now on.</p>
              </>
            ) : null}
            <div className="profile-actions">
              <button className="primary-btn" disabled={saving || !dirty}>
                {saving ? "Saving..." : "Save changes"}
              </button>
              {dirty ? (
                <button type="button" className="secondary-btn" onClick={() => fillForm(profile)} disabled={saving}>
                  Cancel
                </button>
              ) : null}
            </div>
          </form>
        </div>

        <div className="card">
          <h3>Account &amp; security</h3>
          <div className="profile-row">
            <span className="profile-row-icon">
              <Icon name="lock" size={18} />
            </span>
            <div className="profile-row-text">
              <strong>Password</strong>
              <span>Use a strong password you don't use anywhere else.</span>
            </div>
            <button type="button" className="secondary-btn" onClick={() => setPasswordOpen(true)}>
              Change
            </button>
          </div>
          <div className="profile-row">
            <span className="profile-row-icon">
              <Icon name="shield" size={18} />
            </span>
            <div className="profile-row-text">
              <strong>Forgot your password?</strong>
              <span>Reception can give you a one-time reset code.</span>
            </div>
          </div>
          <div className="profile-row">
            <span className="profile-row-icon">
              <Icon name="screen" size={18} />
            </span>
            <div className="profile-row-text">
              <strong>Devices</strong>
              <span>
                Signed in on {profile.active_sessions || 1} device{(profile.active_sessions || 1) === 1 ? "" : "s"}.
                Lost a phone? Sign out everywhere.
              </span>
            </div>
            <button type="button" className="secondary-btn" onClick={signOutEverywhere} disabled={signingOut}>
              {signingOut ? "Signing out..." : "Sign out everywhere"}
            </button>
          </div>
          <div className="profile-row">
            <span className="profile-row-icon">
              <Icon name="logout" size={18} />
            </span>
            <div className="profile-row-text">
              <strong>Sign out</strong>
              <span>Signed in as {user?.email || profile.email}.</span>
            </div>
            <button type="button" className="danger-btn" onClick={() => logout()}>
              Log out
            </button>
          </div>
        </div>
      </div>

      <ChangePasswordModal open={passwordOpen} onClose={() => setPasswordOpen(false)} />
    </div>
  );
}

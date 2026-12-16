import { NavLink } from "react-router-dom";
import { useAuth } from "../../state/AuthContext";
import Icon, { BrandMark } from "../common/Icon";

function iconFor(label) {
  const l = String(label || "").toLowerCase();
  if (l.includes("token")) return "token";
  if (l.includes("waiting")) return "screen";
  if (l.includes("queue")) return "queue";
  if (l.includes("book")) return "book";
  return "dashboard";
}

const ROLE_LABEL = { patient: "Patient", doctor: "Doctor", receptionist: "Reception", admin: "Admin" };

export function initials(name) {
  const parts = String(name || "").trim().split(/\s+/).filter(Boolean);
  return (parts[0]?.[0] || "?").concat(parts.length > 1 ? parts[parts.length - 1][0] : "").toUpperCase();
}

export default function Sidebar({ links, open, onClose }) {
  const { user, logout } = useAuth();

  return (
    <>
      {open && <button className="sidebar-overlay" onClick={onClose} aria-label="Close menu" />}
      <aside className={`sidebar ${open ? "sidebar-open" : ""}`}>
        <div className="sidebar-brand">
          <BrandMark size={32} />
          <span>State Queue</span>
        </div>

        <div className="sidebar-section">Workspace</div>
        <nav className="sidebar-nav">
          {links.map((link) => (
            <NavLink
              key={link.to}
              to={link.to}
              end
              onClick={onClose}
              className={({ isActive }) => "sidebar-link" + (isActive ? " sidebar-link-active" : "")}
            >
              <Icon name={iconFor(link.label)} size={18} />
              <span>{link.label}</span>
            </NavLink>
          ))}
        </nav>

        {user ? (
          <div className="sidebar-user">
            <span className="avatar">{initials(user.name)}</span>
            <div className="sidebar-user-text">
              <span className="sidebar-user-name">{user.name || "Signed in"}</span>
              <span className="sidebar-user-role">{ROLE_LABEL[user.role] || user.role}</span>
            </div>
            <button
              type="button"
              className="icon-btn"
              onClick={() => logout()}
              aria-label="Log out"
              title="Log out"
            >
              <Icon name="logout" size={18} />
            </button>
          </div>
        ) : null}
      </aside>
    </>
  );
}

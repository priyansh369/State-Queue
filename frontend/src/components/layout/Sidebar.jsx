import { Link, NavLink } from "react-router-dom";
import { useAuth } from "../../state/AuthContext";
import Icon, { BrandMark } from "../common/Icon";

function iconFor(label) {
  const l = String(label || "").toLowerCase();
  if (l.includes("check-in")) return "qr";
  if (l.includes("report")) return "chart";
  if (l.includes("token")) return "token";
  if (l.includes("waiting")) return "screen";
  if (l.includes("queue")) return "queue";
  if (l.includes("book")) return "book";
  if (l.includes("profile")) return "user";
  if (l.includes("hours")) return "clock";
  if (l.includes("visits")) return "clipboard";
  if (l.includes("staff")) return "shield";
  return "dashboard";
}

export const ROLE_LABEL = { patient: "Patient", doctor: "Doctor", receptionist: "Reception", admin: "Admin" };

// Base URL of each role's workspace ("/reception" for receptionists).
export function rolePath(role) {
  return role === "receptionist" ? "/reception" : `/${role || ""}`;
}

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
            <Link
              to={`${rolePath(user.role)}/profile`}
              className="sidebar-user-link"
              onClick={onClose}
              title="My profile"
            >
              <span className="avatar">{initials(user.name)}</span>
              <span className="sidebar-user-text">
                <span className="sidebar-user-name">{user.name || "Signed in"}</span>
                <span className="sidebar-user-role">{ROLE_LABEL[user.role] || user.role}</span>
              </span>
            </Link>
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

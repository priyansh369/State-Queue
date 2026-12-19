import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../../state/AuthContext";
import { useNotifications } from "../../state/NotificationContext";
import ChangePasswordModal from "../common/ChangePasswordModal";
import Icon from "../common/Icon";
import ThemeSwitch from "../common/ThemeSwitch";
import { initials, ROLE_LABEL, rolePath } from "./Sidebar";

// Close a popup when the user clicks outside it or presses Escape.
function useDismiss(open, ref, close) {
  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => {
      if (ref.current && !ref.current.contains(e.target)) close();
    };
    const onKey = (e) => {
      if (e.key === "Escape") close();
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open, ref, close]);
}

const TITLE_BY_ROLE = {
  patient: "Patient portal",
  doctor: "Doctor workspace",
  receptionist: "Reception desk",
  admin: "Admin",
};

export default function Header({ onMenuToggle }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const { items, unreadCount, markAllRead, clearAll } = useNotifications();
  const [open, setOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [passwordOpen, setPasswordOpen] = useState(false);
  const panelRef = useRef(null);
  const menuRef = useRef(null);
  const closePanel = useRef(() => setOpen(false)).current;
  const closeMenu = useRef(() => setMenuOpen(false)).current;

  useDismiss(open, panelRef, closePanel);
  useDismiss(menuOpen, menuRef, closeMenu);

  const menuAction = (action) => () => {
    setMenuOpen(false);
    action();
  };

  const today = new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });

  return (
    <header className="header">
      <button className="icon-btn menu-btn" onClick={onMenuToggle} aria-label="Open menu">
        <Icon name="menu" size={20} />
      </button>
      <div className="header-heading">
        <div className="header-title">{TITLE_BY_ROLE[user?.role] || "State Queue"}</div>
        <div className="header-subtitle">{today}</div>
      </div>
      {user && (
        <div className="header-right">
          <div className="header-notifications" ref={panelRef}>
            <button
              type="button"
              className="icon-btn"
              onClick={() => {
                const next = !open;
                setOpen(next);
                setMenuOpen(false);
                if (next) markAllRead();
              }}
              aria-label={unreadCount ? `Notifications (${unreadCount} unread)` : "Notifications"}
              title="Notifications"
            >
              <Icon name="bell" size={18} />
              {unreadCount > 0 ? <span className="notification-badge">{unreadCount}</span> : null}
            </button>
            {open ? (
              <div className="notification-panel">
                <div className="notification-header">
                  <strong>Notifications</strong>
                  {items.length ? (
                    <button type="button" className="link-btn" onClick={clearAll}>
                      Clear all
                    </button>
                  ) : null}
                </div>
                <div className="notification-list">
                  {items.length ? (
                    items.slice(0, 10).map((item) => (
                      <div key={item.id} className="notification-item">
                        <span className="notification-dot" />
                        <div>
                          <div className="notification-item-title">{item.title}</div>
                          <div className="notification-item-message">{item.message}</div>
                        </div>
                      </div>
                    ))
                  ) : (
                    <div className="notification-empty">
                      <Icon name="bell" size={22} />
                      You're all caught up.
                    </div>
                  )}
                </div>
              </div>
            ) : null}
          </div>
          <div className="profile-menu-wrap" ref={menuRef}>
            <button
              type="button"
              className="avatar header-avatar"
              onClick={() => {
                setMenuOpen((prev) => !prev);
                setOpen(false);
              }}
              aria-label="Account menu"
              aria-haspopup="menu"
              aria-expanded={menuOpen}
              title={user.name}
            >
              {initials(user.name)}
            </button>
            {menuOpen ? (
              <div className="profile-menu" role="menu">
                <div className="profile-menu-head">
                  <span className="avatar">{initials(user.name)}</span>
                  <div className="profile-menu-who">
                    <strong>{user.name || "Signed in"}</strong>
                    {user.email ? <span>{user.email}</span> : null}
                    <span className="profile-menu-role">{ROLE_LABEL[user.role] || user.role}</span>
                  </div>
                </div>
                <button
                  type="button"
                  role="menuitem"
                  className="profile-menu-item"
                  onClick={menuAction(() => navigate(`${rolePath(user.role)}/profile`))}
                >
                  <Icon name="user" size={17} />
                  My profile
                </button>
                <button
                  type="button"
                  role="menuitem"
                  className="profile-menu-item"
                  onClick={menuAction(() => setPasswordOpen(true))}
                >
                  <Icon name="lock" size={17} />
                  Change password
                </button>
                <div className="theme-switch-label">Appearance</div>
                <ThemeSwitch />
                <button
                  type="button"
                  role="menuitem"
                  className="profile-menu-item profile-menu-danger"
                  onClick={menuAction(() => logout())}
                >
                  <Icon name="logout" size={17} />
                  Log out
                </button>
              </div>
            ) : null}
          </div>
          <ChangePasswordModal open={passwordOpen} onClose={() => setPasswordOpen(false)} />
        </div>
      )}
    </header>
  );
}

import { useEffect, useRef, useState } from "react";
import { useAuth } from "../../state/AuthContext";
import { useNotifications } from "../../state/NotificationContext";
import ChangePasswordModal from "../common/ChangePasswordModal";
import Icon from "../common/Icon";
import { initials } from "./Sidebar";

const TITLE_BY_ROLE = {
  patient: "Patient portal",
  doctor: "Doctor workspace",
  receptionist: "Reception desk",
  admin: "Admin",
};

export default function Header({ onMenuToggle }) {
  const { user } = useAuth();
  const { items, unreadCount, markAllRead, clearAll } = useNotifications();
  const [open, setOpen] = useState(false);
  const [passwordOpen, setPasswordOpen] = useState(false);
  const panelRef = useRef(null);

  // Close the notification panel on outside click.
  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => {
      if (panelRef.current && !panelRef.current.contains(e.target)) setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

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
          <button
            type="button"
            className="icon-btn"
            onClick={() => setPasswordOpen(true)}
            aria-label="Change password"
            title="Change password"
          >
            <Icon name="lock" size={18} />
          </button>
          <div className="header-notifications" ref={panelRef}>
            <button
              type="button"
              className="icon-btn"
              onClick={() => {
                const next = !open;
                setOpen(next);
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
          <span className="avatar header-avatar" title={user.name}>
            {initials(user.name)}
          </span>
          <ChangePasswordModal open={passwordOpen} onClose={() => setPasswordOpen(false)} />
        </div>
      )}
    </header>
  );
}

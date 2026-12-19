import { useState } from "react";
import ThemeSwitch from "../common/ThemeSwitch";
import Icon, { BrandMark } from "../common/Icon";

const FEATURES = [
  { icon: "pulse", text: "Live queue updates for every desk" },
  { icon: "alert", text: "Emergencies surface to the top" },
  { icon: "clock", text: "Wait estimates patients can trust" },
];

// Decorative preview of the product on the brand panel (not live data).
function QueuePreview() {
  return (
    <div className="auth-preview" aria-hidden="true">
      <div className="auth-preview-head">
        <span>Now serving</span>
        <span className="auth-preview-live">
          <i /> Live
        </span>
      </div>
      <div className="auth-preview-now">
        <strong>12</strong>
        <div>
          <div className="auth-preview-line w-70" />
          <div className="auth-preview-line w-40" />
        </div>
      </div>
      <div className="auth-preview-list">
        {[13, 14, 15].map((n, i) => (
          <div className="auth-preview-row" key={n}>
            <span className="auth-preview-num">{n}</span>
            <div className="auth-preview-line" style={{ width: `${60 - i * 12}%` }} />
            {i === 0 ? <span className="auth-preview-tag">Next</span> : null}
          </div>
        ))}
      </div>
    </div>
  );
}

export default function AuthLayout({ title, subtitle, children, footer }) {
  return (
    <div className="auth-shell">
      <aside className="auth-aside">
        <div className="auth-brand">
          <BrandMark size={38} />
          <span>State Queue</span>
        </div>
        <div className="auth-aside-body">
          <h2>Shorter waits.<br />Calmer clinics.</h2>
          <p>One shared, real-time queue for reception, doctors and patients.</p>
          <QueuePreview />
          <ul className="auth-features">
            {FEATURES.map((f) => (
              <li key={f.text}>
                <span className="auth-feature-icon">
                  <Icon name={f.icon} size={16} />
                </span>
                {f.text}
              </li>
            ))}
          </ul>
        </div>
        <div className="auth-aside-foot">© {new Date().getFullYear()} State Queue</div>
      </aside>

      <main className="auth-main">
        <ThemeSwitch compact className="auth-theme-switch" />
        <div className="auth-panel">
          <div className="auth-brand auth-brand-mobile">
            <BrandMark size={34} />
            <span>State Queue</span>
          </div>
          <h1 className="auth-title">{title}</h1>
          {subtitle ? <p className="auth-subtitle">{subtitle}</p> : null}
          {children}
          {footer ? <div className="auth-footer">{footer}</div> : null}
        </div>
      </main>
    </div>
  );
}

export function AuthField({ label, hint, action, children }) {
  return (
    <label className="auth-field">
      <span className="auth-label-row">
        <span className="auth-label">{label}</span>
        {action}
      </span>
      {children}
      {hint ? <span className="auth-hint">{hint}</span> : null}
    </label>
  );
}

export function PasswordInput({ value, onChange, ...rest }) {
  const [show, setShow] = useState(false);
  return (
    <div className="auth-input-wrap">
      <input
        className="auth-input has-action"
        type={show ? "text" : "password"}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        {...rest}
      />
      <button
        type="button"
        className="auth-input-action"
        onClick={() => setShow((s) => !s)}
        aria-label={show ? "Hide password" : "Show password"}
      >
        <Icon name={show ? "eyeOff" : "eye"} size={18} />
      </button>
    </div>
  );
}

// Mirrors the backend rule in schemas.py (_check_password_strength).
const RULES = [
  { label: "8+ characters", test: (v) => v.length >= 8 },
  { label: "Uppercase", test: (v) => /[A-Z]/.test(v) },
  { label: "Lowercase", test: (v) => /[a-z]/.test(v) },
  { label: "Number", test: (v) => /\d/.test(v) },
  { label: "Symbol", test: (v) => /[^A-Za-z0-9]/.test(v) },
];

export function passwordMeetsRules(value) {
  return RULES.every((r) => r.test(value || ""));
}

export function PasswordRules({ value }) {
  return (
    <ul className="pw-rules" aria-label="Password requirements">
      {RULES.map((r) => {
        const ok = r.test(value || "");
        return (
          <li key={r.label} className={ok ? "ok" : ""}>
            <Icon name={ok ? "check" : "circle"} size={13} strokeWidth={ok ? 2.4 : 1.8} />
            {r.label}
          </li>
        );
      })}
    </ul>
  );
}

export function SubmitButton({ loading, loadingText, children }) {
  return (
    <button type="submit" className="auth-submit" disabled={loading}>
      {loading ? (
        <>
          <span className="spinner spinner-light" /> {loadingText}
        </>
      ) : (
        <>
          {children} <Icon name="arrowRight" size={16} />
        </>
      )}
    </button>
  );
}

import { setThemePreference, useTheme } from "../../utils/theme";
import Icon from "./Icon";

const OPTIONS = [
  { value: "light", label: "Light", icon: "sun" },
  { value: "dark", label: "Dark", icon: "moon" },
  { value: "system", label: "Auto", icon: "monitor", title: "Match my device" },
];

// Light / Dark / Auto picker. `compact` shows icons only (sign-in pages).
export default function ThemeSwitch({ compact = false, className = "" }) {
  const { preference } = useTheme();
  return (
    <div className={`theme-switch ${compact ? "is-compact" : ""} ${className}`} role="group" aria-label="Appearance">
      {OPTIONS.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={preference === option.value}
          title={option.title || `${option.label} mode`}
          aria-label={compact ? option.title || `${option.label} mode` : undefined}
          onClick={() => setThemePreference(option.value)}
        >
          <Icon name={option.icon} size={14} />
          {compact ? null : option.label}
        </button>
      ))}
    </div>
  );
}

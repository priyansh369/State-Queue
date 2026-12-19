// Light / dark / follow-the-device appearance, remembered per browser.
// index.html applies the saved choice before the first paint (no white flash);
// this module keeps it in sync afterwards.
import { useEffect, useState, useSyncExternalStore } from "react";

const KEY = "statq_theme";
const CHOICES = ["light", "dark", "system"];
const media = typeof window !== "undefined" ? window.matchMedia("(prefers-color-scheme: dark)") : null;
const listeners = new Set();

export function getThemePreference() {
  try {
    const saved = localStorage.getItem(KEY);
    return CHOICES.includes(saved) ? saved : "system";
  } catch {
    return "system";
  }
}

function resolve(preference) {
  if (preference === "system") return media?.matches ? "dark" : "light";
  return preference;
}

function apply() {
  const theme = resolve(getThemePreference());
  const root = document.documentElement;
  root.dataset.theme = theme;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "dark" ? "#0c1311" : "#0d9488");
  listeners.forEach((listener) => listener());
}

export function setThemePreference(preference) {
  try {
    localStorage.setItem(KEY, preference);
  } catch {
    /* storage blocked: still switch for this page */
  }
  apply();
}

if (media) {
  media.addEventListener("change", () => {
    if (getThemePreference() === "system") apply();
  });
  // Another tab changed the choice.
  window.addEventListener("storage", (event) => {
    if (event.key === KEY) apply();
  });
}

function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** { preference: "light" | "dark" | "system", theme: "light" | "dark" } */
export function useTheme() {
  const theme = useSyncExternalStore(subscribe, () => document.documentElement.dataset.theme || "light");
  return { preference: getThemePreference(), theme };
}

/** Current values of CSS colour tokens, for libraries that need real colours (charts). */
export function useThemeColors(names) {
  const { theme } = useTheme();
  const key = names.join(",");
  const read = () => {
    const style = getComputedStyle(document.documentElement);
    return Object.fromEntries(names.map((name) => [name, style.getPropertyValue(`--${name}`).trim()]));
  };
  const [colors, setColors] = useState(read);
  useEffect(() => {
    setColors(read());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [theme, key]);
  return colors;
}

import { createContext, useContext, useEffect, useMemo, useRef, useState } from "react";
import toast from "react-hot-toast";
import { useNavigate } from "react-router-dom";
import api, { readStoredAuth, SESSION_ENDED_EVENT, STORAGE_KEY, TOKENS_REFRESHED_EVENT } from "../utils/api";
import { decodeJwt } from "../utils/jwt";

const AuthContext = createContext(null);

function buildUserFromSession(stored) {
  if (!stored?.token) return null;
  const payload = decodeJwt(stored.token);
  if (!payload?.sub || !payload?.role) return null;
  return {
    token: stored.token,
    role: payload.role,
    user: {
      id: Number(stored.user?.id ?? payload.sub),
      role: payload.role,
      name: stored.user?.name ?? stored.name ?? "",
      email: stored.user?.email ?? "",
    },
  };
}

export function AuthProvider({ children }) {
  const navigate = useNavigate();
  const [user, setUser] = useState(null);
  const [token, setToken] = useState(null);
  const [isInitializing, setIsInitializing] = useState(true);

  // Clear this browser's login state (no server call).
  const clearLocal = () => {
    setUser(null);
    setToken(null);
    localStorage.removeItem(STORAGE_KEY);
  };

  const logout = (reason = "Logged out") => {
    const refreshToken = readStoredAuth()?.refreshToken;
    clearLocal();
    // End the session on the server too, so the tokens can't be reused.
    if (refreshToken) api.post("/auth/logout", { refresh_token: refreshToken }).catch(() => {});
    if (reason) toast(reason);
    navigate("/login", { replace: true });
  };

  const navigateRef = useRef(navigate);
  navigateRef.current = navigate;

  useEffect(() => {
    // The API client could not renew the session (signed out elsewhere, disabled, expired).
    const onEnded = (event) => {
      if (!readStoredAuth()) return;
      clearLocal();
      toast.error(event.detail?.message || "Your session has ended. Please sign in again.", { id: "session-ended" });
      navigateRef.current("/login", { replace: true });
    };
    const onRefreshed = (event) => setToken(event.detail?.token || null);
    // Signed out in another tab.
    const onStorage = (event) => {
      if (event.key === STORAGE_KEY && !event.newValue) {
        setUser(null);
        setToken(null);
        navigateRef.current("/login", { replace: true });
      }
    };
    window.addEventListener(SESSION_ENDED_EVENT, onEnded);
    window.addEventListener(TOKENS_REFRESHED_EVENT, onRefreshed);
    window.addEventListener("storage", onStorage);
    return () => {
      window.removeEventListener(SESSION_ENDED_EVENT, onEnded);
      window.removeEventListener(TOKENS_REFRESHED_EVENT, onRefreshed);
      window.removeEventListener("storage", onStorage);
    };
  }, []);

  useEffect(() => {
    const stored = readStoredAuth();
    const restored = buildUserFromSession(stored);
    if (restored) {
      setUser(restored.user);
      setToken(restored.token);
      if (restored.role === "patient") {
        // Reset patient queue session on app re-entry so dashboard starts clean.
        localStorage.removeItem("smarthospital_patient_id");
      }
      localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({
          token: restored.token,
          refreshToken: stored.refreshToken,
          role: restored.role,
          user: restored.user,
        })
      );
    } else if (stored) {
      localStorage.removeItem(STORAGE_KEY);
    }
    setIsInitializing(false);
  }, []);

  const login = async (email, password) => {
    const formData = new FormData();
    formData.append("username", email);
    formData.append("password", password);
    const res = await api.post("/auth/login", formData);
    const { access_token, refresh_token, user_id, role, name } = res.data;
    const decoded = decodeJwt(access_token);
    if (!decoded?.sub || !decoded?.role || decoded.role !== role) {
      throw new Error("Invalid token payload");
    }
    const restoredRole = decoded.role;
    const u = { id: user_id, role: restoredRole, name, email };
    setUser(u);
    setToken(access_token);
    if (restoredRole === "patient") {
      // Start with no active queue context on each fresh login.
      localStorage.removeItem("smarthospital_patient_id");
    }
    localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({ token: access_token, refreshToken: refresh_token, role: restoredRole, user: u })
    );
    toast.success("Logged in");
    return u;
  };

  const register = async ({ name, email, password, role }) => {
    const res = await api.post("/auth/register", { name, email, password, role });
    if (res.data?.account_status === "pending") {
      toast.success(res.data.message, { duration: 8000 });
    } else {
      toast.success("Registered successfully");
    }
    return res.data;
  };

  // Keep the signed-in user's name/email in sync after a profile edit.
  const updateUser = (changes) => {
    setUser((prev) => {
      if (!prev) return prev;
      const next = { ...prev, ...changes };
      const stored = readStoredAuth();
      if (stored) localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...stored, user: next }));
      return next;
    });
  };

  const contextValue = useMemo(
    () => ({ user, token, isInitializing, login, register, logout, updateUser }),
    [user, token, isInitializing]
  );

  return <AuthContext.Provider value={contextValue}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  return useContext(AuthContext);
}

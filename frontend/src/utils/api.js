import axios from "axios";
import { decodeJwt } from "./jwt";

export const STORAGE_KEY = "smarthospital_auth";
// Fired on window when tokens are renewed / when the session can't be renewed.
export const TOKENS_REFRESHED_EVENT = "statq:tokens-refreshed";
export const SESSION_ENDED_EVENT = "statq:session-ended";

const BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";

const api = axios.create({ baseURL: BASE_URL });

export function readStoredAuth() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
  } catch {
    return null;
  }
}

function writeTokens(data) {
  const stored = readStoredAuth();
  if (!stored) return null; // signed out meanwhile: don't resurrect the session
  const next = { ...stored, token: data.access_token, refreshToken: data.refresh_token };
  localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
  window.dispatchEvent(new CustomEvent(TOKENS_REFRESHED_EVENT, { detail: { token: data.access_token } }));
  return next;
}

function endSession(message) {
  window.dispatchEvent(new CustomEvent(SESSION_ENDED_EVENT, { detail: { message } }));
}

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// Only one renewal at a time, across all open tabs (they share localStorage).
function withRefreshLock(fn) {
  if (typeof navigator !== "undefined" && navigator.locks?.request) {
    return navigator.locks.request("statq-token-refresh", fn);
  }
  return fn();
}

let inFlight = null;

/**
 * Renew the access token. `staleToken` is the token that just failed: if
 * another tab already renewed it, the new stored token is used instead.
 * Resolves to the new access token, or null when the session is over.
 */
export function refreshAccessToken(staleToken) {
  if (!inFlight) {
    inFlight = withRefreshLock(async () => {
      const stored = readStoredAuth();
      if (!stored?.refreshToken) return null;
      if (stored.token && stored.token !== staleToken) return stored.token; // another tab did it
      for (let attempt = 0; attempt < 2; attempt += 1) {
        try {
          const res = await axios.post(`${BASE_URL}/auth/refresh`, { refresh_token: stored.refreshToken });
          return writeTokens(res.data)?.token || null;
        } catch (error) {
          const code = error?.response?.status;
          if (code === 409) {
            // Renewed in another tab a moment ago: pick up its tokens.
            await wait(800);
            const latest = readStoredAuth();
            if (latest?.token && latest.token !== staleToken) return latest.token;
            continue;
          }
          if (code === 401 || code === 403) {
            endSession(error?.response?.data?.error?.message || "Your session has ended. Please sign in again.");
            return null;
          }
          throw error; // network trouble: keep the session, let the caller fail
        }
      }
      return null;
    }).finally(() => {
      inFlight = null;
    });
  }
  return inFlight;
}

/** A usable access token, renewed first if it expires within a minute (used by the WebSocket). */
export async function getFreshAccessToken() {
  const stored = readStoredAuth();
  if (!stored?.token) return null;
  const exp = decodeJwt(stored.token)?.exp;
  if (exp && exp * 1000 - Date.now() > 60_000) return stored.token;
  try {
    return await refreshAccessToken(stored.token);
  } catch {
    return stored.token;
  }
}

api.interceptors.request.use((config) => {
  const token = readStoredAuth()?.token;
  if (token) {
    // eslint-disable-next-line no-param-reassign
    config.headers = config.headers || {};
    // eslint-disable-next-line no-param-reassign
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// On 401, renew the access token once and repeat the request.
api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const original = error?.config;
    const isAuthCall = /\/auth\/(login|refresh|logout)/.test(original?.url || "");
    if (error?.response?.status !== 401 || !original || original._retried || isAuthCall) {
      return Promise.reject(error);
    }
    const sent = String(original.headers?.Authorization || "").replace(/^Bearer /, "");
    if (!readStoredAuth()?.refreshToken) {
      if (sent) endSession("Your session has ended. Please sign in again.");
      return Promise.reject(error);
    }
    const token = await refreshAccessToken(sent);
    if (!token) return Promise.reject(error);
    original._retried = true;
    original.headers.Authorization = `Bearer ${token}`;
    return api(original);
  }
);

export default api;

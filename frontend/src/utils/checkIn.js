// Remembers a scanned check-in code while the patient signs in, so the login
// page can send them straight back to finish checking in.
const PENDING_KEY = "statq_pending_check_in";

export function savePendingCheckIn(code) {
  try {
    sessionStorage.setItem(PENDING_KEY, code);
  } catch {
    /* storage blocked: the patient just scans again */
  }
}

export function takePendingCheckIn() {
  try {
    const code = sessionStorage.getItem(PENDING_KEY);
    sessionStorage.removeItem(PENDING_KEY);
    return code;
  } catch {
    return null;
  }
}

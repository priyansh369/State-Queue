import { useEffect, useMemo, useState } from "react";
import toast from "react-hot-toast";
import api from "../../utils/api";
import LoadingSpinner from "../common/LoadingSpinner";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const DEFAULT_HOURS = { start: "09:00", end: "17:00" };

function errorMessage(error, fallback) {
  return error?.response?.data?.error?.message || fallback;
}

const hhmm = (value) => String(value || "").slice(0, 5);

function toRows(hours) {
  const byDay = Object.fromEntries((hours || []).map((h) => [h.weekday, h]));
  return DAYS.map((_, weekday) => ({
    weekday,
    on: Boolean(byDay[weekday]),
    start: hhmm(byDay[weekday]?.start) || DEFAULT_HOURS.start,
    end: hhmm(byDay[weekday]?.end) || DEFAULT_HOURS.end,
  }));
}

function formatDay(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString([], { weekday: "short", day: "numeric", month: "short", year: "numeric" });
}

// Weekly hours + days off for one doctor. Used by the doctor ("My hours") and by admins.
export default function ScheduleEditor({ doctorId, onSaved }) {
  const [data, setData] = useState(null);
  const [rows, setRows] = useState(toRows([]));
  const [saving, setSaving] = useState(false);
  const [leaveDay, setLeaveDay] = useState("");
  const [leaveReason, setLeaveReason] = useState("");
  const [addingLeave, setAddingLeave] = useState(false);

  const apply = (schedule) => {
    setData(schedule);
    setRows(toRows(schedule.hours));
    onSaved?.(schedule);
  };

  useEffect(() => {
    let cancelled = false;
    setData(null);
    api
      .get(`/schedule/${doctorId}`)
      .then((response) => {
        if (cancelled) return;
        setData(response.data);
        setRows(toRows(response.data.hours));
      })
      .catch((error) => toast.error(errorMessage(error, "Couldn't load the schedule")));
    return () => {
      cancelled = true;
    };
  }, [doctorId]);

  const savedRows = useMemo(() => toRows(data?.hours), [data]);
  const dirty = JSON.stringify(rows) !== JSON.stringify(savedRows);
  const invalid = rows.find((r) => r.on && (!r.start || !r.end || r.start >= r.end));

  const update = (weekday, patch) =>
    setRows((prev) => prev.map((r) => (r.weekday === weekday ? { ...r, ...patch } : r)));

  const copyMondayToWeekdays = () => {
    const monday = rows[0];
    setRows((prev) => prev.map((r) => (r.weekday >= 1 && r.weekday <= 4 ? { ...r, on: monday.on, start: monday.start, end: monday.end } : r)));
  };

  const save = async (nextRows = rows) => {
    setSaving(true);
    try {
      const hours = nextRows.filter((r) => r.on).map((r) => ({ weekday: r.weekday, start: r.start, end: r.end }));
      const response = await api.put(`/schedule/${doctorId}`, { hours });
      apply(response.data);
      toast.success(hours.length ? "Working hours saved" : "Working hours cleared");
    } catch (error) {
      toast.error(errorMessage(error, "Couldn't save the hours"));
    } finally {
      setSaving(false);
    }
  };

  const clearHours = () => {
    if (!window.confirm("Clear all working hours? Patients can then book whenever you're marked available.")) return;
    save(rows.map((r) => ({ ...r, on: false })));
  };

  const addLeave = async (event) => {
    event.preventDefault();
    if (!leaveDay) return;
    setAddingLeave(true);
    try {
      const response = await api.post(`/schedule/${doctorId}/leave`, { day: leaveDay, reason: leaveReason || null });
      apply(response.data);
      setLeaveDay("");
      setLeaveReason("");
      toast.success("Day off added");
    } catch (error) {
      toast.error(errorMessage(error, "Couldn't add the day off"));
    } finally {
      setAddingLeave(false);
    }
  };

  const removeLeave = async (leave) => {
    try {
      const response = await api.delete(`/schedule/${doctorId}/leave/${leave.id}`);
      apply(response.data);
      toast.success("Day off removed");
    } catch (error) {
      toast.error(errorMessage(error, "Couldn't remove the day off"));
    }
  };

  if (!data) return <LoadingSpinner label="Loading schedule..." />;

  const status = data.availability;
  const today = new Date();
  const minDay = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
  const timezoneNote = data.timezone === "Asia/Kolkata" ? "India time" : data.timezone.replace(/_/g, " ");

  return (
    <div className="schedule-editor">
      <div className={`schedule-status ${status.bookable ? "is-open" : "is-closed"}`}>
        <span className="schedule-status-dot" />
        <div>
          <strong>{status.bookable ? "Taking bookings" : "Not taking bookings"}</strong>
          <span>{status.availability_message || status.availability_label}</span>
        </div>
      </div>

      <section className="schedule-section">
        <div className="schedule-section-head">
          <div>
            <h4>Weekly hours</h4>
            <p>
              Patients can book from the start of the day until closing time. Times are {timezoneNote}.
            </p>
          </div>
          <button type="button" className="link-btn" onClick={copyMondayToWeekdays}>
            Copy Monday to Tue–Fri
          </button>
        </div>

        {!data.hours.length && !dirty ? (
          <p className="schedule-note">
            No hours set yet, so patients can book whenever {data.doctor_name} is marked available. Turn on the days
            below to set hours.
          </p>
        ) : null}

        <div className="schedule-days">
          {rows.map((row) => {
            const bad = row.on && row.start >= row.end;
            return (
              <div key={row.weekday} className={`schedule-day ${row.on ? "" : "is-off"}`}>
                <label className="schedule-toggle">
                  <input type="checkbox" checked={row.on} onChange={(e) => update(row.weekday, { on: e.target.checked })} />
                  <span>{DAYS[row.weekday]}</span>
                </label>
                {row.on ? (
                  <div className="schedule-times">
                    <input
                      type="time"
                      aria-label={`${DAYS[row.weekday]} start`}
                      value={row.start}
                      onChange={(e) => update(row.weekday, { start: e.target.value })}
                      aria-invalid={bad}
                    />
                    <span>to</span>
                    <input
                      type="time"
                      aria-label={`${DAYS[row.weekday]} end`}
                      value={row.end}
                      onChange={(e) => update(row.weekday, { end: e.target.value })}
                      aria-invalid={bad}
                    />
                  </div>
                ) : (
                  <span className="schedule-off">Not working</span>
                )}
              </div>
            );
          })}
        </div>
        {invalid ? <p className="schedule-error">{DAYS[invalid.weekday]}: the end time must be after the start time.</p> : null}

        <div className="schedule-actions">
          {data.hours.length ? (
            <button type="button" className="secondary-btn" onClick={clearHours} disabled={saving}>
              Clear hours
            </button>
          ) : null}
          <button type="button" className="primary-btn" onClick={() => save()} disabled={!dirty || Boolean(invalid) || saving}>
            {saving ? "Saving..." : "Save hours"}
          </button>
        </div>
      </section>

      <section className="schedule-section">
        <div className="schedule-section-head">
          <div>
            <h4>Days off</h4>
            <p>No bookings are taken on these days, even within working hours.</p>
          </div>
        </div>
        <form className="leave-form" onSubmit={addLeave}>
          <input type="date" aria-label="Day off" min={minDay} value={leaveDay} onChange={(e) => setLeaveDay(e.target.value)} required />
          <input
            type="text"
            aria-label="Reason (optional)"
            placeholder="Reason (optional), e.g. conference"
            maxLength={120}
            value={leaveReason}
            onChange={(e) => setLeaveReason(e.target.value)}
          />
          <button type="submit" className="secondary-btn" disabled={!leaveDay || addingLeave}>
            Add day off
          </button>
        </form>
        {data.leave.length ? (
          <ul className="leave-list">
            {data.leave.map((leave) => (
              <li key={leave.id}>
                <div>
                  <strong>{formatDay(leave.day)}</strong>
                  {leave.reason ? <span>{leave.reason}</span> : null}
                </div>
                <button type="button" className="link-btn danger" onClick={() => removeLeave(leave)}>
                  Remove
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="schedule-note">No upcoming days off.</p>
        )}
      </section>
    </div>
  );
}

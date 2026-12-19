import { useCallback, useEffect, useMemo, useState } from "react";
import toast from "react-hot-toast";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import LoadingSpinner from "../../components/common/LoadingSpinner";
import Modal from "../../components/common/Modal";
import StatCard from "../../components/common/StatCard";
import Table from "../../components/common/Table";
import { useAuth } from "../../state/AuthContext";
import api from "../../utils/api";
import { useThemeColors } from "../../utils/theme";
import { subscribeQueueUpdates } from "../../utils/realtime";
import Icon from "../../components/common/Icon";
import VisitNotesModal from "../../components/visits/VisitNotesModal";
import ArrivalBadge from "../../components/queue/ArrivalBadge";

const CHART_TOKENS = ["chart-grid", "chart-axis", "chart-bar", "chart-cursor"];

export default function DoctorDashboard() {
  const { user } = useAuth();
  const chart = useThemeColors(CHART_TOKENS);
  const [stats, setStats] = useState(null);
  const [queue, setQueue] = useState([]);
  const [selected, setSelected] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [isAvailable, setIsAvailable] = useState(true);
  const [bookingStatus, setBookingStatus] = useState(null);
  const [isUpdatingAvailability, setIsUpdatingAvailability] = useState(false);
  const [clockMs, setClockMs] = useState(Date.now());
  const [queueSyncedAtMs, setQueueSyncedAtMs] = useState(Date.now());
  const [seenToday, setSeenToday] = useState([]);
  const [notesFor, setNotesFor] = useState(null);
  const closeNotes = useCallback(() => setNotesFor(null), []);

  const formatWait = (seconds, minutesFallback = 0) => {
    const base = Number.isFinite(Number(seconds))
      ? Number(seconds)
      : Number(minutesFallback || 0) * 60;
    const elapsed = Math.max(0, Math.floor((clockMs - queueSyncedAtMs) / 1000));
    const total = base + elapsed;
    const mm = Math.floor(total / 60);
    const ss = total % 60;
    return `${mm}:${String(ss).padStart(2, "0")}`;
  };


  const loadAll = useCallback(async ({ background = false } = {}) => {
    if (background) setIsRefreshing(true);
    else setIsLoading(true);
    try {
      const [statsRes, queueRes, availabilityRes, seenRes] = await Promise.all([
        api.get("/doctor/dashboard/stats"),
        api.get("/doctor/queue"),
        api.get("/doctor/availability"),
        api.get("/visits/today"),
      ]);
      setSeenToday(seenRes.data);
      setStats(statsRes.data);
      setQueue(queueRes.data);
      setQueueSyncedAtMs(Date.now());
      setIsAvailable(Boolean(availabilityRes.data?.is_available));
      setBookingStatus(availabilityRes.data);
    } catch (error) {
      toast.error(error?.response?.data?.error?.message || "Failed to load doctor dashboard");
    } finally {
      setIsLoading(false);
      setIsRefreshing(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  useEffect(() => {
    const interval = setInterval(() => setClockMs(Date.now()), 1000);
    return () => clearInterval(interval);
  }, []);

  useEffect(() => {
    const unsubscribe = subscribeQueueUpdates((message) => {
      if (message?.type !== "appointment_update" && message?.type !== "queue_update") return;
      const payload = message?.data;
      if (!payload) return;
      const myId = Number(user?.id);
      const affectsMe =
        !payload.doctor_id ||
        Number(payload.doctor_id) === myId ||
        Number(payload.previous_doctor_id) === myId;
      if (!affectsMe) return;
      loadAll({ background: true });
    });
    return () => unsubscribe();
  }, [loadAll, user?.id]);

  const startServing = async (id) => {
    try {
      await api.put(`/doctor/start/${id}`);
      toast.success("Started serving");
      await loadAll({ background: true });
    } catch (error) {
      toast.error(error?.response?.data?.error?.message || "Failed to start patient");
    }
  };

  const markCompleted = async (id) => {
    try {
      await api.put(`/doctor/complete/${id}`);
      toast.success("Marked as completed");
      setSelected(null);
      await loadAll({ background: true });
    } catch (error) {
      toast.error(error?.response?.data?.error?.message || "Failed to complete patient");
    }
  };

  const nowServing = queue.length ? queue[0] : null;
  const toggleAvailability = async () => {
    try {
      setIsUpdatingAvailability(true);
      const response = await api.put("/doctor/availability", { is_available: !isAvailable });
      setIsAvailable(Boolean(response.data?.is_available));
      setBookingStatus(response.data);
      toast.success(
        response.data?.is_available ? "Bookings resumed" : "New bookings paused"
      );
    } catch (error) {
      toast.error(error?.response?.data?.error?.message || "Failed to update availability");
    } finally {
      setIsUpdatingAvailability(false);
    }
  };
  const chartData = useMemo(
    () =>
      stats
        ? [
            { name: "Today", value: stats.total_patients_today },
            { name: "Avg Wait", value: stats.average_wait_minutes },
            { name: "Emerg %", value: stats.emergency_percentage },
            { name: "Completion %", value: stats.completion_rate },
          ]
        : [],
    [stats]
  );

  if (isLoading) return <LoadingSpinner label="Loading doctor dashboard..." />;

  return (
    <div className="panel">
      <div className="row-between">
        <h2>Doctor Dashboard</h2>
        <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
          <span
            className={`pill booking-pill ${(bookingStatus?.bookable ?? isAvailable) ? "pill-success" : "pill-danger"}`}
            title={bookingStatus?.availability_message || undefined}
          >
            {(bookingStatus?.bookable ?? isAvailable) ? "Taking bookings" : "Not taking bookings"}
            {bookingStatus?.availability_label ? ` · ${bookingStatus.availability_label}` : ""}
          </span>
          <button
            className="secondary-btn"
            onClick={toggleAvailability}
            disabled={isUpdatingAvailability}
            title="Stop or restart new bookings right now, whatever your hours say"
          >
            {isUpdatingAvailability ? "Updating..." : isAvailable ? "Pause bookings" : "Resume bookings"}
          </button>
          <Link className="secondary-btn" to="/doctor/hours">
            <Icon name="clock" size={16} /> Hours
          </Link>
          {isRefreshing ? <LoadingSpinner label="Refreshing..." /> : null}
        </div>
      </div>

      {stats?.overdue_emergencies > 0 ? (
        <div className="alert-banner" role="alert">
          <Icon name="alert" size={18} />
          Emergency alert: {stats.overdue_emergencies} emergency patient(s) waiting over 10 minutes
        </div>
      ) : null}

      <div className="grid-4">
        <StatCard label="Total Patients" value={stats?.total_patients ?? "-"} />
        <StatCard label="Waiting" value={stats?.waiting ?? "-"} />
        <StatCard label="Emergency" value={stats?.emergency ?? "-"} accent="danger" />
        <StatCard label="Completed" value={stats?.completed ?? "-"} accent="success" />
      </div>

      <div className="grid-2 mt-lg">
        <div className="card">
          <h3>Now Serving</h3>
          {nowServing ? (
            <div className="token-now">
              <div className="token-now-main">
                <div className="token-number">#{nowServing.queue_number}</div>
                <div>
                  <div className="token-name">{nowServing.name}</div>
                  <div className="token-meta">
                    <span
                      className={
                        nowServing.priority === "emergency" ? "pill pill-danger" : "pill"
                      }
                    >
                      {nowServing.priority}
                    </span>
                    <span className="token-wait">Est: {nowServing.estimated_wait_minutes} min</span>
                    {nowServing.arrived ? null : <span className="token-away">Not here yet</span>}
                  </div>
                </div>
              </div>
              <div className="token-now-actions">
                <button className="primary-btn" onClick={() => startServing(nowServing.id)}>
                  Start
                </button>
                <button className="danger-btn" onClick={() => markCompleted(nowServing.id)}>
                  Complete
                </button>
                <button className="secondary-btn" onClick={() => setNotesFor(nowServing.id)}>
                  <Icon name="clipboard" size={16} /> Notes
                </button>
              </div>
            </div>
          ) : (
            <p>No waiting patients.</p>
          )}
        </div>

        <div className="card">
          <h3>Analytics</h3>
          <div className="chart-box">
            <ResponsiveContainer width="100%" height={230}>
              <BarChart data={chartData} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                <CartesianGrid vertical={false} stroke={chart["chart-grid"]} />
                <XAxis dataKey="name" tickLine={false} axisLine={false} tick={{ fill: chart["chart-axis"], fontSize: 12 }} />
                <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={{ fill: chart["chart-axis"], fontSize: 12 }} />
                <Tooltip
                  cursor={{ fill: chart["chart-cursor"] }}
                  contentStyle={{ borderRadius: 10, border: "1px solid var(--border-200)", background: "var(--surface-0)", color: "var(--ink-900)" }}
                  labelStyle={{ color: "var(--ink-900)" }}
                />
                <Bar dataKey="value" fill={chart["chart-bar"]} radius={[6, 6, 0, 0]} maxBarSize={44} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="card mt-lg">
        <h3>Queue</h3>
        <Table
          className="table-queue"
          rowKey="id"
          columns={[
            { key: "id", title: "ID", dataIndex: "id" },
            {
              key: "name",
              title: "Name",
              dataIndex: "name",
              render: (value, row) => (
                <div className="queue-name">
                  <span>{value}</span>
                  <ArrivalBadge arrived={row.arrived} />
                </div>
              ),
            },
            {
              key: "priority",
              title: "Priority",
              dataIndex: "priority",
              render: (value, row) => (
                <span
                  className={
                    row.escalation_required
                      ? "pill pill-danger blink"
                      : value === "emergency"
                      ? "pill pill-danger"
                      : "pill"
                  }
                >
                  {value}
                </span>
              ),
            },
            { key: "queue_number", title: "Queue #", dataIndex: "queue_number" },
            { key: "wait", title: "Est. Wait", dataIndex: "estimated_wait_minutes" },
            {
              key: "waiting_seconds",
              title: "Waiting",
              dataIndex: "waiting_seconds",
              render: (value, row) => formatWait(value, row.waiting_minutes),
            },
            {
              key: "actions",
              title: "Actions",
              dataIndex: "id",
              render: (_, row) => (
                <button className="secondary-btn" onClick={() => setSelected(row)}>
                  View
                </button>
              ),
            },
          ]}
          data={queue}
        />
      </div>

      <div className="card mt-lg">
        <div className="row-between">
          <h3>Seen today</h3>
          <span className="visit-hint">{seenToday.length} patient{seenToday.length === 1 ? "" : "s"}</span>
        </div>
        {seenToday.length ? (
          <ul className="seen-list">
            {seenToday.map((visit) => (
              <li key={visit.id}>
                <div className="seen-main">
                  <strong>{visit.patient_name}</strong>
                  <span className="seen-time">
                    {visit.completed_at
                      ? new Date(`${visit.completed_at}Z`).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })
                      : ""}
                  </span>
                </div>
                <div className="seen-note">
                  {visit.note?.diagnosis ? (
                    visit.note.diagnosis
                  ) : visit.note ? (
                    <span className="visit-hint">Notes written</span>
                  ) : (
                    <span className="pill pill-warning">No notes yet</span>
                  )}
                </div>
                <button className="secondary-btn" onClick={() => setNotesFor(visit.id)}>
                  {visit.note ? "View notes" : "Write notes"}
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="visit-hint">Patients you finish today will appear here, so you can write their notes afterwards.</p>
        )}
      </div>

      <VisitNotesModal visitId={notesFor} onClose={closeNotes} onSaved={() => loadAll({ background: true })} />

      <Modal open={!!selected} title={selected ? `Patient #${selected.id}` : ""} onClose={() => setSelected(null)}>
        {selected ? (
          <>
            <p>
              <strong>Name:</strong> {selected.name}
            </p>
            <p>
              <strong>Symptoms:</strong> {selected.symptoms}
            </p>
            <p>
              <strong>Priority:</strong> {selected.priority}
            </p>
            <p>
              <strong>Queue #:</strong> {selected.queue_number}
            </p>
            <p>
              <strong>Waiting:</strong> {formatWait(selected.waiting_seconds, selected.waiting_minutes)}
            </p>
            <button className="primary-btn" onClick={() => startServing(selected.id)}>
              Start Serving
            </button>{" "}
            <button className="danger-btn" onClick={() => markCompleted(selected.id)}>
              Mark Completed
            </button>{" "}
            <button
              className="secondary-btn"
              onClick={() => {
                setNotesFor(selected.id);
                setSelected(null);
              }}
            >
              Notes and history
            </button>
          </>
        ) : null}
      </Modal>
    </div>
  );
}

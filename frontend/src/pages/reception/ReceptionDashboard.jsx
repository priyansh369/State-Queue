import ArrivalBadge from "../../components/queue/ArrivalBadge";
import { useCallback, useEffect, useRef, useState } from "react";
import toast from "react-hot-toast";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Select, TextInput } from "../../components/common/FormControls";
import LoadingSpinner from "../../components/common/LoadingSpinner";
import StatCard from "../../components/common/StatCard";
import Table from "../../components/common/Table";
import api from "../../utils/api";
import { useThemeColors } from "../../utils/theme";
import { formatDateTime } from "../../utils/format";
import { subscribeQueueUpdates } from "../../utils/realtime";
import PasswordResetCodeCard from "./PasswordResetCodeCard";

const CHART_TOKENS = ["chart-grid", "chart-axis", "chart-bar", "chart-cursor"];

export default function ReceptionDashboard() {
  const chart = useThemeColors(CHART_TOKENS);
  const [stats, setStats] = useState(null);
  const [queue, setQueue] = useState([]);
  const [auditLogs, setAuditLogs] = useState([]);
  const [form, setForm] = useState({
    name: "",
    age: "",
    gender: "male",
    contact_number: "",
    symptoms: "",
    priority: "normal",
    doctor_id: "",
  });
  const [doctorOptions, setDoctorOptions] = useState([]);
  const [filterDoctorOptions, setFilterDoctorOptions] = useState([]);
  const [filterDoctorId, setFilterDoctorId] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [clockMs, setClockMs] = useState(Date.now());
  const [queueSyncedAtMs, setQueueSyncedAtMs] = useState(Date.now());
  const filterDoctorIdRef = useRef("");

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

  const handleChange = (field, value) => setForm((prev) => ({ ...prev, [field]: value }));

  const loadStats = async () => {
    const response = await api.get("/reception/dashboard/stats");
    setStats(response.data);
  };

  const loadQueue = async () => {
    const currentFilter = filterDoctorIdRef.current;
    const response = await api.get(
      currentFilter ? `/reception/queue?doctor_id=${Number(currentFilter)}` : "/reception/queue"
    );
    setQueue(response.data);
    setQueueSyncedAtMs(Date.now());
  };

  const loadAuditLogs = async () => {
    const response = await api.get("/reception/audit-logs?limit=30");
    setAuditLogs(response.data);
  };

  const loadAll = useCallback(async ({ background = false } = {}) => {
    if (background) setIsRefreshing(true);
    else setIsLoading(true);
    try {
      await Promise.all([loadStats(), loadQueue(), loadAuditLogs()]);
    } catch (error) {
      toast.error(error?.response?.data?.error?.message || "Failed to load reception dashboard");
    } finally {
      setIsLoading(false);
      setIsRefreshing(false);
    }
  }, []);

  useEffect(() => {
    filterDoctorIdRef.current = filterDoctorId;
  }, [filterDoctorId]);

  useEffect(() => {
    const interval = setInterval(() => setClockMs(Date.now()), 1000);
    return () => clearInterval(interval);
  }, []);

  useEffect(() => {
    loadAll();
    (async () => {
      try {
        const response = await api.get("/reception/doctors");
        const registerOpts = response.data.map((doctor) => ({
          value: String(doctor.id),
          name: doctor.name,
          label: doctor.availability_label ? `${doctor.name} (${doctor.availability_label})` : doctor.name,
          disabled: !doctor.bookable,
        }));
        const firstAvailableDoctor = registerOpts.find((opt) => !opt.disabled)?.value ?? "";
        setDoctorOptions(registerOpts);
        setForm((prev) => ({
          ...prev,
          doctor_id:
            (prev.doctor_id &&
              registerOpts.some((opt) => opt.value === prev.doctor_id && !opt.disabled) &&
              prev.doctor_id) ||
            firstAvailableDoctor,
        }));
        setFilterDoctorOptions([
          { value: "", label: "All doctors" },
          ...registerOpts.map((opt) => ({ value: opt.value, label: opt.name })),
        ]);
      } catch (error) {
        toast.error(error?.response?.data?.error?.message || "Failed to load doctors");
      }
    })();

    const unsubscribe = subscribeQueueUpdates((message) => {
      if (message?.type !== "appointment_update" && message?.type !== "queue_update") return;
      const payload = message?.data;
      const filterId = Number(filterDoctorIdRef.current);
      if (
        payload?.doctor_id &&
        filterId &&
        filterId !== Number(payload.doctor_id) &&
        filterId !== Number(payload.previous_doctor_id)
      ) {
        return;
      }
      loadAll({ background: true });
    });
    return () => unsubscribe();
  }, [loadAll]);

  useEffect(() => {
    loadQueue().catch(() => {});
  }, [filterDoctorId]);

  const handleRegister = async (event) => {
    event.preventDefault();
    if (!form.doctor_id) {
      toast.error("Please select a doctor");
      return;
    }
    try {
      await api.post("/reception/register-patient", {
        ...form,
        patient_name: form.name,
        age: Number(form.age),
        doctor_id: Number(form.doctor_id),
      });
      toast.success("Patient registered");
      setForm({
        name: "",
        age: "",
        gender: "male",
        contact_number: "",
        symptoms: "",
        priority: "normal",
        doctor_id: doctorOptions[0]?.value ?? "",
      });
      await loadAll({ background: true });
    } catch (error) {
      toast.error(error?.response?.data?.error?.message || "Registration failed");
    }
  };

  const updatePriority = async (id, priority) => {
    try {
      await api.put(`/reception/update-priority/${id}`, { priority });
      toast.success("Priority updated");
      await loadAll({ background: true });
    } catch (error) {
      toast.error(error?.response?.data?.error?.message || "Failed to update priority");
    }
  };

  const markArrived = async (id) => {
    try {
      await api.put(`/check-in/visit/${id}`);
      toast.success("Marked as arrived");
      await loadAll({ background: true });
    } catch (error) {
      toast.error(error?.response?.data?.error?.message || "Couldn't mark as arrived");
    }
  };

  const cancel = async (id) => {
    try {
      await api.delete(`/reception/cancel/${id}`);
      toast.success("Appointment cancelled");
      await loadAll({ background: true });
    } catch (error) {
      toast.error(error?.response?.data?.error?.message || "Failed to cancel appointment");
    }
  };

  const transferPatient = async (id, currentDoctorId, nextDoctorId) => {
    const targetDoctorId = Number(nextDoctorId);
    if (!Number.isFinite(targetDoctorId) || targetDoctorId <= 0) return;
    if (Number(currentDoctorId) === targetDoctorId) return;
    try {
      await api.put(`/reception/transfer/${id}`, { doctor_id: targetDoctorId });
      toast.success("Patient transferred");
      await loadAll({ background: true });
    } catch (error) {
      toast.error(error?.response?.data?.error?.message || "Failed to transfer patient");
    }
  };

  const chartData = stats
    ? [
        { name: "Today", value: stats.total_patients_today },
        { name: "Avg Wait", value: stats.average_wait_minutes },
        { name: "Emerg %", value: stats.emergency_percentage },
        { name: "Completion %", value: stats.completion_rate },
      ]
    : [];

  if (isLoading) return <LoadingSpinner label="Loading reception dashboard..." />;

  return (
    <div className="panel">
      <div className="row-between">
        <h2>Reception Dashboard</h2>
        {isRefreshing ? <LoadingSpinner label="Refreshing..." /> : null}
      </div>

      <div className="grid-4">
        <StatCard label="Total" value={stats?.total_patients ?? "-"} />
        <StatCard label="Waiting" value={stats?.waiting ?? "-"} />
        <StatCard label="Emergency" value={stats?.emergency ?? "-"} accent="danger" />
        <StatCard label="Completed" value={stats?.completed ?? "-"} accent="success" />
      </div>

      <div className="grid-2 mt-lg">
        <div className="card">
          <h3>Register New Patient</h3>
          <form onSubmit={handleRegister} className="form-grid">
            <TextInput
              label="Patient name"
              value={form.name}
              onChange={(value) => handleChange("name", value)}
            />
            <TextInput
              label="Age"
              value={form.age}
              onChange={(value) => handleChange("age", value)}
              type="number"
              inputMode="numeric"
              min="0"
              max="130"
            />
            <Select
              label="Gender"
              value={form.gender}
              onChange={(value) => handleChange("gender", value)}
              options={[
                { value: "male", label: "Male" },
                { value: "female", label: "Female" },
                { value: "other", label: "Other" },
              ]}
            />
            <TextInput
              label="Contact number"
              value={form.contact_number}
              onChange={(value) => handleChange("contact_number", value)}
              placeholder="+919876543210"
              type="tel"
              inputMode="tel"
            />
            <Select
              label="Doctor"
              value={form.doctor_id}
              onChange={(value) => handleChange("doctor_id", value)}
              options={doctorOptions}
            />
            <Select
              label="Priority"
              value={form.priority}
              onChange={(value) => handleChange("priority", value)}
              options={[
                { value: "normal", label: "Normal" },
                { value: "emergency", label: "Emergency" },
              ]}
            />
            <div className="form-group form-span-2">
              <label htmlFor="register-symptoms">Symptoms</label>
              <textarea
                id="register-symptoms"
                rows={2}
                value={form.symptoms}
                onChange={(e) => handleChange("symptoms", e.target.value)}
                placeholder="e.g. fever and cough for 3 days"
              />
            </div>
            <div className="form-span-2 form-submit">
              <button className="primary-btn">Register patient</button>
            </div>
          </form>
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
        <div className="row-between">
          <h3>Current Queue</h3>
          <div style={{ width: 260 }}>
            <Select
              label="View queue for"
              value={filterDoctorId}
              onChange={setFilterDoctorId}
              options={filterDoctorOptions}
            />
          </div>
        </div>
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
                  <ArrivalBadge arrived={row.arrived} onMarkArrived={() => markArrived(row.id)} />
                </div>
              ),
            },
            {
              key: "priority",
              title: "Priority",
              dataIndex: "priority",
              render: (value, row) => (
                <select value={value} onChange={(event) => updatePriority(row.id, event.target.value)}>
                  <option value="normal">Normal</option>
                  <option value="emergency">Emergency</option>
                </select>
              ),
            },
            {
              key: "waiting_seconds",
              title: "Waiting",
              dataIndex: "waiting_seconds",
              render: (value, row) =>
                row.escalation_required ? (
                  <span className="blink-text">{formatWait(value, row.waiting_minutes)}</span>
                ) : (
                  formatWait(value, row.waiting_minutes)
                ),
            },
            { key: "queue", title: "Queue #", dataIndex: "queue_number" },
            { key: "wait", title: "Est. Wait", dataIndex: "estimated_wait_minutes" },
            {
              key: "actions",
              title: "Actions",
              dataIndex: "id",
              render: (_, row) => (
                <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                  <select
                    value={String(row.doctor_id)}
                    onChange={(event) => transferPatient(row.id, row.doctor_id, event.target.value)}
                  >
                    {doctorOptions.map((opt) => (
                      <option key={`transfer-${row.id}-${opt.value}`} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                  <button className="danger-btn" onClick={() => cancel(row.id)}>
                    Cancel
                  </button>
                </div>
              ),
            },
          ]}
          data={queue}
        />
      </div>

      <PasswordResetCodeCard onIssued={() => loadAuditLogs().catch(() => {})} />

      <div className="card mt-lg">
        <h3>Audit Logs</h3>
        <Table
          rowKey="id"
          columns={[
            { key: "id", title: "Log ID", dataIndex: "id" },
            { key: "user_id", title: "User ID", dataIndex: "user_id" },
            { key: "action", title: "Action", dataIndex: "action" },
            { key: "patient_id", title: "Patient ID", dataIndex: "patient_id" },
            { key: "timestamp", title: "Time", dataIndex: "timestamp", render: formatDateTime },
          ]}
          data={auditLogs}
        />
      </div>
    </div>
  );
}

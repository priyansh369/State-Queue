import { useEffect, useState } from "react";
import toast from "react-hot-toast";
import { Select, TextInput } from "../../components/common/FormControls";
import Icon from "../../components/common/Icon";
import LoadingSpinner from "../../components/common/LoadingSpinner";
import StatCard from "../../components/common/StatCard";
import Table from "../../components/common/Table";
import { subscribeQueueUpdates } from "../../utils/realtime";
import api from "../../utils/api";
import { formatDateTime, formatStatus } from "../../utils/format";
import {
  alertForTurn,
  alertsEnabled,
  disableAlerts,
  enableAlerts,
  notificationPermission,
  registerAlertWorker,
  turnStage,
} from "../../utils/turnAlerts";

function TurnBanner({ patient, doctorName }) {
  const stage = turnStage(patient);
  if (!stage) return null;
  const ahead = Number(patient.queue_number) - 1;
  return (
    <div className={`turn-banner turn-${stage}`} role="status" aria-live="assertive">
      <Icon name="bell" size={22} />
      <div>
        <strong>{stage === "now" ? "It's your turn" : "Your turn is near"}</strong>
        <span>
          {stage === "now"
            ? `Please go to ${doctorName || "the doctor"}'s room now.`
            : `${ahead} ${ahead === 1 ? "person is" : "people are"} ahead of you. Please stay close.`}
        </span>
      </div>
    </div>
  );
}

function TurnAlertsCard() {
  const [enabled, setEnabled] = useState(alertsEnabled());
  const [permission, setPermission] = useState(notificationPermission());

  const turnOn = async () => {
    const result = await enableAlerts();
    setEnabled(true);
    setPermission(result);
    if (result === "granted") toast.success("We'll notify you when your turn is near.");
  };
  const turnOff = () => {
    disableAlerts();
    setEnabled(false);
  };

  let text;
  if (!enabled) text = "Alerts are off. You'll need to keep an eye on this page.";
  else if (permission === "granted")
    text = "We'll send a notification when 2 people are ahead of you and again when it's your turn. Keep this tab open.";
  else if (permission === "denied")
    text = "Notifications are blocked in your browser settings. This page will still play a sound and show a banner. Keep it open.";
  else if (permission === "unsupported")
    text = "This browser can't show notifications. This page will play a sound and show a banner. Keep it open.";
  else text = "Get a notification when your turn is near, even if you switch to another app or tab.";

  return (
    <div className="turn-alerts">
      <div className="turn-alerts-icon">
        <Icon name="bell" />
      </div>
      <div className="turn-alerts-text">
        <strong>Turn alerts</strong>
        <span>{text}</span>
      </div>
      {enabled && permission === "default" ? (
        <button type="button" className="primary-btn" onClick={turnOn}>
          Turn on notifications
        </button>
      ) : enabled ? (
        <button type="button" className="secondary-btn" onClick={turnOff}>
          Turn off
        </button>
      ) : (
        <button type="button" className="secondary-btn" onClick={turnOn}>
          Turn on
        </button>
      )}
    </div>
  );
}

const REFRESH_INTERVAL = 30000;
// Read by the notification bell to pick out this patient's updates.
const PATIENT_ID_KEY = "smarthospital_patient_id";

export default function PatientDashboard({ showBooking }) {
  const [form, setForm] = useState({
    name: "",
    age: "",
    gender: "male",
    contact_number: "",
    symptoms: "",
    priority: "normal",
    doctor_id: "",
  });
  const [doctors, setDoctors] = useState([]);
  const [appointments, setAppointments] = useState([]);
  const [currentStatus, setCurrentStatus] = useState(null);
  const [live, setLive] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [clockMs, setClockMs] = useState(Date.now());
  const [statusSyncedAtMs, setStatusSyncedAtMs] = useState(Date.now());

  const handleChange = (field, value) => setForm((prev) => ({ ...prev, [field]: value }));

  const formatWait = (seconds, minutesFallback = 0, mode = "up", active = true) => {
    const base = Number.isFinite(Number(seconds))
      ? Number(seconds)
      : Number(minutesFallback || 0) * 60;
    const elapsed = active ? Math.max(0, Math.floor((clockMs - statusSyncedAtMs) / 1000)) : 0;
    const total = mode === "down" ? Math.max(0, base - elapsed) : base + elapsed;
    const mm = Math.floor(total / 60);
    const ss = total % 60;
    return `${mm}:${String(ss).padStart(2, "0")}`;
  };

  const loadDoctors = async ({ quiet = false } = {}) => {
    try {
      const response = await api.get("/auth/doctors");
      const doctorOptions = response.data.map((doctor) => ({
        value: String(doctor.id),
        name: doctor.name,
        label: doctor.availability_label ? `${doctor.name} (${doctor.availability_label})` : doctor.name,
        disabled: !doctor.bookable,
        doctor,
      }));
      setDoctors(doctorOptions);
      const firstOpen = doctorOptions.find((opt) => !opt.disabled)?.value ?? "";
      setForm((prev) => ({
        ...prev,
        doctor_id: doctorOptions.some((opt) => opt.value === prev.doctor_id && !opt.disabled) ? prev.doctor_id : firstOpen,
      }));
    } catch (error) {
      if (!quiet) toast.error(error?.response?.data?.error?.message || "Failed to load doctors");
    }
  };

  const loadAppointments = async (patientId) => {
    const response = await api.get(`/patient/appointments/${patientId}`);
    setAppointments(response.data);
  };

  const loadLiveStatus = async (patientId) => {
    const response = await api.get(`/patient/live-status/${patientId}`);
    setLive(response.data);
    setCurrentStatus(response.data.patient);
    setStatusSyncedAtMs(Date.now());
  };

  const loadCurrentPatientData = async ({ background = false } = {}) => {
    if (background) setIsRefreshing(true);
    else setIsLoading(true);
    try {
      // The server knows which visit this account is waiting on, so the queue
      // status survives reloads and works on any device.
      const current = await api.get("/patient/current");
      const patientId = Number(current.data?.patient_id);
      if (!Number.isFinite(patientId) || patientId <= 0) {
        localStorage.removeItem(PATIENT_ID_KEY);
        setCurrentStatus(null);
        setLive(null);
        setAppointments([]);
        return;
      }
      localStorage.setItem(PATIENT_ID_KEY, String(patientId));
      await Promise.all([loadLiveStatus(patientId), loadAppointments(patientId)]);
    } catch (error) {
      toast.error(error?.response?.data?.error?.message || "Failed to refresh patient data");
    } finally {
      setIsLoading(false);
      setIsRefreshing(false);
    }
  };

  useEffect(() => {
    const interval = setInterval(() => setClockMs(Date.now()), 1000);
    return () => clearInterval(interval);
  }, []);

  useEffect(() => {
    loadDoctors();
    loadCurrentPatientData();
  }, []);

  // Opening and closing times pass while the page is open: keep the list fresh.
  useEffect(() => {
    if (!showBooking) return undefined;
    const timer = setInterval(() => loadDoctors({ quiet: true }), 60000);
    return () => clearInterval(timer);
  }, [showBooking]);

  useEffect(() => {
    if (!currentStatus?.id) return undefined;
    const interval = setInterval(() => {
      loadCurrentPatientData({ background: true });
    }, REFRESH_INTERVAL);
    return () => clearInterval(interval);
  }, [currentStatus?.id]);

  useEffect(() => {
    if (!currentStatus?.id) return undefined;
    const unsubscribe = subscribeQueueUpdates((event) => {
      if (event?.type === "appointment_update" || event?.type === "queue_update") {
        loadCurrentPatientData({ background: true });
      }
    });
    return () => unsubscribe();
  }, [currentStatus?.id]);

  const doctorName =
    live?.doctor_name || doctors.find((d) => d.value === String(currentStatus?.doctor_id))?.name;

  useEffect(() => {
    registerAlertWorker();
  }, []);

  // Alert once when the patient gets close to the front, and again at their turn.
  useEffect(() => {
    const alert = alertForTurn(currentStatus, doctorName, live?.token_number);
    if (alert) toast(`${alert.title}. ${alert.body}`, { icon: "🔔", duration: 10000, id: `turn-${alert.stage}` });
  }, [currentStatus?.id, currentStatus?.status, currentStatus?.queue_number, doctorName, live?.token_number]);

  const selectedDoctor = doctors.find((d) => d.value === form.doctor_id)?.doctor;

  const handleBook = async (event) => {
    event.preventDefault();
    if (!form.doctor_id) {
      toast.error("Please select a doctor");
      return;
    }
    try {
      const payload = {
        ...form,
        patient_name: form.name,
        age: Number(form.age),
        doctor_id: Number(form.doctor_id),
      };
      const response = await api.post("/patient/book", payload);
      toast.success(`Booked successfully with queue #${response.data.queue_number}`);
      setForm({
        name: "",
        age: "",
        gender: "male",
        contact_number: "",
        symptoms: "",
        priority: "normal",
        doctor_id: doctors.find((d) => !d.disabled)?.value ?? "",
      });
      await loadCurrentPatientData({ background: true });
    } catch (error) {
      toast.error(error?.response?.data?.error?.message || "Booking failed");
    }
  };

  if (isLoading) return <LoadingSpinner label="Loading patient dashboard..." />;
  const isWaiting = currentStatus?.status === "waiting";

  return (
    <div className="panel">
      <div className="row-between">
        <h2>Patient Dashboard</h2>
        {isRefreshing ? <LoadingSpinner label="Refreshing..." /> : null}
      </div>
      {showBooking ? (
        <div className="card booking-card">
          <h3>Book Appointment</h3>
          <p className="booking-intro">Fill in the patient's details and choose a doctor. You'll get a queue number straight away.</p>
          <form onSubmit={handleBook} className="form-grid">
            <TextInput
              label="Patient name"
              value={form.name}
              onChange={(value) => handleChange("name", value)}
              autoComplete="name"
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
              autoComplete="tel"
            />
            <Select
              label="Doctor"
              value={form.doctor_id}
              onChange={(value) => handleChange("doctor_id", value)}
              options={doctors}
            />
            {selectedDoctor?.runs_past_closing ? (
              <p className="form-span-2 booking-warning" role="status">
                <Icon name="clock" size={16} />
                {selectedDoctor.name}'s queue is long: about {selectedDoctor.queue_wait_minutes} min, past closing time (
                {selectedDoctor.closes_at}). You may not be seen today.
              </p>
            ) : null}
            {doctors.length && !doctors.some((d) => !d.disabled) ? (
              <p className="form-span-2 booking-warning" role="status">
                <Icon name="clock" size={16} />
                No doctor is taking bookings right now. Opening times are shown in the list.
              </p>
            ) : null}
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
              <label htmlFor="booking-symptoms">Symptoms</label>
              <textarea
                id="booking-symptoms"
                rows={3}
                value={form.symptoms}
                onChange={(e) => handleChange("symptoms", e.target.value)}
                placeholder="e.g. fever and cough for 3 days"
              />
            </div>
            <div className="form-span-2 form-submit">
              <button className="primary-btn">Book Appointment</button>
            </div>
          </form>
        </div>
      ) : null}

      {showBooking ? <h3 className="section-heading">Your queue status</h3> : null}
      <TurnBanner patient={currentStatus} doctorName={doctorName} />
      {currentStatus ? (
        <div className="visit-strip">
          <div className="visit-token">
            <span>Your token</span>
            <strong>{live?.token_number ?? "-"}</strong>
          </div>
          <div className="visit-meta">
            <span className="visit-doctor">{doctorName || "Doctor"}</span>
            <span className={`status-pill status-${String(currentStatus.status || "").toLowerCase()}`}>
              {live?.token_status === "in_progress" ? "With the doctor" : formatStatus(currentStatus.status)}
            </span>
            {isWaiting ? (
              currentStatus.arrived ? (
                <span className="check-in-state is-in">
                  <Icon name="check" size={14} strokeWidth={2.4} /> Checked in
                </span>
              ) : (
                <span className="check-in-state">
                  <Icon name="qr" size={14} /> At the clinic? Scan the check-in QR at the entrance
                </span>
              )
            ) : null}
          </div>
          <a
            className="secondary-btn visit-screen-link"
            href={`/waiting-screen/${currentStatus.doctor_id}`}
            target="_blank"
            rel="noreferrer"
          >
            <Icon name="screen" size={16} /> Waiting-room screen
          </a>
        </div>
      ) : (
        <div className="card visit-empty">
          <h3>No visit in progress</h3>
          <p>
            {showBooking
              ? "Book an appointment above and your token will appear here."
              : "Book an appointment to get a token and follow the queue live."}
          </p>
        </div>
      )}
      <div className="stat-grid patient-stats">
        <StatCard
          label="People ahead"
          value={isWaiting ? Math.max(0, Number(currentStatus.queue_number) - 1) : "-"}
        />
        <StatCard
          label="Now serving"
          value={live?.now_serving_token_number != null ? `Token ${live.now_serving_token_number}` : "-"}
        />
        <StatCard
          label="Estimated wait"
          value={
            isWaiting
              ? formatWait(currentStatus.estimated_wait_minutes * 60, currentStatus.estimated_wait_minutes, "down", true)
              : "-"
          }
        />
        <StatCard
          label="Waiting for"
          value={
            currentStatus
              ? formatWait(currentStatus.waiting_seconds, currentStatus.waiting_minutes, "up", isWaiting)
              : "-"
          }
        />
      </div>

      {isWaiting ? <TurnAlertsCard /> : null}

      <div className="card mt-lg">
        <h3>Appointments</h3>
        <Table
          rowKey="id"
          columns={[
            { key: "id", title: "ID", dataIndex: "id" },
            { key: "date", title: "Date", dataIndex: "appointment_date", render: formatDateTime },
            {
              key: "status",
              title: "Status",
              dataIndex: "status",
              render: (value) => (
                <span className={`status-pill status-${String(value || "").toLowerCase()}`}>
                  {formatStatus(value)}
                </span>
              ),
            },
          ]}
          data={appointments}
        />
      </div>
    </div>
  );
}

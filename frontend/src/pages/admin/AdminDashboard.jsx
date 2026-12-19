import { useCallback, useEffect, useMemo, useState } from "react";
import toast from "react-hot-toast";
import { Select } from "../../components/common/FormControls";
import Icon from "../../components/common/Icon";
import LoadingSpinner from "../../components/common/LoadingSpinner";
import Modal from "../../components/common/Modal";
import ScheduleEditor from "../../components/schedule/ScheduleEditor";
import StatCard from "../../components/common/StatCard";
import Table from "../../components/common/Table";
import { initials, ROLE_LABEL } from "../../components/layout/Sidebar";
import { useAuth } from "../../state/AuthContext";
import api from "../../utils/api";
import { parseApiDate } from "../../utils/format";

const STATUS_STYLE = { active: "status-completed", pending: "status-waiting", disabled: "status-cancelled" };

function errorMessage(error, fallback) {
  return error?.response?.data?.error?.message || fallback;
}

function lockedUntil(account) {
  const until = parseApiDate(account.locked_until);
  return until && until > new Date() ? until : null;
}

function joined(value) {
  const date = parseApiDate(value);
  return date ? date.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "-";
}

export default function AdminDashboard() {
  const { user } = useAuth();
  const [accounts, setAccounts] = useState(null);
  const [busyId, setBusyId] = useState(null);
  const [hoursFor, setHoursFor] = useState(null);
  const [roleFilter, setRoleFilter] = useState("all");
  const [search, setSearch] = useState("");

  const load = useCallback(async () => {
    try {
      const res = await api.get("/admin/users");
      setAccounts(res.data);
    } catch (error) {
      toast.error(errorMessage(error, "Could not load accounts"));
      setAccounts((prev) => prev || []);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const act = async (account, action) => {
    if (action === "reject" && !window.confirm(`Reject and remove the sign-up from ${account.name}?`)) return;
    if (action === "disable" && !window.confirm(`Disable ${account.name}? They will be signed out and can't log in.`))
      return;

    try {
      setBusyId(account.id);
      await api.post(`/admin/users/${account.id}/${action}`);
      const done = { approve: "approved", reject: "rejected", disable: "disabled", enable: "enabled", unlock: "unlocked" }[
        action
      ];
      toast.success(`${account.name} ${done}`);
    } catch (error) {
      toast.error(errorMessage(error, "Action failed"));
    } finally {
      setBusyId(null);
      load();
    }
  };

  const pending = useMemo(() => (accounts || []).filter((a) => a.account_status === "pending"), [accounts]);
  const counts = useMemo(() => {
    const out = { doctor: 0, receptionist: 0, patient: 0 };
    (accounts || []).forEach((a) => {
      if (a.account_status === "active" && a.role in out) out[a.role] += 1;
    });
    return out;
  }, [accounts]);

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (accounts || []).filter(
      (a) =>
        (roleFilter === "all" || a.role === roleFilter) &&
        (!q || a.name.toLowerCase().includes(q) || a.email.toLowerCase().includes(q))
    );
  }, [accounts, roleFilter, search]);

  if (!accounts) return <LoadingSpinner label="Loading accounts..." />;

  return (
    <div className="panel">
      <h2>Staff &amp; accounts</h2>

      <div className="stat-grid">
        <StatCard label="Waiting for approval" value={pending.length} accent={pending.length ? "danger" : undefined} />
        <StatCard label="Active doctors" value={counts.doctor} />
        <StatCard label="Active reception staff" value={counts.receptionist} />
        <StatCard label="Patients" value={counts.patient} accent="success" />
      </div>

      <div className="card mt-lg">
        <h3>Waiting for approval</h3>
        {pending.length ? (
          <div className="approval-list">
            {pending.map((a) => (
              <div className="approval-row" key={a.id}>
                <span className="avatar">{initials(a.name)}</span>
                <div className="approval-who">
                  <strong>{a.name}</strong>
                  <span>{a.email}</span>
                </div>
                <div className="approval-meta">
                  <span className="pill">{ROLE_LABEL[a.role] || a.role}</span>
                  <span className="approval-date">Signed up {joined(a.created_at)}</span>
                </div>
                <div className="approval-actions">
                  <button
                    type="button"
                    className="primary-btn"
                    disabled={busyId === a.id}
                    onClick={() => act(a, "approve")}
                  >
                    <Icon name="check" size={16} />
                    Approve
                  </button>
                  <button
                    type="button"
                    className="danger-btn"
                    disabled={busyId === a.id}
                    onClick={() => act(a, "reject")}
                  >
                    Reject
                  </button>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="approval-empty">
            <Icon name="check" size={18} />
            No sign-ups waiting. New doctor and reception accounts will appear here.
          </p>
        )}
      </div>

      <div className="card mt-lg">
        <div className="row-between accounts-head">
          <h3>All accounts</h3>
          <div className="accounts-filters">
            <div className="form-group">
              <label htmlFor="account-search">Search</label>
              <input
                id="account-search"
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Name or email"
              />
            </div>
            <Select
              label="Role"
              value={roleFilter}
              onChange={setRoleFilter}
              options={[
                { value: "all", label: "Everyone" },
                { value: "doctor", label: "Doctors" },
                { value: "receptionist", label: "Reception" },
                { value: "patient", label: "Patients" },
                { value: "admin", label: "Admins" },
              ]}
            />
          </div>
        </div>
        <Table
          rowKey="id"
          data={visible}
          columns={[
            { key: "name", title: "Name", dataIndex: "name" },
            { key: "email", title: "Email", dataIndex: "email" },
            { key: "role", title: "Role", dataIndex: "role", render: (v) => ROLE_LABEL[v] || v },
            {
              key: "status",
              title: "Status",
              dataIndex: "account_status",
              render: (v, a) => {
                const until = lockedUntil(a);
                return (
                  <span className="status-cell">
                    <span className={`status-pill ${STATUS_STYLE[v] || ""}`}>{v}</span>
                    {until ? (
                      <span
                        className="status-pill status-locked"
                        title={`Too many wrong passwords. Unlocks at ${until.toLocaleTimeString()}`}
                      >
                        locked
                      </span>
                    ) : null}
                  </span>
                );
              },
            },
            { key: "joined", title: "Joined", dataIndex: "created_at", render: joined },
            {
              key: "action",
              title: "",
              dataIndex: "id",
              render: (_, a) => {
                if (lockedUntil(a)) {
                  return (
                    <button
                      type="button"
                      className="secondary-btn"
                      disabled={busyId === a.id}
                      onClick={() => act(a, "unlock")}
                    >
                      Unlock
                    </button>
                  );
                }
                if (a.role === "admin" || a.id === user?.id || a.account_status === "pending") return null;
                const hoursButton =
                  a.role === "doctor" && a.account_status === "active" ? (
                    <button type="button" className="secondary-btn" onClick={() => setHoursFor(a)}>
                      Hours
                    </button>
                  ) : null;
                const statusButton = a.account_status === "disabled" ? (
                  <button
                    type="button"
                    className="secondary-btn"
                    disabled={busyId === a.id}
                    onClick={() => act(a, "enable")}
                  >
                    Enable
                  </button>
                ) : (
                  <button
                    type="button"
                    className="danger-btn"
                    disabled={busyId === a.id}
                    onClick={() => act(a, "disable")}
                  >
                    Disable
                  </button>
                );
                return (
                  <div className="row-actions">
                    {hoursButton}
                    {statusButton}
                  </div>
                );
              },
            },
          ]}
        />
      </div>

      <Modal open={Boolean(hoursFor)} title={hoursFor ? `${hoursFor.name}: working hours` : ""} onClose={() => setHoursFor(null)} wide>
        {hoursFor ? <ScheduleEditor doctorId={hoursFor.id} /> : null}
      </Modal>
    </div>
  );
}

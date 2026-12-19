import { useCallback, useEffect, useMemo, useState } from "react";
import toast from "react-hot-toast";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import api from "../../utils/api";
import { useThemeColors } from "../../utils/theme";
import Icon from "../common/Icon";
import LoadingSpinner from "../common/LoadingSpinner";
import StatCard from "../common/StatCard";

// Every chart here has one series, drawn in the theme's chart colour.
const CHART_TOKENS = ["chart-grid", "chart-axis", "chart-bar", "chart-cursor"];

function iso(date) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function daysAgo(n) {
  const d = new Date();
  d.setDate(d.getDate() - n);
  return iso(d);
}

const PRESETS = [
  { key: "today", label: "Today", range: () => [daysAgo(0), daysAgo(0)] },
  { key: "7d", label: "Last 7 days", range: () => [daysAgo(6), daysAgo(0)] },
  { key: "30d", label: "Last 30 days", range: () => [daysAgo(29), daysAgo(0)] },
  {
    key: "month",
    label: "This month",
    range: () => {
      const d = new Date();
      return [iso(new Date(d.getFullYear(), d.getMonth(), 1)), iso(d)];
    },
  },
];

const fmtMinutes = (v) => (v == null ? "-" : `${Math.round(v)} min`);
const fmtRate = (v) => (v == null ? "-" : `${Math.round(v)}%`);

function dayLabel(value, long = false) {
  const [y, m, d] = value.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, long ? { weekday: "short", day: "numeric", month: "short" } : { day: "numeric", month: "short" });
}

function hourLabel(hour) {
  const h = hour % 12 || 12;
  return `${h}${hour < 12 ? "am" : "pm"}`;
}

function ChartTooltip({ active, payload, title }) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload;
  return (
    <div className="report-tooltip">
      <div className="report-tooltip-title">{title(row)}</div>
      <div>
        <span className="report-tooltip-swatch" /> {row.visits} visit{row.visits === 1 ? "" : "s"}
      </div>
      {"completed" in row ? <div className="report-tooltip-muted">{row.completed} completed, {row.cancelled} cancelled</div> : null}
      {"average_wait_minutes" in row ? <div className="report-tooltip-muted">Average wait {fmtMinutes(row.average_wait_minutes)}</div> : null}
    </div>
  );
}

function ChartCard({ title, subtitle, table, children }) {
  const [asTable, setAsTable] = useState(false);
  return (
    <section className="card report-chart">
      <div className="report-chart-head">
        <div>
          <h3>{title}</h3>
          {subtitle ? <p className="report-muted">{subtitle}</p> : null}
        </div>
        <button type="button" className="link-btn" onClick={() => setAsTable((v) => !v)}>
          {asTable ? "Show chart" : "Show as table"}
        </button>
      </div>
      {asTable ? <div className="report-table-view">{table}</div> : children}
    </section>
  );
}

async function download(path, params, fallbackName) {
  try {
    const response = await api.get(path, { params, responseType: "blob" });
    const disposition = response.headers["content-disposition"] || "";
    const name = /filename="([^"]+)"/.exec(disposition)?.[1] || fallbackName;
    const url = URL.createObjectURL(response.data);
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    let message = "Couldn't download the report";
    try {
      message = JSON.parse(await error.response.data.text())?.error?.message || message;
    } catch {
      /* keep the generic message */
    }
    toast.error(message);
  }
}

// Reports for admins and reception (all doctors) or one doctor (their own).
export default function ReportsPage({ canPickDoctor = true, title = "Reports" }) {
  const chart = useThemeColors(CHART_TOKENS);
  const BAR = chart["chart-bar"];
  const AXIS_INK = chart["chart-axis"];
  const GRID = chart["chart-grid"];
  const [preset, setPreset] = useState("7d");
  const [range, setRange] = useState(() => PRESETS[1].range());
  const [doctorId, setDoctorId] = useState("");
  const [doctors, setDoctors] = useState([]);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  const params = useMemo(
    () => ({ start: range[0], end: range[1], ...(doctorId ? { doctor_id: doctorId } : {}) }),
    [range, doctorId]
  );

  useEffect(() => {
    if (!canPickDoctor) return;
    api
      .get("/reception/doctors", { params: { include_unavailable: true } })
      .then(({ data: list }) => setDoctors(list))
      .catch(() => setDoctors([]));
  }, [canPickDoctor]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const { data: summary } = await api.get("/reports/summary", { params });
      setData(summary);
    } catch (error) {
      toast.error(error?.response?.data?.error?.message || "Couldn't load the report");
    } finally {
      setLoading(false);
    }
  }, [params]);

  useEffect(() => {
    load();
  }, [load]);

  const choosePreset = (p) => {
    setPreset(p.key);
    setRange(p.range());
  };

  const setCustom = (index) => (event) => {
    const value = event.target.value;
    if (!value) return;
    setPreset("custom");
    setRange((current) => (index === 0 ? [value, current[1]] : [current[0], value]));
  };

  const t = data?.totals;
  const busiest = data?.hours?.filter((h) => h.visits > 0) ?? [];
  const firstHour = busiest.length ? Math.max(0, Math.min(...busiest.map((h) => h.hour)) - 1) : 8;
  const lastHour = busiest.length ? Math.min(23, Math.max(...busiest.map((h) => h.hour)) + 1) : 18;
  const hours = (data?.hours ?? []).filter((h) => h.hour >= firstHour && h.hour <= lastHour);
  const peak = busiest.length ? busiest.reduce((a, b) => (b.visits > a.visits ? b : a)) : null;
  const manyDays = (data?.days?.length ?? 0) > 14;

  return (
    <div className="panel">
      <div className="row-between">
        <h2>{title}</h2>
        <div className="row-actions">
          <button type="button" className="secondary-btn" onClick={() => download("/reports/visits.csv", params, "visits.csv")}>
            <Icon name="download" size={16} /> Visits CSV
          </button>
          {canPickDoctor ? (
            <button type="button" className="secondary-btn" onClick={() => download("/reports/doctors.csv", params, "doctors.csv")}>
              <Icon name="download" size={16} /> Doctors CSV
            </button>
          ) : null}
        </div>
      </div>

      <div className="report-filters" role="group" aria-label="Report filters">
        <div className="report-presets">
          {PRESETS.map((p) => (
            <button
              key={p.key}
              type="button"
              className={`chip-btn ${preset === p.key ? "is-active" : ""}`}
              aria-pressed={preset === p.key}
              onClick={() => choosePreset(p)}
            >
              {p.label}
            </button>
          ))}
        </div>
        <div className="report-range">
          <input type="date" value={range[0]} max={range[1]} onChange={setCustom(0)} aria-label="From" />
          <span>to</span>
          <input type="date" value={range[1]} min={range[0]} max={daysAgo(0)} onChange={setCustom(1)} aria-label="To" />
        </div>
        {canPickDoctor ? (
          <select value={doctorId} onChange={(e) => setDoctorId(e.target.value)} aria-label="Doctor">
            <option value="">All doctors</option>
            {doctors.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        ) : null}
      </div>

      {loading && !data ? (
        <LoadingSpinner label="Building the report..." />
      ) : data ? (
        <div className={loading ? "report-body is-loading" : "report-body"}>
          <div className="grid-4">
            <StatCard label="Visits" value={t.visits} trend={`${t.online_bookings} online · ${t.walk_ins} at reception`} />
            <StatCard label="Completed" value={t.completed} accent="success" trend={`${fmtRate(t.completion_rate)} of visits · ${t.cancelled} cancelled`} />
            <StatCard label="Average wait" value={fmtMinutes(t.average_wait_minutes)} trend={`Median ${fmtMinutes(t.median_wait_minutes)}`} />
            <StatCard label="Average consultation" value={fmtMinutes(t.average_consult_minutes)} trend={`${t.emergencies} emergenc${t.emergencies === 1 ? "y" : "ies"} · check-in ${fmtRate(t.check_in_rate)}`} />
          </div>
          <p className="report-muted report-note">
            Wait is from check-in (or booking, if the patient didn't check in) until the doctor started. Times are in{" "}
            {data.timezone.replace("_", " ")} time.
          </p>

          {t.visits === 0 ? (
            <div className="card report-empty">
              <p>No visits in this period.</p>
            </div>
          ) : (
            <>
              <div className="report-grid">
                <ChartCard
                  title="Visits per day"
                  subtitle={`${dayLabel(data.start, true)} to ${dayLabel(data.end, true)}`}
                  table={
                    <table className="table">
                      <thead>
                        <tr><th>Day</th><th>Visits</th><th>Completed</th><th>Cancelled</th><th>Average wait</th></tr>
                      </thead>
                      <tbody>
                        {data.days.map((d) => (
                          <tr key={d.date}>
                            <td>{dayLabel(d.date, true)}</td><td>{d.visits}</td><td>{d.completed}</td><td>{d.cancelled}</td><td>{fmtMinutes(d.average_wait_minutes)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  }
                >
                  <div className="report-chart-box">
                    <ResponsiveContainer width="100%" height={240}>
                      <BarChart data={data.days} margin={{ top: 8, right: 8, left: -20, bottom: 0 }} barCategoryGap={manyDays ? 1 : "20%"}>
                        <CartesianGrid vertical={false} stroke={GRID} />
                        <XAxis
                          dataKey="date"
                          tickFormatter={(v) => dayLabel(v)}
                          tickLine={false}
                          axisLine={{ stroke: GRID }}
                          tick={{ fill: AXIS_INK, fontSize: 12 }}
                          minTickGap={16}
                        />
                        <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={{ fill: AXIS_INK, fontSize: 12 }} />
                        <Tooltip cursor={{ fill: chart["chart-cursor"] }} content={<ChartTooltip title={(row) => dayLabel(row.date, true)} />} />
                        <Bar dataKey="visits" fill={BAR} isAnimationActive={false} radius={[4, 4, 0, 0]} maxBarSize={36} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </ChartCard>

                <ChartCard
                  title="Busiest hours"
                  subtitle={peak ? `Most bookings ${hourLabel(peak.hour)}–${hourLabel((peak.hour + 1) % 24)}` : "When patients book"}
                  table={
                    <table className="table">
                      <thead>
                        <tr><th>Hour</th><th>Visits</th></tr>
                      </thead>
                      <tbody>
                        {hours.map((h) => (
                          <tr key={h.hour}><td>{hourLabel(h.hour)}–{hourLabel((h.hour + 1) % 24)}</td><td>{h.visits}</td></tr>
                        ))}
                      </tbody>
                    </table>
                  }
                >
                  <div className="report-chart-box">
                    <ResponsiveContainer width="100%" height={240}>
                      <BarChart data={hours} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                        <CartesianGrid vertical={false} stroke={GRID} />
                        <XAxis dataKey="hour" tickFormatter={hourLabel} tickLine={false} axisLine={{ stroke: GRID }} tick={{ fill: AXIS_INK, fontSize: 12 }} minTickGap={8} />
                        <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={{ fill: AXIS_INK, fontSize: 12 }} />
                        <Tooltip
                          cursor={{ fill: chart["chart-cursor"] }}
                          content={<ChartTooltip title={(row) => `${hourLabel(row.hour)}–${hourLabel((row.hour + 1) % 24)}`} />}
                        />
                        <Bar dataKey="visits" fill={BAR} isAnimationActive={false} radius={[4, 4, 0, 0]} maxBarSize={28} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </ChartCard>
              </div>

              {canPickDoctor ? (
                <section className="card mt-lg">
                  <h3>By doctor</h3>
                  <div className="table-wrap">
                    <table className="table report-doctors">
                      <thead>
                        <tr>
                          <th>Doctor</th><th>Visits</th><th>Completed</th><th>Cancelled</th><th>Emergencies</th><th>Average wait</th><th>Average consultation</th>
                        </tr>
                      </thead>
                      <tbody>
                        {data.doctors.map((d) => (
                          <tr key={d.doctor_id}>
                            <td>{d.doctor_name}</td>
                            <td>
                              <div className="report-share">
                                <span>{d.visits}</span>
                                <span className="report-share-bar" aria-hidden="true">
                                  <span style={{ width: `${(100 * d.visits) / Math.max(...data.doctors.map((x) => x.visits))}%` }} />
                                </span>
                              </div>
                            </td>
                            <td>{d.completed}</td>
                            <td>{d.cancelled}</td>
                            <td>{d.emergencies}</td>
                            <td>{fmtMinutes(d.average_wait_minutes)}</td>
                            <td>{fmtMinutes(d.average_consult_minutes)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
              ) : null}
            </>
          )}
        </div>
      ) : null}
    </div>
  );
}

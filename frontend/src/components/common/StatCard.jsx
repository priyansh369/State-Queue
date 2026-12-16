// `trend` is optional and only shown when a caller passes real data.
export default function StatCard({ label, value, accent, trend }) {
  const accentClass =
    accent === "success" ? "stat-card-success" : accent === "danger" ? "stat-card-danger" : "stat-card-primary";

  return (
    <div className={`stat-card ${accentClass}`}>
      <div className="stat-label">
        <span className="stat-dot" />
        {label}
      </div>
      <div className={`stat-value ${accent || ""}`}>{value}</div>
      {trend ? <div className="stat-trend">{trend}</div> : null}
    </div>
  );
}

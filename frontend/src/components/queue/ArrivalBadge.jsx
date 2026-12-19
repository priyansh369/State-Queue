import Icon from "../common/Icon";

// Whether a queued patient has checked in at the clinic.
export default function ArrivalBadge({ arrived, onMarkArrived }) {
  if (arrived) {
    return (
      <span className="arrival-badge is-here">
        <Icon name="check" size={12} strokeWidth={2.6} /> Arrived
      </span>
    );
  }
  return (
    <span className="arrival-wrap">
      <span className="arrival-badge is-away">Not here yet</span>
      {onMarkArrived ? (
        <button type="button" className="link-btn arrival-mark" onClick={onMarkArrived}>
          Mark arrived
        </button>
      ) : null}
    </span>
  );
}

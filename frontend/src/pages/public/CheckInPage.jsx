import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import AuthLayout from "../../components/auth/AuthLayout";
import Icon from "../../components/common/Icon";
import LoadingSpinner from "../../components/common/LoadingSpinner";
import { useAuth } from "../../state/AuthContext";
import api from "../../utils/api";
import { savePendingCheckIn } from "../../utils/checkIn";

// Opened by scanning the QR poster at the clinic entrance.
export default function CheckInPage() {
  const { code } = useParams();
  const { user, isInitializing } = useAuth();
  const [state, setState] = useState({ phase: "idle" });
  const sent = useRef(false);

  const signedInPatient = user?.role === "patient";

  useEffect(() => {
    if (isInitializing) return;
    if (!user) {
      savePendingCheckIn(code);
      return;
    }
    if (!signedInPatient || sent.current) return;
    sent.current = true;
    setState({ phase: "sending" });
    api
      .post(`/check-in/${encodeURIComponent(code)}`)
      .then(({ data }) => setState({ phase: "done", result: data }))
      .catch((error) =>
        setState({
          phase: "error",
          message: error?.response?.data?.error?.message || "We couldn't check you in. Please ask at reception.",
        })
      );
  }, [code, user, signedInPatient, isInitializing]);

  if (isInitializing) {
    return (
      <AuthLayout title="Checking in">
        <LoadingSpinner label="One moment..." />
      </AuthLayout>
    );
  }

  if (!user) {
    return (
      <AuthLayout
        title="Check in at the clinic"
        subtitle="Sign in to the account you booked with and we'll tell the doctor you're here."
        footer={
          <>
            No account? <Link to="/register">Create one</Link>, or check in at reception.
          </>
        }
      >
        <Link className="primary-btn check-in-cta" to="/login">
          Sign in to check in
        </Link>
      </AuthLayout>
    );
  }

  if (!signedInPatient) {
    return (
      <AuthLayout title="Check-in is for patients" subtitle="You're signed in with a staff account.">
        <p className="check-in-text">
          Patients scan this code with their own phone. To mark someone as arrived, use the queue on the reception
          dashboard.
        </p>
        <Link className="secondary-btn check-in-cta" to="/">
          Back to my dashboard
        </Link>
      </AuthLayout>
    );
  }

  if (state.phase === "error") {
    return (
      <AuthLayout title="Couldn't check you in">
        <div className="check-in-result is-error" role="alert">
          <Icon name="alert" size={20} />
          <span>{state.message}</span>
        </div>
        <Link className="primary-btn check-in-cta" to="/patient">
          Go to my dashboard
        </Link>
      </AuthLayout>
    );
  }

  if (state.phase !== "done") {
    return (
      <AuthLayout title="Checking in">
        <LoadingSpinner label="Telling the doctor you're here..." />
      </AuthLayout>
    );
  }

  const { result } = state;
  return (
    <AuthLayout
      title={result.already_checked_in ? "You're already checked in" : "You're checked in"}
      subtitle="Please take a seat. Watch your phone or the waiting-room screen for your token."
    >
      <div className="check-in-result is-ok">
        <span className="check-in-tick">
          <Icon name="check" size={26} strokeWidth={2.6} />
        </span>
        <ul className="check-in-visits">
          {result.visits.map((visit) => (
            <li key={visit.id}>
              <span className="check-in-token">
                Token <strong>{visit.token_number ?? "-"}</strong>
              </span>
              <span>
                {visit.doctor_name}
                <small>
                  {visit.people_ahead === 0
                    ? "You're next"
                    : `${visit.people_ahead} ${visit.people_ahead === 1 ? "person" : "people"} ahead of you`}
                </small>
              </span>
            </li>
          ))}
        </ul>
      </div>
      <Link className="primary-btn check-in-cta" to="/patient">
        See my place in the queue
      </Link>
    </AuthLayout>
  );
}

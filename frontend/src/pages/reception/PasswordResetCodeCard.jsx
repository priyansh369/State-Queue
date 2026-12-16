import { useState } from "react";
import toast from "react-hot-toast";
import { TextInput } from "../../components/common/FormControls";
import api from "../../utils/api";
import { parseApiDate } from "../../utils/format";

// Reception issues a one-time code; the user enters it on the Forgot Password page.
// There is no email delivery, so the code is handed over in person or by phone.
export default function PasswordResetCodeCard({ onIssued }) {
  const [email, setEmail] = useState("");
  const [issued, setIssued] = useState(null);
  const [loading, setLoading] = useState(false);

  const issueCode = async (event) => {
    event.preventDefault();
    try {
      setLoading(true);
      const response = await api.post("/reception/password-reset-code", { email: email.trim() });
      setIssued(response.data);
      setEmail("");
      onIssued?.();
    } catch (error) {
      setIssued(null);
      toast.error(error?.response?.data?.error?.message || "Failed to issue reset code");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="card mt-lg">
      <h3>Password Reset Code</h3>
      <p>
        Check the person&apos;s identity first. They enter this code on the Forgot Password page. It works once
        and expires in 15 minutes.
      </p>
      <form onSubmit={issueCode}>
        <TextInput
          label="Account email"
          type="email"
          value={email}
          onChange={setEmail}
          placeholder="user@example.com"
          required
        />
        <button className="primary-btn" disabled={loading}>
          {loading ? "Issuing..." : "Issue reset code"}
        </button>
      </form>
      {issued ? (
        <div className="reset-code-result" aria-live="polite">
          <div className="reset-code-meta">
            One-time code for <strong>{issued.name}</strong> · {issued.email}
          </div>
          <div className="reset-code-value">{issued.code}</div>
          <div className="reset-code-meta">
            Valid until {parseApiDate(issued.expires_at)?.toLocaleTimeString()}
          </div>
        </div>
      ) : null}
    </div>
  );
}

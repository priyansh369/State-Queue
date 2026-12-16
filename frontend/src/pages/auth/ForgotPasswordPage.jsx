import { useState } from "react";
import toast from "react-hot-toast";
import { Link, useNavigate } from "react-router-dom";
import AuthLayout, {
  AuthField,
  PasswordInput,
  PasswordRules,
  SubmitButton,
  passwordMeetsRules,
} from "../../components/auth/AuthLayout";
import Icon from "../../components/common/Icon";
import api from "../../utils/api";

export default function ForgotPasswordPage() {
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [done, setDone] = useState(false);

  const onSubmit = async (event) => {
    event.preventDefault();
    if (!passwordMeetsRules(password)) {
      toast.error("Password doesn't meet all the requirements yet");
      return;
    }
    if (password !== confirmPassword) {
      toast.error("Passwords do not match");
      return;
    }
    try {
      setLoading(true);
      await api.post("/auth/reset-password", { email, code: code.trim(), new_password: password });
      setDone(true);
      toast.success("Password reset");
    } catch (error) {
      toast.error(error?.response?.data?.error?.message || "Failed to reset password");
    } finally {
      setLoading(false);
    }
  };

  if (done) {
    return (
      <AuthLayout title="Password updated" subtitle="You can now sign in with your new password.">
        <div className="auth-success">
          <span className="auth-success-icon">
            <Icon name="check" size={26} strokeWidth={2.4} />
          </span>
        </div>
        <button type="button" className="auth-submit" onClick={() => navigate("/login")}>
          Back to sign in <Icon name="arrowRight" size={16} />
        </button>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      title="Reset your password"
      subtitle="We don't send emails. Ask the hospital reception desk for a one-time reset code, then enter it below."
      footer={
        <Link to="/login" className="auth-back">
          <Icon name="arrowLeft" size={15} /> Back to sign in
        </Link>
      }
    >
      <form onSubmit={onSubmit} className="auth-form">
        <AuthField label="Email">
          <input
            className="auth-input"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@clinic.com"
            autoComplete="email"
            required
          />
        </AuthField>

        <AuthField label="Reset code" hint="8 characters from reception · expires 15 minutes after it's issued">
          <input
            className="auth-input auth-input-code"
            type="text"
            value={code}
            onChange={(e) => setCode(e.target.value.toUpperCase())}
            placeholder="ABCD2345"
            autoComplete="one-time-code"
            maxLength={12}
            required
          />
        </AuthField>

        <AuthField label="New password">
          <PasswordInput
            value={password}
            onChange={setPassword}
            placeholder="Create a strong password"
            autoComplete="new-password"
            required
          />
        </AuthField>
        <PasswordRules value={password} />

        <AuthField label="Confirm new password">
          <PasswordInput
            value={confirmPassword}
            onChange={setConfirmPassword}
            placeholder="Re-enter new password"
            autoComplete="new-password"
            required
          />
        </AuthField>

        <SubmitButton loading={loading} loadingText="Resetting…">
          Reset password
        </SubmitButton>
      </form>
    </AuthLayout>
  );
}

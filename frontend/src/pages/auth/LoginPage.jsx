import { useState } from "react";
import toast from "react-hot-toast";
import { Link, useNavigate } from "react-router-dom";
import AuthLayout, { AuthField, PasswordInput, SubmitButton } from "../../components/auth/AuthLayout";
import { useAuth } from "../../state/AuthContext";
import { takePendingCheckIn } from "../../utils/checkIn";

const HOME_BY_ROLE = { patient: "/patient", doctor: "/doctor", receptionist: "/reception", admin: "/admin" };

export default function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);

  const onSubmit = async (event) => {
    event.preventDefault();
    try {
      setLoading(true);
      const user = await login(email, password);
      const pendingCheckIn = takePendingCheckIn();
      if (pendingCheckIn && user.role === "patient") {
        navigate(`/check-in/${pendingCheckIn}`);
        return;
      }
      navigate(HOME_BY_ROLE[user.role] || "/");
    } catch (error) {
      toast.error(error?.response?.data?.error?.message || "Login failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthLayout
      title="Welcome back"
      subtitle="Sign in to your State Queue workspace."
      footer={
        <>
          New to State Queue? <Link to="/register">Create an account</Link>
        </>
      }
    >
      <form onSubmit={onSubmit} className="auth-form">
        <AuthField label="Email">
          <input
            className="auth-input"
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            placeholder="you@clinic.com"
            autoComplete="email"
            autoFocus
            required
          />
        </AuthField>

        <AuthField
          label="Password"
          action={
            <Link to="/forgot-password" className="auth-link-sm">
              Forgot password?
            </Link>
          }
        >
          <PasswordInput
            value={password}
            onChange={setPassword}
            placeholder="Enter your password"
            autoComplete="current-password"
            required
          />
        </AuthField>

        <SubmitButton loading={loading} loadingText="Signing in…">
          Sign in
        </SubmitButton>
      </form>
    </AuthLayout>
  );
}

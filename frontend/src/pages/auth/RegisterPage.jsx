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
import { useAuth } from "../../state/AuthContext";

const ROLES = [
  { value: "patient", label: "Patient", hint: "Book & track visits", icon: "user" },
  { value: "doctor", label: "Doctor", hint: "Run your queue", icon: "stethoscope" },
  { value: "receptionist", label: "Reception", hint: "Manage the desk", icon: "clipboard" },
];

export default function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("patient");
  const [loading, setLoading] = useState(false);

  const onSubmit = async (event) => {
    event.preventDefault();
    if (!passwordMeetsRules(password)) {
      toast.error("Password doesn't meet all the requirements yet");
      return;
    }
    try {
      setLoading(true);
      await register({ name, email, password, role });
      navigate("/login");
    } catch (error) {
      toast.error(error?.response?.data?.error?.message || "Registration failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthLayout
      title="Create your account"
      subtitle="Choose how you'll use State Queue."
      footer={
        <>
          Already have an account? <Link to="/login">Sign in</Link>
        </>
      }
    >
      <form onSubmit={onSubmit} className="auth-form">
        <div className="role-picker" role="radiogroup" aria-label="Account type">
          {ROLES.map((r) => (
            <label key={r.value} className={`role-option ${role === r.value ? "selected" : ""}`}>
              <input
                type="radio"
                name="role"
                value={r.value}
                checked={role === r.value}
                onChange={() => setRole(r.value)}
              />
              <span className="role-icon">
                <Icon name={r.icon} size={18} />
              </span>
              <span className="role-label">{r.label}</span>
              <span className="role-hint">{r.hint}</span>
            </label>
          ))}
        </div>
        {role !== "patient" ? (
          <p className="role-approval-note">
            <Icon name="shield" size={15} />
            Doctor and reception accounts can see patient details, so the hospital admin approves them before
            the first sign-in.
          </p>
        ) : null}

        <AuthField label="Full name">
          <input
            className="auth-input"
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="Jane Doe"
            autoComplete="name"
            required
          />
        </AuthField>

        <AuthField label="Email" hint="Use a real address — temporary inboxes are not accepted.">
          <input
            className="auth-input"
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            placeholder="you@clinic.com"
            autoComplete="email"
            required
          />
        </AuthField>

        <AuthField label="Password">
          <PasswordInput
            value={password}
            onChange={setPassword}
            placeholder="Create a strong password"
            autoComplete="new-password"
            required
          />
        </AuthField>
        <PasswordRules value={password} />

        <SubmitButton loading={loading} loadingText="Creating account…">
          Create account
        </SubmitButton>
      </form>
    </AuthLayout>
  );
}

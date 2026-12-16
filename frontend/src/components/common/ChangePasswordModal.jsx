import { useState } from "react";
import toast from "react-hot-toast";
import api from "../../utils/api";
import { TextInput } from "./FormControls";
import Modal from "./Modal";

const EMPTY = { current: "", next: "", confirm: "" };

export default function ChangePasswordModal({ open, onClose }) {
  const [form, setForm] = useState(EMPTY);
  const [loading, setLoading] = useState(false);

  const close = () => {
    setForm(EMPTY);
    onClose();
  };

  const submit = async (event) => {
    event.preventDefault();
    if (form.next !== form.confirm) {
      toast.error("New passwords do not match");
      return;
    }
    try {
      setLoading(true);
      await api.post("/auth/change-password", {
        current_password: form.current,
        new_password: form.next,
      });
      toast.success("Password changed");
      close();
    } catch (error) {
      const data = error?.response?.data?.error;
      const detail = data?.details?.[0]?.msg?.replace(/^Value error, /, "");
      toast.error(detail || data?.message || "Failed to change password");
    } finally {
      setLoading(false);
    }
  };

  return (
    <Modal open={open} title="Change password" onClose={close}>
      <form onSubmit={submit}>
        <TextInput
          label="Current password"
          type="password"
          value={form.current}
          onChange={(value) => setForm((prev) => ({ ...prev, current: value }))}
          autoComplete="current-password"
          required
        />
        <TextInput
          label="New password"
          type="password"
          value={form.next}
          onChange={(value) => setForm((prev) => ({ ...prev, next: value }))}
          placeholder="Min 8 chars with upper/lower/number/symbol"
          autoComplete="new-password"
          required
        />
        <TextInput
          label="Confirm new password"
          type="password"
          value={form.confirm}
          onChange={(value) => setForm((prev) => ({ ...prev, confirm: value }))}
          autoComplete="new-password"
          required
        />
        <button className="primary-btn" disabled={loading}>
          {loading ? "Saving..." : "Change password"}
        </button>
      </form>
    </Modal>
  );
}

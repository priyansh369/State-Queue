import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { Toaster } from "react-hot-toast";
import App from "./App";
import { AuthProvider } from "./state/AuthContext";
import { NotificationProvider } from "./state/NotificationContext";
import "./styles.css";
import "./utils/theme";

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <NotificationProvider>
          <Toaster
            position="top-right"
            toastOptions={{
              style: {
                borderRadius: "12px",
                border: "1px solid var(--border-200)",
                boxShadow: "var(--shadow-md)",
                background: "var(--surface-0)",
                color: "var(--ink-900)",
                fontSize: "0.88rem",
                fontWeight: 500,
              },
              success: { iconTheme: { primary: "#0d9488", secondary: "#fff" } },
              error: { iconTheme: { primary: "#e11d48", secondary: "#fff" } },
            }}
          />
          <App />
        </NotificationProvider>
      </AuthProvider>
    </BrowserRouter>
  </React.StrictMode>
);


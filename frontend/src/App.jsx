import { useEffect, useRef, useState } from "react";

import {
  BrowserRouter,
  Routes,
  Route,
  Navigate,
  useNavigate,
} from "react-router-dom";

import Login from "./pages/login";
import Register from "./pages/Register";
import Dashboard from "./pages/Dashboard";
import Tasks from "./pages/Tasks";
import Ledger from "./pages/Ledger";

import {
  getAccessToken,
  getTokenExpiry,
  restoreSession,
  expireSession,
  clearSession,
} from "./api";

import "./App.css";
import "./Session.css";

restoreSession();

function SessionExpiredDialog({ onSignIn }) {
  const dialogRef = useRef(null);

  useEffect(() => {
    const dialog = dialogRef.current;

    if (dialog && !dialog.open) {
      dialog.showModal();
    }
  }, []);

  return (
    <dialog
      ref={dialogRef}
      className="session-dialog"
      aria-labelledby="session-title"
      aria-describedby="session-description"
      onCancel={(event) => event.preventDefault()}
    >
      <div className="session-dialog-content">
        <div className="session-icon">
          <svg
            width="28"
            height="28"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <circle cx="12" cy="12" r="9" />
            <path d="M12 7v5l3 2" />
          </svg>
        </div>

        <p className="session-eyebrow">
          TASK LEDGER / SESSION
        </p>

        <h2 id="session-title">
          Your session has expired
        </h2>

        <p id="session-description">
          For your security, please sign in again to
          continue working in Task Ledger.
        </p>

        <p className="session-note">
          Your saved work and earned points are safe.
          Unsaved changes may be lost when you sign in again.
        </p>

        <button
          type="button"
          className="session-signin-button"
          onClick={onSignIn}
          autoFocus
        >
          Sign in again
        </button>
      </div>
    </dialog>
  );
}

function ProtectedRoute({ children }) {
  const navigate = useNavigate();

  const [expired, setExpired] = useState(() => {
    const token = getAccessToken();

    return Boolean(
      token && !(getTokenExpiry(token) > Date.now())
    );
  });

  const initialToken = useRef(getAccessToken());

  useEffect(() => {
    let timeoutId;

    function handleExpired() {
      setExpired(true);
    }

    function checkSession() {
      window.clearTimeout(timeoutId);

      const token = getAccessToken();

      if (!token) {
        if (initialToken.current) {
          setExpired(true);
        }

        return;
      }

      // A different login in another tab must not
      // reuse the current user's workspace screen.
      if (token !== initialToken.current) {
        window.location.reload();
        return;
      }

      const remaining =
        getTokenExpiry(token) - Date.now();

      if (!(remaining > 0)) {
        expireSession();
        return;
      }

      timeoutId = window.setTimeout(
        checkSession,
        Math.min(remaining, 2147483647)
      );
    }

    function handleStorage(event) {
      if (
        event.key === "access_token" ||
        event.key === null
      ) {
        checkSession();
      }
    }

    function handleVisibility() {
      if (document.visibilityState === "visible") {
        checkSession();
      }
    }

    window.addEventListener(
      "task-ledger:session-expired",
      handleExpired
    );

    window.addEventListener("storage", handleStorage);
    window.addEventListener("focus", checkSession);

    document.addEventListener(
      "visibilitychange",
      handleVisibility
    );

    checkSession();

    return () => {
      window.clearTimeout(timeoutId);

      window.removeEventListener(
        "task-ledger:session-expired",
        handleExpired
      );

      window.removeEventListener(
        "storage",
        handleStorage
      );

      window.removeEventListener(
        "focus",
        checkSession
      );

      document.removeEventListener(
        "visibilitychange",
        handleVisibility
      );
    };
  }, []);

  function handleSignIn() {
    clearSession();

    navigate("/login", { replace: true });
  }

  if (!initialToken.current && !expired) {
    return <Navigate to="/login" replace />;
  }

  return (
    <>
      {children}

      {expired && (
        <SessionExpiredDialog
          onSignIn={handleSignIn}
        />
      )}
    </>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route
          path="/"
          element={<Navigate to="/dashboard" replace />}
        />

        <Route
          path="/login"
          element={<Login />}
        />

        <Route
          path="/register"
          element={<Register />}
        />

        <Route
          path="/dashboard"
          element={
            <ProtectedRoute>
              <Dashboard key="home" view="home" />
            </ProtectedRoute>
          }
        />

        <Route
          path="/my-workspaces"
          element={
            <ProtectedRoute>
              <Dashboard
                key="overview"
                view="overview"
              />
            </ProtectedRoute>
          }
        />

        <Route
          path="/joined-workspaces"
          element={
            <ProtectedRoute>
              <Dashboard key="joined" view="joined" />
            </ProtectedRoute>
          }
        />

        <Route
          path="/explore"
          element={
            <ProtectedRoute>
              <Dashboard key="explore" view="explore" />
            </ProtectedRoute>
          }
        />

        <Route
          path="/activity"
          element={
            <ProtectedRoute>
              <Dashboard key="activity" view="activity" />
            </ProtectedRoute>
          }
        />

        <Route
          path="/join-requests"
          element={
            <ProtectedRoute>
              <Dashboard
                key="requests"
                view="requests"
              />
            </ProtectedRoute>
          }
        />

        <Route
          path="/my-points"
          element={
            <ProtectedRoute>
              <Dashboard key="points" view="points" />
            </ProtectedRoute>
          }
        />

        <Route
          path="/workspaces/:workspaceId/tasks"
          element={
            <ProtectedRoute>
              <Tasks />
            </ProtectedRoute>
          }
        />

        <Route
          path="/workspaces/:workspaceId/ledger"
          element={
            <ProtectedRoute>
              <Ledger />
            </ProtectedRoute>
          }
        />

        <Route
          path="*"
          element={<Navigate to="/dashboard" replace />}
        />
      </Routes>
    </BrowserRouter>
  );
}
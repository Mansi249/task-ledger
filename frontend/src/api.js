const BASE_URL = (
  import.meta.env.VITE_API_BASE_URL ||
  "https://task-ledger-twnl.onrender.com/api/v1"
).replace(/\/+$/, "");

export function getTokenExpiry(token) {
  try {
    const encoded = token.split(".")[1];

    const normalized = encoded
      .replace(/-/g, "+")
      .replace(/_/g, "/");

    const payload = JSON.parse(atob(normalized));

    return Number(payload.exp) * 1000;
  } catch {
    return 0;
  }
}

export function getAccessToken() {
  return localStorage.getItem("access_token");
}

export function saveSession(data) {
  localStorage.setItem("access_token", data.access_token);
  localStorage.setItem("user", JSON.stringify(data.user));

  // Compatibility with existing workspace pages.
  sessionStorage.setItem("user", JSON.stringify(data.user));

  window.dispatchEvent(
    new Event("task-ledger:session-started")
  );
}

export function restoreSession() {
  const token = getAccessToken();
  const user = localStorage.getItem("user");

  if (token && user) {
    sessionStorage.setItem("user", user);
  } else {
    sessionStorage.removeItem("user");
  }
}

export function clearSession() {
  localStorage.removeItem("access_token");
  localStorage.removeItem("user");

  sessionStorage.removeItem("access_token");
  sessionStorage.removeItem("user");
}

export function expireSession() {
  window.dispatchEvent(
    new Event("task-ledger:session-expired")
  );

  clearSession();
}

function sessionError() {
  const error = new Error(
    "Your session has expired. Please sign in again."
  );

  error.status = 401;
  return error;
}

export async function apiRequest(endpoint, options = {}) {
  const token = getAccessToken();

  const isAuthRequest =
    endpoint === "/auth/login" ||
    endpoint === "/auth/register";

  if (!isAuthRequest) {
    if (!token || !(getTokenExpiry(token) > Date.now())) {
      expireSession();
      throw sessionError();
    }
  }

  const headers = {
    Accept: "application/json",
    "Content-Type": "application/json",
    ...options.headers,
  };

  if (token && !isAuthRequest) {
    headers.Authorization = `Bearer ${token}`;
  }

  const response = await fetch(`${BASE_URL}${endpoint}`, {
    ...options,
    headers,
  });

  if (response.status === 204) return null;

  const data = await response.json().catch(() => null);

  if (!response.ok) {
    if (response.status === 401 && !isAuthRequest) {
      if (getAccessToken() === token) {
        expireSession();
      }

      throw sessionError();
    }

    const detail = data?.detail;

    let message = `Request failed (${response.status})`;

    if (typeof detail === "string") {
      message = detail;
    } else if (Array.isArray(detail)) {
      message = detail.map((item) => item.msg).join(". ");
    } else if (detail?.message) {
      message = detail.message;
    }

    const error = new Error(message);
    error.status = response.status;
    error.detail = detail;

    throw error;
  }

  return data;
}
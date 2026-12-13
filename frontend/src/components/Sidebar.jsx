import { NavLink, useNavigate } from "react-router-dom";
import { clearSession } from "../api";

const navigation = [
  {
    path: "/dashboard",
    label: "Home",
    icon: "M3 10l9-8 9 8v11h-6v-7H9v7H3z",
  },
  {
    path: "/my-workspaces",
    label: "My workspaces",
    icon: "M3 5h7l2 3h9v13H3z",
  },
  {
    path: "/joined-workspaces",
    label: "Joined workspaces",
    icon: "M3 21v-3a4 4 0 0 1 4-4h5a4 4 0 0 1 4 4v3 M9 3a4 4 0 1 0 0 8 4 4 0 0 0 0-8 M20 8v6 M17 11h6",
  },
  {
    path: "/explore",
    label: "Discover",
    icon: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20 M16 8l-3 5-5 3 3-5z",
  },
  {
    path: "/activity",
    label: "Activity",
    icon: "M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9 M10 21h4",
  },
  {
    path: "/my-points",
    label: "My points",
    icon: "M12 2l10 10-10 10L2 12z M12 7l5 5-5 5-5-5z",
  },
];

export default function Sidebar() {
  const navigate = useNavigate();

  const user = JSON.parse(
    sessionStorage.getItem("user") || "{}"
  );

  function handleLogout() {
    clearSession();

    navigate("/login", { replace: true });
  }

  return (
    <aside className="sidebar">
      <div>
        <div className="sidebar-brand">
          <div className="brand-icon">TL</div>

          <div>
            <strong>Task Ledger</strong>
            <small>Work. Value. Recognition.</small>
          </div>
        </div>

        <p className="nav-heading">
          WORKSPACE PLATFORM
        </p>

        <nav className="sidebar-nav">
          {navigation.map((item) => (
            <NavLink key={item.path} to={item.path}>
              <svg
                width="19"
                height="19"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.5"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <path d={item.icon} />
              </svg>

              <span>{item.label}</span>
            </NavLink>
          ))}
        </nav>
      </div>

      <div className="sidebar-bottom">
        <div className="user-profile">
          <div className="avatar">
            {(user.full_name || user.email || "U")
              .charAt(0)
              .toUpperCase()}
          </div>

          <div className="user-info">
            <strong>{user.full_name || "User"}</strong>
            <small>{user.email}</small>
          </div>
        </div>

        <button
          className="secondary-button"
          onClick={handleLogout}
        >
          Sign out
        </button>
      </div>
    </aside>
  );
}
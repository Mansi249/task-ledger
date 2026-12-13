import "./HomeDesign.css";
import { useEffect, useState, useCallback } from "react";
import { Link, useLocation } from "react-router-dom";
import { apiRequest } from "../api";
import Sidebar from "../components/Sidebar";
import "./Dashboard.css";
import "./PlatformDesign.css";

const isManager = (workspace) =>
  ["ADMIN", "MANAGER"].includes(workspace.role);

const formatPoints = (value) =>
  Number(value ?? 0).toLocaleString("en-IN", {
    maximumFractionDigits: 2,
  });

function formatDate(value) {
  if (!value) return "-";

  const normalized = /Z$|[+-]\d{2}:\d{2}$/.test(value)
    ? value
    : `${value}Z`;

  return new Date(normalized).toLocaleString();
}

const newestFirst = (a, b) =>
  String(b.created_at || b.submitted_at || "")
    .localeCompare(
      String(a.created_at || a.submitted_at || "")
    );

const pageDetails = {
  home: ["Home", "Your activity and new opportunities."],
  overview: ["My workspaces", "Projects you manage."],
  joined: ["Joined workspaces", "Projects you contribute to."],
  explore: ["Discover", "Find your next project."],
  activity: ["Activity", "Reviews, applications and updates."],
  requests: ["Join requests", "Manage developer applications."],
  points: ["My points", "Your earnings and reward history."],
};

function taskLink(item) {
  return `/workspaces/${item.workspace_id}/tasks?task=${item.task_id}&submission=${item.submission_id}`;
}

export default function Dashboard({ view = "home" }) {
  const location = useLocation();
  const reviewsOnly =
    view === "activity" &&
    new URLSearchParams(location.search).get("section") === "reviews";
  const user = JSON.parse(
    sessionStorage.getItem("user") || "{}"
  );

  const [workspaces, setWorkspaces] = useState([]);
  const [discovered, setDiscovered] = useState([]);
  const [requests, setRequests] = useState([]);
  const [pendingReviews, setPendingReviews] = useState([]);
  const [personalUpdates, setPersonalUpdates] = useState([]);
  const [newTasks, setNewTasks] = useState([]);
  const [budgets, setBudgets] = useState({});
  const [balance, setBalance] = useState(null);
  const [rewards, setRewards] = useState([]);

  const [workspaceName, setWorkspaceName] = useState("");
  const [initialBudget, setInitialBudget] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [search, setSearch] = useState("");
  const [requestFilter, setRequestFilter] = useState("PENDING");

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [warning, setWarning] = useState("");

  const loadData = useCallback(async () => {
    setWarning("");

    if (view === "points") {
      const [balanceResult, rewardResult] = await Promise.all([
        apiRequest("/ledger/me/balance"),
        apiRequest("/ledger/me/rewards"),
      ]);

      setBalance(balanceResult.data);
      setRewards(rewardResult.data);
      return;
    }

    const result = await apiRequest("/workspaces/");
    const memberships = result.data;

    setWorkspaces(memberships);

    const managed = memberships.filter(isManager);
    const joined = memberships.filter((w) => !isManager(w));

    const membershipIds = new Set(
      memberships.map((w) => w.workspace_id)
    );

    const jobs = [];

    // Discovery: exclude every existing membership.
    if (["home", "explore"].includes(view)) {
      jobs.push(async () => {
        const response = await apiRequest("/workspaces/discover");

        setDiscovered(
          response.data
            .filter(
              (w) =>
                !membershipIds.has(w.workspace_id) &&
                w.membership_status !== "MEMBER"
            )
            .sort(newestFirst)
        );
      });
    }

    // Budget information belongs only on managed workspaces.
    if (view === "overview") {
      jobs.push(async () => {
        const results = await Promise.all(
          managed.map(async (workspace) => {
            try {
              const response = await apiRequest(
                `/workspaces/${workspace.workspace_id}/budget`
              );

              return [workspace.workspace_id, response.data];
            } catch (err) {
              return [
                workspace.workspace_id,
                { error: err.message },
              ];
            }
          })
        );

        setBudgets(Object.fromEntries(results));
      });
    }

    // Manager review queue.
    if (["home", "activity", "overview"].includes(view)) {
      jobs.push(async () => {
        const results = await Promise.allSettled(
          managed.map(async (workspace) => {
            const taskResult = await apiRequest(
              `/tasks/workspace/${workspace.workspace_id}`
            );

            const submissions = await Promise.allSettled(
              taskResult.data.map(async (task) => {
                const response = await apiRequest(
                  `/tasks/${task.task_id}/submissions`
                );

                return response.data
                  .filter((item) => item.status === "PENDING")
                  .map((item) => ({
                    ...item,
                    task_id: task.task_id,
                    task_title: task.title,
                    workspace_id: workspace.workspace_id,
                    workspace_name: workspace.name,
                  }));
              })
            );

            return {
              items: submissions
                .filter((r) => r.status === "fulfilled")
                .flatMap((r) => r.value),
              incomplete: submissions.some(
                (r) => r.status === "rejected"
              ),
            };
          })
        );

        setPendingReviews(
          results
            .filter((r) => r.status === "fulfilled")
            .flatMap((r) => r.value.items)
            .sort(newestFirst)
        );

        if (
          results.some(
            (r) =>
              r.status === "rejected" ||
              r.value.incomplete
          )
        ) {
          throw new Error("Some submissions could not be loaded.");
        }
      });
    }

    // Developer applications.
    if (["home", "activity", "requests"].includes(view)) {
      jobs.push(async () => {
        const results = await Promise.allSettled(
          managed.map(async (workspace) => {
            const response = await apiRequest(
              `/workspaces/${workspace.workspace_id}/join-requests`
            );

            return response.data.map((item) => ({
              ...item,
              workspace_id: workspace.workspace_id,
              workspace_name: workspace.name,
            }));
          })
        );

        setRequests(
          results
            .filter((r) => r.status === "fulfilled")
            .flatMap((r) => r.value)
            .sort(newestFirst)
        );

        if (results.some((r) => r.status === "rejected")) {
          throw new Error("Some applications could not be loaded.");
        }
      });
    }

    // Personal submission outcomes.
    if (["home", "activity"].includes(view)) {
      jobs.push(async () => {
        const results = await Promise.allSettled(
          joined
            .filter((w) => w.role === "DEVELOPER")
            .map(async (workspace) => {
              const response = await apiRequest(
                `/tasks/workspace/${workspace.workspace_id}`
              );

              const tasks = response.data
                .filter((task) => task.created_at)
                .map((task) => ({
                  ...task,
                  workspace_id: workspace.workspace_id,
                  workspace_name: workspace.name,
                }));

              const updates = response.data.flatMap((task) =>
                (task.submission_history || [])
                  .filter((item) =>
                    ["APPROVED", "REJECTED"].includes(item.status)
                  )
                  .map((item) => ({
                    ...item,
                    task_id: task.task_id,
                    task_title: task.title,
                    workspace_id: workspace.workspace_id,
                    workspace_name: workspace.name,
                  }))
              );

              return { tasks, updates };
            })
        );

        setNewTasks(
          results
            .filter((r) => r.status === "fulfilled")
            .flatMap((r) => r.value.tasks)
            .sort(newestFirst)
        );

        setPersonalUpdates(
          results
            .filter((r) => r.status === "fulfilled")
            .flatMap((r) => r.value.updates)
            .sort((a, b) =>
              String(b.reviewed_at || b.submitted_at)
                .localeCompare(
                  String(a.reviewed_at || a.submitted_at)
                )
            )
        );

        if (results.some((r) => r.status === "rejected")) {
          throw new Error("Some personal updates could not be loaded.");
        }
      });

      jobs.push(async () => {
        const response = await apiRequest("/ledger/me/rewards");
        setRewards(response.data);
      });
    }

    const results = await Promise.allSettled(
      jobs.map((job) => job())
    );

    const failures = results
      .filter((r) => r.status === "rejected")
      .map((r) => r.reason?.message || "Data unavailable.");

    setWarning(failures.join(" "));
  }, [view]);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      await loadData();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [loadData]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function performAction(action, message) {
    setBusy(true);
    setError("");
    setSuccess("");

    try {
      await action();
      setSuccess(message);

      try {
        await loadData();
      } catch (err) {
        setError(`Action completed. Refresh failed: ${err.message}`);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function createWorkspace(event) {
    event.preventDefault();

    if (
      !workspaceName.trim() ||
      !/^\d+(\.\d{1,2})?$/.test(initialBudget) ||
      Number(initialBudget) <= 0 ||
      Number(initialBudget) > 9999999999999.99
    ) {
      setError("Enter a workspace name and valid initial budget.");
      return;
    }

    await performAction(async () => {
      await apiRequest("/workspaces/", {
        method: "POST",
        body: JSON.stringify({
          name: workspaceName.trim(),
          initial_budget: initialBudget,
        }),
      });

      setWorkspaceName("");
      setInitialBudget("");
      setShowCreate(false);
    }, "Workspace created successfully.");
  }

  async function joinWorkspace(workspaceId) {
    await performAction(
      () =>
        apiRequest(`/workspaces/${workspaceId}/join`, {
          method: "POST",
        }),
      "Join request sent."
    );
  }

  async function reviewRequest(request, approved) {
    await performAction(
      () =>
        apiRequest(
          `/workspaces/${request.workspace_id}/join-requests/${request.request_id}`,
          {
            method: "PATCH",
            body: JSON.stringify({ approved }),
          }
        ),
      approved
        ? "Developer approved."
        : "Application rejected."
    );
  }

  const managed = workspaces.filter(isManager);

  const visibleWorkspaces = workspaces.filter(
    (workspace) =>
      (view === "joined"
        ? !isManager(workspace)
        : isManager(workspace)) &&
      workspace.name
        .toLowerCase()
        .includes(search.toLowerCase())
  );

  const visibleProjects = discovered.filter((workspace) =>
    workspace.name.toLowerCase().includes(search.toLowerCase())
  );

  const pendingRequests = requests.filter(
    (item) => item.status === "PENDING"
  );

  const visibleRequests = requests.filter(
    (item) =>
      requestFilter === "ALL" ||
      item.status === requestFilter
  );

  const newProjects = discovered.filter(
    (item) => item.membership_status === "NOT_JOINED"
  );

  const activityItems = [
    ...newTasks.map((item) => ({
      id: `new-task-${item.task_id}`,
      title: `New task: ${item.title}`,
      description: `${item.workspace_name} | ${
        item.reward_points != null
          ? `${formatPoints(item.reward_points)} pts`
          : "Workspace task"
      }`,
      date: item.created_at,
      link: `/workspaces/${item.workspace_id}/tasks?task=${item.task_id}`,
    })),

    ...pendingReviews.map((item) => ({
      id: `review-${item.submission_id}`,
      title: `New submission: ${item.task_title}`,
      description: item.workspace_name,
      date: item.submitted_at,
      link: taskLink(item),
    })),

    ...pendingRequests.map((item) => ({
      id: `request-${item.request_id}`,
      title: `${item.full_name || item.email} requested to join`,
      description: item.workspace_name,
      date: item.created_at,
      link: "/join-requests",
    })),

    ...personalUpdates.map((item) => ({
      id: `update-${item.submission_id}`,
      title: `${item.task_title}: ${item.status.toLowerCase()}`,
      description: item.workspace_name,
      date: item.reviewed_at || item.submitted_at,
      link: taskLink(item),
    })),

    ...rewards.map((item) => ({
      id: `reward-${item.reward_id}`,
      title: `You earned ${formatPoints(item.points)} points`,
      description: `${item.task_title} | ${item.workspace_name}`,
      date: item.received_at,
      link: "/my-points",
    })),
  ].sort((a, b) =>
    String(b.date || "").localeCompare(String(a.date || ""))
  );

  const [pageTitle, pageDescription] =
    pageDetails[view] || pageDetails.home;

  function renderBudget(workspace) {
    const budget = budgets[workspace.workspace_id];

    if (!budget) return null;

    if (budget.error) {
      return <p className="muted">{budget.error}</p>;
    }

    const categories = [
      ["Available", "available_points"],
      ["Reserved", "reserved_points"],
      ["Awarded", "awarded_points"],
    ];

    return (
      <div className="workspace-budget">
        <div className="budget-heading">
          <span>Fixed budget</span>
          <strong>{formatPoints(budget.initial_budget)} pts</strong>
        </div>

        <div className="budget-track">
          {categories.map(([label, key]) => (
            <div
              key={key}
              className={`budget-segment ${key}`}
              title={`${label}: ${formatPoints(budget[key])}`}
              style={{
                width: `${
                  budget.initial_budget
                    ? (budget[key] / budget.initial_budget) * 100
                    : 0
                }%`,
              }}
            />
          ))}
        </div>

        <div className="budget-breakdown">
          {categories.map(([label, key]) => (
            <div key={key}>
              <span>{label}</span>
              <strong>{formatPoints(budget[key])}</strong>
            </div>
          ))}
        </div>
      </div>
    );
  }

  function renderJoinButton(workspace) {
    const pending = workspace.membership_status === "PENDING";

    return (
      <button
        className="secondary-button"
        disabled={busy || pending}
        onClick={() => joinWorkspace(workspace.workspace_id)}
      >
        {pending
          ? "Awaiting approval"
          : workspace.membership_status === "REJECTED"
            ? "Request again"
            : "Request to join"}
      </button>
    );
  }

  return (
    <div className="dashboard-layout">
      <Sidebar />

      <main className={`dashboard-main platform-main view-${view}`}>
        <header className="platform-header">
          <div>
            <h1>
              {view === "home"
                ? `Welcome back, ${user.full_name?.split(" ")[0] || "Developer"}.`
                : reviewsOnly
                  ? "Pending reviews"
                  : pageTitle}
            </h1>
            <p className="muted">
              {view === "home"
                ? "Here's what's happening in your workspaces."
                : reviewsOnly
                  ? "Review developer submissions."
                  : pageDescription}
            </p>
          </div>

          <div className="platform-actions">
            <button
              className="secondary-button"
              disabled={busy || loading}
              onClick={refresh}
            >
              Refresh
            </button>

            {view === "overview" && (
              <button
                className="primary-button"
                disabled={busy}
                onClick={() => setShowCreate(!showCreate)}
              >
                {showCreate ? "Cancel" : "+ New workspace"}
              </button>
            )}
          </div>
        </header>

        {error && (
          <p className="error-message" role="alert">{error}</p>
        )}

        {warning && (
          <p className="error-message">{warning}</p>
        )}

        {success && (
          <p className="success-message" role="status">
            {success}
          </p>
        )}

        {loading ? (
          <p className="muted">Loading...</p>
        ) : (
          <>
            {/* HOME */}

            {view === "home" && (
              <div className="compact-home">
                <div className="home-overview">
  <div className="home-stat-strip">
    <Link to="/my-workspaces" className="home-stat">
      <span>Managed workspaces</span>
      <strong>
        {workspaces.filter((w) =>
          ["ADMIN", "MANAGER"].includes(w.role)
        ).length}
      </strong>
      <small>Manage your projects &rarr;</small>
    </Link>

    <Link to="/joined-workspaces" className="home-stat">
      <span>Joined workspaces</span>
      <strong>
        {workspaces.filter((w) =>
          !["ADMIN", "MANAGER"].includes(w.role)
        ).length}
      </strong>
      <small>Your contributions &rarr;</small>
    </Link>

    <div className="home-stat">
      <span>Pending actions</span>
      <strong>
        {warning
          ? "?"
          : pendingReviews.length + pendingRequests.length}
      </strong>

      <Link to="/activity?section=reviews">
        <small>
          {pendingReviews.length} pending reviews &rarr;
        </small>
      </Link>

      <Link to="/join-requests">
        <small>
          {pendingRequests.length} join requests &rarr;
        </small>
      </Link>
    </div>
  </div>
</div>

                <section className="compact-panel">
                  <div className="compact-heading">
                    <h2>Recent activity</h2>
                    <Link to="/activity">View all &rarr;</Link>
                  </div>

                  {pendingReviews.length > 0 && (
                    <Link
                      to="/activity?section=reviews"
                      className="workspace-review-notice"
                    >
                      {pendingReviews.length} pending reviews &rarr;
                    </Link>
                  )}

                  {pendingRequests.length > 0 && (
                    <Link
                      to="/join-requests"
                      className="workspace-review-notice"
                    >
                      {pendingRequests.length} join requests &rarr;
                    </Link>
                  )}

                  {activityItems.length === 0 && (
                    <p className="muted">
                      {warning
                        ? "Activity could not be fully loaded."
                        : "You're all caught up."}
                    </p>
                  )}

                  {activityItems.slice(0, 3).map((item) => (
                    <Link
                      key={item.id}
                      to={item.link}
                      className="compact-row"
                    >
                      <span className="activity-dot" />

                      <div>
                        <strong>{item.title}</strong>
                        <small>{item.description}</small>
                      </div>

                      <span className="compact-arrow">&rarr;</span>
                    </Link>
                  ))}
                </section>

                <section className="compact-panel">
                  <div className="compact-heading">
                    <h2>New to discover</h2>
                    <Link to="/explore">Explore all &rarr;</Link>
                  </div>

                  {newProjects.length === 0 && (
                    <p className="muted">
                      No new projects available.
                    </p>
                  )}

                  {newProjects.slice(0, 3).map((workspace) => (
                    <div
                      className="compact-row"
                      key={workspace.workspace_id}
                    >
                      <div className="compact-project-icon">
                        {workspace.name.slice(0, 2).toUpperCase()}
                      </div>

                      <div>
                        <strong>{workspace.name}</strong>
                        <small>
                          {workspace.initial_budget != null
                            ? `${formatPoints(workspace.initial_budget)} pts budget`
                            : "Collaborative project"}
                        </small>
                      </div>

                      {renderJoinButton(workspace)}
                    </div>
                  ))}
                </section>
              </div>
            )}

            {/* MANAGED AND JOINED WORKSPACES */}

            {["overview", "joined"].includes(view) && (
              <>
                {view === "overview" && showCreate && (
                  <section className="dashboard-panel">
                    <h2>Create workspace</h2>

                    <form
                      className="inline-form"
                      onSubmit={createWorkspace}
                    >
                      <input
                        placeholder="Workspace name"
                        aria-label="Workspace name"
                        value={workspaceName}
                        onChange={(e) =>
                          setWorkspaceName(e.target.value)
                        }
                        required
                      />

                      <input
                        type="number"
                        min="0.01"
                        max="9999999999999.99"
                        step="0.01"
                        placeholder="Fixed budget"
                        aria-label="Initial budget"
                        value={initialBudget}
                        onChange={(e) =>
                          setInitialBudget(e.target.value)
                        }
                        required
                      />

                      <button
                        className="primary-button"
                        disabled={busy}
                      >
                        Create
                      </button>
                    </form>

                    <small className="muted">
                      Your initial budget cannot be increased later.
                    </small>
                  </section>
                )}

                <div className="section-toolbar">
                  <h2>{visibleWorkspaces.length} projects</h2>

                  <input
                    className="platform-input"
                    placeholder="Search workspaces..."
                    aria-label="Search workspaces"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                  />
                </div>

                {visibleWorkspaces.length === 0 && (
                  <div className="empty-state">
                    <p>No matching workspaces.</p>
                    <Link to="/explore">Discover projects</Link>
                  </div>
                )}

                <div className="project-grid">
                  {visibleWorkspaces.map((workspace) => {
                    const reviewCount = pendingReviews.filter(
                      (item) =>
                        item.workspace_id === workspace.workspace_id
                    ).length;

                    return (
                      <article
                        className="project-card"
                        key={workspace.workspace_id}
                      >
                        <div className="workspace-card-top">
                          <div className="workspace-icon">
                            {workspace.name.slice(0, 2).toUpperCase()}
                          </div>

                          <span className="role-badge">
                            {workspace.role}
                          </span>
                        </div>

                        <h3>{workspace.name}</h3>

                        {isManager(workspace) &&
                          renderBudget(workspace)}

                        {isManager(workspace) && reviewCount > 0 && (
                          <Link
                            to="/activity?section=reviews"
                            className="workspace-review-notice"
                          >
                            {reviewCount} submissions awaiting review
                          </Link>
                        )}

                        <div className="project-card-footer">
                          <Link
                            className="primary-button"
                            to={`/workspaces/${workspace.workspace_id}/tasks`}
                          >
                            Open workspace
                          </Link>

                          {isManager(workspace) && (
                            <Link
                              className="secondary-button"
                              to={`/workspaces/${workspace.workspace_id}/ledger`}
                            >
                              Ledger
                            </Link>
                          )}
                        </div>
                      </article>
                    );
                  })}
                </div>
              </>
            )}

            {/* DISCOVER */}

            {view === "explore" && (
              <>
                <div className="section-toolbar">
                  <h2>{visibleProjects.length} projects</h2>

                  <input
                    className="platform-input"
                    placeholder="Find a project..."
                    aria-label="Find a project"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                  />
                </div>

                <div className="project-grid">
                  {visibleProjects.map((workspace) => (
                    <article
                      className="project-card"
                      key={workspace.workspace_id}
                    >
                      <div className="workspace-card-top">
                        <div className="workspace-icon">
                          {workspace.name.slice(0, 2).toUpperCase()}
                        </div>

                        <span className="role-badge">
                          {workspace.membership_status.replaceAll("_", " ")}
                        </span>
                      </div>

                      <h3>{workspace.name}</h3>

                      <p className="muted">
                        {workspace.initial_budget != null
                          ? `${formatPoints(workspace.initial_budget)} pts project budget`
                          : "Collaborative project"}
                      </p>

                      <div className="project-card-footer">
                        {renderJoinButton(workspace)}
                      </div>
                    </article>
                  ))}
                </div>

                {visibleProjects.length === 0 && (
                  <p className="muted">No matching projects.</p>
                )}
              </>
            )}

            {/* ACTIVITY */}

            {view === "activity" && (
              <>
                {reviewsOnly && (
                  <Link
                    to="/activity"
                    className="secondary-button"
                  >
                    &larr; All activity
                  </Link>
                )}

                {!reviewsOnly &&
                  workspaces.some((w) => w.role === "DEVELOPER") && (
                  <section className="compact-panel">
                    <div className="compact-heading">
                      <h2>New tasks</h2>
                    </div>

                    {newTasks.length === 0 && (
                      <p className="muted">
                        {warning
                          ? "Task activity could not be fully loaded."
                          : "No task activity yet."}
                      </p>
                    )}

                    {newTasks.map((item) => (
                      <Link
                        key={item.task_id}
                        to={`/workspaces/${item.workspace_id}/tasks?task=${item.task_id}`}
                        className="compact-row"
                      >
                        <span className="activity-dot" />

                        <div>
                          <strong>{item.title}</strong>

                          <small>
                            {item.workspace_name}
                            {item.reward_points != null &&
                              ` | ${formatPoints(item.reward_points)} pts`}
                          </small>

                          <small>
                            {formatDate(item.created_at)}
                          </small>
                        </div>

                        <span className="compact-arrow">
                          &rarr;
                        </span>
                      </Link>
                    ))}
                  </section>
                )}

                {(reviewsOnly || managed.length > 0) && (
                  <section className="compact-panel">
                    <div className="compact-heading">
                      <h2>Awaiting review</h2>
                      <span className="role-badge">
                        {pendingReviews.length} pending
                      </span>
                    </div>

                    {pendingReviews.length === 0 && (
                      <p className="muted">No pending submissions.</p>
                    )}

                    {pendingReviews.map((item) => (
                      <div
                        className="compact-row"
                        key={item.submission_id}
                      >
                        <span className="activity-dot" />

                        <div>
                          <strong>{item.task_title}</strong>

                          <small>
                            {item.workspace_name} |{" "}
                            {item.developer_name || item.developer_email}
                          </small>

                          <small>
                            Attempt #{item.attempt_number} |{" "}
                            {formatDate(item.submitted_at)}
                          </small>
                        </div>

                        <Link
                          to={taskLink(item)}
                          className="secondary-button"
                        >
                          Review
                        </Link>
                      </div>
                    ))}
                  </section>
                )}

                {!reviewsOnly && (
                <section className="compact-panel">
                  <div className="compact-heading">
                    <h2>Your submission updates</h2>
                  </div>

                  {personalUpdates.length === 0 && (
                    <p className="muted">No submission updates.</p>
                  )}

                  {personalUpdates.map((item) => (
                    <div
                      className="compact-row"
                      key={item.submission_id}
                    >
                      <div>
                        <strong>{item.task_title}</strong>

                        <small>
                          {item.workspace_name} | Attempt #{item.attempt_number}
                        </small>

                        {item.review_feedback && (
                          <small>{item.review_feedback}</small>
                        )}
                      </div>

                      <span
                        className={`platform-status status-${item.status.toLowerCase()}`}
                      >
                        {item.status}
                      </span>
                    </div>
                  ))}
                </section>

                )}

                {!reviewsOnly && rewards.length > 0 && (
                  <section className="compact-panel">
                    <div className="compact-heading">
                      <h2>Recent rewards</h2>
                      <Link to="/my-points">View all</Link>
                    </div>

                    {rewards.slice(0, 5).map((item) => (
                      <div className="compact-row" key={item.reward_id}>
                        <div>
                          <strong>{item.task_title}</strong>
                          <small>{item.workspace_name}</small>
                        </div>

                        <span className="reward-amount">
                          +{formatPoints(item.points)} pts
                        </span>
                      </div>
                    ))}
                  </section>
                )}
              </>
            )}

            {/* JOIN APPLICATIONS */}

            {view === "requests" && (
              <Link
                to="/activity"
                className="secondary-button"
              >
                &larr; All activity
              </Link>
            )}

            {!reviewsOnly &&
              ["activity", "requests"].includes(view) &&
              managed.length > 0 && (
                <section className="compact-panel">
                  <div className="compact-heading">
                    <h2>Join requests</h2>

                    <select
                      className="platform-input"
                      aria-label="Filter requests"
                      value={requestFilter}
                      onChange={(e) =>
                        setRequestFilter(e.target.value)
                      }
                    >
                      <option value="PENDING">Pending</option>
                      <option value="APPROVED">Approved</option>
                      <option value="REJECTED">Rejected</option>
                      <option value="ALL">All</option>
                    </select>
                  </div>

                  {visibleRequests.length === 0 && (
                    <p className="muted">No matching applications.</p>
                  )}

                  {visibleRequests.map((item) => (
                    <article
                      className="compact-row"
                      key={item.request_id}
                    >
                      <div>
                        <strong>{item.full_name || item.email}</strong>
                        <small>{item.email}</small>
                        <small>{item.workspace_name}</small>
                      </div>

                      {item.status === "PENDING" ? (
                        <div className="platform-actions">
                          <button
                            className="primary-button"
                            disabled={busy}
                            onClick={() => reviewRequest(item, true)}
                          >
                            Approve
                          </button>

                          <button
                            className="danger-button"
                            disabled={busy}
                            onClick={() => reviewRequest(item, false)}
                          >
                            Reject
                          </button>
                        </div>
                      ) : (
                        <span className="role-badge">
                          {item.status}
                        </span>
                      )}
                    </article>
                  ))}
                </section>
              )}

            {view === "requests" && managed.length === 0 && (
              <p className="muted">No managed workspaces.</p>
            )}

            {/* PERSONAL POINTS */}

            {view === "points" && (
              <>
                <section className="compact-panel">
                  <p className="eyebrow">TOTAL EARNED POINTS</p>

                  <div className="points-total">
                    {balance
                      ? formatPoints(balance.total_points)
                      : "-"}
                    <span> PTS</span>
                  </div>
                </section>

                <section className="compact-panel">
                  <div className="compact-heading">
                    <h2>Workspace balances</h2>
                  </div>

                  {!balance?.accounts?.length && (
                    <p className="muted">No earned points yet.</p>
                  )}

                  {balance?.accounts?.map((account) => (
                    <div
                      className="compact-row"
                      key={account.account_id}
                    >
                      <div>
                        <strong>{account.workspace_name}</strong>
                      </div>

                      <span className="reward-amount">
                        {formatPoints(account.balance)} pts
                      </span>
                    </div>
                  ))}
                </section>

                <section className="compact-panel">
                  <div className="compact-heading">
                    <h2>Reward history</h2>
                  </div>

                  {rewards.length === 0 && (
                    <p className="muted">No rewards earned yet.</p>
                  )}

                  {rewards.map((reward) => (
                    <div
                      className="compact-row"
                      key={reward.reward_id}
                    >
                      <div>
                        <strong>{reward.task_title}</strong>
                        <small>{reward.workspace_name}</small>
                        <small>{formatDate(reward.received_at)}</small>
                      </div>

                      <span className="reward-amount">
                        +{formatPoints(reward.points)} pts
                      </span>
                    </div>
                  ))}
                </section>
              </>
            )}
          </>
        )}
      </main>
    </div>
  );
}
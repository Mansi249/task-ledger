import {
  useEffect,
  useState,
  useCallback,
  useRef,
} from "react";

import {
  Link,
  useParams,
  useSearchParams,
} from "react-router-dom";

import { apiRequest } from "../api";
import Sidebar from "../components/Sidebar";

import "./Tasks.css";
import "./WorkspaceNavigation.css";

const formatPoints = (value) =>
  Number(value ?? 0).toLocaleString("en-IN", {
    maximumFractionDigits: 2,
  });

function formatDate(value) {
  if (!value) return "Not yet";

  const normalized = /Z$|[+-]\d{2}:\d{2}$/.test(value)
    ? value
    : `${value}Z`;

  return new Date(normalized).toLocaleString();
}

function Modal({ title, children, onClose, busy }) {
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
      className="workspace-modal"
      aria-label={title}
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onClose();
      }}
    >
      <div className="workspace-modal-header">
        <h2>{title}</h2>

        <button
          type="button"
          className="modal-close-button"
          disabled={busy}
          onClick={onClose}
          aria-label="Close dialog"
        >
          ×
        </button>
      </div>

      {children}
    </dialog>
  );
}

export default function Tasks() {
  const { workspaceId } = useParams();

  return (
    <WorkspaceTasks
      key={workspaceId}
      workspaceId={workspaceId}
    />
  );
}

function WorkspaceTasks({ workspaceId }) {
  const [searchParams, setSearchParams] =
    useSearchParams();

  const selectedTask = searchParams.get("task");
  const selectedSubmission = searchParams.get("submission");

  const activeTab =
    searchParams.get("tab") === "dependencies"
      ? "dependencies"
      : "tasks";

  const mainRef = useRef(null);

  const [workspace, setWorkspace] = useState(null);
  const [tasks, setTasks] = useState([]);
  const [dependencies, setDependencies] = useState([]);
  const [budget, setBudget] = useState(null);
  const [budgetError, setBudgetError] = useState("");

  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [rewardPoints, setRewardPoints] = useState("");

  const [predecessor, setPredecessor] = useState("");
  const [successor, setSuccessor] = useState("");

  const [submissions, setSubmissions] = useState([]);
  const [submissionsLoading, setSubmissionsLoading] =
    useState(false);

  const [submissionTaskId, setSubmissionTaskId] =
    useState(null);

  const [submissionUrl, setSubmissionUrl] = useState("");
  const [notes, setNotes] = useState("");
  const [feedback, setFeedback] = useState("");

  const [modal, setModal] = useState(null);
  const [search, setSearch] = useState("");

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const isManager = ["ADMIN", "MANAGER"].includes(
    workspace?.role
  );

  const isDeveloper = workspace?.role === "DEVELOPER";

  const activeTask = tasks.find(
    (task) => task.task_id === selectedTask
  );

  const visibleTasks = tasks.filter((task) =>
    task.title.toLowerCase().includes(search.toLowerCase())
  );

  const taskSubmissions = isManager
    ? submissionTaskId === selectedTask
      ? submissions
      : []
    : activeTask?.submission_history || [];

  const activeSubmission = taskSubmissions.find(
    (item) => item.submission_id === selectedSubmission
  );

  const loadData = useCallback(async () => {
    const response = await apiRequest("/workspaces/");

    const current = response.data.find(
      (item) => item.workspace_id === workspaceId
    );

    if (!current) {
      setWorkspace(null);

      throw new Error(
        "You are not a member of this workspace."
      );
    }

    setWorkspace(current);

    const [taskResponse, dagResponse] = await Promise.all([
      apiRequest(`/tasks/workspace/${workspaceId}`),
      apiRequest(`/tasks/dag/${workspaceId}`),
    ]);

    setTasks(taskResponse.data);
    setDependencies(dagResponse.dependencies || []);

    if (["ADMIN", "MANAGER"].includes(current.role)) {
      try {
        const result = await apiRequest(
          `/workspaces/${workspaceId}/budget`
        );

        setBudget(result.data);
        setBudgetError("");
      } catch (err) {
        setBudget(null);
        setBudgetError(err.message);
      }
    }
  }, [workspaceId]);

  useEffect(() => {
    loadData()
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [loadData]);

  useEffect(() => {
    setError("");
    setSuccess("");
    setModal(null);
    setFeedback("");

    window.scrollTo(0, 0);

    if (mainRef.current) {
      mainRef.current.scrollTop = 0;
    }
  }, [selectedTask, selectedSubmission, activeTab]);

  useEffect(() => {
    setSubmissionUrl("");
    setNotes("");
  }, [selectedTask]);

  useEffect(() => {
    if (!isManager || !selectedTask) {
      setSubmissions([]);
      setSubmissionTaskId(null);
      setSubmissionsLoading(false);
      return;
    }

    let cancelled = false;

    setSubmissions([]);
    setSubmissionTaskId(null);
    setSubmissionsLoading(true);

    apiRequest(`/tasks/${selectedTask}/submissions`)
      .then((result) => {
        if (!cancelled) {
          setSubmissions(result.data);
          setSubmissionTaskId(selectedTask);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err.message);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setSubmissionsLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [selectedTask, isManager]);

  function openTask(taskId) {
    setSearchParams({ task: taskId });
  }

  function openSubmission(submissionId) {
    setSearchParams({
      task: selectedTask,
      submission: submissionId,
    });
  }

  function changeTab(tab) {
    setSearchParams(
      tab === "dependencies"
        ? { tab: "dependencies" }
        : {}
    );
  }

  function backToWorkspace() {
    setSearchParams({});
  }

  function backToTask() {
    setSearchParams({ task: selectedTask });
  }

  function openModal(name) {
    setError("");
    setSuccess("");
    setModal(name);
  }

  function closeModal() {
    if (!busy) {
      setModal(null);
      setError("");
    }
  }

  async function loadSubmissions(taskId) {
    const result = await apiRequest(
      `/tasks/${taskId}/submissions`
    );

    setSubmissions(result.data);
    setSubmissionTaskId(taskId);
  }

  async function performAction(action, message) {
    setBusy(true);
    setError("");
    setSuccess("");

    try {
      await action();

      setSuccess(message);

      try {
        await loadData();

        if (selectedTask && isManager) {
          await loadSubmissions(selectedTask);
        }
      } catch (err) {
        setError(
          `Action completed, but refresh failed: ${err.message}`
        );
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function createTask(event) {
    event.preventDefault();

    if (!isManager || !budget) return;

    if (
      !title.trim() ||
      !/^\d+(\.\d{1,2})?$/.test(rewardPoints) ||
      Number(rewardPoints) <= 0
    ) {
      setError(
        "Enter a task title and valid positive reward."
      );
      return;
    }

    if (Number(rewardPoints) > budget.available_points) {
      setError(
        "Reward exceeds the available workspace budget."
      );
      return;
    }

    const params = new URLSearchParams({
      workspace_id: workspaceId,
      title: title.trim(),
      description: description.trim(),
      reward_points: rewardPoints,
    });

    await performAction(async () => {
      await apiRequest(`/tasks/?${params}`, {
        method: "POST",
      });

      setTitle("");
      setDescription("");
      setRewardPoints("");
      setModal(null);
    }, "Task created and reward reserved.");
  }

  async function addDependency(event) {
    event.preventDefault();

    if (!isManager) return;

    if (
      !predecessor ||
      !successor ||
      predecessor === successor
    ) {
      setError("Select two different tasks.");
      return;
    }

    const params = new URLSearchParams({
      predecessor_id: predecessor,
      successor_id: successor,
    });

    await performAction(async () => {
      await apiRequest(`/tasks/dependencies?${params}`, {
        method: "POST",
      });

      setPredecessor("");
      setSuccessor("");
      setModal(null);
    }, "Task dependency added.");
  }

  async function submitWork(event) {
    event.preventDefault();

    if (!isDeveloper || !activeTask?.can_submit) return;

    await performAction(async () => {
      await apiRequest(
        `/tasks/${selectedTask}/submissions`,
        {
          method: "POST",
          body: JSON.stringify({
            submission_url: submissionUrl,
            notes: notes.trim() || null,
          }),
        }
      );

      setSubmissionUrl("");
      setNotes("");
      setModal(null);
    }, "Work submitted for review.");
  }

  async function reviewSubmission(approved) {
    if (
      !isManager ||
      activeSubmission?.status !== "PENDING"
    ) {
      return;
    }

    await performAction(
      async () => {
        await apiRequest(
          `/tasks/${selectedTask}/submissions/${selectedSubmission}/review`,
          {
            method: "PATCH",
            body: JSON.stringify({
              approved,
              feedback: feedback.trim() || null,
            }),
          }
        );

        setFeedback("");
      },
      approved
        ? "Submission approved."
        : "Submission rejected. Developer may submit again."
    );
  }

  async function awardReward() {
    if (
      !isManager ||
      !activeSubmission ||
      activeTask?.reward_awarded ||
      activeTask?.reward_points == null ||
      activeSubmission.status !== "APPROVED"
    ) {
      return;
    }

    const storageKey =
      `task-ledger:reward:${selectedTask}:${selectedSubmission}`;

    const key =
      sessionStorage.getItem(storageKey) ||
      crypto.randomUUID();

    sessionStorage.setItem(storageKey, key);

    await performAction(async () => {
      await apiRequest(
        `/ledger/tasks/${selectedTask}/reward`,
        {
          method: "POST",
          headers: {
            "X-Idempotency-Key": key,
          },
          body: JSON.stringify({
            submission_id: selectedSubmission,
          }),
        }
      );

      sessionStorage.removeItem(storageKey);
      setModal(null);
    }, "Task reward successfully awarded.");
  }

  function taskName(taskId) {
    return (
      tasks.find((task) => task.task_id === taskId)?.title ||
      taskId
    );
  }

  function taskStatus(task) {
    if (task.reward_awarded) return "Reward awarded";

    if (isDeveloper) {
      return task.personal_status || task.status;
    }

    return "Open reward";
  }

  function renderDependencies() {
    return (
      <section className="dashboard-panel">
        <div className="task-section-heading">
          <div>
            <h2>Task dependencies</h2>

            <p className="muted">
              Prerequisites and task execution order
            </p>
          </div>

          {isManager && (
            <button
              className="primary-button"
              disabled={busy || tasks.length < 2}
              onClick={() => openModal("dependency")}
            >
              + Add dependency
            </button>
          )}
        </div>

        {dependencies.length === 0 ? (
          <p className="muted">
            All tasks in this workspace are independent.
          </p>
        ) : (
          <div className="dependency-list">
            {dependencies.map((edge) => (
              <div
                className="dependency-item"
                key={`${edge.predecessor}-${edge.successor}`}
              >
                <span>{taskName(edge.predecessor)}</span>

                <span className="dependency-arrow">
                  &rarr;
                </span>

                <span>{taskName(edge.successor)}</span>
              </div>
            ))}
          </div>
        )}
      </section>
    );
  }

  function renderTaskCatalog() {
    return (
      <section className="dashboard-panel">
        <div className="task-section-heading">
          <div>
            <h2>All tasks</h2>

            <p className="muted">
              {tasks.length}{" "}
              {tasks.length === 1 ? "task" : "tasks"} in
              this workspace
            </p>
          </div>

          <div className="task-actions">
            <input
              className="workspace-search"
              placeholder="Search tasks..."
              aria-label="Search tasks"
              value={search}
              onChange={(event) =>
                setSearch(event.target.value)
              }
            />

            {isManager && (
              <button
                className="primary-button"
                disabled={!budget || busy}
                onClick={() => openModal("create")}
              >
                + Create task
              </button>
            )}
          </div>
        </div>

        {visibleTasks.length === 0 ? (
          <div className="empty-state">
            {tasks.length
              ? "No matching tasks."
              : "No tasks have been created yet."}
          </div>
        ) : (
          <div className="workspace-task-list">
            {visibleTasks.map((task) => (
              <button
                type="button"
                className="workspace-task-row"
                key={task.task_id}
                disabled={busy}
                onClick={() => openTask(task.task_id)}
              >
                <span className="workspace-task-icon">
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
                    <path d="M6 3h9l4 4v14H6z" />
                    <path d="M14 3v5h5M9 12h7M9 16h7" />
                  </svg>
                </span>

                <span className="workspace-row-text">
                  <strong>{task.title}</strong>

                  <small>
                    {task.description ||
                      "No description provided."}
                  </small>
                </span>

                <span className="workspace-row-meta">
                  <span className="task-reward">
                    {task.reward_points == null
                      ? "Unpriced"
                      : `${formatPoints(task.reward_points)} pts`}
                  </span>

                  <small>{taskStatus(task)}</small>
                </span>

                <span className="workspace-chevron">
                  &rsaquo;
                </span>
              </button>
            ))}
          </div>
        )}
      </section>
    );
  }

  function renderWorkspace() {
    return (
      <>
        <header className="task-hero">
          <div>
            <p className="eyebrow">
              WORKSPACE / {workspace.role}
            </p>

            <h1>{workspace.name}</h1>
          </div>

          {isManager && (
            <Link
              className="secondary-button"
              to={`/workspaces/${workspaceId}/ledger`}
            >
              Workspace ledger
            </Link>
          )}
        </header>

        {isManager && budget && (
          <div className="task-budget-grid">
            {[
              ["Initial budget", budget.initial_budget],
              ["Available", budget.available_points],
              ["Reserved", budget.reserved_points],
              ["Awarded", budget.awarded_points],
            ].map(([label, value]) => (
              <div className="stat-card" key={label}>
                <span>{label}</span>
                <strong>{formatPoints(value)}</strong>
                <small>POINTS</small>
              </div>
            ))}
          </div>
        )}

        {isManager && budgetError && (
          <p className="error-message">{budgetError}</p>
        )}

        <nav
          className="workspace-tabs"
          aria-label="Workspace sections"
        >
          <button
            type="button"
            className={`workspace-tab ${
              activeTab === "tasks" ? "active" : ""
            }`}
            aria-pressed={activeTab === "tasks"}
            disabled={busy}
            onClick={() => changeTab("tasks")}
          >
            Tasks

            <span className="workspace-tab-count">
              {tasks.length}
            </span>
          </button>

          <button
            type="button"
            className={`workspace-tab ${
              activeTab === "dependencies" ? "active" : ""
            }`}
            aria-pressed={activeTab === "dependencies"}
            disabled={busy}
            onClick={() => changeTab("dependencies")}
          >
            Dependencies

            <span className="workspace-tab-count">
              {dependencies.length}
            </span>
          </button>
        </nav>

        {activeTab === "tasks"
          ? renderTaskCatalog()
          : renderDependencies()}
      </>
    );
  }

  function renderTaskDetails() {
    if (!activeTask) {
      return (
        <section className="dashboard-panel">
          <h2>Task not found</h2>

          <p className="muted">
            This task is unavailable in this workspace.
          </p>
        </section>
      );
    }

    return (
      <>
        <header className="task-hero">
          <div>
            <p className="eyebrow">
              {workspace.name} / TASK DETAILS
            </p>

            <h1>{activeTask.title}</h1>

            <p className="muted">
              {taskStatus(activeTask)}
            </p>
          </div>

          {isDeveloper && activeTask.can_submit && (
            <button
              className="primary-button"
              disabled={busy}
              onClick={() => openModal("submit")}
            >
              Submit your work
            </button>
          )}
        </header>

        <section className="dashboard-panel">
          <div className="task-section-heading">
            <h2>Task overview</h2>

            <span className="task-reward">
              {activeTask.reward_points == null
                ? "No advertised reward"
                : `${formatPoints(activeTask.reward_points)} pts`}
            </span>
          </div>

          <p className="workspace-description">
            {activeTask.description ||
              "No description provided."}
          </p>

          {isDeveloper &&
            activeTask.personal_status === "LOCKED" &&
            activeTask.missing_prerequisites?.length > 0 && (
              <div className="prerequisite-notice">
                <strong>Task locked</strong>

                <p>
                  Complete these prerequisites and receive
                  approval before submitting.
                </p>

                {activeTask.missing_prerequisites.map(
                  (item) => (
                    <button
                      type="button"
                      className="secondary-button"
                      key={item.task_id}
                      onClick={() => openTask(item.task_id)}
                    >
                      {item.title} &rarr;
                    </button>
                  )
                )}
              </div>
            )}
        </section>

        {(isManager || isDeveloper) && (
          <section className="dashboard-panel">
            <div className="task-section-heading">
              <div>
                <h2>
                  {isManager
                    ? "Developer submissions"
                    : "Your submission history"}
                </h2>

                <p className="muted">
                  {taskSubmissions.length}{" "}
                  {taskSubmissions.length === 1
                    ? "submission"
                    : "submissions"}
                </p>
              </div>
            </div>

            {submissionsLoading ? (
              <p className="muted">
                Loading submissions...
              </p>
            ) : taskSubmissions.length === 0 ? (
              <p className="muted">
                No submissions yet.
              </p>
            ) : (
              <div className="workspace-task-list">
                {taskSubmissions.map((submission) => (
                  <button
                    type="button"
                    className="workspace-task-row"
                    key={submission.submission_id}
                    disabled={busy}
                    onClick={() =>
                      openSubmission(submission.submission_id)
                    }
                  >
                    <span className="workspace-task-icon">
                      {submission.attempt_number}
                    </span>

                    <span className="workspace-row-text">
                      <strong>
                        {isManager
                          ? submission.developer_name ||
                            submission.developer_email
                          : `Attempt #${submission.attempt_number}`}
                      </strong>

                      <small>
                        {isManager &&
                          `Attempt #${submission.attempt_number} · `}

                        {formatDate(submission.submitted_at)}
                      </small>
                    </span>

                    <span
                      className={`submission-status status-${submission.status.toLowerCase()}`}
                    >
                      {submission.status}
                    </span>

                    <span className="workspace-chevron">
                      &rsaquo;
                    </span>
                  </button>
                ))}
              </div>
            )}
          </section>
        )}
      </>
    );
  }

  function renderSubmissionDetails() {
    if (
      submissionsLoading ||
      (isManager &&
        submissionTaskId !== selectedTask &&
        !error)
    ) {
      return (
        <div className="dashboard-panel">
          Loading submission...
        </div>
      );
    }

    if (!activeTask || !activeSubmission) {
      return (
        <div className="dashboard-panel">
          <h2>Submission unavailable</h2>

          <p className="muted">
            This submission could not be loaded.
          </p>
        </div>
      );
    }

    const submission = activeSubmission;

    return (
      <>
        <header className="task-hero">
          <div>
            <p className="eyebrow">
              {workspace.name} / SUBMISSION
            </p>

            <h1>
              {isManager
                ? "Review submission"
                : "Your submitted work"}
            </h1>

            <p className="muted">
              {activeTask.title}
            </p>
          </div>

          <span
            className={`submission-status status-${submission.status.toLowerCase()}`}
          >
            {submission.status}
          </span>
        </header>

        <div className="submission-detail-grid">
          <section className="dashboard-panel">
            <h2>Submitted work</h2>

            <div className="submission-field">
              <label>Deliverable URL</label>

              <p className="submission-url">
                {submission.submission_url}
              </p>

              <a
                href={submission.submission_url}
                target="_blank"
                rel="noopener noreferrer"
                className="secondary-button"
              >
                Open external link ↗
              </a>
            </div>

            <div className="submission-field">
              <label>Submission notes</label>

              <p className="workspace-description">
                {submission.notes ||
                  "No notes provided."}
              </p>
            </div>

            {submission.review_feedback && (
              <div className="review-feedback">
                <strong>Manager feedback</strong>

                <p>{submission.review_feedback}</p>
              </div>
            )}
          </section>

          <section className="dashboard-panel">
            <h2>Submission information</h2>

            {isManager && (
              <div className="submission-field">
                <label>Developer</label>

                <strong>
                  {submission.developer_name ||
                    submission.developer_email}
                </strong>

                <small className="muted">
                  {submission.developer_email}
                </small>
              </div>
            )}

            <div className="submission-field">
              <label>Attempt</label>

              <strong>
                #{submission.attempt_number}
              </strong>
            </div>

            <div className="submission-field">
              <label>Submitted</label>

              <p>{formatDate(submission.submitted_at)}</p>
            </div>

            <div className="submission-field">
              <label>Reviewed</label>

              <p>{formatDate(submission.reviewed_at)}</p>
            </div>

            <div className="submission-field">
              <label>Task reward</label>

              <strong className="task-reward">
                {activeTask.reward_points == null
                  ? "Unpriced"
                  : `${formatPoints(activeTask.reward_points)} pts`}
              </strong>
            </div>
          </section>
        </div>

        {isManager && submission.status === "PENDING" && (
          <section className="dashboard-panel">
            <h2>Review decision</h2>

            <div className="task-editor">
              <label>
                Review feedback

                <textarea
                  rows={4}
                  placeholder="Explain your review decision..."
                  value={feedback}
                  onChange={(event) =>
                    setFeedback(event.target.value)
                  }
                />
              </label>

              <div className="task-actions">
                <button
                  className="primary-button"
                  disabled={busy}
                  onClick={() => reviewSubmission(true)}
                >
                  Approve work
                </button>

                <button
                  className="danger-button"
                  disabled={busy}
                  onClick={() => reviewSubmission(false)}
                >
                  Reject work
                </button>
              </div>
            </div>
          </section>
        )}

        {isManager &&
          submission.status === "APPROVED" &&
          !activeTask.reward_awarded &&
          activeTask.reward_points != null && (
            <section className="dashboard-panel">
              <h2>Award task reward</h2>

              <p className="muted">
                Only one submission can receive the
                fixed task reward.
              </p>

              <button
                className="primary-button"
                disabled={busy}
                onClick={() => openModal("award")}
              >
                Select winner · Award{" "}
                {formatPoints(activeTask.reward_points)} pts
              </button>
            </section>
          )}

        {activeTask.reward_awarded && (
          <p className="success-message">
            This task's reward has already been awarded.
          </p>
        )}
      </>
    );
  }

  function renderModal() {
    if (!modal) return null;

    const modalTitles = {
      create: "Create a task",
      dependency: "Add task dependency",
      submit: "Submit your work",
      award: "Confirm task reward",
    };

    return (
      <Modal
        title={modalTitles[modal]}
        onClose={closeModal}
        busy={busy}
      >
        {error && (
          <p className="error-message" role="alert">
            {error}
          </p>
        )}

        {modal === "create" && isManager && budget && (
          <form
            className="task-editor"
            onSubmit={createTask}
          >
            <p className="muted">
              The reward is fixed at creation and reserved
              from the available budget.
            </p>

            <label>
              Task title

              <input
                value={title}
                onChange={(event) =>
                  setTitle(event.target.value)
                }
                placeholder="Implement authentication"
                required
                autoFocus
              />
            </label>

            <label>
              Task description

              <textarea
                value={description}
                onChange={(event) =>
                  setDescription(event.target.value)
                }
                placeholder="Requirements and deliverables"
                rows={4}
              />
            </label>

            <label>
              Fixed reward (points)

              <input
                type="number"
                min="0.01"
                step="0.01"
                max={budget.available_points}
                value={rewardPoints}
                onChange={(event) =>
                  setRewardPoints(event.target.value)
                }
                required
              />

              <small className="muted">
                Available:{" "}
                {formatPoints(budget.available_points)} pts
              </small>
            </label>

            <div className="workspace-modal-actions">
              <button
                type="button"
                className="secondary-button"
                disabled={busy}
                onClick={closeModal}
              >
                Cancel
              </button>

              <button
                type="submit"
                className="primary-button"
                disabled={busy}
              >
                {busy ? "Creating..." : "Create task"}
              </button>
            </div>
          </form>
        )}

        {modal === "dependency" && isManager && (
          <form
            className="task-editor"
            onSubmit={addDependency}
          >
            <p className="muted">
              Developers must receive approval for the
              prerequisite before submitting the dependent task.
            </p>

            <label>
              Prerequisite task

              <select
                value={predecessor}
                onChange={(event) => {
                  setPredecessor(event.target.value);

                  if (event.target.value === successor) {
                    setSuccessor("");
                  }
                }}
                required
              >
                <option value="">Select task</option>

                {tasks.map((task) => (
                  <option
                    key={task.task_id}
                    value={task.task_id}
                  >
                    {task.title}
                  </option>
                ))}
              </select>
            </label>

            <label>
              Dependent task

              <select
                value={successor}
                onChange={(event) =>
                  setSuccessor(event.target.value)
                }
                required
              >
                <option value="">Select task</option>

                {tasks
                  .filter(
                    (task) => task.task_id !== predecessor
                  )
                  .map((task) => (
                    <option
                      key={task.task_id}
                      value={task.task_id}
                    >
                      {task.title}
                    </option>
                  ))}
              </select>
            </label>

            <div className="workspace-modal-actions">
              <button
                type="button"
                className="secondary-button"
                disabled={busy}
                onClick={closeModal}
              >
                Cancel
              </button>

              <button
                type="submit"
                className="primary-button"
                disabled={busy || tasks.length < 2}
              >
                {busy ? "Adding..." : "Add dependency"}
              </button>
            </div>
          </form>
        )}

        {modal === "submit" &&
          isDeveloper &&
          activeTask?.can_submit && (
            <form
              className="task-editor"
              onSubmit={submitWork}
            >
              <p className="muted">
                {activeTask.title}
              </p>

              <label>
                Deliverable URL

                <input
                  type="url"
                  value={submissionUrl}
                  onChange={(event) =>
                    setSubmissionUrl(event.target.value)
                  }
                  placeholder="https://github.com/..."
                  required
                  autoFocus
                />
              </label>

              <label>
                Submission notes

                <textarea
                  rows={4}
                  value={notes}
                  onChange={(event) =>
                    setNotes(event.target.value)
                  }
                  placeholder="Describe what you implemented"
                />
              </label>

              <div className="workspace-modal-actions">
                <button
                  type="button"
                  className="secondary-button"
                  disabled={busy}
                  onClick={closeModal}
                >
                  Cancel
                </button>

                <button
                  type="submit"
                  className="primary-button"
                  disabled={busy}
                >
                  {busy
                    ? "Submitting..."
                    : "Submit for review"}
                </button>
              </div>
            </form>
          )}

        {modal === "award" &&
          isManager &&
          activeSubmission && (
            <div className="task-editor">
              <div className="reward-confirmation">
                <span className="muted">
                  Fixed task reward
                </span>

                <strong>
                  {formatPoints(activeTask.reward_points)} pts
                </strong>
              </div>

              <p>
                Award these points to{" "}
                <strong>
                  {activeSubmission.developer_name ||
                    activeSubmission.developer_email}
                </strong>
                ?
              </p>

              <p className="muted">
                Only one winner can receive this task reward.
                Confirm your selection carefully.
              </p>

              <div className="workspace-modal-actions">
                <button
                  type="button"
                  className="secondary-button"
                  disabled={busy}
                  onClick={closeModal}
                >
                  Cancel
                </button>

                <button
                  type="button"
                  className="primary-button"
                  disabled={busy}
                  onClick={awardReward}
                >
                  {busy ? "Awarding..." : "Confirm reward"}
                </button>
              </div>
            </div>
          )}
      </Modal>
    );
  }

  return (
    <div className="dashboard-layout">
      <Sidebar />

      <main
        ref={mainRef}
        className="dashboard-main task-page focused-workspace"
      >
        <nav
          className="workspace-breadcrumb"
          aria-label="Workspace navigation"
        >
          {selectedSubmission ? (
            <button
              className="workspace-back"
              disabled={busy}
              onClick={backToTask}
            >
              &larr; Back to task
            </button>
          ) : selectedTask ? (
            <button
              className="workspace-back"
              disabled={busy}
              onClick={backToWorkspace}
            >
              &larr; Back to workspace
            </button>
          ) : (
            <Link
              className="workspace-back"
              to={
                workspace && !isManager
                  ? "/joined-workspaces"
                  : "/my-workspaces"
              }
            >
              &larr;{" "}
              {workspace && !isManager
                ? "Joined workspaces"
                : "My workspaces"}
            </Link>
          )}
        </nav>

        {error && !modal && (
          <p className="error-message" role="alert">
            {error}
          </p>
        )}

        {success && (
          <p className="success-message" role="status">
            {success}
          </p>
        )}

        {loading ? (
          <div className="dashboard-panel">
            Loading workspace...
          </div>
        ) : workspace ? (
          selectedSubmission
            ? renderSubmissionDetails()
            : selectedTask
              ? renderTaskDetails()
              : renderWorkspace()
        ) : null}

        {renderModal()}
      </main>
    </div>
  );
}
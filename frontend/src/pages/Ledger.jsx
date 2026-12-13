import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { apiRequest } from "../api";
import Sidebar from "../components/Sidebar";
import "./Ledger.css";

const formatPoints = (value) =>
  Number(value ?? 0).toLocaleString("en-IN", {
    maximumFractionDigits: 2,
  });

function formatDate(value) {
  if (!value) return "-";

  const normalized = /Z$|[+-]\d{2}:\d{2}$/.test(value)
    ? value
    : `${value}Z`;

  return new Date(normalized).toLocaleString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function Ledger() {
  const { workspaceId } = useParams();

  return (
    <LedgerWorkspace
      key={workspaceId}
      workspaceId={workspaceId}
    />
  );
}

function LedgerWorkspace({ workspaceId }) {
  const [workspace, setWorkspace] = useState(null);
  const [transactions, setTransactions] = useState([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    setTransactions([]);

    try {
      const response = await apiRequest("/workspaces/");

      const currentWorkspace = response.data.find(
        (item) => item.workspace_id === workspaceId
      );

      if (!currentWorkspace) {
        throw new Error("Workspace not found.");
      }

      setWorkspace(currentWorkspace);

      if (
        !["ADMIN", "MANAGER"].includes(currentWorkspace.role)
      ) {
        throw new Error(
          "You do not have access to workspace transactions."
        );
      }

      const result = await apiRequest(
        `/ledger/workspaces/${workspaceId}/rewards`
      );

      setTransactions(result.data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const totalIssued = transactions.reduce(
    (total, item) => total + Number(item.points),
    0
  );

  const visibleTransactions = transactions.filter((item) =>
    [
      item.developer_name,
      item.developer_email,
      item.task_title,
      item.transaction_id,
    ]
      .filter(Boolean)
      .join(" ")
      .toLowerCase()
      .includes(search.trim().toLowerCase())
  );

  return (
    <div className="dashboard-layout">
      <Sidebar />

      <main className="dashboard-main transaction-page">
        <Link
          className="transaction-back"
          to={`/workspaces/${workspaceId}/tasks`}
        >
          &larr; Back to workspace
        </Link>

        <header className="transaction-header">
          <div>
            <p className="transaction-eyebrow">
              {workspace?.name || "Workspace"}
            </p>

            <h1>Workspace transactions</h1>

            <p className="transaction-muted">
              A record of rewards issued by you.
            </p>
          </div>

          <button
            className="transaction-refresh"
            onClick={refresh}
            disabled={loading}
            aria-label="Refresh transactions"
            title="Refresh transactions"
          >
            <svg
              width="18"
              height="18"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.6"
            >
              <path d="M20 7v5h-5M4 17v-5h5" />
              <path d="M6 8a7 7 0 0 1 12-2l2 6M4 12l2 6a7 7 0 0 0 12-2" />
            </svg>
          </button>
        </header>

        {error ? (
          <p className="error-message" role="alert">
            {error}
          </p>
        ) : loading ? (
          <p className="transaction-muted">
            Loading transactions...
          </p>
        ) : (
          <>
            <section className="transaction-summary">
              <div>
                <span>Total points issued by you</span>

                <strong className="transaction-total">
                  {formatPoints(totalIssued)}
                  <small> pts</small>
                </strong>
              </div>

              <div>
                <span>Transactions</span>
                <strong>{transactions.length}</strong>
              </div>
            </section>

            <section className="transaction-history">
              <div className="transaction-toolbar">
                <h2>Transaction history</h2>

                <input
                  type="search"
                  placeholder="Search transactions..."
                  aria-label="Search transactions"
                  value={search}
                  onChange={(event) =>
                    setSearch(event.target.value)
                  }
                />
              </div>

              {visibleTransactions.length === 0 ? (
                <div className="transaction-empty">
                  <span className="transaction-empty-icon">
                    &#9671;
                  </span>

                  <h3>
                    {search
                      ? "No matching transactions"
                      : "No transactions yet"}
                  </h3>

                  <p>
                    {search
                      ? "Try another developer or task name."
                      : "Rewards you issue will appear here."}
                  </p>
                </div>
              ) : (
                <div className="transaction-table-wrap">
                  <table className="transaction-table">
                    <thead>
                      <tr>
                        <th>Recipient</th>
                        <th>Task</th>
                        <th>Date</th>
                        <th>Reference</th>
                        <th>Points issued</th>
                      </tr>
                    </thead>

                    <tbody>
                      {visibleTransactions.map((item) => (
                        <tr key={item.reward_id}>
                          <td>
                            <div className="transaction-recipient">
                              <span className="transaction-avatar">
                                {(
                                  item.developer_name ||
                                  item.developer_email ||
                                  "D"
                                )
                                  .slice(0, 1)
                                  .toUpperCase()}
                              </span>

                              <div>
                                <strong>
                                  {item.developer_name ||
                                    item.developer_email ||
                                    "Developer"}
                                </strong>

                                {item.developer_name && (
                                  <small>
                                    {item.developer_email}
                                  </small>
                                )}
                              </div>
                            </div>
                          </td>

                          <td>{item.task_title}</td>

                          <td className="transaction-muted">
                            {formatDate(item.created_at)}
                          </td>

                          <td>
                            <span
                              className="transaction-reference"
                              title={item.transaction_id}
                            >
                              {item.transaction_id.slice(0, 8)}
                            </span>
                          </td>

                          <td className="transaction-amount">
                            {formatPoints(item.points)} pts
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </>
        )}
      </main>
    </div>
  );
}
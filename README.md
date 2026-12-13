
# Task Ledger

**Work. Value. Recognition.**

A full-stack collaborative workspace platform that connects task management, developer contributions, and transactional reward accounting.

[Live Application](https://task-ledger-frontend.onrender.com) | [API Documentation](https://task-ledger-twnl.onrender.com/docs)

![React](https://img.shields.io/badge/React-Frontend-61DAFB)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Database-4169E1)
![Tests](https://img.shields.io/badge/Tests-67%20Passed-success)
![Deployment](https://img.shields.io/badge/Deployment-Live-success)

## Overview

Task Ledger brings collaborative project management and contribution-based rewards into a single platform.

Managers create workspaces with fixed point budgets, publish tasks, define dependencies, review developer submissions, and reward approved contributions.

Developers discover workspaces, request membership, complete tasks, submit their work, and earn points for their contributions.

Unlike a conventional task management application, Task Ledger integrates workflow management with a transactional ledger that enforces budget constraints and prevents duplicate rewards.

## Key Features

### Workspace Management

- Create workspaces with fixed initial budgets.
- Discover and join collaborative projects.
- Approve or reject membership requests.
- Role-based access control.
- Separate managed and joined workspaces.

### Task Management

- Create tasks with predefined reward points.
- Define task dependencies using directed acyclic graphs (DAGs).
- Prevent circular dependencies.
- Track individual developer progress.
- Enforce prerequisite completion before submissions.

### Submission and Review Workflow

- Submit work through URLs and supporting notes.
- Maintain individual submission attempt history.
- Approve or reject submissions with feedback.
- Allow resubmission after rejection.
- Award the predefined task reward to an approved developer.

### Transactional Reward System

- Fixed workspace budgets.
- Automatic reservation of task reward points.
- Double-entry ledger accounting.
- Atomic reward transactions.
- Idempotent reward issuance.
- Concurrent budget allocation protection.
- Private developer balances and reward history.
- Manager-specific reward transaction history.

### Dashboard and Activity

- Personalized workspace overview.
- Pending reviews and membership requests.
- New task activity.
- Submission approval and rejection updates.
- Reward notifications.
- Direct navigation to relevant tasks and pending actions.

### Authentication and Security

- JWT-based authentication.
- Bcrypt password hashing.
- Role-based authorization.
- Workspace-level data isolation.
- 24-hour authentication sessions.
- Session expiration handling.
- Environment-based configuration.

## Technology Stack

| Layer | Technologies |
|---|---|
| Frontend | React, Vite, React Router, CSS |
| Backend | Python, FastAPI, Pydantic |
| Database | PostgreSQL, Neon |
| ORM | SQLAlchemy |
| Migrations | Alembic |
| Authentication | JWT, bcrypt |
| Testing | pytest, FastAPI TestClient |
| Local Infrastructure | Docker Compose |
| Deployment | Render |

## System Architecture

```mermaid
flowchart TD
    A[React Frontend] -->|REST API / JWT| B[FastAPI]
    B --> C[Authentication and Authorization]
    C --> D[Commands and Queries]
    D --> E[Domain and Business Logic]
    E --> F[Unit of Work / Persistence]
    F --> G[(PostgreSQL)]
    H[Alembic] --> G
```

The backend separates HTTP handling, business operations, and persistence responsibilities, with transaction boundaries protecting critical reward operations.

## Application Workflow

```mermaid
flowchart TD
    A[Manager Creates Workspace] --> B[Defines Fixed Budget]
    B --> C[Creates Tasks with Rewards]
    D[Developer Discovers Workspace] --> E[Requests Membership]
    E --> F[Manager Approves Membership]
    F --> G[Developer Completes Prerequisites]
    C --> G
    G --> H[Submits Work]
    H --> I{Manager Review}
    I -->|Rejected| J[Feedback and Resubmission]
    J --> H
    I -->|Approved| K[Eligible for Reward]
    K --> L[Atomic Reward Transaction]
    L --> M[Developer Earns Points]
```

## Engineering Highlights

### 1. Budget Conservation

Every workspace starts with a fixed point budget.

The system maintains the following invariant:

```text
Initial Budget = Available Points
               + Reserved Points
               + Awarded Points
```

Creating a task reserves its advertised reward. Issuing a reward converts reserved points into awarded points.

Managers cannot arbitrarily increase the budget or override a task's predefined reward during issuance.

### 2. Concurrency Control

Concurrent task creation requests can otherwise reserve more points than a workspace has available.

Task Ledger uses PostgreSQL row-level locking and transactional validation to serialize competing budget operations and prevent overspending.

### 3. Idempotency

Repeated reward requests must not credit a developer multiple times.

Reward issuance uses an idempotency key backed by durable database records. Repeated requests with matching keys and payloads return the existing result, while conflicting requests are rejected.

### 4. Atomic Transactions

Reward issuance involves multiple related database changes:

- Recording the reward.
- Creating the ledger transaction.
- Recording corresponding ledger entries.
- Updating treasury and developer balances.

These operations are performed within a transaction so that partial reward updates do not persist.

### 5. Dependency Validation

Task dependencies are represented as a directed acyclic graph.

The system prevents circular dependencies and evaluates prerequisite completion independently for each developer.

### 6. Data Privacy

Authorization is enforced by the backend rather than relying solely on frontend visibility.

Developers can access their own balances and reward history. Managers can access workspace treasury information and rewards they personally issued, without accessing another developer's private balance.

## Testing

The backend has **67 passing automated tests** covering areas including:

- Authentication and authorization.
- Workspace membership.
- Task dependency validation.
- Submission and resubmission workflows.
- Reward issuance.
- Idempotency.
- Budget conservation.
- Concurrent budget allocation.
- Developer balance privacy.
- Transactional consistency.

Latest verified test result:

```text
................................................................... [100%]
67 passed in 16.53s
```

Run the tests from the project root after configuring the test database and applying its migrations:

```powershell
$env:PYTHONPATH = "src"
py -3.10 -m pytest -q --tb=short
```

## Project Structure

```text
task-ledger/
├── src/
│   └── app/
│       ├── core/
│       │   ├── commands/
│       │   └── queries/
│       ├── inbound/
│       │   └── http/
│       │       └── v1/
│       ├── outbound/
│       │   └── persistence_sqla/
│       └── main/
├── frontend/
│   ├── public/
│   └── src/
│       ├── components/
│       ├── pages/
│       ├── api.js
│       └── App.jsx
├── alembic/
├── tests/
├── requirements.txt
├── docker-compose.yml
└── README.md
```

## Deployment

| Service | Platform |
|---|---|
| Frontend | Render Static Site |
| Backend | Render Web Service |
| Database | Neon PostgreSQL |

The frontend and backend are deployed independently and communicate through authenticated REST APIs.

Production configuration includes environment variables, CORS configuration, database migrations, and client-side routing rewrite rules.

## Future Improvements

- Real-time notifications and unread activity tracking.
- Continuous integration and automated deployment checks.
- Enhanced monitoring and observability.
- Pagination and query optimization for larger workspaces.
- Additional accessibility and responsive design improvements.

## Project Status

**Version 1.0 — Deployed**

Task Ledger is a functional full-stack portfolio project demonstrating collaborative workflows, database transactions, concurrency control, authorization, and production deployment.

The reward system uses virtual points, not real monetary payments.

## Author

**Mansi Sangwan**

[GitHub](https://github.com/Mansi249)

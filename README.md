# Task Ledger

A backend API for workspace-based task management and transactional ledger operations, built with FastAPI and PostgreSQL.

## Features

### Authentication and Workspaces
- JWT-based authentication.
- Workspace membership with role-based access control: `ADMIN`, `MANAGER`, and `MEMBER`.
- Workspace-level authorization and data isolation.

### Task Management
- Create and manage tasks within workspaces.
- Define task dependencies.
- Detect dependency cycles to prevent invalid task graphs.

### Transactional Ledger
- Manage ledger accounts and payouts.
- Maintain transactional consistency for ledger operations.
- Use database-level idempotency to prevent duplicate operations.
- Support ledger reversals and reversal tracking.
- Protect against overspending through database locking and transaction controls.

### Reliability and Health Checks
- Database migrations managed with Alembic.
- Automated tests for authentication, authorization, workspace isolation, ledger operations, rollback behavior, idempotency, reversals, and concurrency.
- GitHub Actions workflow for automated migrations and tests.
- Liveness and readiness endpoints for application and database health checks.
- Generic service-unavailable responses for database operational errors.

## Tech Stack

- **Language:** Python 3.10
- **API:** FastAPI
- **Database:** PostgreSQL
- **ORM:** SQLAlchemy
- **Migrations:** Alembic
- **Authentication:** JWT, bcrypt
- **Validation and configuration:** Pydantic, pydantic-settings
- **Testing:** pytest, HTTPX
- **Infrastructure:** Docker Compose, GitHub Actions

## Architecture

The application follows a layered structure inspired by Clean Architecture:

- **HTTP/API layer:** Routes and request handling.
- **Application and business logic:** Task, workspace, authorization, and ledger operations.
- **Persistence layer:** SQLAlchemy and PostgreSQL.
- **Migration layer:** Version-controlled schema changes managed by Alembic.
- **Test layer:** Automated tests for business rules, isolation, transactional behavior, and failure scenarios.

## Getting Started

### Prerequisites

Install the following:

- Python 3.10
- Docker Desktop with Docker Compose
- Git

### 1. Clone the repository

```bash
git clone https://github.com/Mansi249/task-ledger.git
cd task-ledger
```

### 2. Create and activate a virtual environment

For Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```powershell
python -m pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file in the project root. Configure the variables used by the application and Docker Compose:

- `DATABASE_URL` — PostgreSQL connection string for the application.
- `JWT_SECRET_KEY` — secret used for JWT signing.
- `CORS_ALLOWED_ORIGINS` — comma-separated list of permitted frontend origins.
- `POSTGRES_PASSWORD` — password used by the local PostgreSQL service, if configured through Docker Compose.
- `TEST_DATABASE_URL` — test database connection string, when required by the test configuration.

For local development, ensure the database URL matches the PostgreSQL port and credentials configured in `docker-compose.yml`. In this project, the application database is configured on host port `5433`.

Use a strong, locally generated JWT secret. Do not commit `.env`, database credentials, or production secrets to version control.

### 5. Start PostgreSQL

```powershell
docker compose up -d
```

Confirm the database container is running before applying migrations.

### 6. Configure Python imports and apply migrations

From the project root, in the same PowerShell terminal:

```powershell
$env:PYTHONPATH = "src"
alembic upgrade head
```

This adds the `src` directory to Python's import path and applies the database migrations.

### 7. Start the API

From the project root, open a PowerShell terminal and run:

```powershell
$env:PYTHONPATH = "src"
python -m uvicorn app.main.run:app --reload
```

The development server is available at `http://127.0.0.1:8000` by default.

Interactive API documentation:

- Swagger UI: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- ReDoc: [http://127.0.0.1:8000/redoc](http://127.0.0.1:8000/redoc)

## Health Checks

The API exposes the following health endpoints:

- `GET /health/live` — checks whether the application process is responding. It does not query PostgreSQL.
- `GET /health/ready` — executes a database query to check whether the application can access PostgreSQL.

The readiness endpoint returns a service-unavailable response when the database check fails.

## Running Tests

Configure the test database according to the project's test configuration. From the project root, run:

```powershell
$env:PYTHONPATH = "src"
pytest -q
```

The verified test suite passed **42 tests** in the local development and GitHub Actions environments.

Coverage includes authentication, workspace permissions and isolation, task dependencies, ledger authorization, idempotency, reversals, concurrency, rollback behavior, and database failure handling.

## Continuous Integration

GitHub Actions automates the backend validation workflow. The workflow:

1. Sets up Python and installs project dependencies.
2. Starts PostgreSQL as a service.
3. Applies Alembic database migrations.
4. Runs the automated test suite.

The latest verified workflow completed with all 42 tests passing.

## Engineering Focus

This project explores backend engineering concerns beyond basic CRUD operations:

- Enforcing authorization and workspace boundaries.
- Detecting cycles in task dependency graphs.
- Maintaining consistency across ledger operations.
- Handling duplicate requests through idempotency.
- Protecting concurrent balance-changing operations.
- Testing rollback and database failure scenarios.
- Managing schema evolution with version-controlled migrations.
- Separating application liveness from database readiness.

## Project Status

Task Ledger is a backend engineering project with automated tests for its core functionality. Production deployment, monitoring, secret management, database operations, and additional security hardening require separate evaluation.

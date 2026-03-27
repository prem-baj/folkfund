# Folkfund API

Backend REST API for **Folkfund** — a platform for managing private loans between family members and friends. Built with FastAPI, PostgreSQL, Redis, and Celery.

## Features

- **Authentication** — email + password login, JWT (access + refresh tokens), phone verification via SMS OTP, social login (Google, Apple)
- **Loan calculator** — annuity schedule, automatic NBP reference rate fetching, PCC-3 tax calculation
- **Loan lifecycle** — create draft, invite counterparty (SMS/link/QR), negotiate terms (up to 3 rounds), accept/decline
- **Digital signing** — SMS-based signing codes, borrower-first flow, automatic loan activation
- **Payment tracking** — generated payment schedule, report-paid / confirm-receipt flow
- **PDF agreements** — Polish-language loan agreement generation (WeasyPrint + Jinja2)
- **Early repayment & overpayments** — partial/full early repayment, overpayment tracking with automatic schedule recalculation
- **Stripe integration** — platform fee checkout sessions, webhook handling
- **Push notifications** — Firebase Cloud Messaging (FCM)
- **Dashboards** — borrower, lender, and combined overview with aggregated stats
- **Admin panel** — SQLAdmin with authentication at `/admin`
- **Security & GDPR** — rate limiting, security headers, audit logging, GDPR data export/deletion

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Framework | FastAPI 0.115 |
| Language | Python 3.12+ |
| Database | PostgreSQL 16 (asyncpg) |
| Cache / Broker | Redis 7 |
| Task Queue | Celery 5.4 (beat scheduler) |
| ORM | SQLAlchemy 2.0 (async) |
| Migrations | Alembic |
| PDF | WeasyPrint + Jinja2 |
| Payments | Stripe |
| Auth | JWT (python-jose), bcrypt, Fernet AES-256 (PESEL encryption) |
| SMS | SMSAPI |
| Email | SendGrid |
| Push | Firebase Cloud Messaging |

## Prerequisites

- Python 3.12+
- [uv](https://docs.astral.sh/uv/) — fast Python package manager
- Docker & Docker Compose
- (Optional) Stripe CLI — for local webhook testing

## Getting Started

### 1. Clone and install dependencies

```bash
git clone <repo-url> folkfund
cd folkfund

uv sync
```

This creates a `.venv` and installs all dependencies (including dev tools) automatically.

### 2. Configure environment variables

```bash
cp .env.example .env
```

Edit `.env` and fill in your values. Key settings:

| Variable | Description |
|----------|-------------|
| `SECRET_KEY` | JWT signing secret (change in production!) |
| `DATABASE_URL` | PostgreSQL connection string (default port: **5433** via Docker) |
| `REDIS_URL` | Redis connection string |
| `STRIPE_SECRET_KEY` | Stripe API secret key (`sk_test_...`) |
| `STRIPE_WEBHOOK_SECRET` | Stripe webhook signing secret (`whsec_...`) |
| `SMSAPI_TOKEN` | SMSAPI.pl API token |
| `SENDGRID_API_KEY` | SendGrid API key |
| `GOOGLE_CLIENT_ID` | Google OAuth client ID (for social login) |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | Admin panel credentials |
| `FIREBASE_SERVICE_ACCOUNT_JSON` | Path to Firebase service account JSON |

> **Dev mode:** When `APP_ENV=development`, SMS codes are printed to console instead of being sent via SMSAPI.

### 3. Start infrastructure services

```bash
make services
```

This starts PostgreSQL (port `5433`) and Redis (port `6379`) in Docker.

### 4. Run database migrations

```bash
make migrate
```

### 5. Start the API server

```bash
make dev
```

The API will be available at `http://localhost:8000` with hot-reload enabled.

### 6. Start Celery workers (optional)

For background tasks (notifications, payment reminders, loan expiry checks):

```bash
# In separate terminals:
make worker   # Celery worker
make beat     # Celery beat scheduler
```

## Project Structure

```
folkfund/
├── app/
│   ├── main.py                 # FastAPI app, middleware, routers
│   ├── admin/                  # SQLAdmin panel (views, auth, templates)
│   ├── api/
│   │   ├── routes/             # Non-versioned routes (invite web redirect)
│   │   └── v1/routes/          # Versioned API endpoints
│   ├── core/                   # Config, database, redis, security, dependencies
│   ├── middleware/              # Security headers, request ID
│   ├── models/                 # SQLAlchemy ORM models
│   ├── schemas/                # Pydantic request/response schemas
│   ├── services/               # Business logic layer
│   ├── tasks/                  # Celery tasks (notifications, payments, loans)
│   ├── templates/              # Jinja2 templates (PDF agreement)
│   └── utils/                  # Utility functions
├── alembic/                    # Database migrations
│   └── versions/               # Migration files
├── tests/                      # Test suite (unit + integration)
├── docker-compose.yml          # PostgreSQL + Redis
├── Makefile                    # Dev commands
├── pyproject.toml              # Dependencies & tool config
├── .env.example                # Environment template
└── API_CONTRACTS.md            # API endpoint contracts
```

## Makefile Commands

| Command | Description |
|---------|-------------|
| `make dev` | Start server with hot-reload |
| `make run` | Start server without hot-reload |
| `make worker` | Start Celery worker |
| `make beat` | Start Celery beat scheduler |
| `make services` | Start Docker services (Postgres + Redis) |
| `make stop` | Stop Docker services |
| `make migrate` | Run database migrations |
| `make revision msg="description"` | Create new migration |
| `make downgrade` | Rollback last migration |
| `make lint` | Run ruff linter |
| `make format` | Auto-format code with ruff |
| `make test` | Run all tests |
| `make test-unit` | Run unit tests only |
| `make test-integration` | Run integration tests only |

> All `make` commands use `uv run` — no need to activate the virtualenv manually.

## Conventions

- **Amounts** are stored in grosze (Polish cents) as integers. `500000` = 5 000,00 PLN
- **Interest rates** are stored in basis points as integers. `600` = 6,00%
- **NBP reference rate** is fetched from the NBP API and cached in Redis for 24h (fallback: 5,75%)
- **Maximum interest rate** = 2x NBP reference rate (art. 359 Kodeks Cywilny)
- **PCC-3 tax** threshold: 9 637,00 PLN; exempt for: parent-child, sibling relationships
- **JWT tokens**: access token = 15 min, refresh token = 30 days (blacklist in Redis)
- **PESEL** numbers are encrypted at rest with Fernet (AES-256)

## API Documentation

Full API contracts are documented in [API_CONTRACTS.md](API_CONTRACTS.md).

Interactive documentation is available at `/docs` (Swagger) and `/redoc` when running in development mode.

## Stripe Webhook (Local Testing)

To test Stripe webhooks locally, install [Stripe CLI](https://stripe.com/docs/stripe-cli) and run:

```bash
stripe listen --forward-to localhost:8000/v1/stripe/webhook
```

Copy the `whsec_...` secret from the CLI output into your `.env` as `STRIPE_WEBHOOK_SECRET`.

## License

Private / proprietary.

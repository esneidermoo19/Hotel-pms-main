<p align="center">
  <img src="app/static/img/logo_gold.png" width="110" alt="La Orquídea logo">
</p>

<h1 align="center">Hotel PMS · La Orquídea</h1>

<p align="center">
  Hotel management system built with Flask: online booking for guests<br>
  and front desk, till, billing and staff tools for the hotel team.
</p>

<p align="center">
  <a href="https://github.com/esneidermoo19/Hotel_pms-main/actions/workflows/pytest.yml"><img src="https://github.com/esneidermoo19/Hotel_pms-main/actions/workflows/pytest.yml/badge.svg?branch=main" alt="Test status"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-7A6755" alt="Python 3.10 or later">
  <img src="https://img.shields.io/badge/Flask-3.1-7A6755" alt="Flask 3.1">
  <img src="https://img.shields.io/badge/PostgreSQL-17-7A6755" alt="PostgreSQL 17">
</p>

<p align="center">
  <b>English</b> · <a href="README.es.md">Español</a>
</p>

> **Status:** in development, not in production yet. The Nequi QR code and number are placeholders. Before publishing the app, go through [the production checklist](#-before-going-to-production).

## Contents

- [What it does](#-what-it-does)
- [Roles and access](#-roles-and-access)
- [Tech stack](#-tech-stack)
- [Local setup](#-local-setup)
- [Environment variables](#-environment-variables)
- [Docker](#-docker)
- [Tests](#-tests)
- [Migrations](#-migrations)
- [Project structure](#-project-structure)
- [Before going to production](#-before-going-to-production)

## <img src="docs/iconos/sparkles.svg" width="22" height="22" alt=""> What it does

| Module | Description |
|---|---|
| <img src="docs/iconos/calendar-check.svg" width="20" height="20" alt=""> &nbsp;**Online booking** | Guests choose a room and dates, pay with Nequi (a Colombian mobile wallet) or cash, and get a code. They can book without an account and cancel with that code. |
| <img src="docs/iconos/concierge-bell.svg" width="20" height="20" alt=""> &nbsp;**Front desk** | Check-in, walk-in bookings, Nequi payment verification and the status of each room. |
| <img src="docs/iconos/bed-double.svg" width="20" height="20" alt=""> &nbsp;**Rooms** | Add and edit rooms with photos, price per night, capacity and amenities. |
| <img src="docs/iconos/utensils.svg" width="20" height="20" alt=""> &nbsp;**Till and extras** | Charges extras to the booking and adds them to the total for the stay. |
| <img src="docs/iconos/receipt.svg" width="20" height="20" alt=""> &nbsp;**Billing** | Invoices the outstanding balance on payment or checkout, with a printable version and delivery by email. |
| <img src="docs/iconos/clock.svg" width="20" height="20" alt=""> &nbsp;**Staff and shifts** | Employee records, clock-in and clock-out, and an hours report. |
| <img src="docs/iconos/chart-column.svg" width="20" height="20" alt=""> &nbsp;**Reports** | Daily summary, booking history and customer directory. |
| <img src="docs/iconos/mail.svg" width="20" height="20" alt=""> &nbsp;**Emails** | Booking confirmations and cancellations. If the email fails, the booking is still saved. |
| <img src="docs/iconos/shield-check.svg" width="20" height="20" alt=""> &nbsp;**Security** | Hashed passwords, CSRF protection, a 15-minute lockout after 5 failed login attempts and a log of staff logins. Only staff can open payment receipts. |

## <img src="docs/iconos/users.svg" width="22" height="22" alt=""> Roles and access

| Role | Signs in at | Can use |
|---|---|---|
| **Guest** | `/huespedes/` | Book, pay, view their bookings and cancel them |
| **Staff** (front desk and other positions) | `/staff/login` | Front desk, till, extras, billing, customers, history and their own shift |
| **Administrator** | `/staff/login` | All of the above, plus rooms, users, employees, schedules, daily summary and hotel settings |

## <img src="docs/iconos/layers.svg" width="22" height="22" alt=""> Tech stack

- **Backend:** Python, Flask 3.1, Flask-Login, Flask-WTF, Flask-Mail
- **Data:** SQLAlchemy and Flask-Migrate, with SQLite locally and PostgreSQL on the server
- **Interface:** Jinja2 templates, custom CSS and JavaScript
- **Tests:** Pytest and Playwright, run on GitHub Actions
- **Deployment:** Docker, Gunicorn and Docker Compose, ready for Coolify

## <img src="docs/iconos/rocket.svg" width="22" height="22" alt=""> Local setup

You need **Python 3.10 or later** and **Git**. Local development uses SQLite, so there is no database to install.

**1. Clone the repository**

```bash
git clone https://github.com/esneidermoo19/Hotel_pms-main.git
cd Hotel_pms-main
```

**2. Create and activate the virtual environment**

On Linux or macOS:

```bash
python3 -m venv venv
source venv/bin/activate
```

On Windows (PowerShell):

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

**3. Install the dependencies**

```bash
pip install -r requirements.txt
```

**4. Create a `.env` file** in the project root with this content, choosing your own passwords:

```env
DATABASE_URL=sqlite:///hotel.db
SECRET_KEY=write-a-long-key
FLASK_ENV=development
ADMIN_EDWIN_PASS=choose-a-password
RECEP_ANA_PASS=choose-another-password
```

> Don't copy `.env.example` as is for local work: its `DATABASE_URL` points to the Docker PostgreSQL.

**5. Start the application**

```bash
python run.py
```

The first run creates the database in `instance/hotel.db`, six sample rooms and the users whose passwords you set.

| Page | Address | Initial user |
|---|---|---|
| Guests | <http://localhost:5000> | Not needed |
| Administration | <http://localhost:5000/staff/login> | `edwin` |
| Front desk | <http://localhost:5000/staff/login> | `ana` |

## <img src="docs/iconos/settings.svg" width="22" height="22" alt=""> Environment variables

The full list is in [`.env.example`](.env.example). Never commit your `.env` file.

| Variable | What it does |
|---|---|
| `DATABASE_URL` | Database connection. If it is missing, SQLite is used. |
| `SECRET_KEY` | Signs the sessions. Required with `FLASK_ENV=production`. |
| `ADMIN_JHONNY_PASS`, `ADMIN_EDWIN_PASS`, `RECEP_ANA_PASS` | Passwords for the initial users `jhonny`, `edwin` and `ana`. Without a password, the user is not created. |
| `MAIL_USERNAME`, `MAIL_PASSWORD` | Account that sends the emails. Gmail needs an [app password](https://myaccount.google.com/apppasswords). |
| `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USE_TLS`, `MAIL_USE_SSL`, `MAIL_DEFAULT_SENDER` | Mail server and sender. |
| `TRUST_PROXY` | Set it to `true` only behind a trusted proxy, such as Coolify, Cloudflare or Nginx. |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Docker Compose database. |

To generate a `SECRET_KEY`:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

## <img src="docs/iconos/container.svg" width="22" height="22" alt=""> Docker

`docker-compose.yml` starts the app, PostgreSQL 17 and a daily backup service. It is designed for Coolify, which provides the `coolify` network and the proxy.

```bash
cp .env.example .env              # change every CHANGE_ME value
docker network create coolify     # only if the network does not exist
docker compose up -d --build
```

The file does not publish any ports: the app is reached through the proxy. To open it at `localhost:5000` without a proxy, create a `docker-compose.override.yml`:

```yaml
services:
  app:
    ports:
      - "5000:5000"
```

`/health` returns `{"status": "healthy"}` when the app is running.

## <img src="docs/iconos/flask-conical.svg" width="22" height="22" alt=""> Tests

```bash
pytest --ignore=tests/ui          # unit and end-to-end
```

The UI tests use a real browser and start their own server:

```bash
pip install pytest-playwright
playwright install chromium
pytest tests/ui -m ui --no-cov
```

GitHub Actions runs them all on every pull request to `main` and checks the migrations against PostgreSQL.

## <img src="docs/iconos/database.svg" width="22" height="22" alt=""> Migrations

A new installation does not need them: `run.py` creates the complete tables. The migrations are for a **PostgreSQL** database that already existed with the previous schema. Make a backup before applying them. Each one is described in [`migrations/README.md`](migrations/README.md).

```bash
python scripts/preflight_check.py             # read-only, warns about locks
python -m flask --app app:create_app db upgrade
```

## <img src="docs/iconos/folder-tree.svg" width="22" height="22" alt=""> Project structure

```text
Hotel_pms-main/
├── app/
│   ├── config.py        Settings and environment variables
│   ├── models/          Database tables
│   ├── routes/          Pages and actions of each module
│   ├── services/        Booking, billing, shift and email rules
│   ├── helpers/         Permissions, security and error handling
│   ├── templates/       HTML views (Jinja2)
│   └── static/          CSS, JavaScript and images
├── docs/iconos/         Documentation icons
├── migrations/          Alembic migrations for PostgreSQL
├── scripts/             Maintenance tasks
├── tests/               Unit, e2e and UI tests
├── docker-compose.yml   App, PostgreSQL and backups
├── Dockerfile           App image with Gunicorn
└── run.py               Startup and initial data
```

## <img src="docs/iconos/triangle-alert.svg" width="22" height="22" alt=""> Before going to production

- [ ] Replace the placeholder QR code, `app/static/img/qr_nequi.png`, with the real one.
- [ ] Change the Nequi number and the hotel details in **Configuración** (Settings).
- [ ] Set your own `SECRET_KEY` and new passwords for the initial users.
- [ ] Set up email and make a test booking.
- [ ] Check that the backup is created and can be restored.

---

<sub>Icons by [Lucide](https://lucide.dev), under the [ISC license](docs/iconos/LICENSE).</sub>

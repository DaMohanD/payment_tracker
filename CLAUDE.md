# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

`payment-tracker` is a Python 3.14 FastAPI web app for tracking vendor bills and payments, managed with `uv`.

## Commands

```bash
# Install dependencies
uv sync

# Run the app
uv run uvicorn main:app --reload --port 8000

# Add a dependency
uv add <package>
```

## Architecture

The entry point is `main.py`, which registers five routers and creates DB tables on startup.

### Routers
| Router | Prefix | Purpose |
|--------|--------|---------|
| `routers/dashboard.py` | `/dashboard` | Summary dashboard |
| `routers/bills.py` | `/bills` | Bill CRUD |
| `routers/vendor_payments.py` | `/vendor-payments` | Payment CRUD |
| `routers/vendors.py` | `/vendors` | Vendor CRUD |
| `routers/locations.py` | `/locations` | Location CRUD |

### Data model (`models.py`)
Three main tables:
- **`bills`** — invoices received (one per location per invoice); status auto-computed from allocations
- **`vendor_payments`** — actual money paid out; supports multiple bill allocations per payment
- **`payment_allocations`** — join table linking a payment to specific bills with an amount each

Key helper: `recompute_bill_status(bill, db)` — recalculates `bill.status` from the sum of its allocations. Must be called after every allocation create or delete.

### Templates
Jinja2 templates under `templates/`, extending `templates/base.html` (Bootstrap 5 navbar).
- `templates/bills/` — list, add, detail
- `templates/vendor_payments/` — list, add (JS-driven allocation table), detail
- `templates/vendors/`, `templates/locations/` — list, add

### Database
SQLite file `payments.db` (auto-created on first run via `create_all()`).
If the schema changes, delete `payments.db` and restart.

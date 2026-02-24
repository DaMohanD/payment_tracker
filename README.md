# Payment Tracker

A FastAPI web app for tracking vendor bills and payments across multiple locations.

## Features

- **Bills** — record invoices per vendor per location; status auto-updates (Pending → Partial → Paid) as payments are allocated
- **Payments** — log actual money paid out with payment mode (Bank Transfer / UPI / Cheque / Cash) and reference number
- **Allocations** — a single payment can cover multiple bills across locations; deleting a payment automatically reverts bill statuses
- **Dashboard** — total pending balance, paid this month, overdue bill count, breakdown by location and payment type
- **Vendors & Locations** — manage vendor and office location records

## Stack

- Python 3.14
- [FastAPI](https://fastapi.tiangolo.com/) + [Uvicorn](https://www.uvicorn.org/)
- [SQLAlchemy](https://www.sqlalchemy.org/) with SQLite
- [Jinja2](https://jinja.palletsprojects.com/) templates
- [Bootstrap 5](https://getbootstrap.com/)
- [`uv`](https://github.com/astral-sh/uv) for dependency management

## Getting started

```bash
# Install dependencies
uv sync

# Run the development server
uv run uvicorn main:app --reload --port 8000
```

Then open [http://localhost:8000](http://localhost:8000).

## Project structure

```
main.py                     # App entry point, router registration
database.py                 # SQLAlchemy engine & session
models.py                   # ORM models: Bill, VendorPayment, PaymentAllocation
routers/
  dashboard.py              # /dashboard/
  bills.py                  # /bills/
  vendor_payments.py        # /vendor-payments/
  vendors.py                # /vendors/
  locations.py              # /locations/
templates/
  base.html                 # Shared navbar layout
  index.html                # Dashboard
  bills/                    # list.html, add.html, detail.html
  vendor_payments/          # list.html, add.html, detail.html
  vendors/                  # list.html, add.html
  locations/                # list.html, add.html
static/
  app.css                   # Custom styles
payments.db                 # SQLite database (auto-created on first run)
```

## Workflow

1. Add **Locations** (e.g. Delhi, Mumbai) and **Vendors** (e.g. Landlord X)
2. Add **Bills** — one per location per invoice; set amount, due date, and type
3. **Make a Payment** — select a vendor, tick the bills to allocate against, enter the amount per bill, choose payment mode and reference number
4. Bill statuses update automatically: **Pending → Partial → Paid**
5. Deleting a payment cascades to remove its allocations and reverts affected bill statuses

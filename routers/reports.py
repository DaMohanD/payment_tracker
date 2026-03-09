from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy import func
from sqlalchemy.orm import Session

from database import get_db
from models import Bill, PaymentAllocation, PaymentStatus

router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/pending")
def pending_report(request: Request, db: Session = Depends(get_db)):
    today = date.today()

    # All non-PAID bills
    bills = (
        db.query(Bill)
        .filter(Bill.status != PaymentStatus.PAID)
        .order_by(Bill.due_date.asc(), Bill.created_at.asc())
        .all()
    )
    bill_ids = [b.id for b in bills]

    # Paid amounts per bill from allocations
    paid_map: dict[int, float] = {}
    if bill_ids:
        rows = (
            db.query(
                PaymentAllocation.bill_id,
                func.sum(PaymentAllocation.allocated_amount).label("paid"),
            )
            .filter(PaymentAllocation.bill_id.in_(bill_ids))
            .group_by(PaymentAllocation.bill_id)
            .all()
        )
        paid_map = {r.bill_id: r.paid for r in rows}

    # Build enriched bill items
    bill_items = []
    for b in bills:
        paid = paid_map.get(b.id, 0.0)
        remaining = b.amount - paid
        if remaining < 0.01:
            continue  # fully covered despite status lag
        overdue = bool(b.due_date and b.due_date.date() < today)
        bill_items.append(
            {"bill": b, "paid": paid, "remaining": remaining, "overdue": overdue}
        )

    # Summary totals
    total_pending = sum(item["remaining"] for item in bill_items)
    overdue_count = sum(1 for item in bill_items if item["overdue"])
    bill_count = len(bill_items)

    # ── Group by Payment Type ──────────────────────────────────────────────────
    type_groups: dict[str, dict] = {}
    for item in bill_items:
        t = item["bill"].payment_type.value
        if t not in type_groups:
            type_groups[t] = {
                "key": t,
                "label": t.replace("_", " ").title(),
                "name": t.replace("_", " ").title(),
                "count": 0,
                "total": 0.0,
                "pending": 0.0,
                "bills": [],
            }
        type_groups[t]["count"] += 1
        type_groups[t]["total"] += item["bill"].amount
        type_groups[t]["pending"] += item["remaining"]
        type_groups[t]["bills"].append(item)
    by_type = sorted(type_groups.values(), key=lambda g: -g["pending"])

    # ── Group by Vendor / Payee ────────────────────────────────────────────────
    vendor_groups: dict[str, dict] = {}
    for item in bill_items:
        b = item["bill"]
        if b.vendor_id:
            key = f"v_{b.vendor_id}"
            name = b.vendor.name
        else:
            payee = (b.payee_name or "").strip() or "(No Vendor / Payee)"
            key = f"p_{payee}"
            name = payee
        if key not in vendor_groups:
            vendor_groups[key] = {
                "key": key,
                "name": name,
                "count": 0,
                "total": 0.0,
                "pending": 0.0,
                "bills": [],
            }
        vendor_groups[key]["count"] += 1
        vendor_groups[key]["total"] += b.amount
        vendor_groups[key]["pending"] += item["remaining"]
        vendor_groups[key]["bills"].append(item)
    by_vendor = sorted(vendor_groups.values(), key=lambda g: -g["pending"])

    # ── Group by Location ──────────────────────────────────────────────────────
    location_groups: dict[int, dict] = {}
    for item in bill_items:
        b = item["bill"]
        lid = b.location_id
        if lid not in location_groups:
            location_groups[lid] = {
                "key": f"loc_{lid}",
                "name": b.location.name,
                "count": 0,
                "total": 0.0,
                "pending": 0.0,
                "bills": [],
            }
        location_groups[lid]["count"] += 1
        location_groups[lid]["total"] += b.amount
        location_groups[lid]["pending"] += item["remaining"]
        location_groups[lid]["bills"].append(item)
    by_location = sorted(location_groups.values(), key=lambda g: -g["pending"])

    return templates.TemplateResponse(
        "reports/pending.html",
        {
            "request": request,
            "today": today,
            "total_pending": total_pending,
            "overdue_count": overdue_count,
            "bill_count": bill_count,
            "by_type": by_type,
            "by_vendor": by_vendor,
            "by_location": by_location,
        },
    )

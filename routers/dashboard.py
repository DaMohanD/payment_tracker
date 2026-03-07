from datetime import date, datetime

from fastapi import APIRouter, Depends, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy import func
from sqlalchemy.orm import Session

from database import get_db
from models import (
    Bill,
    Location,
    PaymentAllocation,
    PaymentStatus,
    PaymentType,
    VendorPayment,
)

router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/")
def dashboard(request: Request, db: Session = Depends(get_db)):
    today = date.today()

    # -- Total Pending: sum of (bill.amount - allocated) for non-PAID bills --
    non_paid_bills = db.query(Bill).filter(Bill.status != PaymentStatus.PAID).all()
    non_paid_ids = [b.id for b in non_paid_bills]

    paid_map = {}
    if non_paid_ids:
        rows = (
            db.query(
                PaymentAllocation.bill_id,
                func.sum(PaymentAllocation.allocated_amount).label("paid"),
            )
            .filter(PaymentAllocation.bill_id.in_(non_paid_ids))
            .group_by(PaymentAllocation.bill_id)
            .all()
        )
        paid_map = {r.bill_id: r.paid for r in rows}

    total_pending = sum(b.amount - paid_map.get(b.id, 0.0) for b in non_paid_bills)

    # -- Paid This Month: sum of VendorPayment.total_amount this month --
    now = datetime.utcnow()
    paid_this_month = (
        db.query(func.sum(VendorPayment.total_amount))
        .filter(
            func.strftime("%Y-%m", VendorPayment.payment_date) == now.strftime("%Y-%m")
        )
        .scalar()
        or 0.0
    )

    # -- Overdue Bills --
    overdue_count = (
        db.query(func.count(Bill.id))
        .filter(
            Bill.due_date < datetime.combine(today, datetime.min.time()),
            Bill.status != PaymentStatus.PAID,
        )
        .scalar()
        or 0
    )

    # -- By Location --
    location_bill_stats = (
        db.query(
            Location.name,
            func.count(Bill.id).label("count"),
            func.sum(Bill.amount).label("total"),
        )
        .join(Bill, Bill.location_id == Location.id, isouter=True)
        .group_by(Location.id)
        .all()
    )

    # Paid sums per location via allocations
    loc_paid_rows = (
        db.query(
            Bill.location_id,
            func.sum(PaymentAllocation.allocated_amount).label("paid"),
        )
        .join(PaymentAllocation, PaymentAllocation.bill_id == Bill.id, isouter=True)
        .group_by(Bill.location_id)
        .all()
    )
    loc_paid_map = {r.location_id: (r.paid or 0.0) for r in loc_paid_rows}

    # Attach location_id to results by re-querying with id
    location_rows = db.query(Location.id, Location.name).order_by(Location.name).all()
    location_stats = []
    for loc in location_rows:
        bill_data = next((s for s in location_bill_stats if s.name == loc.name), None)
        location_stats.append(
            {
                "name": loc.name,
                "count": bill_data.count if bill_data else 0,
                "total": bill_data.total or 0.0 if bill_data else 0.0,
                "paid": loc_paid_map.get(loc.id, 0.0),
            }
        )

    # -- By Payment Type --
    type_stats = (
        db.query(
            Bill.payment_type,
            func.count(Bill.id).label("count"),
            func.sum(Bill.amount).label("total"),
        )
        .group_by(Bill.payment_type)
        .all()
    )

    # -- Recent payments (last 10 VendorPayments) --
    recent_payments = (
        db.query(VendorPayment)
        .order_by(VendorPayment.payment_date.desc())
        .limit(10)
        .all()
    )

    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "total_pending": total_pending,
            "paid_this_month": paid_this_month,
            "overdue_count": overdue_count,
            "location_stats": location_stats,
            "type_stats": type_stats,
            "recent_payments": recent_payments,
            "today": today,
        },
    )

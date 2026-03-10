import csv
import io
from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func
from sqlalchemy.orm import Session

from database import get_db
from models import Bill, Location, PaymentAllocation, PaymentStatus, Vendor, VendorPayment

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


@router.get("/payments")
def payments_report(
    request: Request,
    db: Session = Depends(get_db),
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    vendor_id: Optional[str] = None,
):
    query = db.query(VendorPayment)

    if date_from:
        try:
            query = query.filter(VendorPayment.payment_date >= datetime.fromisoformat(date_from))
        except ValueError:
            pass
    if date_to:
        try:
            query = query.filter(VendorPayment.payment_date <= datetime.fromisoformat(date_to))
        except ValueError:
            pass

    vendor_id_int = int(vendor_id) if vendor_id else None
    if vendor_id_int:
        query = query.filter(VendorPayment.vendor_id == vendor_id_int)

    payments = query.order_by(VendorPayment.payment_date.desc()).all()

    # ── Group by Vendor / Payee ────────────────────────────────────────────────
    vendor_groups: dict = {}
    for vp in payments:
        if vp.vendor_id:
            key = f"v_{vp.vendor_id}"
            name = vp.vendor.name
        else:
            payee = (vp.payee_name or "").strip() or "(No Vendor / Payee)"
            key = f"p_{payee}"
            name = payee

        if key not in vendor_groups:
            vendor_groups[key] = {
                "key": key,
                "name": name,
                "payment_count": 0,
                "total_paid": 0.0,
                "payments": [],
            }

        # Build bill allocation detail for this payment
        alloc_items = []
        for alloc in sorted(vp.allocations, key=lambda a: a.bill.due_date or datetime.min):
            alloc_items.append({
                "alloc": alloc,
                "bill": alloc.bill,
            })

        vendor_groups[key]["payment_count"] += 1
        vendor_groups[key]["total_paid"] += vp.total_amount
        vendor_groups[key]["payments"].append({
            "payment": vp,
            "alloc_items": alloc_items,
        })

    by_vendor = sorted(vendor_groups.values(), key=lambda g: -g["total_paid"])

    vendors = db.query(Vendor).order_by(Vendor.name).all()
    grand_total = sum(vp.total_amount for vp in payments)

    return templates.TemplateResponse(
        "reports/payments.html",
        {
            "request": request,
            "by_vendor": by_vendor,
            "vendors": vendors,
            "grand_total": grand_total,
            "payment_count": len(payments),
            "vendor_count": len(vendor_groups),
            "filters": {
                "date_from": date_from or "",
                "date_to": date_to or "",
                "vendor_id": vendor_id_int,
            },
        },
    )


def _csv_response(rows: list[list], headers: list[str], filename: str) -> StreamingResponse:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(headers)
    writer.writerows(rows)
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/pending/export")
def export_pending(db: Session = Depends(get_db)):
    today = date.today()

    bills = (
        db.query(Bill)
        .filter(Bill.status != PaymentStatus.PAID)
        .order_by(Bill.due_date.asc(), Bill.created_at.asc())
        .all()
    )
    bill_ids = [b.id for b in bills]

    paid_map: dict = {}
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

    data_rows = []
    for b in bills:
        paid = paid_map.get(b.id, 0.0)
        remaining = b.amount - paid
        if remaining < 0.01:
            continue
        overdue = b.due_date and b.due_date.date() < today and b.status != PaymentStatus.PAID
        data_rows.append([
            b.vendor.name if b.vendor else (b.payee_name or ""),
            b.payment_type.value.replace("_", " "),
            b.id,
            b.invoice_number or "",
            b.description or "",
            b.location.name,
            b.due_date.strftime("%d-%m-%Y") if b.due_date else "",
            round(b.amount, 2),
            round(paid, 2),
            round(remaining, 2),
            b.status.value,
            "Yes" if overdue else "No",
        ])

    return _csv_response(
        data_rows,
        ["Vendor / Payee", "Type", "Bill #", "Invoice #", "Description",
         "Location", "Due Date", "Amount (INR)", "Paid (INR)", "Remaining (INR)", "Status", "Overdue"],
        f"pending_invoices_{date.today().isoformat()}.csv",
    )


@router.get("/payments/export")
def export_payments(
    db: Session = Depends(get_db),
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    vendor_id: Optional[str] = None,
):
    query = db.query(VendorPayment)

    if date_from:
        try:
            query = query.filter(VendorPayment.payment_date >= datetime.fromisoformat(date_from))
        except ValueError:
            pass
    if date_to:
        try:
            query = query.filter(VendorPayment.payment_date <= datetime.fromisoformat(date_to))
        except ValueError:
            pass

    vendor_id_int = int(vendor_id) if vendor_id else None
    if vendor_id_int:
        query = query.filter(VendorPayment.vendor_id == vendor_id_int)

    payments = query.order_by(VendorPayment.payment_date.desc()).all()

    data_rows = []
    for vp in payments:
        vendor_name = vp.vendor.name if vp.vendor else (vp.payee_name or "")
        if vp.allocations:
            for alloc in vp.allocations:
                b = alloc.bill
                data_rows.append([
                    vendor_name,
                    vp.payment_date.strftime("%d-%m-%Y"),
                    vp.id,
                    vp.payment_mode.value.replace("_", " "),
                    vp.reference_number or "",
                    round(vp.total_amount, 2),
                    b.id,
                    b.payment_type.value.replace("_", " "),
                    b.invoice_number or "",
                    b.description or "",
                    b.location.name,
                    b.due_date.strftime("%d-%m-%Y") if b.due_date else "",
                    round(b.amount, 2),
                    round(alloc.allocated_amount, 2),
                    b.status.value,
                ])
        else:
            data_rows.append([
                vendor_name,
                vp.payment_date.strftime("%d-%m-%Y"),
                vp.id,
                vp.payment_mode.value.replace("_", " "),
                vp.reference_number or "",
                round(vp.total_amount, 2),
                "", "", "", "", "", "", "", "", "",
            ])

    return _csv_response(
        data_rows,
        ["Vendor / Payee", "Payment Date", "Payment #", "Mode", "Reference", "Payment Amount (INR)",
         "Bill #", "Bill Type", "Invoice #", "Description", "Location",
         "Bill Due Date", "Bill Amount (INR)", "Allocated (INR)", "Bill Status"],
        f"payment_report_{date.today().isoformat()}.csv",
    )

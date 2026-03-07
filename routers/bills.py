import csv
import io
from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func
from sqlalchemy.orm import Session

from database import get_db
from models import Bill, Location, PaymentAllocation, PaymentStatus, PaymentType, Vendor

router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/")
def list_bills(
    request: Request,
    db: Session = Depends(get_db),
    location_id: Optional[str] = None,
    payment_type: Optional[str] = None,
    status: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
):
    query = db.query(Bill)

    location_id_int = int(location_id) if location_id else None
    if location_id_int:
        query = query.filter(Bill.location_id == location_id_int)
    if payment_type:
        query = query.filter(Bill.payment_type == payment_type)
    if status:
        query = query.filter(Bill.status == status)
    if date_from:
        try:
            query = query.filter(Bill.due_date >= datetime.fromisoformat(date_from))
        except ValueError:
            pass
    if date_to:
        try:
            query = query.filter(Bill.due_date <= datetime.fromisoformat(date_to))
        except ValueError:
            pass

    bills = query.order_by(Bill.created_at.desc()).all()
    bill_ids = [b.id for b in bills]

    paid_by_bill = {}
    if bill_ids:
        paid_sums = (
            db.query(
                PaymentAllocation.bill_id,
                func.sum(PaymentAllocation.allocated_amount).label("paid"),
            )
            .filter(PaymentAllocation.bill_id.in_(bill_ids))
            .group_by(PaymentAllocation.bill_id)
            .all()
        )
        paid_by_bill = {row.bill_id: row.paid for row in paid_sums}

    locations = db.query(Location).order_by(Location.name).all()

    return templates.TemplateResponse(
        "bills/list.html",
        {
            "request": request,
            "bills": bills,
            "paid_by_bill": paid_by_bill,
            "locations": locations,
            "payment_types": list(PaymentType),
            "statuses": list(PaymentStatus),
            "today": date.today(),
            "filters": {
                "location_id": location_id_int,
                "payment_type": payment_type,
                "status": status,
                "date_from": date_from,
                "date_to": date_to,
            },
        },
    )


@router.get("/export")
def export_bills(
    db: Session = Depends(get_db),
    location_id: Optional[str] = None,
    payment_type: Optional[str] = None,
    status: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
):
    query = db.query(Bill)

    location_id_int = int(location_id) if location_id else None
    if location_id_int:
        query = query.filter(Bill.location_id == location_id_int)
    if payment_type:
        query = query.filter(Bill.payment_type == payment_type)
    if status:
        query = query.filter(Bill.status == status)
    if date_from:
        try:
            query = query.filter(Bill.due_date >= datetime.fromisoformat(date_from))
        except ValueError:
            pass
    if date_to:
        try:
            query = query.filter(Bill.due_date <= datetime.fromisoformat(date_to))
        except ValueError:
            pass

    bills = query.order_by(Bill.created_at.desc()).all()
    bill_ids = [b.id for b in bills]

    paid_by_bill: dict = {}
    if bill_ids:
        paid_sums = (
            db.query(
                PaymentAllocation.bill_id,
                func.sum(PaymentAllocation.allocated_amount).label("paid"),
            )
            .filter(PaymentAllocation.bill_id.in_(bill_ids))
            .group_by(PaymentAllocation.bill_id)
            .all()
        )
        paid_by_bill = {row.bill_id: row.paid for row in paid_sums}

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "ID", "Type", "Invoice Number", "Description", "Payee / Vendor",
        "Location", "Amount (INR)", "Paid (INR)", "Balance (INR)", "Status", "Due Date",
    ])
    for b in bills:
        paid = paid_by_bill.get(b.id, 0)
        writer.writerow([
            b.id,
            b.payment_type.value.replace("_", " "),
            b.invoice_number or "",
            b.description or "",
            b.vendor.name if b.vendor else (b.payee_name or ""),
            b.location.name,
            round(b.amount, 2),
            round(paid, 2),
            round(b.amount - paid, 2),
            b.status.value,
            b.due_date.strftime("%d-%m-%Y") if b.due_date else "",
        ])

    output.seek(0)
    filename = f"bills_export_{date.today().isoformat()}.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/add")
def add_bill_form(
    request: Request,
    db: Session = Depends(get_db),
    clone_from: Optional[int] = None,
    error: Optional[str] = None,
):
    locations = db.query(Location).order_by(Location.name).all()
    vendors = db.query(Vendor).order_by(Vendor.name).all()

    prefill = {}
    if clone_from is not None:
        source = db.query(Bill).filter(Bill.id == clone_from).first()
        if not source:
            return RedirectResponse(
                url="/bills/add?error=invalid_clone", status_code=303
            )
        prefill = {
            "payment_type": source.payment_type.value,
            "location_id": source.location_id,
            "vendor_id": source.vendor_id or "",
            "payee_name": source.payee_name or "",
            "invoice_number": "",
            "due_date": source.due_date.strftime("%Y-%m-%d") if source.due_date else "",
            "amount": source.amount,
            "description": source.description or "",
            "notes": source.notes or "",
        }

    return templates.TemplateResponse(
        "bills/add.html",
        {
            "request": request,
            "locations": locations,
            "vendors": vendors,
            "payment_types": list(PaymentType),
            "prefill": prefill,
            "clone_from": clone_from,
            "error": error,
        },
    )


@router.post("/add")
def add_bill(
    payment_type: str = Form(...),
    invoice_number: str = Form(""),
    description: str = Form(""),
    amount: float = Form(...),
    due_date: str = Form(""),
    location_id: int = Form(...),
    vendor_id: str = Form(""),
    payee_name: str = Form(""),
    notes: str = Form(""),
    db: Session = Depends(get_db),
):
    parsed_due_date = None
    if due_date:
        try:
            parsed_due_date = datetime.fromisoformat(due_date)
        except ValueError:
            pass

    bill = Bill(
        payment_type=PaymentType(payment_type),
        invoice_number=invoice_number.strip() or None,
        description=description.strip() or None,
        amount=amount,
        due_date=parsed_due_date,
        status=PaymentStatus.PENDING,
        location_id=location_id,
        vendor_id=int(vendor_id) if vendor_id else None,
        payee_name=payee_name.strip() or None,
        notes=notes.strip() or None,
    )
    db.add(bill)
    db.commit()
    return RedirectResponse(url="/bills/", status_code=303)


@router.get("/{bill_id}")
def bill_detail(
    bill_id: int,
    request: Request,
    db: Session = Depends(get_db),
    error: Optional[str] = None,
):
    bill = db.query(Bill).filter(Bill.id == bill_id).first()
    if not bill:
        return RedirectResponse(url="/bills/")
    locations = db.query(Location).order_by(Location.name).all()
    vendors = db.query(Vendor).order_by(Vendor.name).all()

    paid_amount = (
        db.query(func.sum(PaymentAllocation.allocated_amount))
        .filter(PaymentAllocation.bill_id == bill_id)
        .scalar()
        or 0.0
    )

    return templates.TemplateResponse(
        "bills/detail.html",
        {
            "request": request,
            "bill": bill,
            "locations": locations,
            "vendors": vendors,
            "payment_types": list(PaymentType),
            "paid_amount": paid_amount,
            "error": error,
        },
    )


@router.post("/{bill_id}/edit")
def edit_bill(
    bill_id: int,
    payment_type: str = Form(...),
    invoice_number: str = Form(""),
    description: str = Form(""),
    amount: float = Form(...),
    due_date: str = Form(""),
    location_id: int = Form(...),
    vendor_id: str = Form(""),
    payee_name: str = Form(""),
    notes: str = Form(""),
    db: Session = Depends(get_db),
):
    bill = db.query(Bill).filter(Bill.id == bill_id).first()
    if not bill:
        return RedirectResponse(url="/bills/", status_code=303)

    parsed_due_date = None
    if due_date:
        try:
            parsed_due_date = datetime.fromisoformat(due_date)
        except ValueError:
            pass

    bill.payment_type = PaymentType(payment_type)
    bill.invoice_number = invoice_number.strip() or None
    bill.description = description.strip() or None
    # Only update amount if no allocations exist
    if not bill.allocations:
        bill.amount = amount
    bill.due_date = parsed_due_date
    bill.location_id = location_id
    bill.vendor_id = int(vendor_id) if vendor_id else None
    bill.payee_name = payee_name.strip() or None
    bill.notes = notes.strip() or None
    bill.updated_at = datetime.utcnow()

    db.commit()
    return RedirectResponse(url=f"/bills/{bill_id}", status_code=303)


@router.post("/{bill_id}/delete")
def delete_bill(bill_id: int, db: Session = Depends(get_db)):
    bill = db.query(Bill).filter(Bill.id == bill_id).first()
    if not bill:
        return RedirectResponse(url="/bills/", status_code=303)

    if bill.allocations:
        return RedirectResponse(
            url=f"/bills/{bill_id}?error=has_payments", status_code=303
        )

    db.delete(bill)
    db.commit()
    return RedirectResponse(url="/bills/", status_code=303)

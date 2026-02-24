from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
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
    location_id: Optional[int] = None,
    payment_type: Optional[str] = None,
    status: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
):
    query = db.query(Bill)

    if location_id:
        query = query.filter(Bill.location_id == location_id)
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
                "location_id": location_id,
                "payment_type": payment_type,
                "status": status,
                "date_from": date_from,
                "date_to": date_to,
            },
        },
    )


@router.get("/add")
def add_bill_form(request: Request, db: Session = Depends(get_db)):
    locations = db.query(Location).order_by(Location.name).all()
    vendors = db.query(Vendor).order_by(Vendor.name).all()
    return templates.TemplateResponse(
        "bills/add.html",
        {
            "request": request,
            "locations": locations,
            "vendors": vendors,
            "payment_types": list(PaymentType),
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
        .scalar() or 0.0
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

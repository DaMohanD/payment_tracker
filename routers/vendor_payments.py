from datetime import date, datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from database import get_db
from models import (
    Bill,
    PaymentAllocation,
    PaymentMode,
    PaymentStatus,
    Vendor,
    VendorPayment,
    recompute_bill_status,
)

router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/")
def list_vendor_payments(request: Request, db: Session = Depends(get_db)):
    payments = db.query(VendorPayment).order_by(VendorPayment.payment_date.desc()).all()
    return templates.TemplateResponse(
        "vendor_payments/list.html",
        {"request": request, "payments": payments},
    )


@router.get("/add")
def add_payment_form(request: Request, db: Session = Depends(get_db)):
    vendors = db.query(Vendor).order_by(Vendor.name).all()
    # All non-PAID bills for the JS allocation table
    open_bills = (
        db.query(Bill)
        .filter(Bill.status != PaymentStatus.PAID)
        .order_by(Bill.due_date)
        .all()
    )

    # Compute remaining balance per bill
    from sqlalchemy import func
    from sqlalchemy.orm import Session

    bill_ids = [b.id for b in open_bills]
    paid_map = {}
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

    bills_data = [
        {
            "id": b.id,
            "vendor_id": b.vendor_id,
            "payee_name": b.vendor.name if b.vendor else (b.payee_name or ""),
            "location": b.location.name,
            "description": b.description or b.invoice_number or f"Bill #{b.id}",
            "amount": b.amount,
            "remaining": round(b.amount - paid_map.get(b.id, 0.0), 2),
            "due_date": b.due_date.strftime("%d %b %Y") if b.due_date else "",
            "payment_type": b.payment_type.value,
        }
        for b in open_bills
    ]

    return templates.TemplateResponse(
        "vendor_payments/add.html",
        {
            "request": request,
            "vendors": vendors,
            "bills_data": bills_data,
            "payment_modes": list(PaymentMode),
            "today_str": date.today().isoformat(),
        },
    )


@router.post("/add")
def add_payment(
    request: Request,
    payment_date: str = Form(...),
    vendor_id: str = Form(""),
    payee_name: str = Form(""),
    total_amount: float = Form(...),
    payment_mode: str = Form(...),
    reference_number: str = Form(""),
    notes: str = Form(""),
    bill_ids: List[int] = Form(default=[]),
    alloc_amounts: List[float] = Form(default=[]),
    db: Session = Depends(get_db),
):
    # Validate allocation total
    alloc_total = sum(alloc_amounts)
    if alloc_total > total_amount + 0.01:
        raise HTTPException(
            status_code=400,
            detail=f"Allocated amount ({alloc_total:.2f}) exceeds payment total ({total_amount:.2f})",
        )

    parsed_date = datetime.fromisoformat(payment_date)

    # 1. Create VendorPayment
    vp = VendorPayment(
        payment_date=parsed_date,
        vendor_id=int(vendor_id) if vendor_id else None,
        payee_name=payee_name.strip() or None,
        total_amount=total_amount,
        payment_mode=PaymentMode(payment_mode),
        reference_number=reference_number.strip() or None,
        notes=notes.strip() or None,
    )
    db.add(vp)
    db.flush()  # get vp.id

    # 2. Create allocations
    affected_bill_ids = set()
    for bill_id, amt in zip(bill_ids, alloc_amounts):
        if amt > 0:
            alloc = PaymentAllocation(
                vendor_payment_id=vp.id,
                bill_id=bill_id,
                allocated_amount=amt,
            )
            db.add(alloc)
            affected_bill_ids.add(bill_id)

    db.flush()

    # 3. Expire cache, then recompute status for each affected bill
    db.expire_all()
    for bill_id in affected_bill_ids:
        bill = db.query(Bill).filter(Bill.id == bill_id).first()
        if bill:
            recompute_bill_status(bill, db)

    db.commit()
    return RedirectResponse(url=f"/vendor-payments/{vp.id}", status_code=303)


@router.get("/{payment_id}/edit-allocations")
def edit_allocations_form(payment_id: int, request: Request, db: Session = Depends(get_db)):
    from sqlalchemy import func

    vp = db.query(VendorPayment).filter(VendorPayment.id == payment_id).first()
    if not vp:
        return RedirectResponse(url="/vendor-payments/")

    # Map of bill_id → current alloc amount for this payment
    alloc_map = {alloc.bill_id: alloc.allocated_amount for alloc in vp.allocations}
    allocated_bill_ids = set(alloc_map.keys())

    # Open (non-PAID) bills for the same vendor/payee, not already allocated to this payment
    open_q = db.query(Bill).filter(Bill.status != PaymentStatus.PAID)
    if vp.vendor_id:
        open_q = open_q.filter(Bill.vendor_id == vp.vendor_id)
    else:
        open_q = open_q.filter(Bill.vendor_id.is_(None))
        if vp.payee_name:
            open_q = open_q.filter(Bill.payee_name == vp.payee_name)
    if allocated_bill_ids:
        open_q = open_q.filter(Bill.id.notin_(allocated_bill_ids))
    open_bills = open_q.order_by(Bill.due_date).all()

    # Bills already allocated (regardless of current status)
    allocated_bills = (
        db.query(Bill).filter(Bill.id.in_(allocated_bill_ids)).all()
        if allocated_bill_ids else []
    )

    all_bills = allocated_bills + open_bills
    all_bill_ids = [b.id for b in all_bills]

    # Total paid per bill across ALL allocations
    paid_map: dict = {}
    if all_bill_ids:
        rows = (
            db.query(
                PaymentAllocation.bill_id,
                func.sum(PaymentAllocation.allocated_amount).label("paid"),
            )
            .filter(PaymentAllocation.bill_id.in_(all_bill_ids))
            .group_by(PaymentAllocation.bill_id)
            .all()
        )
        paid_map = {r.bill_id: r.paid for r in rows}

    bills_data = []
    for b in all_bills:
        total_paid = paid_map.get(b.id, 0.0)
        this_alloc = alloc_map.get(b.id, 0.0)
        # Remaining balance if this payment's contribution is removed
        remaining = round(b.amount - total_paid + this_alloc, 2)
        bills_data.append({
            "id": b.id,
            "vendor_id": b.vendor_id,
            "payee_name": b.vendor.name if b.vendor else (b.payee_name or ""),
            "location": b.location.name,
            "description": b.description or b.invoice_number or f"Bill #{b.id}",
            "amount": b.amount,
            "remaining": remaining,
            "due_date": b.due_date.strftime("%d %b %Y") if b.due_date else "",
            "payment_type": b.payment_type.value,
            "current_alloc": this_alloc,
        })

    return templates.TemplateResponse(
        "vendor_payments/edit_allocations.html",
        {"request": request, "payment": vp, "bills_data": bills_data},
    )


@router.post("/{payment_id}/edit-allocations")
def save_allocations(
    payment_id: int,
    bill_ids: List[int] = Form(default=[]),
    alloc_amounts: List[float] = Form(default=[]),
    db: Session = Depends(get_db),
):
    vp = db.query(VendorPayment).filter(VendorPayment.id == payment_id).first()
    if not vp:
        return RedirectResponse(url="/vendor-payments/", status_code=303)

    alloc_total = sum(a for a in alloc_amounts if a > 0)
    if alloc_total > vp.total_amount + 0.01:
        return RedirectResponse(
            url=f"/vendor-payments/{payment_id}/edit-allocations?error=over_allocated",
            status_code=303,
        )

    # Collect bill ids affected before we delete
    old_bill_ids = {alloc.bill_id for alloc in vp.allocations}

    # Delete all existing allocations for this payment
    for alloc in list(vp.allocations):
        db.delete(alloc)
    db.flush()

    # Insert new allocations
    new_bill_ids: set = set()
    for bill_id, amt in zip(bill_ids, alloc_amounts):
        if amt > 0:
            db.add(PaymentAllocation(
                vendor_payment_id=vp.id,
                bill_id=bill_id,
                allocated_amount=amt,
            ))
            new_bill_ids.add(bill_id)
    db.flush()

    # Expire session cache so recompute reads fresh allocation sums from DB
    db.expire_all()

    # Recompute status for every affected bill
    for bill_id in old_bill_ids | new_bill_ids:
        bill = db.query(Bill).filter(Bill.id == bill_id).first()
        if bill:
            recompute_bill_status(bill, db)

    db.commit()
    return RedirectResponse(url=f"/vendor-payments/{payment_id}", status_code=303)


@router.get("/{payment_id}")
def payment_detail(payment_id: int, request: Request, db: Session = Depends(get_db)):
    vp = db.query(VendorPayment).filter(VendorPayment.id == payment_id).first()
    if not vp:
        return RedirectResponse(url="/vendor-payments/")
    return templates.TemplateResponse(
        "vendor_payments/detail.html",
        {"request": request, "payment": vp},
    )


@router.post("/{payment_id}/delete")
def delete_payment(payment_id: int, db: Session = Depends(get_db)):
    vp = db.query(VendorPayment).filter(VendorPayment.id == payment_id).first()
    if not vp:
        return RedirectResponse(url="/vendor-payments/", status_code=303)

    # Capture affected bill ids before delete
    affected_bill_ids = [alloc.bill_id for alloc in vp.allocations]

    db.delete(vp)  # ORM cascade removes PaymentAllocation rows
    db.flush()

    # Recompute status for formerly-allocated bills
    for bill_id in affected_bill_ids:
        bill = db.query(Bill).filter(Bill.id == bill_id).first()
        if bill:
            recompute_bill_status(bill, db)

    db.commit()
    return RedirectResponse(url="/vendor-payments/", status_code=303)

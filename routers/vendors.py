from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from database import get_db
from models import Vendor

router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/")
def list_vendors(request: Request, db: Session = Depends(get_db)):
    vendors = db.query(Vendor).order_by(Vendor.name).all()
    return templates.TemplateResponse(
        "vendors/list.html", {"request": request, "vendors": vendors}
    )


@router.get("/add")
def add_vendor_form(request: Request):
    return templates.TemplateResponse("vendors/add.html", {"request": request})


@router.post("/add")
def add_vendor(
    name: str = Form(...),
    contact_person: str = Form(""),
    phone: str = Form(""),
    email: str = Form(""),
    db: Session = Depends(get_db),
):
    vendor = Vendor(
        name=name.strip(),
        contact_person=contact_person.strip() or None,
        phone=phone.strip() or None,
        email=email.strip() or None,
    )
    db.add(vendor)
    db.commit()
    return RedirectResponse(url="/vendors/", status_code=303)


@router.post("/{vendor_id}/delete")
def delete_vendor(vendor_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    vendor = db.query(Vendor).filter(Vendor.id == vendor_id).first()
    if vendor:
        db.delete(vendor)
        db.commit()
    return RedirectResponse(url="/vendors/", status_code=303)

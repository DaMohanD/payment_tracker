from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from database import get_db
from models import Location

router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/")
def list_locations(request: Request, db: Session = Depends(get_db)):
    locations = db.query(Location).order_by(Location.name).all()
    return templates.TemplateResponse(
        "locations/list.html", {"request": request, "locations": locations}
    )


@router.get("/add")
def add_location_form(request: Request):
    return templates.TemplateResponse("locations/add.html", {"request": request})


@router.post("/add")
def add_location(
    name: str = Form(...),
    code: str = Form(...),
    db: Session = Depends(get_db),
):
    location = Location(name=name.strip(), code=code.strip().upper())
    db.add(location)
    db.commit()
    return RedirectResponse(url="/locations/", status_code=303)


@router.post("/{location_id}/delete")
def delete_location(location_id: int, db: Session = Depends(get_db)):
    location = db.query(Location).filter(Location.id == location_id).first()
    if location:
        db.delete(location)
        db.commit()
    return RedirectResponse(url="/locations/", status_code=303)

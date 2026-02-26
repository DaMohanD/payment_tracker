from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

import database
import models
from routers import locations, vendors
from routers import bills, vendor_payments, dashboard, reports

app = FastAPI(title="Payment Tracker")

app.mount("/static", StaticFiles(directory="static"), name="static")

app.include_router(locations.router, prefix="/locations", tags=["locations"])
app.include_router(vendors.router, prefix="/vendors", tags=["vendors"])
app.include_router(bills.router, prefix="/bills", tags=["bills"])
app.include_router(vendor_payments.router, prefix="/vendor-payments", tags=["vendor_payments"])
app.include_router(dashboard.router, prefix="/dashboard", tags=["dashboard"])
app.include_router(reports.router, prefix="/reports", tags=["reports"])


@app.on_event("startup")
def create_tables():
    models.Base.metadata.create_all(bind=database.engine)


@app.get("/")
def root():
    return RedirectResponse(url="/dashboard/")

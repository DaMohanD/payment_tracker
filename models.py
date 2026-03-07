import enum
from datetime import datetime

from sqlalchemy import Column, DateTime, Enum, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from database import Base


class PaymentType(str, enum.Enum):
    VENDOR_INVOICE = "VENDOR_INVOICE"
    PETTY_CASH = "PETTY_CASH"
    GST = "GST"
    TDS = "TDS"
    RENT = "RENT"
    ADMIN = "ADMIN"
    OTHER = "OTHER"


class PaymentStatus(str, enum.Enum):
    PENDING = "PENDING"
    PARTIAL = "PARTIAL"
    PAID = "PAID"


class PaymentMode(str, enum.Enum):
    BANK_TRANSFER = "BANK_TRANSFER"
    UPI = "UPI"
    CHEQUE = "CHEQUE"
    CASH = "CASH"


class Location(Base):
    __tablename__ = "locations"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    code = Column(String(10), nullable=False, unique=True)

    bills = relationship("Bill", back_populates="location")


class Vendor(Base):
    __tablename__ = "vendors"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    contact_person = Column(String(100))
    phone = Column(String(20))
    email = Column(String(100))

    bills = relationship("Bill", back_populates="vendor")
    vendor_payments = relationship("VendorPayment", back_populates="vendor")


class Bill(Base):
    """An invoice/bill received — one per location per invoice."""

    __tablename__ = "bills"

    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    payment_type = Column(Enum(PaymentType), nullable=False)
    invoice_number = Column(String(100))
    description = Column(String(500))
    amount = Column(Float, nullable=False)
    due_date = Column(DateTime, nullable=True)
    status = Column(Enum(PaymentStatus), default=PaymentStatus.PENDING)

    location_id = Column(Integer, ForeignKey("locations.id"), nullable=False)
    vendor_id = Column(Integer, ForeignKey("vendors.id"), nullable=True)
    payee_name = Column(String(200))
    notes = Column(Text)

    location = relationship("Location", back_populates="bills")
    vendor = relationship("Vendor", back_populates="bills")
    allocations = relationship(
        "PaymentAllocation", back_populates="bill", cascade="all, delete-orphan"
    )


class VendorPayment(Base):
    """Actual money paid out — can cover multiple bills across locations."""

    __tablename__ = "vendor_payments"

    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    payment_date = Column(DateTime, nullable=False)
    vendor_id = Column(Integer, ForeignKey("vendors.id"), nullable=True)
    payee_name = Column(String(200))
    total_amount = Column(Float, nullable=False)
    payment_mode = Column(Enum(PaymentMode), nullable=False)
    reference_number = Column(String(200))
    notes = Column(Text)

    vendor = relationship("Vendor", back_populates="vendor_payments")
    allocations = relationship(
        "PaymentAllocation",
        back_populates="vendor_payment",
        cascade="all, delete-orphan",
    )


class PaymentAllocation(Base):
    """Setoff linking a VendorPayment to a specific Bill."""

    __tablename__ = "payment_allocations"

    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    vendor_payment_id = Column(
        Integer, ForeignKey("vendor_payments.id", ondelete="CASCADE"), nullable=False
    )
    bill_id = Column(Integer, ForeignKey("bills.id"), nullable=False)
    allocated_amount = Column(Float, nullable=False)

    vendor_payment = relationship("VendorPayment", back_populates="allocations")
    bill = relationship("Bill", back_populates="allocations")


def recompute_bill_status(bill, db):
    """Recalculate and persist bill status from sum of allocations."""
    from sqlalchemy import func

    total_paid = (
        db.query(func.sum(PaymentAllocation.allocated_amount))
        .filter(PaymentAllocation.bill_id == bill.id)
        .scalar()
        or 0.0
    )
    if total_paid <= 0:
        bill.status = PaymentStatus.PENDING
    elif total_paid >= bill.amount:
        bill.status = PaymentStatus.PAID
    else:
        bill.status = PaymentStatus.PARTIAL
    bill.updated_at = datetime.utcnow()

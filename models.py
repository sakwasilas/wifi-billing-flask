from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Enum
from sqlalchemy.orm import relationship
from datetime import datetime

from connections import Base

class Plan(Base):
    __tablename__ = "plans"

    id = Column(Integer, primary_key=True)
    name = Column(String(50), nullable=False)          # e.g. "1 Hour"
    minutes = Column(Integer, nullable=False)          # e.g. 60
    amount_ksh = Column(Integer, nullable=False)       # e.g. 10

    purchases = relationship("Purchase", back_populates="plan")


class ClientSession(Base):
    __tablename__ = "client_sessions"

    id = Column(Integer, primary_key=True)
    username = Column(String(50), nullable=True)       # e.g. "silas"
    ip = Column(String(50), nullable=False)
    mac = Column(String(50), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    purchases = relationship("Purchase", back_populates="client_session")


class Purchase(Base):
    __tablename__ = "purchases"

    id = Column(Integer, primary_key=True)
    client_session_id = Column(Integer, ForeignKey("client_sessions.id"), nullable=False)
    plan_id = Column(Integer, ForeignKey("plans.id"), nullable=False)

    status = Column(
        Enum("pending", "paid", "expired", "failed", name="purchase_status"),
        default="pending",
        nullable=False,
    )

    created_at = Column(DateTime, default=datetime.utcnow)
    paid_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)  # when WiFi should end

    client_session = relationship("ClientSession", back_populates="purchases")
    plan = relationship("Plan", back_populates="purchases")
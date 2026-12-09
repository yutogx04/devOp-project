from datetime import datetime, timezone
from sqlalchemy import (Column, Integer, Float, String, Text, DateTime, JSON,
                        ForeignKey, UniqueConstraint)
from sqlalchemy.dialects.postgresql import JSONB
from app.database import Base

JSONType = JSON().with_variant(JSONB, "postgresql")


def utcnow():
    return datetime.now(timezone.utc)


class Prediction(Base):
    __tablename__ = "predictions"

    id = Column(Integer, primary_key=True, index=True)
    features = Column(JSON, nullable=False)
    prediction = Column(Integer, nullable=False)
    latency_ms = Column(Float)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

class Model(Base):
    __tablename__ = "models"
    __table_args__ = (UniqueConstraint("name", "version"),)

    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    version = Column(String(50), nullable=False)
    n_features = Column(Integer)
    created_at = Column(DateTime(timezone=True), default=utcnow)
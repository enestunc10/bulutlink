from datetime import datetime, timezone
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ShortURL(Base):
    __tablename__ = "short_urls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    short_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    original_url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    qr_filename: Mapped[str] = mapped_column(String(64), nullable=False)
    click_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    clicks: Mapped[list["ClickEvent"]] = relationship(
        "ClickEvent",
        back_populates="short_url",
        cascade="all, delete-orphan",
        order_by="ClickEvent.clicked_at.desc()",
    )


class ClickEvent(Base):
    __tablename__ = "click_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    short_url_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("short_urls.id", ondelete="CASCADE"), index=True, nullable=False
    )
    clicked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(300), nullable=True)
    referer: Mapped[str | None] = mapped_column(String(300), nullable=True)
    device_type: Mapped[str] = mapped_column(String(32), default="Masaüstü", nullable=False)

    short_url: Mapped["ShortURL"] = relationship("ShortURL", back_populates="clicks")

"""User interaction models: UserSettings."""

from sqlalchemy import ARRAY, Boolean, Column, String, text

from .base import Base, TimestampMixin


class UserSettings(Base, TimestampMixin):
    """Per-user typed settings (one row per user)."""

    __tablename__ = "user_settings"

    user_id = Column(String, primary_key=True)
    tutorial_completed = Column(Boolean, nullable=False, server_default=text("false"))
    reading_language_qids = Column(ARRAY(String), nullable=True)

"""Sources API endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..archiving import archive_storage
from ..database import get_db_session
from ..models import Source
from .auth import User, get_current_user

router = APIRouter()


@router.get("/{source_id}.html")
async def get_source_html(
    source_id: str,
    db: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """Get source HTML content explicitly."""
    try:
        source_uuid = UUID(source_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid source ID format",
        )

    path = db.scalar(select(Source.standalone_html).where(Source.id == source_uuid))
    if not path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Source not found"
        )

    try:
        content = await archive_storage().read_artifact(path)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Source not found"
        ) from exc
    return HTMLResponse(content=content, headers={"Content-Security-Policy": "sandbox"})

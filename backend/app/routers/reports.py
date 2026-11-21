"""Report access. Both partners receive the same joint report."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session as DbSession

from ..db import get_db
from ..deps import get_current_profile
from ..models import Profile, Report
from ..services.reports import report_view

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("")
def list_reports(
    room_id: int | None = None,
    profile: Profile = Depends(get_current_profile),
    db: DbSession = Depends(get_db),
):
    query = db.query(Report).filter(Report.couple_id == profile.couple_id)
    if room_id is not None:
        query = query.filter(Report.room_id == room_id)
    reports = query.order_by(Report.id.desc()).limit(50).all()
    return {"reports": [report_view(db, report) for report in reports]}


@router.get("/{report_id}")
def get_report(
    report_id: int,
    profile: Profile = Depends(get_current_profile),
    db: DbSession = Depends(get_db),
):
    report = db.get(Report, report_id)
    if report is None or report.couple_id != profile.couple_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
    return {"report": report_view(db, report)}

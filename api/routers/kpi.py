from typing import Literal

from fastapi import APIRouter, Depends, Query

from ..auth import require_login
from ..db import get_conn
from ..services import kpi

router = APIRouter(prefix="/api", tags=["KPI"], dependencies=[Depends(require_login)])


@router.get("/kpi")
def get_kpi(
    member: Literal["전체", "조합원", "비조합원"] = "전체",
    year: str = Query("전체", pattern=r"^(전체|\d{4})$"),
    gender: Literal["거세", "암"] = "거세",
    conn=Depends(get_conn),
):
    """농가 컨설팅 KPI 보고서 데이터 (활동·성적 전국비교·전후개선·수익성)."""
    return kpi.build(conn, member=member, year=year, gender=gender)

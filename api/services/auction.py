"""성별·등급별 경락단가 — 2020년부터의 연·월 평균(api/auction_prices.json)과, 그 파일 뒤의 달만 실행 중에 받는 값 (2026-12-28).

어느 값을 쓰나(조합 실제 수취 단가 381두와 대조):
- 거세우: 음성공판장(조합 거세우가 주로 가는 곳). 전국 거세 평균과 거의 같다.
- 암소: 전국. 음성공판장 암소 평균은 실제 수취보다 약 15% 낮았고, 전국 암소 평균은 약 3% 차이였다.
"""
import importlib.util
import json
import logging
import time
from datetime import date
from functools import lru_cache
from pathlib import Path

from . import ekape

log = logging.getLogger("consulting.auction")

ROOT = Path(__file__).resolve().parents[2]
FILE = ROOT / "api" / "auction_prices.json"
GRADE_KEYS = ("1++", "1+", "1", "2", "3", "등외")
SEX_KEY = {"거세": "거세", "암": "암"}
_live: dict = {}                       # {(기간, 성별): (받은 시각, {등급: [...]} 또는 None)}


@lru_cache(maxsize=1)
def _file() -> dict:
    return json.loads(FILE.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _builder():
    spec = importlib.util.spec_from_file_location("build_auction_prices", ROOT / "tools" / "build_auction_prices.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _bounds(period: str) -> tuple[str, str]:
    import calendar
    if len(period) == 4:
        return f"{period}0101", f"{period}1231"
    y, m = int(period[:4]), int(period[5:7])
    return f"{y}{m:02d}01", f"{y}{m:02d}{calendar.monthrange(y, m)[1]}"


def _rows(period: str, sex: str) -> dict:
    """{등급: [음성 단가, 음성 두수, 전국 단가, 전국 두수]}. 파일을 만든 달(해)부터는 새로 받고 하루 동안 기억한다(실패는 1시간)."""
    data = _file()
    saved = data["periods"].get(period, {}).get(sex) or {}
    if period < data["as_of"][:len(period)] or period > date.today().isoformat()[:len(period)]:
        return saved
    key = ekape.api_key()
    if not key:
        return saved
    hit = _live.get((period, sex))
    if hit and time.time() - hit[0] < (86400 if hit[1] else 3600):
        return hit[1] or saved
    try:
        got = _builder().fetch(*_bounds(period), sex, key) or None
    except Exception as e:             # noqa: BLE001
        log.warning("경락단가 새로 받기 실패 %s %s: %s", period, sex, e)
        got = None
    _live[(period, sex)] = (time.time(), got)
    return got or saved


def _pick(rows: dict, sex: str, national: bool = False) -> dict:
    """{등급: 원/kg}. 두수가 0 인 등급은 뺀다."""
    i = 2 if national or sex == "암" else 0
    return {g: float(v[i]) for g, v in rows.items() if v[i + 1] > 0 and v[i] > 0}


def year_table(year: int | None, gender: str) -> tuple[dict, str]:
    """(등급별 단가, 근거 문구). 그 해 값이 없으면 가장 가까운 해."""
    sex = SEX_KEY.get(gender, "거세")
    years = sorted(int(p) for p, v in _file()["periods"].items() if len(p) == 4 and v.get(sex))
    y = min(max(year or years[-1], years[0]), date.today().year)
    rows = _rows(str(y), sex)
    while not rows and y > years[0]:
        y -= 1
        rows = _rows(str(y), sex)
    where = "전국" if sex == "암" else "음성공판장"
    name = "암소" if sex == "암" else "거세우"
    return ({g: p for g, p in _pick(rows, sex).items() if g in GRADE_KEYS},
            f"{where} {name} {y}년 육질등급별 평균 경락단가 (축평원)")


def month_price(period: str, gender: str, grade: str | None) -> float | None:
    """그 달 전국 같은 성별·같은 등급의 평균 단가(원/kg). grade 가 D·없음이면 등외, '평균'이면 전 등급."""
    sex = SEX_KEY.get(gender)
    if sex is None or len(period) != 7:
        return None
    g = "등외" if grade in ("D", None, "") else grade
    return _pick(_rows(period, sex), sex, national=True).get(g)

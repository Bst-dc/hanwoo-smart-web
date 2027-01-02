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
    closed = len(period) == 7 and period < date.today().isoformat()[:7]       # 이미 끝난 달: 한 번 받은 값은 다시 바뀌지 않는다
    if hit and (hit[1] and closed or time.time() - hit[0] < (86400 if hit[1] else 3600)):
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


ROLL_MONTHS = 12         # 올해·기본 화면 단가표: 직전에 끝난 12개월 (2027-01 토론 결정 — 1~3월 며칠치 표·4월 1일 급변을 없앤다)
ROLL_WIDE = 24           # 12개월 두수가 적은 등급은 24개월로 넓힌다
ROLL_MIN_HEADS = 30


def _months_back(end: str, n: int) -> list[str]:
    """end('YYYY-MM')를 포함해 거슬러 n 개월, 오래된 달부터."""
    y, m = int(end[:4]), int(end[5:7])
    out = []
    for _ in range(n):
        out.append(f"{y}-{m:02d}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out[::-1]


def rolling_table(gender: str, today: date | None = None) -> tuple[dict, str]:
    """(등급별 단가, 근거 문구) — 직전에 끝난 12개월의 등급별 두수 가중평균. 한 표를 한 화면·리포트의 모든 소에 쓴다.
    거세는 음성공판장, 암소는 전국. 12개월 두수가 30두 미만인 등급은 24개월로, 그래도 모자라면(거세) 같은 24개월 전국 값으로 채운다.
    받지 못한 달은 빼고 근거 문구에 적는다. 한 달도 없으면 작년 연평균(year_table)."""
    sex = SEX_KEY.get(gender, "거세")
    today = today or date.today()
    last = f"{today.year - 1}-12" if today.month == 1 else f"{today.year}-{today.month - 1:02d}"
    wide = _months_back(last, ROLL_WIDE)
    rows = {p: _rows(p, sex) for p in wide}
    near = wide[-ROLL_MONTHS:]
    i = 2 if sex == "암" else 0

    def pooled(months, idx):
        acc = {}
        for p in months:
            for g, v in (rows[p] or {}).items():
                if g in GRADE_KEYS and v[idx + 1] > 0 and v[idx] > 0:
                    s, n = acc.get(g, (0.0, 0))
                    acc[g] = (s + float(v[idx]) * v[idx + 1], n + v[idx + 1])
        return acc

    short, long_, nat_long = pooled(near, i), pooled(wide, i), pooled(wide, 2)
    if not short:
        return year_table(today.year - 1, gender)
    table, widened, national_fill = {}, [], []
    for g in GRADE_KEYS:
        s, n = short.get(g, (0.0, 0))
        if n >= ROLL_MIN_HEADS:
            table[g] = s / n
            continue
        s, n = long_.get(g, (0.0, 0))
        if n >= ROLL_MIN_HEADS or (n and i == 2):
            table[g] = s / n
            widened.append(g)
            continue
        s, n = nat_long.get(g, (0.0, 0))
        if n:
            table[g] = s / n
            national_fill.append(g)
    missing = [p for p in near if not rows[p]]
    where = "전국" if sex == "암" else "음성공판장"
    name = "암소" if sex == "암" else "거세우"
    basis = f"{where} {name} 최근 12개월({near[0]}~{near[-1]}) 육질등급별 평균 경락단가 (축평원)"
    if widened:
        basis += f" · {'·'.join(widened)}등급은 두수가 적어 24개월"
    if national_fill:
        basis += f" · {'·'.join(national_fill)}등급은 전국 값"
    if missing:
        basis += f" · 단가를 받지 못한 달 {', '.join(missing)} 제외"
    return {g: round(p) for g, p in table.items()}, basis


def table_for(year: int | None, gender: str, today: date | None = None) -> tuple[dict, str]:
    """화면·리포트가 쓰는 단가표 고르기(2027-01 토론 결정): 연도를 고르지 않았거나 올해를 고르면 직전 12개월 표,
    끝난 해를 고르면 그 해 연평균."""
    today = today or date.today()
    if year and int(year) < today.year:
        return year_table(int(year), gender)
    return rolling_table(gender, today)


def month_price(period: str, gender: str, grade: str | None) -> float | None:
    """그 달 전국 같은 성별·같은 등급의 평균 단가(원/kg). grade 가 D·없음이면 등외, '평균'이면 전 등급."""
    sex = SEX_KEY.get(gender)
    if sex is None or len(period) != 7:
        return None
    g = "등외" if grade in ("D", None, "") else grade
    return _pick(_rows(period, sex), sex, national=True).get(g)

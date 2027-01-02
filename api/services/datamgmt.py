"""데이터 관리 · 백업, 신규 농가 등록 — 기존 앱 메뉴 5와 사이드바 '신규 농가 등록'과 같은 내용.

- 농가·출하성적·방문 이력: 표 미리보기와 CSV(엑셀에서 한글이 깨지지 않게 UTF-8 BOM) 내려받기. 열·파일 이름은 기존 앱과 같다.
- DB 전체 파일(.db): Supabase 면 hanwoo 스키마를 SQLite 파일로 떠서, 로컬이면 파일 그대로.
- 신규 농가: 이름이나 조합원번호가 기존 농가와 정확히 같으면 확인을 받는다 (같은 농가가 둘로 쪼개지면
  출하성적과 조사표가 서로 연결되지 않는다). 조합원번호를 비우면 기존 앱처럼 F + 숫자 4자리를 붙인다.
"""
import json
import logging
import os
import tempfile
from datetime import datetime

import pandas as pd

from .. import config, db

log = logging.getLogger("consulting.datamgmt")

FARM_COLS = "id AS 농가ID, farm_code, farm_name, owner_name, region, breeding_type, total_heads, created_at"
SHIP_COLS = "s.animal_no, f.farm_name, s.gender, s.slaughter_date, s.carcass_weight, s.grade_quality, s.grade_yield, s.bms, s.backfat, s.ribeye"
VISIT_COLS = ("v.id AS 방문ID, v.farm_id AS 농가ID, f.farm_name, v.visit_number, v.visit_date, v.consultant_name, "
              "s.consult_notes, s.consultant_memo, s.facility_info, s.feed_info")
REPORT_COLS = "r.id AS 리포트ID, v.farm_id AS 농가ID, f.farm_name, v.visit_date, r.report_type, r.report_mode, r.created_at"
BREEDING_TYPES = ["비육우", "일관사육", "번식우"]


def _sql(kind: str, farm_id: int | None) -> tuple[str, tuple]:
    where_f, where_v = ("WHERE id = ?", "WHERE v.farm_id = ?") if farm_id else ("", "")
    p = (farm_id,) if farm_id else ()
    return {
        "farms": (f"SELECT {FARM_COLS} FROM farms {where_f}", p),
        "shipments": (f"SELECT {SHIP_COLS} FROM shipment_records s JOIN farms f ON s.farm_id = f.id "
                      f"{'WHERE s.farm_id = ?' if farm_id else ''} ORDER BY s.slaughter_date DESC", p),
        "visits": (f"SELECT {VISIT_COLS} FROM visits v JOIN farms f ON v.farm_id = f.id LEFT JOIN field_surveys s ON s.visit_id = v.id "
                   f"{where_v} ORDER BY v.visit_date DESC", p),
        "reports": (f"SELECT {REPORT_COLS} FROM ai_reports r JOIN visits v ON r.visit_id = v.id JOIN farms f ON v.farm_id = f.id "
                    f"{where_v} ORDER BY r.created_at DESC", p),
    }[kind]


def frame(conn, kind: str, farm_id: int | None) -> pd.DataFrame:
    sql, p = _sql(kind, farm_id)
    cur = conn.execute(sql, p)
    return pd.DataFrame([tuple(r) for r in cur.fetchall()], columns=[c[0] for c in cur.description])


CSV_NAMES = {"farms": "농가목록_DB.csv", "shipments": "출하성적_전체_DB.csv", "visits": "현장방문이력_전체_DB.csv"}


def _with_survey(conn, df: pd.DataFrame) -> pd.DataFrame:
    """방문이력에 조사표 내용을 한 칸씩 붙인다(예전에는 옛 앱의 네 칸만 나가 새 조사 내용이 빠졌다)."""
    from . import report_data, surveys
    data = {}
    for vid, text in conn.execute("SELECT visit_id, survey_data FROM field_surveys WHERE survey_data IS NOT NULL").fetchall():
        try:
            d = json.loads(text)
        except (TypeError, ValueError):
            continue
        data[vid] = d if isinstance(d, dict) else {}
    rows = [data.get(v, {}) for v in df["방문ID"]]
    # 옛 양식의 0·기본값은 surveys.interpret 로 읽는다(2027-01): 미조사 0 은 빈칸, 옛 기본값은 따로 표시
    infos = [surveys.interpret(r) for r in rows]
    rows = [{k: (None if k in i["unknown"] else v) for k, v in r.items()} for r, i in zip(rows, infos)]
    cols = {"조사 옛 기록(미확인) 칸": ["·".join(report_data.SURVEY_FIELD_LABELS[k] for k in sorted(i["unchecked"])) or None for i in infos]}
    for k in surveys.FIELDS:
        if k == "feed_matrix":
            for st in surveys.FEED_STAGES:
                for row in surveys.FEED_ROWS:
                    cols[f"사료 {st} {row}"] = [((r.get(k) or {}).get(st) or {}).get(row) for r in rows]
        else:
            cols[f"조사 {report_data.SURVEY_FIELD_LABELS[k]}"] = [r.get(k) for r in rows]
    return pd.concat([df, pd.DataFrame(cols, index=df.index, dtype=object)], axis=1)


def _csv_safe(v):
    """엑셀이 =, +, -, @ 로 시작하는 글자를 수식으로 실행하지 못하게 앞에 작은따옴표를 붙인다(수식 인젝션 방지)."""
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def csv_bytes(conn, kind: str, farm_id: int | None) -> bytes:
    df = _with_survey(conn, frame(conn, kind, farm_id)) if kind == "visits" else frame(conn, kind, farm_id)
    for c in df.columns:
        if df[c].dtype == object:
            df[c] = df[c].map(_csv_safe)
    return df.to_csv(index=False).encode("utf-8-sig")


def _jsonable(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    return v.item() if hasattr(v, "item") else v


def summary(conn, farm_id: int | None, preview: int = 30) -> dict:
    out = {}
    for kind in ("farms", "shipments", "visits", "reports"):
        df = frame(conn, kind, farm_id)
        if kind == "visits":                     # 긴 원본 글은 미리보기에서 줄인다
            for c in ("consult_notes", "consultant_memo", "facility_info", "feed_info"):
                df[c] = df[c].map(lambda s: (str(s)[:40] + "…") if isinstance(s, str) and len(s) > 40 else s)
        out[kind] = {"count": len(df), "columns": list(df.columns),
                     "rows": [[_jsonable(v) for v in row] for row in df.head(preview if kind != "reports" else len(df)).itertuples(index=False)]}
    return out


def db_file() -> tuple[bytes, str]:
    """DB 전체를 SQLite 파일 바이트로. (내용, 파일 이름)"""
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    name = f"consulting_{stamp}.db"
    if not db.using_supabase():
        return config.DB_PATH.read_bytes(), name
    fd, tmp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.remove(tmp)
    try:
        db.db_adapter.export_to_sqlite(db.db_schema.SCHEMA, tmp, db.db_schema.SQLITE_DDL, db.db_schema.TABLES)
        with open(tmp, "rb") as f:
            data = f.read()
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    log.info("DB 파일 만듦: %d bytes", len(data))
    return data, name


# ---------------------------------------------------------------- 신규 농가
class FarmError(ValueError):
    pass


def find_duplicate(conn, name: str, code: str) -> dict | None:
    name, code = name.strip(), code.strip()
    if not name and not code:
        return None
    for r in conn.execute("SELECT id, farm_name, owner_name, region, farm_code FROM farms ORDER BY id DESC").fetchall():
        if (name and (r[1] or "").strip() == name) or (code and (r[4] or "").strip() == code):
            return {"id": r[0], "name": r[1], "owner": r[2] or "", "region": r[3] or "", "code": r[4] or ""}
    return None


def create_farm(conn, d: dict, now: datetime | None = None) -> int:
    name = d["name"].strip()
    if not name:
        raise FarmError("농가명을 넣어주세요.")
    member_type = d.get("member_type", "조합원")
    # 번호를 비우면 자동 번호: 조합원 F+숫자, 비조합원 N+숫자 (비조합원은 조합원번호가 없는 게 정상)
    code = d.get("code", "").strip() or f"{'N' if member_type == '비조합원' else 'F'}{int((now or datetime.now()).timestamp()) % 10000}"
    try:
        new_id = conn.execute("""INSERT INTO farms (farm_code, farm_name, owner_name, region, breeding_type, total_heads, member_type)
                                 VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING id""",
                              (code, name, d.get("owner", "").strip(), d.get("region", "").strip(), d["breeding_type"], int(d["total_heads"]), member_type)).fetchone()[0]
        conn.commit()
    except Exception as e:
        conn.rollback()
        if "UNIQUE" in str(e).upper():
            raise FarmError(f"조합원번호 '{code}'가 이미 다른 농가에 등록되어 있어 저장하지 못했습니다. 별개의 농가라면 조합원번호를 다르게 넣어주세요.") from None
        raise
    log.info("신규 농가 등록: %s (id %s)", code, new_id)
    return new_id


def get_farm(conn, farm_id: int) -> dict | None:
    """농가 기본정보(수정 화면용): 농가명·주소·사육두수와 참고용 번호·대표자·지역."""
    r = conn.execute("SELECT id, farm_name, address, total_heads, farm_code, owner_name, region FROM farms WHERE id = ?", (farm_id,)).fetchone()
    if not r:
        return None
    return {"id": r[0], "name": r[1] or "", "address": r[2] or "", "total_heads": int(r[3] or 0), "code": r[4] or "", "owner": r[5] or "", "region": r[6] or ""}


def update_farm(conn, farm_id: int, d: dict) -> dict:
    """농가명·주소·사육두수(와 d 에 code 가 있으면 조합원번호)를 고친다. 출하성적·조사표는 농가 ID 로 이어져 있어 이름·번호를 바꿔도 그대로다.
    같은 이름의 다른 농가가 있으면 confirm_duplicate 가 없는 한 막는다. 조합원번호는 다른 농가와 겹치면 언제나 막는다(UNIQUE).
    code 키가 없거나 None 이면 번호는 건드리지 않는다."""
    name = str(d.get("name", "")).strip()
    address = str(d.get("address", "")).strip()
    if not name:
        raise FarmError("농가명을 넣어주세요.")
    if len(name) > 60 or len(address) > 200:
        raise FarmError("농가명은 60자, 주소는 200자까지 쓸 수 있습니다.")
    try:
        heads = int(d.get("total_heads", 0))
    except (TypeError, ValueError):
        raise FarmError("사육두수는 숫자로 넣어주세요.") from None
    if not 0 <= heads <= 100000:
        raise FarmError("사육두수는 0 이상 100000 이하로 넣어주세요.")
    cur = conn.execute("SELECT farm_code FROM farms WHERE id = ?", (farm_id,)).fetchone()
    if not cur:
        raise FarmError("농가를 찾을 수 없습니다.")
    code = None                                    # None = 번호는 그대로
    if d.get("code") is not None:
        code = str(d["code"]).strip()
        if not code:
            raise FarmError("조합원번호는 비울 수 없습니다. 바꾸지 않으려면 원래 번호를 그대로 두세요.")
        if len(code) > 30:
            raise FarmError("조합원번호는 30자까지 쓸 수 있습니다.")
        if code == (cur[0] or ""):
            code = None                            # 같은 번호면 바꾸지 않는다
        else:
            other = conn.execute("SELECT id, farm_name FROM farms WHERE farm_code = ? AND id <> ?", (code, farm_id)).fetchone()
            if other:
                raise FarmError(f"조합원번호 '{code}'는 이미 다른 농가({other[1]})에 등록되어 있습니다.")
    if not d.get("confirm_duplicate"):
        other = conn.execute("SELECT id, farm_name, farm_code FROM farms WHERE farm_name = ? AND id <> ?", (name, farm_id)).fetchone()
        if other:
            raise FarmError(f"이미 같은 이름의 다른 농가가 있습니다: {other[1]} (조합원번호 {other[2] or '미입력'}).")
    try:
        if code is None:
            conn.execute("UPDATE farms SET farm_name = ?, address = ?, total_heads = ? WHERE id = ?", (name, address, heads, farm_id))
        else:
            conn.execute("UPDATE farms SET farm_name = ?, address = ?, total_heads = ?, farm_code = ? WHERE id = ?", (name, address, heads, code, farm_id))
        conn.commit()
    except Exception as e:
        conn.rollback()
        if code is not None and "UNIQUE" in str(e).upper():       # 위 확인과 저장 사이에 다른 곳에서 같은 번호를 쓴 경우
            raise FarmError(f"조합원번호 '{code}'는 이미 다른 농가에 등록되어 있습니다.") from None
        raise
    log.info("농가 정보 수정: id %s%s", farm_id, " (조합원번호 변경)" if code is not None else "")
    return get_farm(conn, farm_id)


def region_from_surveys(conn) -> dict:
    """기존 앱처럼 농가 지역은 조사표에 적힌 가장 최근(조사일 기준) 지역으로 보여 준다. {농가ID: 지역}"""
    import json
    out = {}
    for fid, s in conn.execute("""SELECT v.farm_id, fs.survey_data FROM visits v JOIN field_surveys fs ON v.id = fs.visit_id
                                  WHERE fs.survey_data IS NOT NULL ORDER BY v.visit_date ASC""").fetchall():
        try:
            d = json.loads(s)
        except (TypeError, ValueError):
            continue
        if isinstance(d, dict) and d.get("region"):
            out[fid] = d["region"]
    return out

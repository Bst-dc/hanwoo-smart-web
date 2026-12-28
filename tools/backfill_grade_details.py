"""이미 저장된 소의 판정 항목(성숙도·육색·지방색·조직감·육량지수·도축장)을 축평원에서 다시 받아 빈칸만 채운다.

consulting-next 컨테이너 안에서 실행한다. 다른 칸(도체중·등급·단가 등)은 절대 바꾸지 않고, 이미 채워진 소는 건너뛴다.
중간에 멈춰도 다시 실행하면 남은 소부터 이어 간다. 축평원에 부담을 주지 않게 50두씩 받는다.

  미리보기:  python -m tools.backfill_grade_details
  채우기:    python -m tools.backfill_grade_details --apply [--gender 암] [--limit 200]
"""
import argparse
import sys

from api import backup, db
from api.services import ekape
from api.services.shipment_input import grade_details

COLS = ("maturity", "meat_color", "fat_color", "texture", "yield_index", "abattoir")
CHUNK = 50


def targets(conn, gender=None, limit=None) -> list[str]:
    """성숙도가 빈 소. 나이 많은 암소부터(성숙도가 필요한 순서)."""
    sql = "SELECT animal_no FROM shipment_records WHERE maturity IS NULL" + (" AND gender = ?" if gender else "")
    sql += " ORDER BY CASE WHEN gender = '암' THEN 0 ELSE 1 END, month_age DESC, animal_no" + (f" LIMIT {int(limit)}" if limit else "")
    return [r[0] for r in conn.execute(sql, (gender,) if gender else ()).fetchall()]


def fill(conn, records: list[dict]) -> int:
    n = 0
    for r in records:
        if r.get("maturity") is None:
            continue
        cur = conn.execute(f"UPDATE shipment_records SET {', '.join(f'{c} = ?' for c in COLS)} WHERE animal_no = ? AND maturity IS NULL",
                           (*grade_details(r), r["animal_no"]))
        n += cur.rowcount
    conn.commit()
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="실제로 채운다 (없으면 대상 수만 보여 준다)")
    ap.add_argument("--gender", choices=["거세", "암", "수"])
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    if not db.using_supabase():
        sys.exit("운영 DB(Supabase)에 연결되어 있지 않습니다. consulting-next 컨테이너 안에서 실행하세요.")
    conn = db.connect()
    try:
        nos = targets(conn, a.gender, a.limit)
        print(f"채울 소 {len(nos)}두")
        if not a.apply or not nos:
            return
        key = ekape.api_key()
        if not key:
            sys.exit("축평원 API 키가 없습니다.")
        done = failed = 0
        for i in range(0, len(nos), CHUNK):
            found, bad = ekape.fetch_many(nos[i:i + CHUNK], key)
            done += fill(conn, found)
            failed += len(bad)
            print(f"{min(i + CHUNK, len(nos))}/{len(nos)} · 채움 {done} · 실패 {failed}", flush=True)
            if bad and not found:
                sys.exit("축평원이 응답하지 않아 멈춥니다. 나중에 다시 실행하면 이어서 채웁니다.")
        print("백업:", backup.run("판정 항목 채움")["message"])
    finally:
        conn.close()


if __name__ == "__main__":
    main()

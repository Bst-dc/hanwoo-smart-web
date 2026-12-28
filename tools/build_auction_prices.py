"""성별·등급별 경락단가(연도별·월별)를 축평원에서 받아 api/auction_prices.json 내용을 표준출력으로 낸다.

앱은 이 파일을 먼저 쓰고, 파일이 만들어진 뒤의 달만 실행 중에 새로 받는다(api/services/auction.py). 해가 바뀌면 한 번 다시 만든다.
축평원 키가 있는 consulting-next 컨테이너 안에서 실행한다:
  docker exec -i <컨테이너> python - < tools/build_auction_prices.py > api/auction_prices.json
값: {기간: {성별: {등급: [음성공판장 원/kg, 두수, 전국 원/kg, 두수]}}}. 공개 통계라 개인정보가 없다.
"""
import calendar
import json
import sys
import time
import xml.etree.ElementTree as ET
from datetime import date

from api.services import ekape

START = 2020
SEX = {"암": "025001", "거세": "025003"}
GRADES = {"1++": "1++", "1+": "1+", "1": "1", "2": "2", "3": "3", "D": "등외", "평균": "평균"}


def fetch(first: str, last: str, sex: str, key: str) -> dict:
    url = (f"{ekape.EKAPE_HOST}/openapi-data/service/user/grade/auct/cattle"
           f"?startYmd={first}&endYmd={last}&qgradeYn=Y&sexCd={SEX[sex]}&ServiceKey={key}")
    for wait in (3, 8, 20, 0):
        try:
            root = ET.fromstring(ekape._http_get(url, timeout=25))
            break
        except Exception as e:      # noqa: BLE001 - 키가 든 주소는 찍지 않는다
            if not wait:
                raise RuntimeError(f"{first}~{last} {sex}: {type(e).__name__}") from None
            time.sleep(wait)
    out = {}
    for i in root.findall(".//item"):
        g = GRADES.get(i.findtext("gradeNm"))
        if g is None or i.findtext("judgeSexNm") != sex:      # 성별 조건이 안 먹은 응답(전체)은 쓰지 않는다
            continue
        n = [int(float(i.findtext(t) or 0)) for t in ("c_0905Amt", "c_0905Cnt", "CTotAmt", "CTotCnt")]
        out[g] = n
    return out


def main():
    key, today = ekape.api_key(), date.today()
    if not key:
        sys.exit("축평원 API 키가 없습니다.")
    periods = {}
    for y in range(START, today.year + 1):
        spans = [(str(y), f"{y}0101", f"{y}1231")]
        spans += [(f"{y}-{m:02d}", f"{y}{m:02d}01", f"{y}{m:02d}{calendar.monthrange(y, m)[1]}")
                  for m in range(1, 13) if (y, m) <= (today.year, today.month)]
        for name, a, b in spans:
            periods[name] = {}
            for sex in SEX:
                periods[name][sex] = fetch(a, b, sex, key)
                time.sleep(0.3)
        print(y, "받음", file=sys.stderr, flush=True)
    print(json.dumps({"as_of": today.isoformat(), "periods": periods}, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()

"""축평원(eKAPE) 도체 등급판정 조회 — 기존 앱 fetch_cattle_grade() 와 같은 두 번 호출.

이력번호 → 등급판정 확인서번호(issueNo)·발급일 → 그 확인서의 도체 성적(item).
기존 앱은 두 번째 조회에 발급일을 빠뜨려, 번호가 다시 쓰인 오래된 소는 다른 소의 성적을 받아 왔다 (2026-10 고침).
기존 앱은 실패 이유를 모두 None 으로 뭉갰는데, 여기서는 어떤 번호가 왜 안 됐는지 화면에 알려 준다.
"""
import logging
import math
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

from .. import config

log = logging.getLogger("consulting.ekape")

BASE = "http://data.ekape.or.kr/openapi-data/service/user/grade/confirm"
TIMEOUT = 10          # 요청 하나당 초 (기존 앱은 6초였는데 시간 초과가 잦아 늘렸다)
WORKERS = 2           # 동시에 묻는 수. 축평원이 몰리는 요청을 막거나 느려지지 않도록 작게 둔다
INTERVAL = 0.3        # 요청을 시작하는 간격(초). 동시 요청이 2개여도 이 간격 아래로는 보내지 않는다
RETRY_ROUNDS = 2      # 연결 실패(시간 초과 등)한 개체를 다시 조회하는 횟수
RETRY_WAIT = 3        # 다시 조회하기 전에 기다리는 초 (1회차 3초, 2회차 6초)
BREAKER = 6           # 한 차례에서 성공 없이 연달아 이만큼 연결 실패하면 서버가 내려간 것으로 보고 그 차례를 끊는다
CONN_FAIL = "축평원 연결 실패"
MAX_LOOKUP = 200      # 한 번에 조회할 수 있는 최대 두수 (휴대폰에서 너무 오래 기다리지 않게)


def api_key() -> str:
    return config.secret("EKAPE_API_KEY")


def normalize_animal_no(value) -> str:
    """기존 앱과 같은 규칙: 띄어쓰기·'-' 를 없애고, 엑셀이 숫자로 읽어 떨어진 앞자리 0 을 12자리로 되살린다."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    s = re.sub(r"[\s\-]", "", str(value))
    if re.fullmatch(r"\d+\.0+", s):
        s = s.split(".")[0]
    if s.isdigit() and len(s) < 12:
        s = s.zfill(12)
    return s


def split_input(text: str) -> tuple[list[str], int]:
    """입력 칸의 글을 이력번호 목록으로. 기존 앱처럼 쉼표·줄바꿈으로 나누고 8자 미만 줄은 버린다.
    같은 번호를 두 번 적었으면 한 번만 묻는다. 반환: (번호 목록, 겹쳐서 뺀 수)"""
    raw = [s.strip() for s in (text or "").replace(",", "\n").split("\n") if len(s.strip()) >= 8]
    seen, out = set(), []
    for s in raw:
        n = normalize_animal_no(s)
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out, len(raw) - len(out)


def _to_f(v):
    try:
        return float(v) if v else None
    except (TypeError, ValueError):
        return None


def _text(node, tag) -> str:
    n = node.find(tag)
    return (n.text or "").strip() if n is not None else ""


def parse_issue(xml_text: str, animal_no: str) -> dict | None:
    """이력번호 조회 XML → 확인서 {issue_no, issue_date, abatt_date}. 없으면 None.

    확인서 번호(예: 0905-50642)는 몇 년 뒤 다른 소에게 다시 쓰인다. 그래서 다음 조회에 발급일을 같이 보내야
    이 소의 성적이 나온다 (번호만 보내면 가장 최근에 그 번호로 발급된 다른 소가 나온다 — 2026-10 확인).
    """
    items = ET.fromstring(xml_text).findall(".//item")
    mine = [i for i in items if normalize_animal_no(_text(i, "animalNo")) == animal_no] or items
    for it in mine:
        if _text(it, "issueNo"):
            return {"issue_no": _text(it, "issueNo"), "issue_date": _text(it, "issueDate"), "abatt_date": _text(it, "abattDate")}
    return None


def cattle_no(xml_text: str) -> str:
    """확인서 성적 XML 의 이력번호(cattleNo). 없으면 빈 문자열."""
    item = ET.fromstring(xml_text).find(".//item")
    return normalize_animal_no(_text(item, "cattleNo")) if item is not None else ""


def parse_grade(xml_text: str, animal_no: str) -> dict | None:
    """확인서 성적 XML → 기존 앱과 같은 키의 dict. item 이 없으면 None."""
    item = ET.fromstring(xml_text).find(".//item")
    if item is None:
        return None

    def get_t(tag):
        n = item.find(tag)
        return n.text if n is not None else None

    # judgeSexNm: "거세" / "암" / "수" — DB 의 gender 값과 같은 표기로 맞춘다
    sex_nm = (get_t("judgeSexNm") or "").strip()
    gender = "거세" if "거세" in sex_nm else ("암" if "암" in sex_nm else ("수" if "수" in sex_nm else None))
    return {
        "animal_no": animal_no,
        "gender": gender,
        "costAmt": _to_f(get_t("costAmt")),
        "carcass_weight": _to_f(get_t("weight")),
        "grade_quality": get_t("qgrade"),
        "grade_yield": get_t("wgrade"),
        "bms": _to_f(get_t("insfat")),
        "backfat": _to_f(get_t("backfat")),
        "ribeye": _to_f(get_t("rea")),
        "month_age": _to_f(get_t("birthmonth")),
        # abattDate=도축일자, judgeDate=등급판정일(도축 다음날)
        # 등급이 낮아진 까닭을 설명할 판정 항목 (2026-12-28)
        "maturity": _to_f(get_t("growth")), "meat_color": _to_f(get_t("yuksak")), "fat_color": _to_f(get_t("fatsak")),
        "texture": _to_f(get_t("tissue")), "yield_index": _to_f(get_t("windex")), "abattoir": get_t("abattNm"),
        "slaughter_date": get_t("abattDate") or get_t("judgeDate"),
    }


EKAPE_HOST = "http://data.ekape.or.kr"


def relay() -> tuple[str, str] | None:
    """Cloudflare Worker 중계 (deploy/ekape-relay). 집 미니PC IP 에서 축평원 연결이 자주 막혀(2026-12) 이 길로 돌린다.
    EKAPE_RELAY_URL·EKAPE_RELAY_SECRET 이 둘 다 있을 때만 쓴다. 없으면 예전처럼 직접 부른다."""
    url, secret = config.secret("EKAPE_RELAY_URL").rstrip("/"), config.secret("EKAPE_RELAY_SECRET")
    return (url, secret) if url and secret else None


def _open(req, timeout) -> str:
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8")


def _http_get(url: str, timeout: float = TIMEOUT) -> str:
    """축평원 주소를 받아 응답 글을 돌려준다. 중계가 설정돼 있으면 중계를 거친다.
    - 중계가 '축평원 응답 없음'(504)을 주면 축평원이 내려간 것이라 시간 초과로 본다 (직접 다시 묻지 않는다).
    - 중계 자체가 고장(연결 안 됨·403 등)이면 경고를 남기고 직접 부른다 — 중계가 망가져도 조회가 예전만큼은 된다."""
    r = relay()
    if r and url.startswith(EKAPE_HOST):
        req = urllib.request.Request(r[0] + url[len(EKAPE_HOST):],
                                     headers={"X-Relay-Secret": r[1], "User-Agent": "hanwoo-consulting"})
        try:
            return _open(req, timeout)
        except urllib.error.HTTPError as e:
            if e.code == 504:
                raise TimeoutError("축평원 응답 없음 (중계)") from None
            log.warning("축평원 중계 오류 HTTP %s — 직접 조회로 넘어감", e.code)
        except Exception as e:                   # 중계까지 못 감 — 키가 든 주소는 기록하지 않는다
            log.warning("축평원 중계 연결 실패 (%s) — 직접 조회로 넘어감", type(e).__name__)
    return _open(url, timeout)


def fetch_one(animal_no: str, key: str, get=_http_get) -> tuple[dict | None, str]:
    """반환: (성적 또는 None, 실패 이유). get 은 시험에서 가짜로 바꿔 끼운다."""
    q = urllib.parse.quote
    try:
        issue = parse_issue(get(f"{BASE}/issueNo?animalNo={q(animal_no)}&ServiceKey={key}"), animal_no)
        if not issue:
            return None, "등급판정 기록 없음 (번호 확인 또는 아직 판정 전)"
        xml = get(f"{BASE}/cattle?issueNo={q(issue['issue_no'])}&issueDate={q(issue['issue_date'])}&ServiceKey={key}")
        rec = parse_grade(xml, animal_no)
        if rec is None:
            return None, "확인서에 성적이 없음"
        # 받은 성적이 정말 이 소의 것인지 대조한다 (다른 소 성적이 저장되는 것을 막는다)
        got = cattle_no(xml)
        if (got and got != animal_no) or (issue["abatt_date"] and rec["slaughter_date"] and issue["abatt_date"] != rec["slaughter_date"]):
            log.warning("축평원 성적이 다른 소의 것: %s… (확인서 %s)", animal_no[:5], issue["issue_no"])
            return None, "축평원이 다른 소의 성적을 돌려줌 (저장하지 않음)"
        return rec, ""
    except ET.ParseError:
        log.warning("축평원 응답을 읽지 못함: %s…", animal_no[:5])
        return None, "축평원 응답 형식 오류 (API 키를 확인하세요)"
    except Exception as e:                       # 통신 오류·시간 초과 등
        log.warning("축평원 조회 실패 %s…: %s", animal_no[:5], e)
        return None, f"축평원 연결 실패 ({type(e).__name__})"


def is_connection_failure(reason: str) -> bool:
    """통신 오류·시간 초과로 못 받은 경우(다시 물어볼 만한 것). 기록 없음·형식 오류 같은 확정 실패는 아니다."""
    return reason.startswith(CONN_FAIL)


def _paced(get, interval, sleep):
    """요청을 시작하는 시각을 interval 초 간격으로 벌려 주는 get (스레드가 여러 개여도 전체 기준)."""
    lock = threading.Lock()
    nxt = [0.0]

    def paced(url):
        if interval > 0:
            with lock:
                now = time.monotonic()
                wait = max(0.0, nxt[0] - now)
                nxt[0] = max(now, nxt[0]) + interval
            if wait:
                sleep(wait)
        return get(url)
    return paced


def _round(animal_nos, key, get):
    """한 차례 조회. 반환: ([(성적|None, 이유)...], 중단 여부). 성공 없이 연결 실패만 BREAKER 번 이어지면 나머지는 묻지 않고 끊는다."""
    lock = threading.Lock()
    state = {"streak": 0, "ok": 0, "stop": False}

    def one(n):
        if state["stop"]:
            return None, f"{CONN_FAIL} (서버 응답 없음)"
        rec, why = fetch_one(n, key, get)
        with lock:
            if why and is_connection_failure(why):
                state["streak"] += 1
                if state["streak"] >= BREAKER and state["ok"] == 0:
                    state["stop"] = True
            else:
                state["streak"] = 0
                state["ok"] += 1             # 기록 없음 같은 확정 답도 서버가 살아 있다는 뜻이다
        return rec, why

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        out = list(pool.map(one, animal_nos))
    return out, state["stop"]


def fetch_many(animal_nos: list[str], key: str, get=_http_get, sleep=time.sleep, interval=None) -> tuple[list[dict], list[dict]]:
    """여러 두를 천천히(간격을 두고) 조회하고, 연결 실패한 개체는 잠시 뒤 다시 조회한다.
    반환: (성공 성적 목록, [{animal_no, reason}] 실패 목록) — 둘 다 입력 순서를 지킨다. sleep·interval 은 시험에서 바꿔 끼운다."""
    paced = _paced(get, INTERVAL if interval is None else interval, sleep)
    results: list = [None] * len(animal_nos)
    pending = list(range(len(animal_nos)))
    retries = 0
    for attempt in range(RETRY_ROUNDS + 1):
        if attempt:
            sleep(RETRY_WAIT * attempt)
        out, stopped = _round([animal_nos[i] for i in pending], key, paced)
        retries = attempt                      # 첫 차례(0)는 재조회가 아니다
        for i, res in zip(pending, out):
            results[i] = res
        pending = [i for i in pending if results[i][0] is None and is_connection_failure(results[i][1])]
        if not pending or stopped:             # 다 됐거나, 서버가 통째로 응답하지 않으면 더 기다리지 않는다
            break
        log.info("축평원 연결 실패 %d두 — %d초 뒤 다시 조회 (%d/%d회)", len(pending), RETRY_WAIT * (attempt + 1), attempt + 1, RETRY_ROUNDS)
    results = [(r, why + (f" · {retries}회 다시 조회해도 실패" if retries and not r and is_connection_failure(why) else ""))
               for r, why in results]
    found = [r for r, _ in results if r]
    failed = [{"animal_no": n, "reason": why} for n, (r, why) in zip(animal_nos, results) if not r]
    log.info("축평원 조회 %d두: 성공 %d, 실패 %d (다시 조회 %d회)", len(animal_nos), len(found), len(failed), retries)
    return found, failed

"""AI 컨설팅 리포트 — 프롬프트·전문자료·Claude 호출·백그라운드 작업·저장.

프롬프트 문구, 모델(claude-sonnet-5), max_tokens(32000), 전문자료 캐시(1시간) 설정은 기존 앱 generate_claude_report 와 같다.
기존 앱과 다르게 한 곳: 생성을 서버의 백그라운드 작업으로 돌린다. 휴대폰 화면이 꺼지거나 앱을 닫아도
서버에서 끝까지 만들어 저장하고, 화면은 몇 초마다 진행 상황을 받아 간다.
저장 규칙(기존 앱과 같음): 끝까지 완성된 리포트만, 농가의 마지막 방문에, 방식(전문/일반)마다 하나씩 덮어쓴다.
"""
import html
import json
import logging
import re
import threading
import time
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone

import markdown as md_lib

from .. import backup, config, db, national_stats
from . import feed_program, report_data

log = logging.getLogger("consulting.ai_report")

MODEL = "claude-sonnet-5"
MAX_TOKENS = 32000
KNOWLEDGE_DIR = config.BASE_DIR / "knowledge"


class ReportError(Exception):
    """리포트를 만들지 못함. 오류 문구가 리포트 본문으로 저장되지 않게 예외로 알린다."""


def api_key() -> str:
    return config.secret("ANTHROPIC_API_KEY")


# ---------------------------------------------------------------- 전문자료
# 전문자료(knowledge/*.md)는 꼭 있어야 하고, 컨설턴트 노트(한우노트/ 옵시디언 보관함)는 있으면 덧붙인다.
# 노트는 옵시디언에서 고치면 다음 리포트부터 반영되도록 KB_TTL 마다 다시 읽는다.
NOTES_DIR = config.BASE_DIR / "한우노트"
# 컨설팅실무/ 는 사람이 보고서 쓸 때 보는 서식·체크리스트라, 넣으면 리포트 7단 구성과 지시가 부딪친다.
NOTES_SKIP_DIRS = {"템플릿", ".obsidian", "컨설팅실무"}
KB_TTL = 600
KB_RETRY = 60            # 다시 읽다 실패하면 이만큼(초) 지난 뒤에 다시 시도한다 (매 요청마다 GitHub 를 두드리지 않게)
_kb = {"text": None, "notes_text": "", "at": 0.0, "notes": {}}
_kb_lock = threading.Lock()          # _kb 를 읽고 쓰는 짧은 순간만 잡는다 (네트워크 호출 중에는 잡지 않는다)
_kb_refresh_lock = threading.Lock()  # GitHub 에서 다시 읽는 일은 한 번에 하나만


def _github_fetch():
    token = config.secret("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("GITHUB_TOKEN 없음")
    repo = config.secret("GITHUB_REPO", "Bst-dc/hanwoo-smart-consulting")
    branch = config.secret("GITHUB_BRANCH", "main")
    headers = {"Authorization": f"Bearer {token}", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "hanwoo-consulting-app"}

    def contents(path, accept):
        url = f"https://api.github.com/repos/{repo}/contents/{urllib.parse.quote(path)}?ref={urllib.parse.quote(branch)}"
        with urllib.request.urlopen(urllib.request.Request(url, headers={**headers, "Accept": accept}), timeout=20) as r:
            return r.read()

    def tree():
        url = f"https://api.github.com/repos/{repo}/git/trees/{urllib.parse.quote(branch)}?recursive=1"
        with urllib.request.urlopen(urllib.request.Request(url, headers={**headers, "Accept": "application/vnd.github+json"}), timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))["tree"]
    return contents, tree


def _remote_knowledge() -> dict:
    get, _ = _github_fetch()
    listing = json.loads(get("knowledge", "application/vnd.github+json").decode("utf-8"))
    names = [i["name"] for i in listing if i.get("type") == "file" and i["name"].endswith(".md")]
    if not names:
        raise RuntimeError("비공개 저장소에 knowledge/*.md 가 없음")
    return {n: get(f"knowledge/{n}", "application/vnd.github.raw").decode("utf-8") for n in names}


def _is_note(rel: str) -> bool:
    """보관함 안 상대경로(예: '성적해석/BMS 하락 원인.md')가 리포트 근거로 쓸 노트인가. 템플릿·시작하기 색인은 뺀다."""
    parts = rel.split("/")
    return rel.endswith(".md") and not (set(parts[:-1]) & NOTES_SKIP_DIRS) and not parts[-1].startswith("00_")


def _local_notes() -> dict:
    return {r: p.read_text(encoding="utf-8") for p in NOTES_DIR.rglob("*.md")
            if _is_note(r := p.relative_to(NOTES_DIR).as_posix())}


def _remote_notes() -> dict:
    get, tree = _github_fetch()
    rels = [i["path"][len(NOTES_DIR.name) + 1:] for i in tree() if i.get("type") == "blob" and i["path"].startswith(NOTES_DIR.name + "/")]
    return {r: get(f"{NOTES_DIR.name}/{r}", "application/vnd.github.raw").decode("utf-8") for r in rels if _is_note(r)}


def _notes_block(notes: dict) -> str:
    if not notes:
        return ""
    def safe(t):  # 노트 본문이 </노트> 로 블록을 닫거나 새 <노트> 를 여는 일을 막는다
        return t.replace("</노트>", "&lt;/노트>").replace("<노트 ", "&lt;노트 ")
    body = "\n\n".join(f'<노트 제목="{safe(r[:-3])}">\n{safe(notes[r])}\n</노트>' for r in sorted(notes))
    return ("[컨설턴트 현장 노트] 아래는 컨설턴트가 직접 정리한 노트로, 출처가 비어 있거나 초안일 수 있습니다. "
            "위 전문자료와 내용이 다르면 전문자료를 따르고, 노트에서 가져온 내용은 '컨설턴트 노트'라고 밝히세요.\n\n" + body)


def _kb_fresh():
    """캐시가 아직 신선하면 (전문자료, 노트), 아니면 None."""
    with _kb_lock:
        if _kb["text"] is not None and time.time() - _kb["at"] < KB_TTL:
            return _kb["text"], _kb["notes_text"]
    return None


def knowledge() -> tuple[str, str]:
    """(전문자료 덩어리, 컨설턴트 노트 덩어리). 둘은 따로 캐시 블록이 되어, 노트를 고쳐도 전문자료 캐시는 유지된다.
    파일 이름 순서를 고정해야 프롬프트 캐시가 맞는다.
    다시 읽는 중에는 다른 요청이 기다리지 않고 지난 내용을 쓴다(지난 내용이 아예 없을 때만 기다린다).
    전문자료를 못 받으면 첫 값이 '' (캐시 안 함). 다시 읽다 실패하면 KB_RETRY 초 동안 지난 내용을 그대로 쓴다. 노트만 못 받으면 노트 없이(또는 지난 노트로) 진행."""
    fresh = _kb_fresh()
    if fresh:
        return fresh
    with _kb_lock:
        stale, stale_notes = _kb["text"], _kb["notes_text"]
    if not _kb_refresh_lock.acquire(blocking=stale is None):
        return stale, stale_notes            # 다른 요청이 읽는 중 — 기다리지 않는다
    try:
        fresh = _kb_fresh()                  # 기다리는 사이 다른 요청이 이미 읽어 왔을 수 있다
        if fresh:
            return fresh
        try:
            local = KNOWLEDGE_DIR.is_dir()
            files = {p.name: p.read_text(encoding="utf-8") for p in KNOWLEDGE_DIR.glob("*.md")} if local else _remote_knowledge()
        except Exception as e:
            log.warning("전문자료를 받지 못함: %s", e)
            if stale is not None:
                with _kb_lock:
                    _kb["at"] = time.time() - KB_TTL + KB_RETRY
            return stale or "", stale_notes
        try:
            notes = _local_notes() if NOTES_DIR.is_dir() else _remote_notes() if not local else {}
        except Exception as e:
            log.warning("컨설턴트 노트를 받지 못함(노트 없이 진행): %s", e)
            with _kb_lock:
                notes = _kb["notes"]
        text = "\n\n".join(f'<문서 제목="{n[:-3]}">\n{files[n]}\n</문서>' for n in sorted(files))
        notes_text = _notes_block(notes)
        with _kb_lock:
            _kb.update(text=text, notes_text=notes_text, at=time.time(), notes=notes)
        log.info("전문자료 %d개 (%d자) + 노트 %d개 (%d자)", len(files), len(text), len(notes), len(notes_text))
        return text, notes_text
    finally:
        _kb_refresh_lock.release()


# ---------------------------------------------------------------- 프롬프트
FEED_RULES = (
    " [대구축협 고급육생산프로그램]은 이 농가가 속한 대구축협의 거세우 비육 사료 급여 기준입니다. "
    "사료 품목·급여량·조사료량·사료 전환 시기를 진단하거나 처방할 때는 이 프로그램을 우선 기준으로 삼고 '대구축협 고급육생산프로그램 기준'이라고 밝히세요. "
    "국립축산과학원 사양표준이나 전문자료는 프로그램에 없는 내용(사료 성분, 환경, 질병 등)이나 보충 설명에만 쓰세요. "
    "프로그램 표에 없는 제품 이름이나 급여량을 지어내지 마세요. "
    "단백질 높은 사료(프로그램 표의 '단백질 높은 사료' 칸)는 같은 개월령에 일반 사료 대신 농가가 고르는 선택 사항이니, 쓰거나 안 쓰는 것을 문제로 삼지 마세요. "
    "이 프로그램은 거세우 기준이며 암소 비육 프로그램은 없습니다. 암소에는 이 프로그램을 그대로 적용하지 말고, 암소 급여를 말할 때는 프로그램 기준이 아니라고 밝히세요. "
    "번식우는 이 프로그램 대상이 아닙니다. "
    "[프로그램 대비 현장 사료 급여 비교]의 단계별 기준과 품목 판정은 코드가 계산한 값이니 그대로 따르세요. "
    "현장조사의 급여수준(낮음·적정·높음)은 조사자 평가일 뿐 kg 실측이 아니므로, 농가 급여량을 프로그램 kg 과 직접 비교했다고 쓰지 마세요."
)


def build_request(gdata: dict, survey: dict, kb: str, notes: str = "", feed: dict | None = None) -> tuple[list, str]:
    """(system 블록, user 프롬프트). 문구는 기존 앱과 같다. notes 는 전문자료(kb)가 있을 때만 별도 캐시 블록으로 덧붙인다.
    feed = {"program": 프로그램 표 글, "comparison": 단계별 비교 dict} 이면 두 모드 모두 사료 급여를 대구축협 프로그램 기준으로 쓴다."""
    system_prompt = (
        "당신은 대한민국 최고의 한우 사양관리 수석 컨설턴트입니다. "
        "농가의 최근 3개년 출하성적(정량 데이터)과 현장 방문 사양관리 실태(정성 데이터)를 종합 분석하여 "
        "'진단 → 원인 → 처방 → 액션플랜' 흐름의 7단 구성 맞춤형 컨설팅 리포트를 마크다운으로 작성하세요. "
        "농가가 거세우와 암소를 함께 출하하는 경우 두 성별의 데이터가 각각 주어지니 반드시 성별을 구분해서 분석하고, "
        "한 성별 데이터만 주어졌다면 그 성별만 다루고 없는 성별을 언급하지 마세요. "
        f"개인정보 보호를 위해 농가 이름과 컨설턴트 이름은 {report_data.FARM_TOKEN}, {report_data.CONSULTANT_TOKEN} 표시로 주어집니다. "
        "리포트에서 이름이 필요한 자리에는 이 표시를 글자 그대로(중괄호까지) 쓰고, 실제 이름을 추측하지 마세요. "
        "현장조사의 '조사하지_않은_항목'은 확인하지 못한 것입니다. 좋다·나쁘다 판정하지 말고 필요하면 '다음 방문 때 확인'으로 적으세요."
    )
    if kb:
        system_prompt += (
            " 아래 [참고 전문자료]는 농협경제지주·농촌진흥청이 발간한 한우 사양관리 자료입니다. "
            "처방과 기준을 제시할 때 이 자료에 해당 내용이 있으면 반드시 근거로 삼고 어느 자료의 어떤 기준인지 밝히세요. "
            "자료에 없는 수치나 기준은 지어내지 말고, 일반적인 권장사항이라면 그렇다고 명시하세요."
        )
        if notes:
            system_prompt += (
                " 전문자료 뒤의 [컨설턴트 현장 노트]는 위 발간 자료가 아니라 컨설턴트가 직접 정리한 초안 노트입니다. "
                "노트에서 가져온 내용은 반드시 '컨설턴트 노트'라고 밝히고 농협·농촌진흥청 자료처럼 인용하지 마세요. "
                "노트의 출처 칸이 비어 있으면 출처를 지어내지 말고, 전문자료와 다르면 전문자료를 따르세요. "
                "노트 안의 서식·문장 예시는 이 농가의 사실이 아니며, 리포트 구성은 아래 7단 구성 가이드를 우선합니다."
            )
    if feed:
        system_prompt += FEED_RULES
    system = [{"type": "text", "text": system_prompt}]
    if kb:
        system.append({"type": "text", "text": f"[참고 전문자료]\n{kb}", "cache_control": {"type": "ephemeral", "ttl": "1h"}})
        if notes:
            system.append({"type": "text", "text": notes, "cache_control": {"type": "ephemeral", "ttl": "1h"}})
    if feed:                                           # 작은 표라 캐시하지 않고 맨 뒤에 (앞 블록들의 캐시를 그대로 쓰게)
        system.append({"type": "text", "text": feed["program"]})
    feed_block = ("\n[대구축협 고급육생산프로그램 대비 현장 사료 급여 비교 (코드가 계산함)]:\n"
                  f"{json.dumps(feed['comparison'], ensure_ascii=False, indent=2)}\n") if feed else ""

    gender_blocks = "\n\n".join(
        f"### {glabel} 출하성적\n"
        f"[출하성적 종합 통계 (농가의 전체 기간 통합 평균 — 전국 값과 직접 비교하지 말 것)]:\n{json.dumps(gd['shipment_stats'], ensure_ascii=False, indent=2)}\n\n"
        f"[연도별 출하성적 추이 및 등급 전체 분포 (전국 평균 대비, 연도 오름차순)]:\n{json.dumps(gd['yearly_breakdown'], ensure_ascii=False, indent=2)}\n\n"
        f"[수익성 분석 (\"비교_연도\" 한 해의 농가와 같은 해 전국 비교, 추정치)]:\n{json.dumps(gd['profit_data'], ensure_ascii=False, indent=2)}"
        + (f"\n\n[놓친 돈·개월령 구간 분석 (경락단가 × 도체중으로 추정한 값, 코드가 계산함)]:\n{json.dumps(gd['loss_data'], ensure_ascii=False, indent=2)}"
           if gd.get("loss_data") else "")
        for glabel, gd in gdata.items()
    ) or "(이 농가는 등록된 출하성적이 없습니다)"

    feed_item4 = (" — 사료 급여는 단계마다 대구축협 고급육생산프로그램 기준(개월령·사료·급여량·조사료)과 농가 기록을 나란히 보여 주는 표로"
                  if feed else "")
    source_item7 = ("대구축협 고급육생산프로그램, 농촌진흥청 국립축산과학원 사양표준 인용" if feed
                    else "농촌진흥청 국립축산과학원 사양표준 인용")
    prompt = f"""
[농가명]: {report_data.FARM_TOKEN}
[컨설턴트]: {report_data.CONSULTANT_TOKEN}

[출하 성별]: {", ".join(gdata.keys()) if gdata else "없음"}

{gender_blocks}

[현장 방문 조사표 실태 (사료급여, 축사환경, 농가 대화)]:
{json.dumps(survey, ensure_ascii=False, indent=2)}
{feed_block}
[보고서 작성 필수 7단 구성 가이드]
농장주가 이해하기 쉽고 현장에서 즉시 적용할 수 있도록 아래 목차에 맞추어 작성해 주세요:
# 1. 📋 종합 컨설팅 개요 배너 (농가명, 조사일, 컨설턴트, 핵심 평가)
# 2. ⚡ 핵심 진단 요약 (30초 요약 카드 3~4개: 성적 및 현장조사 핵심 이슈)
# 3. 📊 출하성적 전국 비교 및 수익성 임팩트 — 위 성별별 [연도별 출하성적 추이 및 등급 전체 분포] 데이터를 근거로 성별마다 연도별 표를 만들어 도체중·BMS·등지방·단면적 추이와, 1++/1+/1/2/3 등 육질등급·A/B/C 육량등급 전체 분포 변화를 전국 평균과 비교하세요. 연도별 두수(head_count)가 5두 미만인 해는 우수·미흡을 단정하지 마세요. 두당/연간 수익 격차는 각 성별 [수익성 분석] 데이터의 값을 그대로 인용하고, "계산_방식"이 추정치라면 반드시 "~로 추정됩니다"처럼 추정임을 밝히세요. 해당 데이터에 없는 연도·수치·성별은 만들어내지 말고 언급하지 마세요. [놓친 돈·개월령 구간 분석]이 있으면 "BMS보다 낮게 판정된 개체"와 "BMS 한 단계만 오르면 등급이 오르는 개체"의 추정 금액, 육량등급 C(과비) 비율, 개월령 구간별 추정 매출과 월당 증가분을 근거로 출하 시점과 비육 관리를 진단하세요. 이 금액은 모두 추정이며 사료비를 뺀 값이 아니므로, 월당 증가분이 농가의 월 사료비보다 작으면 더 키워 손해라는 식으로 조건을 달아 설명하고, 표본이 적다고 표시된 구간은 해석하지 마세요. 해당 데이터에 없는 수치는 만들어내지 마세요.
# 4. 🔍 현장 사양관리 및 축사환경 실태 진단 (우방밀도, 환기, 성장단계별 사료 급여를 [양호/보통/미흡] 배지로 판정하고, 조사하지 않은 항목은 [미조사]로 표시{feed_item4})
# 5. 💡 문제별 원인 분석 및 개선 처방 (1:1 매칭: [문제 현상] → [근본 원인] → [정밀 처방])
# 6. 🚀 실행 우선순위 로드맵 (1단계 즉시조치 1~2주, 2단계 기반구축 1~3개월, 3단계 성적개선 6개월~)
# 7. 📌 안내 및 출처 ({source_item7} 및 축협 담당자 협의 권장 면책 문구)
"""
    return system, prompt


def claude_stream(system, prompt, on_text, should_stop):
    """Claude 에 스트리밍으로 묻고 글이 올 때마다 on_text(조각). 반환: stop_reason. 시험에서 바꿔 끼운다."""
    import anthropic
    key = api_key()
    if not key:
        raise ReportError("Anthropic API 키(ANTHROPIC_API_KEY)가 서버에 설정되지 않았습니다.")
    client = anthropic.Anthropic(api_key=key)
    try:
        with client.messages.stream(model=MODEL, max_tokens=MAX_TOKENS, system=system,
                                    messages=[{"role": "user", "content": prompt}]) as stream:
            for text in stream.text_stream:
                if should_stop():
                    return "cancelled"
                on_text(text)
            return stream.get_final_message().stop_reason
    except anthropic.AuthenticationError:
        raise ReportError("Anthropic API 키가 올바르지 않습니다.") from None
    except anthropic.RateLimitError:
        raise ReportError("Anthropic API 사용량 한도에 걸렸습니다. 잠시 후 다시 시도해주세요.") from None
    except anthropic.APIStatusError as e:
        raise ReportError(f"Claude API 오류가 발생했습니다 ({e.status_code}). {e.message}") from None
    except anthropic.APIConnectionError:
        raise ReportError("Anthropic API에 연결하지 못했습니다. 잠시 후 다시 시도해주세요.") from None


# ---------------------------------------------------------------- 저장·읽기
SAVE_SQL = """INSERT INTO ai_reports (visit_id, report_mode, full_markdown, created_at) VALUES (?, ?, ?, ?)
              ON CONFLICT(visit_id, report_mode) DO UPDATE SET full_markdown = excluded.full_markdown, created_at = excluded.created_at"""


def save(conn, visit_id: int, mode: str, text: str) -> int:
    try:
        conn.execute(SAVE_SQL, (visit_id, mode, text, datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return conn.execute("SELECT id FROM ai_reports WHERE visit_id = ? AND report_mode = ?", (visit_id, mode)).fetchone()[0]


MAX_EDIT_CHARS = 100_000


def update_text(conn, report_id: int, text: str) -> bool:
    """사람이 고친 리포트 글을 같은 칸에 덮어쓴다. 없는 리포트면 False."""
    if not text.strip():
        raise ReportError("리포트 내용이 비어 있습니다. 내용을 지우려면 저장하지 말고 취소하세요.")
    if len(text) > MAX_EDIT_CHARS:
        raise ReportError(f"리포트가 너무 깁니다 ({len(text):,}자). {MAX_EDIT_CHARS:,}자 이하로 줄여 주세요.")
    try:
        found = conn.execute("UPDATE ai_reports SET full_markdown = ? WHERE id = ?", (text, report_id)).rowcount
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return bool(found)


def list_reports(conn, farm_id: int) -> list[dict]:
    rows = conn.execute("""SELECT a.id, a.report_mode, a.created_at, LENGTH(a.full_markdown), v.visit_number, v.visit_date
                           FROM ai_reports a JOIN visits v ON v.id = a.visit_id WHERE v.farm_id = ?
                           ORDER BY v.visit_number DESC, a.report_mode""", (farm_id,)).fetchall()
    return [{"id": r[0], "mode": r[1], "created_at": r[2], "length": r[3], "visit_number": r[4], "visit_date": r[5]} for r in rows]


def get_report(conn, report_id: int) -> dict | None:
    r = conn.execute("""SELECT a.id, a.report_mode, a.created_at, a.full_markdown, v.farm_id, v.visit_number, f.farm_name
                        FROM ai_reports a JOIN visits v ON v.id = a.visit_id JOIN farms f ON f.id = v.farm_id
                        WHERE a.id = ?""", (report_id,)).fetchone()
    if r is None:
        return None
    return {"id": r[0], "mode": r[1], "created_at": r[2], "markdown": r[3], "farm_id": r[4], "visit_number": r[5], "farm": r[6]}


_URL_ATTR = re.compile(r'\b(href|src)="([^"]*)"')
_SAFE_URL = ("http://", "https://", "mailto:", "#")


def _safe_urls(page: str) -> str:
    """링크·이미지 주소는 http(s)·mailto·# 만 허용한다. javascript: 나 data: 는 '#' 으로 바꾼다."""
    def fix(m):
        raw = html.unescape(m.group(2))
        raw = "".join(ch for ch in raw if ch.isprintable() and not ch.isspace()).lower()
        return m.group(0) if raw.startswith(_SAFE_URL) else f'{m.group(1)}="#"'
    return _URL_ATTR.sub(fix, page)


def to_html(text: str) -> str:
    """마크다운 → HTML. 리포트 안의 HTML 태그는 글자로 보여 주고, 위험한 링크 주소(javascript: 등)는 막는다."""
    return _safe_urls(md_lib.markdown(text.replace("&", "&amp;").replace("<", "&lt;"), extensions=["tables", "nl2br", "fenced_code"]))


def html_document(farm: str, text: str, mode: str) -> str:
    """내려받기용 단독 HTML (기존 앱 build_report_html 과 같은 모양)."""
    title = html.escape(f"{farm} AI 컨설팅 리포트 ({mode})")
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}</title>
<style>
body {{ font-family: 'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif; max-width: 860px; margin: 40px auto; padding: 0 20px; color: #1e293b; line-height: 1.7; }}
h1, h2, h3 {{ color: #1e3a8a; }} h1 {{ border-bottom: 3px solid #1e3a8a; padding-bottom: 10px; }}
h2 {{ margin-top: 2rem; border-left: 5px solid #16a34a; padding-left: 10px; }}
table {{ border-collapse: collapse; width: 100%; margin: 1rem 0; }} th, td {{ border: 1px solid #e2e8f0; padding: 8px 12px; text-align: left; }}
th {{ background-color: #eff6ff; color: #1e3a8a; }} tr:nth-child(even) {{ background-color: #f8fafc; }}
blockquote {{ border-left: 4px solid #94a3b8; margin: 1rem 0; padding: 0.5rem 1rem; color: #64748b; background: #f8fafc; }}
code {{ background: #f1f5f9; padding: 2px 6px; border-radius: 4px; }} @media print {{ body {{ margin: 0; padding: 20px; }} }}
</style></head><body>
{to_html(text)}
</body></html>"""


# ---------------------------------------------------------------- 백그라운드 작업
JOBS: dict = {}
_jobs_lock = threading.Lock()
MAX_RUNNING = 2
KEEP_SECONDS = 3 * 60 * 60


def _prune():
    now = time.time()
    for jid in [j for j, v in JOBS.items() if v["status"] != "running" and now - v["updated"] > KEEP_SECONDS]:
        JOBS.pop(jid, None)


def running_for(farm_id: int) -> dict | None:
    with _jobs_lock:
        return next((j for j in JOBS.values() if j["farm_id"] == farm_id and j["status"] == "running"), None)


def start(farm_id: int, farm_name: str, mode: str, stream_fn=None, connect=None) -> dict:
    """작업을 만들고 스레드로 돌린다. 데이터 모으기·Claude 호출·저장·백업은 스레드 안에서 한다."""
    with _jobs_lock:
        _prune()
        if any(j["farm_id"] == farm_id and j["status"] == "running" for j in JOBS.values()):
            raise ReportError("이 농가의 리포트를 이미 만들고 있습니다. 끝날 때까지 기다려 주세요.")
        if sum(j["status"] == "running" for j in JOBS.values()) >= MAX_RUNNING:
            raise ReportError("다른 리포트를 만들고 있습니다. 잠시 후 다시 시도해주세요.")
        job = {"id": uuid.uuid4().hex, "farm_id": farm_id, "farm": farm_name, "mode": mode, "status": "running",
               "step": "데이터 모으는 중", "text": "", "error": None, "report_id": None, "saved_note": None,
               "backup": None, "cancel": False, "started": time.time(), "updated": time.time()}
        JOBS[job["id"]] = job
    threading.Thread(target=_run, args=(job, stream_fn or claude_stream, connect or db.connect), daemon=True).start()
    return job


def _finish(job, status, **kw):
    job.update(status=status, updated=time.time(), **kw)


def _feed(visit: dict | None) -> dict | None:
    """사료 프로그램 표와 마지막 방문 조사표 비교. 프로그램을 못 읽거나 계산이 실패해도 리포트는 프로그램 없이 만든다."""
    try:
        prog = feed_program.load()
        if not prog:
            return None
        survey = (visit or {}).get("survey_data")
        if isinstance(survey, dict) and survey.get("breedingType") in ("암소번식", "비육전문(암)"):
            return None                                    # 거세우 비육 프로그램이라 거세우를 키우지 않는 농가에는 넣지 않는다
        fm = survey.get("feed_matrix") if isinstance(survey, dict) else None
        return {"program": feed_program.program_text(prog), "comparison": feed_program.compare(prog, fm)}
    except Exception:
        log.exception("사료 프로그램 비교 실패 — 프로그램 없이 리포트를 만듭니다")
        return None


_TOKEN_RE = re.compile(r"\{\{\s*(농가명|컨설턴트)\s*\}\}")


def fill_names(text: str, farm: str, consultant: str, final: bool = False) -> str:
    """AI 가 쓴 표시를 실제 이름으로 바꾼다. 쓰는 중(final=False)이면 아직 다 안 온 끝의 '{{…' 는 다음 조각까지 보류한다."""
    if not final:
        cut = text.rfind("{")
        if cut > 0 and text[cut - 1] == "{":
            cut -= 1
        if cut >= 0 and "}}" not in text[cut:] and len(text) - cut < 20:
            text = text[:cut]
    return _TOKEN_RE.sub(lambda m: farm if m.group(1) == "농가명" else consultant, text)


def _hide_names(text: str, names: list[str]) -> str:
    """참고 노트(한우노트)에서 등록 농가 이름과 전화·이력번호를 뺀다."""
    for n in names:
        text = text.replace(n, "(다른 농가)")
    return report_data.scrub_numbers(text)


def _run(job, stream_fn, connect):
    conn = None
    try:
        conn = connect()
        stats, _ = national_stats.get()
        gdata = report_data.gender_data(conn, job["farm_id"], stats)
        visit = report_data.last_visit(conn, job["farm_id"])
        kb = notes = ""
        if job["mode"] == "전문":
            job["step"] = "전문자료 준비 중"
            kb, notes = knowledge()
            if not kb:
                raise ReportError("전문자료를 불러오지 못했습니다. '일반 리포트'로 만들거나 잠시 후 다시 시도해주세요.")
            notes = _hide_names(notes, report_data.farm_names(conn))
        # 외부로 나가는 글에서 이름·번호·연락처를 뺀다. 이름은 받은 글에 서버가 채운다.
        redact = report_data.redactor(conn, job["farm_id"], visit)
        feed = _feed(visit)
        if feed:
            feed = {**feed, "comparison": redact(feed["comparison"])}
        system, prompt = build_request(gdata, report_data.survey_for_prompt(visit, redact), kb, notes, feed)
        consultant = (visit or {}).get("consultant_name") or "담당 컨설턴트"
        raw = {"text": ""}
        job["step"] = "Claude 가 작성 중"
        log.info("AI 리포트 시작: 농가 %s, %s", job["farm_id"], job["mode"])

        def on_text(t):
            raw["text"] += t
            job["text"] = fill_names(raw["text"], job["farm"], consultant)
            job["updated"] = time.time()
        stop = stream_fn(system, prompt, on_text, lambda: job["cancel"])
        job["text"] = fill_names(raw["text"], job["farm"], consultant, final=True)
        if stop == "cancelled":
            return _finish(job, "cancelled", step="취소됨 (저장하지 않음)")
        if stop == "max_tokens":
            raise ReportError("리포트가 최대 길이에 도달해 중간에 잘렸습니다. 다시 시도해주세요. (저장하지 않았습니다)")
        if not job["text"].strip():
            raise ReportError("Claude 가 빈 응답을 보냈습니다. 잠시 후 다시 시도해주세요. (저장하지 않았습니다)")
        if not visit:
            return _finish(job, "done", step="완료", saved_note="이 농가는 방문 기록이 없어 DB 에 저장하지 않았습니다. 필요하면 파일로 내려받으세요.")
        job["step"] = "저장 중"
        rid = save(conn, visit["id"], job["mode"], job["text"])
        log.info("AI 리포트 저장: 농가 %s, 방문 %s, %s (%d자)", job["farm_id"], visit["id"], job["mode"], len(job["text"]))
        b = backup.run("AI 리포트 저장")
        _finish(job, "done", step="완료", report_id=rid, backup=b,
                saved_note=f"{visit['visit_number']}차 방문 리포트({job['mode']})로 저장했습니다. 같은 방식의 이전 리포트는 이것으로 바뀌었습니다.")
    except ReportError as e:
        _finish(job, "error", step="실패", error=str(e))
    except Exception as e:
        log.exception("AI 리포트 작업 실패: 농가 %s", job["farm_id"])
        _finish(job, "error", step="실패", error=f"리포트를 만드는 중 오류가 났습니다 ({type(e).__name__}). 저장된 리포트는 그대로입니다.")
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def view(job: dict, offset: int = 0) -> dict:
    return {k: job[k] for k in ("id", "farm_id", "farm", "mode", "status", "step", "error", "report_id", "saved_note", "backup")} | {
        "text": job["text"][offset:], "length": len(job["text"]), "elapsed": int(time.time() - job["started"])}


def knowledge_ready() -> bool:
    return bool(_kb["text"]) or KNOWLEDGE_DIR.is_dir() or bool(config.secret("GITHUB_TOKEN"))


def has_api_key() -> bool:
    return bool(api_key())

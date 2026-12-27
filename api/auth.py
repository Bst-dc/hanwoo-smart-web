"""접속 권한 — 기존 앱 require_password() 를 쿠키 세션으로 옮긴 것. 역할 구분 없이 비밀번호 하나(APP_PASSWORD).

APP_PASSWORD 가 없으면 로컬(SQLite)에서만 로그인 없이 들어간다. 운영(Supabase)에서 없으면 서버가 뜨지 않는다(check_startup). 같은 접속 주소에서 5번 틀리면 15분 동안 로그인을 받지 않는다.
"""
import hashlib
import hmac
import secrets
import threading
import time

from fastapi import HTTPException, Request

from . import config


def session_secret() -> str:
    """세션 쿠키 서명 키. SESSION_SECRET 이 없으면 비밀번호에서 만들어, 서버를 다시 켜도 로그인이 풀리지 않고
    비밀번호를 바꾸면 모든 로그인이 풀리게 한다."""
    explicit = config.secret("SESSION_SECRET")
    if explicit:
        return explicit
    pw = config.app_password()
    if pw:
        # 쿠키 서명값에서 비밀번호를 거꾸로 맞춰 보는 공격이 느리도록 scrypt 로 키를 만든다(서버를 켤 때 한 번)
        return hashlib.scrypt(pw.encode("utf-8"), salt=b"hanwoo-consulting-session", n=2**14, r=8, p=1, dklen=32).hex()
    return secrets.token_hex(32)


def check_startup(using_supabase: bool) -> None:
    """운영(Supabase)인데 접속 비밀번호가 없으면 서버를 띄우지 않는다.
    설정 파일 마운트가 빠졌을 때 조합원 개인정보가 든 DB 가 인터넷에 그대로 열리는 것을 막는다(fail-closed)."""
    if using_supabase and config.app_password() is None:
        raise RuntimeError("APP_PASSWORD 가 없어 시작하지 않습니다. 운영(Supabase)에서는 접속 비밀번호가 필수입니다.")


def is_logged_in(request: Request) -> bool:
    if config.app_password() is None:
        return True
    return request.session.get("authed") is True


def require_login(request: Request) -> None:
    if not is_logged_in(request):
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")


MAX_LOGIN_FAILS = 5
LOCK_SECONDS = 15 * 60
_fails: dict = {}                 # {주소: [실패 횟수, 잠금이 풀리는 시각(time.monotonic), 마지막 실패 시각]}
_fails_lock = threading.Lock()


def client_key(request: Request) -> str:
    """로그인 잠금에 쓰는 실제 접속 주소 (12-17).
    Cloudflare 터널 뒤라 Cloudflare 가 늘 덮어쓰는 CF-Connecting-IP 를 먼저 본다(접속자가 위조할 수 없음).
    X-Forwarded-For 는 접속자가 마음대로 넣을 수 있고 uvicorn --forwarded-allow-ips=* 가 맨 왼쪽 값을
    request.client 로 쓰므로, 그것만 믿으면 헤더를 바꿔 가며 잠금을 피할 수 있다."""
    cf = (request.headers.get("cf-connecting-ip") or "").strip()
    if cf:
        return cf
    return request.client.host if request.client else "unknown"


def login_locked_for(key: str) -> int:
    """잠겨 있으면 남은 초, 아니면 0."""
    with _fails_lock:
        rec = _fails.get(key)
        if not rec:
            return 0
        left = rec[1] - time.monotonic()
        if left > 0:
            return int(left) + 1
        if rec[1] and left <= 0:
            _fails.pop(key, None)
        return 0


def note_login_failure(key: str) -> int:
    """실패를 기록하고 남은 시도 횟수를 돌려준다 (0 이면 방금 잠겼다)."""
    now = time.monotonic()
    with _fails_lock:
        # 오래된 기록 정리: 잠기지 않은 채 쉰 주소, 잠금이 풀린 지 한참 지난 주소(다시 접속하지 않아도 쌓이지 않게)
        for k in [k for k, v in _fails.items() if (v[1] == 0 and now - v[2] > LOCK_SECONDS) or (v[1] > 0 and now > v[1] + LOCK_SECONDS)]:
            _fails.pop(k, None)
        rec = _fails.setdefault(key, [0, 0.0, now])
        rec[0] += 1
        rec[2] = now
        if rec[0] >= MAX_LOGIN_FAILS:
            rec[1] = now + LOCK_SECONDS
        return max(0, MAX_LOGIN_FAILS - rec[0])


def note_login_success(key: str) -> None:
    with _fails_lock:
        _fails.pop(key, None)


def check_password(candidate: str) -> bool:
    """맞으면 True. 틀리면 대입 시도를 늦추고 False."""
    pw = config.app_password()
    if pw is None:
        return True
    if hmac.compare_digest(candidate.encode("utf-8"), pw.encode("utf-8")):
        return True
    time.sleep(0.7)
    return False

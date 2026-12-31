"""한우 스마트 컨설팅 — FastAPI 백엔드 (모바일용 새 화면).

API 는 /api/... 로, 화면(web/ 폴더의 HTML·JS)은 같은 서버의 / 로 내보낸다.
실행: uvicorn api.main:app --reload   (저장소 맨 위 폴더에서)
기존 Streamlit 앱(streamlit_app.py)과 같은 저장소·같은 DB 를 쓰며 병행 운영한다.
"""
import logging
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import auth, config, db
from . import health as health_check
from .limits import BodyLimitMiddleware
from .routers import auth as auth_router
from .routers import dashboard, data, farms, kpi, reports, shipment_input, shipments, surveys

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("consulting.api")

auth.check_startup(db.using_supabase())

# 운영에서는 /docs·/openapi.json 을 닫는다. 개발할 때만 ENABLE_API_DOCS=1.
_docs = config.secret("ENABLE_API_DOCS") == "1"
app = FastAPI(title="한우 스마트 컨설팅 API", version="0.1.0",
              docs_url="/docs" if _docs else None, redoc_url="/redoc" if _docs else None,
              openapi_url="/openapi.json" if _docs else None)

# 미들웨어는 나중에 붙인 것이 바깥쪽이다: CORS → 본문 제한 → 세션 → 앱 순서로 지난다.
app.add_middleware(
    SessionMiddleware,
    secret_key=auth.session_secret(),
    session_cookie="consulting_session",
    max_age=60 * 60 * 24 * 14,           # 2주
    same_site="lax",
    https_only=config.secret("COOKIE_SECURE", "1" if db.using_supabase() else "0") == "1",   # 운영 기본은 보안 쿠키
)
app.add_middleware(BodyLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    # 분석앱과 같은 보안 헤더: 내용 추측 실행 금지, 다른 사이트 안에 끼워 넣기 금지, 바깥 링크에 주소 넘기지 않기
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if not request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-cache"      # 배포 뒤 옛 화면이 남지 않게
    else:
        log.info("%s %s → %s (%.0f ms)", request.method, request.url.path, response.status_code,
                 (time.perf_counter() - started) * 1000)
    return response


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("처리 중 오류: %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": f"서버 오류가 났습니다 ({type(exc).__name__})."})


@app.api_route("/api/health", methods=["GET", "HEAD"], tags=["상태"])
def health():
    """Docker 상태 확인용. DB 에는 붙지 않는다. (HEAD 도 받는다 — 일부 감시 서비스가 HEAD 로 확인)"""
    return {"ok": True, "db": "supabase" if db.using_supabase() else "sqlite"}


@app.api_route("/api/health/deep", methods=["GET", "HEAD"], tags=["상태"])
def health_deep():
    """외부 감시용. DB 에 실제로 붙어 본다(api/health.py). 내려가 있으면 503. Docker 상태 확인에는 쓰지 않는다."""
    up = health_check.is_up()
    return JSONResponse(status_code=200 if up else 503, content={"ok": up, "db": "up" if up else "down"},
                        headers={"Cache-Control": "no-store"})


app.include_router(auth_router.router)
app.include_router(data.router)          # /api/farms/duplicate 가 /api/farms/{id}/... 보다 먼저
app.include_router(farms.router)
app.include_router(dashboard.router)
app.include_router(kpi.router)
app.include_router(shipments.router)
app.include_router(shipment_input.router)
app.include_router(surveys.router)
app.include_router(reports.router)

# 화면 파일. API 경로를 다 등록한 뒤 마지막에 붙여야 /api/... 를 가리지 않는다.
app.mount("/", StaticFiles(directory=config.WEB_DIR, html=True), name="web")

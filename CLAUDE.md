# CLAUDE.md

한우 스마트 컨설팅 웹시스템: 대구축협 한우 컨설팅용 앱. 하는 일은 다음과 같다.
- 이력제 출하성적 자동 추출
- 전국 평균 비교
- 현장조사 입력
- Claude AI 리포트

**대화·주석·화면 문구는 모두 한국어로 쓴다.**

## 지금 운영 구조 (2026-11 기준)

- **앱**: FastAPI `api/` + 화면 `web/`(빌드 없는 vanilla JS). 서버 컨테이너 이름은 `consulting-next`.
- **주소**: https://consulting.bst84.win/ (집 미니PC, Cloudflare Tunnel). 옛 `consulting.3-38-225-111.sslip.io` 는 AWS 해지(2026-11-27)로 없어졌다.
- **옛 Streamlit 앱**은 2026-10-15에 내렸다.
  - 실행 가능한 전체는 git 태그 `legacy-streamlit` 에 있다. 되돌리는 스크립트는 없으니 필요하면 이 태그에서 다시 빌드한다.
  - `tests/legacy_snapshot/streamlit_app_legacy.py` 는 규칙 비교 시험 전용이다. 실행하지 않는다.
  - Streamlit Community Cloud 앱은 2026-10-16에 모두 지웠다.
- **배포**: 집 미니PC(시험농장·출하성적 분석앱과 같이 씀). AWS Lightsail 은 2026-11-27 해지.
  - 미니PC `hanwoo-update.timer` 가 공개 저장소 `Bst-dc/hanwoo-smart-web` 의 `main` 을 2분마다 받아 새로 빌드한다. **즉 `main` 에 푸시하면 곧 배포된다.**
  - 이미지는 Python 3.12.
  - Docker 설정과 운영 안내는 `work-notes/50_허브_서버/minipc-deploy/`, `work-notes/00_문서/10_미니PC_작업환경_사용법.md` 에 있다. 이 저장소의 `deploy/consulting-next/setup.sh` 는 옛 AWS 설치용 기록이다.
- **작업 방식**: `main` 에서 바로 작업한다. force push 는 `.claude/hooks/block_force_push.py` 가 막는다.
  - 이 훅은 한 Bash 명령에 `git` 과 함께 `[ -f`·`rm -f` 같은 글자가 있으면 force push 로 잘못 알고 막는다. 그럴 때는 명령을 나눈다.

## 폴더

| 경로 | 내용 |
|---|---|
| `api/main.py` | 앱 시작점. 로그 미들웨어, 처리 안 된 예외 → 500(화면에는 오류 종류 이름만 보임), `/api/health`·`/api/health/deep`, 라우터 등록, `web/` 정적 파일 제공 |
| `api/health.py` | `/api/health/deep` 의 DB 점검 — 일회용 연결로 `SELECT 1`, 3초 제한, 20초 캐시 |
| `api/routers/` | 화면별 API: auth, farms, dashboard, shipments, shipment_input, surveys, reports, data |
| `api/services/` | 실제 처리: 대시보드, 출하성적, eKAPE(`ekape.py`), 현장조사·조사표, AI 리포트(`ai_report.py`·`report_data.py`), 데이터 관리 |
| `api/config.py` | 설정값. 환경변수 → `.streamlit/secrets.toml` 순서로 읽는다. `CONSULTING_LOCAL_ONLY`, `CONSULTING_DB_PATH` 도 여기서 처리 |
| `api/db.py` | DB 연결. 요청마다 열고 닫는다(`get_conn`) |
| `api/backup.py` | 저장한 뒤 Supabase 전체를 SQLite 로 떠서 비공개 저장소 `data/consulting.db` 로 올림. 무료 요금제의 유일한 복구 수단 |
| `api/backup_job.py` | 미니PC systemd `hanwoo-consulting-backup.timer`(매일 03:50)가 부르는 정기 백업. `backup.run` 을 한 번 더 돌리고 실패하면 종료 코드 1 |
| `api/auth.py`, `api/limits.py` | 접속 비밀번호(`APP_PASSWORD`) 세션 쿠키, 요청 제한 |
| `web/` | `index.html`·`app.js`·`api.js`·`charts.js`(Chart.js)·`farmpicker.js`·`survey_draft.js`·`print_compare.js`(인쇄 창), 화면별 `web/pages/*.js` |
| `db_adapter.py` | psycopg2 를 sqlite3 처럼 쓰게 해 주는 층(아래 참고). 원본은 시험농장 저장소에 있다 |
| `db_schema.py` | Postgres DDL(`PG_DDL`), SQLite DDL(`SQLITE_DDL`), 필수 표·칸 목록 |
| `tools/` | `sync_notes.py`(한우노트 업로드), `fix_gender.py`, `fix_shipments.py` |
| `tests/` | `test_*.py` 가 시험이다. `analyze_farms.py`·`check_schema.py`·`import_temp_survey.py` 는 일회성 스크립트라 시험이 아니다 |
| `docs/01_…md`–`06_…md` | 설계 문서(옛 앱 기준 내용 포함) |
| 맨 위 `check_*.py`, `fix_dupes.py`, `cleanup_dupes.py`, `import_all_data.py`, `migrate_to_supabase.py`, `build_knowledge.py` | 손으로 돌리는 데이터 정리 스크립트(아래 참고) |

## 명령

이 PC 의 기본 Python 에는 fastapi·psycopg2 가 없다. scratchpad 에 venv 를 만들어 쓴다.

```bash
python -m venv <scratchpad>/venv && <scratchpad>/venv/Scripts/python -m pip install -r api/requirements.txt
```

```bash
CONSULTING_LOCAL_ONLY=1 DATABASE_URL= <venv>/Scripts/python -m unittest discover tests
```

- 시험은 **반드시 `CONSULTING_LOCAL_ONLY=1`** 로 돌린다. 그래야 운영 Supabase 에 시험 데이터가 들어가지 않는다. 2026-11-06 기준 178건 통과.
- 한 모듈만 돌릴 때: `python -m unittest tests.test_db_adapter`.
- `tests/test_survey_draft_js.py` 는 node 가 있을 때만 돈다.
- 로컬 실행은 저장소 맨 위 폴더에서 `uvicorn api.main:app --reload` 로 한다. `DATABASE_URL` 이 없으면 로컬 `data/consulting.db` 를 쓴다.
- 로컬 비밀값은 `.streamlit/secrets.toml` 에 둔다(gitignore 됨). 앱이 읽는 이름:
  - `DATABASE_URL`, `APP_PASSWORD`, `SESSION_SECRET`, `COOKIE_SECURE`, `CORS_ORIGINS`
  - `ANTHROPIC_API_KEY`, `EKAPE_API_KEY`, `KOSIS_API_KEY`
  - `GITHUB_TOKEN`, `GITHUB_REPO`, `GITHUB_BRANCH`, `ENABLE_API_DOCS`

## DB

- **운영은 Supabase**: 시험농장과 같은 프로젝트의 **`hanwoo` 스키마**를 쓴다. `sunsan`·`goa` 스키마는 절대 건드리지 않는다.
  - 접속은 pooler(Supavisor, 세션 모드)를 거친다.
  - `DATABASE_URL` 이 없거나 `CONSULTING_LOCAL_ONLY=1` 이면 로컬 SQLite 를 쓴다.
  - Turso 는 쓰지 않는다(코드에서도 빠짐).
- **표**: `farms` → `visits` → (`field_surveys`, `shipment_records`, `ai_reports`).
  - `shipment_records` 는 `animal_no` 하나로만 유일하다.
- **스키마를 바꿀 때**는 `db_schema.py` 의 `PG_DDL` 과 SQLite 쪽을 **둘 다** 고친다.
  - 날짜는 TEXT, 실수 칸은 NUMERIC 이다(Postgres `round()` 가 double 을 받지 않음).
  - Supabase 에서는 `api/db.py` 가 프로세스마다 한 번 `ensure_schema` 로 점검한다.
- **`db_adapter.py` 가 하는 일**:
  - `?` 자리표시자, `PRAGMA`, `sqlite_master`, 대소문자 섞인 별칭을 Postgres 용으로 바꾼다.
  - 명령마다 SAVEPOINT 를 건다.
  - 연결 풀을 둔다.
  - **SELECT 결과를 600초 캐시**한다. 이 프로세스의 쓰기는 캐시를 바로 비우지만, Supabase 대시보드처럼 밖에서 고친 값은 최대 10분 뒤에 보인다.
- **`db_adapter.py` 가 바꿔 주지 않는 것**:
  - `INSERT OR REPLACE` 와 `lastrowid` 는 바꿔 주지 않는다. `INSERT … ON CONFLICT(…) DO UPDATE` 와 `RETURNING id` 를 쓴다.
  - 행 클래스는 `dict` 를 상속하면 안 된다(pandas 가 값 대신 키를 읽음). 연결 래퍼는 pandas 가 쓰는 DBAPI 메서드를 모두 갖춰야 한다.
- **끊긴 연결 (2026-11-06 장애)**: Supavisor 가 쉬던 연결을 끊으면 psycopg2 는 `DatabaseError: server closed the connection unexpectedly` 를 내고 `closed` 를 0 으로 둘 수 있다.
  - `_connection_lost()` 가 이를 잡아 그 연결을 버리고, 쓰기가 없던 조회는 한 번 다시 시도한다.
  - 5분 넘게 쉰 연결은 재사용하지 않는다.
  - 시험: `tests/test_db_adapter.py` 의 `DeadConnectionTest`. 이 부분을 고칠 때는 시험농장 쪽 `db_adapter.py` 도 같이 본다.
- **`hanwoo.shipment_alerts` 는 이 앱의 표가 아니다.**
  - 출하성적 이상 농가 분석앱이 쓰고(역할 `analysis_writer`), 이 앱은 읽기만 한다. 출하성적 화면의 근내지방도 신호 카드가 이 표를 쓴다. 표나 권한이 없으면 카드를 숨기고 경고만 남긴다.
  - `PG_DDL` 과 백업에 들어 있지 않다. 그래서 `migrate_to_supabase.py <file.db> --run`(DROP SCHEMA … CASCADE 로 스키마를 통째로 바꿈)을 돌리면 이 표와 `analysis_writer` 권한, `farms` 조회 정책이 같이 지워진다. 그 뒤에는 분석앱의 `deploy/supabase_alerts.sql` 을 다시 실행하고 분석앱에서 '보내기'를 다시 누른다.

## 판정·조사 규칙 (2026-12-28)

- **전국 비교 판정**(`shipments.py`): 5두 미만은 '두수 적음', 차이가 표준오차 2배 안이면 '평균 수준'. 암소 출하월령은 '참고'. 나머지는 '좋음'·'보통'·'보완 필요'(화면·인쇄물 같은 말, 화살표 없음). 등지방은 '좋음'이 없고 두껍거나(전국+1mm 초과) 얇으면(도체중·BMS·등심 2개 이상 낮을 때) '보완 필요'. 요약(`insights.summary`)도 같은 판정을 따른다.
- **추정 매출 차이**: 농가·전국 모두 도체중 × 등급별 단가, 같은 해끼리(`report_data.revenue_pair`).
- **단가**(`api/services/auction.py`): 2020년부터 성별·등급별 연·월 평균을 `api/auction_prices.json` 에 두고, 만든 달 뒤만 실행 중에 받는다. 거세우는 음성공판장, 암소는 전국(축평원 조회에 `sexCd` 025001 암·025003 거세를 줘야 성별이 나뉜다). 해가 바뀌면 `tools/build_auction_prices.py` 로 다시 만든다.
- **받은 단가 비교**(`price_compare.py`): 소마다 출하한 달의 전국 같은 성별·등급 평균과 비교. 받은 단가가 있는 소만.
- **암소 월령 구간**: 36개월 미만 / 36~59개월 / 60개월 이상.
- **놓친 돈**: 성숙도 8~9(모르면 60개월 이상 암소)로 등급이 내려간 소는 금액에서 빼고 두수만 알린다. 성숙도 등은 `shipment_records` 의 `maturity`~`abattoir` 칸(축평원 조회 저장 때 채움, 예전 소는 `tools/backfill_grade_details.py`).
- **조사표 빈칸은 미조사**(`surveys.py`): 숫자는 None, 선택은 ''. 0 은 정말 0. 새 양식 조사표에는 `_form: 2`. 표시가 없는 예전 조사표의 0 은 미조사로 본다.
- **AI 로 보내는 글에 개인정보를 넣지 않는다**(`report_data.redactor`·`survey_for_prompt`): 이름은 `{{농가명}}`·`{{컨설턴트}}` 표시로 보내고 서버가 채운다. 조사 칸을 새로 만들면 `SURVEY_FIELD_LABELS` 에 넣어야 AI 와 CSV 에 나간다.

## 외부 연동

- **축평원 eKAPE OpenAPI**(`api/services/ekape.py`): 출하성적.
- **KOSIS**(`api/national_stats.py`): 전국 평균. **월별**(`prdSe=M`) 자료를 받아 연도별로 모은다(2026-12-11).
  - 연간(`prdSe=Y`) 호출은 2011년까지만 준다 — 2011년부터는 월별로만 집계된다. 그래서 예전에는 2023년 이후 값이 모두 고정값이었다.
  - 표: 도체성적 상세 `DT_APGS_011`(도체중·근내지방·등지방·등심면적·두수·경락단가), 등급 판정 두수 `DT_APGS_002`. 등급 비율 `DT_APGS_003`(%)은 대조용.
  - 도체성적은 월 평균을 월 도축 두수로 가중해 연 평균, 등급은 월별 두수를 합쳐 비율. 지난 해는 12개월이 다 있어야 쓰고 올해는 있는 달만(누계).
  - **`DT_APGS_011` 은 판정한 소의 일부만 담은 '상세분석' 표다**(2025년 거세 약 23%, 암 약 12%). 그래서 도체중·BMS·등심이 통계연보(판정 전체)보다 조금 높다(예: 2025 거세 등심 105.2 대 100.3). KOSIS 에 판정 전체 도체성적 표는 없다. 사용자 결정(2026-12-14)으로 **2023~2025 도체중·BMS·등지방·등심은 통계연보 값(`YEARBOOK`)이 KOSIS 값을 이긴다**. 연보가 없는 해(2026 등)는 **'마지막 연보 값 + 상세분석의 변화분'으로 추정**한다(예: 거세 등심 2026 = 100.3 + (107.1 − 105.2) = 102.2). **2026 거세는 예외**: 축산물품질평가원 소도체분석센터 '우리농장성적' 전국 행(도체중 486.6·BMS 6.5·등지방 12.5·등심 103.6, 사용자 확인 2026-12-22)을 `MANUAL` 로 덮어쓴다. 암소 2026 은 계속 추정이다. 새 해 연보가 나오면 `YEARBOOK` 에 그 해를 넣는다. 등급 비율(`DT_APGS_002`)은 판정 전체 기준이다.
  - **전국값은 손으로 넣는다(`LIVE_KOSIS=False`) — 운영 규칙(2027-01 토론 결정)**: 출하성적 기본 화면('전체 누적')은 **전국값이 있는 마지막 해** 안에서 5두 이상인 가장 최근 해로 비교한다(`shipments.pick_default`). 그래서 **전국 누계를 적어도 7월(상반기)과 연말 두 번** 넣는다. 한 해 전체가 아닌 누계를 넣으면 `national_stats.THROUGH[연도] = 마지막 달` 을 같이 적는다(화면에 '전국 2027년(6월까지)'로 나온다). 전국값이 없는 올해 출하는 화면·인쇄물에 '진행 중 N두' 한 줄로만 보인다.
  - 못 받을 때 쓰는 고정값(`BASELINE`)도 같은 값으로 맞춰 두었다. 출하월령은 KOSIS 표에 없어 예전 값 그대로.
- **경락단가표(2027-01 토론 결정, `auction.table_for`)**: 연도를 고르지 않았거나 올해를 고르면 **직전에 끝난 12개월 두수 가중평균**(30두 미만 등급은 24개월, 거세는 그래도 모자라면 전국 값), 끝난 해를 고르면 그 해 연평균. 한 화면·리포트의 모든 소에 같은 표를 쓰고 근거 문구에 기간과 받지 못한 달을 적는다. 출하한 달 단가는 '받은 단가 비교'에만 쓴다.
- **KPI 컨설팅 전·후(2027-01 토론 결정, `kpi.effect`)**: '전' = 첫 방문 직전 12개월, '후' = 첫 방문 12개월 뒤 출하. 농가마다 전·후 각 5두, 그런 농가 5곳·후 30두 전에는 '판단할 출하 아직 없음'. 변화는 같은 해 전국값·같은 달 전국 시세를 뺀 값이고, 금액은 '시세 변동 / 농가 몫'으로 나눠 보인다.
- **옛 양식 조사표(2027-01 토론 결정, `surveys.interpret`)**: 화면·AI·조사 연결·CSV 가 모두 이 함수로 읽는다. 옛 0 은 빈칸, 예전 앱 기본값과 같은 값은 '옛 기록(미확인)'. 화면이 손댄 칸 목록(`_touched`)을 보내면 새 양식으로 바꾸고 `_legacy_zero`·`_legacy_unchecked` 를 남긴다. 목록 없이 온 저장은 예전처럼 둔다.
- **Anthropic Claude**(`api/services/ai_report.py`): AI 리포트. 근거 자료는 두 가지다.
  - `knowledge/*.md`(전문자료, 주 근거): `build_knowledge.py` 로 `reference/원본PDF/` 에서 뽑는다. 자료가 바뀔 때만 손으로 돌리고, 새로 뽑은 파일은 비공개 저장소 `knowledge/` 에 올린다. 서버는 거기서 읽는다.
  - `한우노트/`(옵시디언 보관함, 보조 근거): 전문자료와 어긋나면 전문자료가 우선이다. 고친 뒤 `python tools/sync_notes.py` 로 미리보기를 하고, `--run` 으로 비공개 저장소에 올린다. 서버는 10분 안에 읽는다.
  - **대구축협 고급육생산프로그램**(`api/services/feed_program.py`, 2026-11-06): 사료 급여는 전문·일반 두 모드 모두 이 프로그램을 우선 기준으로 쓴다(사양표준은 보충).
    - 내부 자료라 비공개 저장소 `knowledge/feed_program.json` 에만 둔다. 엑셀 원본은 `reference/사료프로그램/`.
    - 바뀌면 `python tools/build_feed_program.py <엑셀>` 로 표를 확인하고(`--check` 는 로컬 조사표 판정 집계), `--run` 으로 올린다. 서버는 10분 안에 읽는다.
    - 거세우 비육 기준이다. 암소 프로그램은 없고 번식우는 대상이 아니다. 단백질 높은 사료(팔공500·800)는 농가 선택 사항이다.
    - 현장조사 단계 ↔ 개월령은 `STAGES`(송아지 1~3, 육성우 4~16, 비육전기 17~23, 비육후기 24~출하, 29개월 뒤는 29개월 급여 유지).
    - 프로그램을 못 읽으면 리포트는 예전처럼(사양표준 기준) 만들어진다. 시험은 가짜 표만 쓴다(`tests/test_feed_program.py`).
- **GitHub contents API**(`api/backup.py`·`ai_report.py`): 비공개 데이터 저장소(`GITHUB_REPO`, 기본 `Bst-dc/hanwoo-smart-consulting`)를 쓴다. 한글 경로는 `urllib.parse.quote` 로 인코딩한다.

## 공개 저장소에 절대 올리지 않는 것

코드 저장소는 **공개**다. 민감한 것은 모두 비공개 데이터 저장소나 로컬에만 둔다(gitignore 됨).

- `data/consulting.db`, `knowledge/`, `한우노트/`(제3자 출판물 발췌·저작권)
- `reference/`(원본 PDF·엑셀·통계·과거 리포트, 조합원 실명 포함)
- `migrate.py`(Turso 토큰 평문), `dump.sql`(조합원 개인정보)
- `api_key.txt`·`access_token.txt` 같은 키 파일, `.streamlit/secrets.toml`

코드나 주석에도 조합원 이름·번호·키를 쓰지 않는다. 로컬 브랜치 `private-history` 는 공개 전 이력(DB 포함)이라 `origin` 에 절대 푸시하지 않는다.

## 데이터 정리 스크립트 (로컬 SQLite 대상, 손으로만 실행)

- `import_all_data.py` / `check_data.py`: `reference/원본엑셀/` 의 엑셀 백업을 한꺼번에 넣고 확인한다.
- `check_dupes.py`·`check_farms.py`·`check_linkage.py`·`check_nulls.py`: 읽기만 한다.
- `fix_dupes.py`·`cleanup_dupes.py`: **데이터를 지운다.** 두 스크립트는 무엇을 남길지 규칙이 서로 달라서 둘 다 돌리면 안 된다. 돌리기 전에 `data/consulting.db` 를 백업한다.
- `migrate_to_supabase.py <file.db> --run`: `.db` 파일로 `hanwoo` 스키마를 통째로 바꾸고 모든 칸을 대조한다. `.db` 파일은 앱의 데이터 관리 화면에서 받는다. 위 `shipment_alerts` 주의를 꼭 본다.

## 화면 디자인 (2026-11-01)

- **공통 기준**: 한우 업무 시스템 공통 기준을 따른다(`../시험농장/DESIGN.md`, `../../50_허브_서버/hanwoo-portal/theme/hanwoo-theme.css`).
  - 중립 회색 바탕, 잉크색 단추. 글꼴은 오빗(Orbit 400, 2026-11-06 다른 앱과 같게) — 제목·본문·표·차트 모두. 인쇄 창은 맑은 고딕 그대로.
  - 장부 녹색(`accent`)은 데이터와 '고른 표시'에만 쓴다.
  - 모서리 6px/4px(`web/index.html` 의 `@theme` 토큰). **이모지는 쓰지 않는다.**
  - 앱 고유색은 노랑: 머리글 윗줄·'컨' 표시·지금 여기 표시·고른 탭 밑줄.
- **뼈대**(2026-11-18 '2안'): 공통 머리글(시스템 바로가기·로그아웃) 아래 `index.html` 의 `.shell` 격자 하나가 폭에 따라 자리를 옮긴다(`app.css` 의 `.shell*`).
  - 1280px(xl) 이상: 왼쪽 = 앱 제목 + 세로 메뉴 5개(고른 메뉴는 왼쪽 앱 색 막대), 오른쪽 위 = 농가 요약 띠(이름·지역·출하·방문 + '농가 전환'), 그 아래 본문.
  - 그보다 좁으면: 위쪽 한 줄(앱 이름 + 농가 선택 단추) → 가로 메뉴 탭 → 본문.
  - 농가 목록은 모든 폭에서 단추(PC 는 띠)를 눌러 여는 떠 있는 상자다. 제목과 농가 선택은 한 줄 묶음(`.shell-top`)으로 감싸 폰·패드에서 상자가 그 줄 전체 폭으로 펴지고, PC 에서는 묶음을 풀어(`display: contents`) 격자 칸에 나눠 앉는다.
  - 본문 폭은 최대 1440px. 폰은 깨지지 않게 하고, 현장 입력(농가 선택·표·조사표·차트)은 폰 기준으로 맞춘다.
- **인쇄 창**(`web/print_compare.js`)은 인쇄물이라 색을 그대로 둔다.
- **Chart.js 4**: 같은 캔버스에 다시 그리기 전에 이전 차트를 먼저 지운다(`Chart.getChart(canvas)?.destroy()`).

## 운영 확인·장애 진단

1. **배포 반영**: `curl https://consulting.bst84.win/<파일>.js | grep <새 코드>`. 화면 파일은 로그인 없이 받아진다.
2. **`/api/health` 는 DB 에 붙지 않는다**(Docker 생존 확인용 — DB 가 끊겼다고 컨테이너를 다시 띄우지 않게). 그래서 DB 가 끊겨도 항상 정상으로 나온다.
   - **DB 까지 보려면 `/api/health/deep`**(2026-11-18 추가, 로그인 불필요). 일회용 연결로 `SELECT 1` 을 해서 정상이면 200 `{"ok":true,"db":"up"}`, 내려가 있으면 503 `{"ok":false,"db":"down"}` 이다(오류 내용은 담지 않음). 연결 풀·조회 캐시(600초)를 거치지 않는다. 3초 제한·20초 캐시라 감시가 자주 불러도 DB 에 부하가 없다.
   - **외부 감시(UptimeRobot 등)는 이 주소를 GET 으로 걸고 키워드 `"ok":true` 를 확인**한다. Docker HEALTHCHECK 에는 쓰지 않는다(Supabase 가 잠깐 끊길 때마다 컨테이너가 재시작되므로). 두 주소 모두 HEAD 도 받는다. 구현·시험: `api/health.py`, `tests/test_api_health.py`.
   - 그 밖에 앱 동작을 확인하려면 로그인한 브라우저에서 `fetch('/api/farms')` 처럼 실제 API 를 부른다.
3. **500 화면에는 오류 종류 이름만 나온다.** 원인을 보려면:
   - 서버 로그: 서버에서 `cd /opt/hanwoo/deploy && sudo docker compose logs --tail 100 consulting-next`
   - Supabase 쪽: 프로젝트 상태와 로그(supavisor·postgres)
4. **자동 배포 기록**: `journalctl -u hanwoo-update -n 50`

## "로컬로 띄워" 규칙

사용자가 **"로컬로 띄워"** 라고 말하면 아래를 그대로 실행한다. 직접 명령을 조립하지 말고 공통 실행기를 쓴다.

```bash
/DATA/Documents/work/tools/dev_preview/dev_preview.sh consulting
```

- 3000·3100 포트를 쓰는 프로세스가 내 계정(BST) 것이면 종료하고, 다른 계정 것이면 건드리지 않고 멈춘다.
- **이 앱은 서버 앱이라 개발 서버를 새로 띄우지 않고, 이미 떠 있는 운영 서버(127.0.0.1:18002)를 그대로 보여 준다.** 선택 모드를 끈 상태에서 누르면 실제 데이터가 바뀌고, 코드를 고쳐도 배포 전에는 화면에 나타나지 않는다.
- 선택 도구가 붙은 화면은 3100 번이며 Tailscale 주소(`http://100.74.177.88:3100`)에만 열린다. 노트북은 Tailscale 이 켜져 있어야 한다.
- 로그는 `/tmp/herdr-dev.log`, `/tmp/herdr-stagewise.log`. 완료 보고는 실행기의 마지막 줄(접속 주소 또는 실패 사유)을 그대로 전한다.
- 사용자가 화면에서 고른 요소의 요청문(`선택자`·`HTML`·요청)을 붙여 넣으면 그 요소를 찾아 고친다. 선택자가 여러 곳에 맞으면 추측하지 말고 되묻는다.
- 이 도구는 개발 확인용이다. `main` 푸시는 사용자 확인 후에만 한다.

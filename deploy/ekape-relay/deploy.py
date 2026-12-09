"""축평원 중계 Worker 를 Cloudflare 에 올리고, 앱 비밀 파일에 중계 주소·비밀값을 넣는다.

미니PC 에서 손으로 돌린다 (표준 라이브러리만 씀):
    python3 deploy/ekape-relay/deploy.py            # 올리고 시험만 (앱 설정은 안 바꿈)
    python3 deploy/ekape-relay/deploy.py --apply    # + 앱 비밀 파일에 EKAPE_RELAY_URL·EKAPE_RELAY_SECRET 기록

- Cloudflare API 토큰: TOKEN_FILE ('Edit Cloudflare Workers' 템플릿으로 만든 토큰). 저장소에 올리지 않는다.
- 중계 비밀값은 앱 비밀 파일에 이미 있으면 그것을 쓰고, 없으면 새로 만든다. 화면에 찍지 않는다.
- --apply 뒤에는 앱 컨테이너를 다시 띄워야 설정을 읽는다 (설정은 프로세스마다 한 번 읽어 둔다).
"""
import argparse
import json
import re
import secrets
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOKEN_FILE = Path("/DATA/Documents/work/deploy/secrets/cloudflare_workers.token")
APP_SECRETS = Path("/DATA/Documents/work/deploy/secrets/consulting.toml")
NAME = "ekape-relay"
API = "https://api.cloudflare.com/client/v4"
TEST_PATH = "/openapi-data/service/user/grade/confirm/issueNo?animalNo=002000000001&ServiceKey=RELAYTEST"


def cf(method, path, token, body=None, ctype="application/json"):
    data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
    req = urllib.request.Request(API + path, data=data, method=method,
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": ctype})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            out = json.load(r)
    except urllib.error.HTTPError as e:
        out = json.loads(e.read() or b"{}")
    if not out.get("success"):
        msgs = "; ".join(f"{x.get('code')} {x.get('message')}" for x in out.get("errors", []))
        raise SystemExit(f"Cloudflare API 실패: {method} {path.split('?')[0]} — {msgs or out}")
    return out["result"]


def read_toml_value(text, name):
    m = re.search(rf'^\s*{name}\s*=\s*"([^"]*)"', text, re.M)
    return m.group(1) if m else ""


def set_toml_value(text, name, value):
    line = f'{name} = "{value}"'
    if re.search(rf"^\s*{name}\s*=", text, re.M):
        return re.sub(rf"^\s*{name}\s*=.*$", line, text, flags=re.M)
    return text.rstrip("\n") + "\n" + line + "\n"


def upload(token, account):
    boundary = uuid.uuid4().hex
    meta = json.dumps({"main_module": "worker.js", "compatibility_date": "2026-01-01"})
    code = (HERE / "worker.js").read_text(encoding="utf-8")
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="metadata"\r\nContent-Type: application/json\r\n\r\n{meta}\r\n',
        f'--{boundary}\r\nContent-Disposition: form-data; name="worker.js"; filename="worker.js"\r\n'
        f'Content-Type: application/javascript+module\r\n\r\n{code}\r\n',
        f"--{boundary}--\r\n",
    ]
    cf("PUT", f"/accounts/{account}/workers/scripts/{NAME}", token, "".join(parts).encode(),
       ctype=f"multipart/form-data; boundary={boundary}")


def probe(url, secret, path, timeout=15):
    req = urllib.request.Request(url + path, headers={"X-Relay-Secret": secret, "User-Agent": "hanwoo-consulting"})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace"), time.time() - t
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace"), time.time() - t
    except Exception as e:
        return None, type(e).__name__, time.time() - t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="앱 비밀 파일에 중계 주소·비밀값을 기록")
    ap.add_argument("--tries", type=int, default=5, help="축평원 시험 호출 횟수")
    args = ap.parse_args()

    token = TOKEN_FILE.read_text().strip()
    accounts = cf("GET", "/accounts", token)
    if len(accounts) != 1:
        raise SystemExit(f"계정이 {len(accounts)}개 — 어느 계정에 올릴지 정해야 합니다: {[a['name'] for a in accounts]}")
    account = accounts[0]["id"]
    print("계정:", accounts[0]["name"])

    upload(token, account)
    print("Worker 올림:", NAME)

    app_text = APP_SECRETS.read_text(encoding="utf-8")
    secret = read_toml_value(app_text, "EKAPE_RELAY_SECRET") or secrets.token_urlsafe(32)
    cf("PUT", f"/accounts/{account}/workers/scripts/{NAME}/secrets", token,
       {"name": "RELAY_SECRET", "text": secret, "type": "secret_text"})
    print("중계 비밀값 설정 (값은 표시하지 않음)")

    cf("POST", f"/accounts/{account}/workers/scripts/{NAME}/subdomain", token, {"enabled": True})
    sub = cf("GET", f"/accounts/{account}/workers/subdomain", token).get("subdomain")
    if not sub:
        raise SystemExit("workers.dev 하위 도메인이 없습니다. 대시보드 Workers 화면에서 한 번 만들어 주세요.")
    url = f"https://{NAME}.{sub}.workers.dev"
    print("중계 주소:", url)

    for _ in range(6):                                     # 새 Worker 가 퍼지는 데 몇 초 걸린다
        st, body, _s = probe(url, secret, "/health")
        if st == 200:
            break
        time.sleep(5)
    print("중계 살아 있음:", st == 200, "| 비밀값 없이 부르면:", probe(url, "wrong", "/health")[0])

    ok = 0
    for i in range(args.tries):                            # 가짜 키 → 축평원이 응답하면 '등록되지 않은 서비스키'
        st, body, sec = probe(url, secret, TEST_PATH)
        msg = re.findall(r"<resultMsg>(.*?)</resultMsg>", body)
        good = st == 200 and bool(msg)
        ok += good
        print(f"  축평원 시험 {i + 1}: HTTP {st} {sec:.2f}s {msg[:1] or body[:40]}")
        time.sleep(2)
    print(f"축평원 응답 {ok}/{args.tries}")

    if args.apply:
        if not ok:
            raise SystemExit("중계로도 축평원이 응답하지 않아 앱 설정은 바꾸지 않았습니다.")
        text = set_toml_value(set_toml_value(app_text, "EKAPE_RELAY_URL", url), "EKAPE_RELAY_SECRET", secret)
        APP_SECRETS.write_text(text, encoding="utf-8")
        print("앱 비밀 파일에 기록함:", APP_SECRETS, "→ 앱 컨테이너를 다시 띄워야 적용됩니다.")


if __name__ == "__main__":
    sys.exit(main())

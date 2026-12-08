"""화면 파일 주소 버전 표시(?v=) 자동 갱신 — 브라우저·Cloudflare 가 옛 CSS·JS 를 4시간 붙들지 않게 한다.

    python tools/bump_asset_version.py          web 폴더 내용에 맞는 표시(?v=지문10자)로 모두 고친다
    python tools/bump_asset_version.py --check  고칠 것이 있으면 1 로 끝난다 (시험이 부른다)

- 지문 = web 폴더 텍스트 파일(.html .js .css, 만든 tailwind.css 는 뺀다)의 경로+내용 SHA-256. 지문 계산에서는 ?v=… 표시를 뺀다.
- 고치는 곳: web/index.html 과 web/**/*.js 안의 '….js?v=…' · '….css?v=…' 주소. 표시가 없는 상대 import 는 이 도구가 건드리지 않는다
  (새 import 를 만들면 from "./x.js?v=0" 처럼 한 번 써 두면 된다 — 시험이 표시 없는 상대 import 를 잡아 준다).
- web 폴더를 고친 뒤 배포 전에 한 번 돌린다. 시험농장은 끝에 tailwind.css 도 다시 만든다.
"""
import hashlib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
TOKEN = re.compile(r"(\.(?:js|css))\?v=[0-9A-Za-z]+")
REL_IMPORT = re.compile(r"""(?:from\s+|import\s*\(\s*|import\s+)["'](\.{1,2}/[^"']+\.js)(\?v=[0-9A-Za-z]+)?["']""")


def files():
    return sorted(p for p in WEB.rglob("*") if p.is_file() and p.suffix in {".html", ".js", ".css"} and p.name != "tailwind.css")


def digest() -> str:
    h = hashlib.sha256()
    for p in files():
        txt = TOKEN.sub(r"\1", p.read_bytes().replace(b"\r", b"").decode("utf-8", "replace"))
        h.update(p.relative_to(WEB).as_posix().encode("utf-8") + b"\0" + txt.encode("utf-8") + b"\0")
    return h.hexdigest()[:10]


def stale(token: str):
    """(고쳐야 할 파일 목록, 표시 없는 상대 import 목록)"""
    todo, bare = [], []
    for p in files():
        if p.parent.name == "shell" and p.parent.parent == WEB:      # 빌드 결과(shell/*.js)는 안의 import 가 해시 이름이라 대상이 아니다
            continue
        txt = p.read_text(encoding="utf-8")
        if TOKEN.sub(lambda m: f"{m.group(1)}?v={token}", txt) != txt:
            todo.append(p)
        if p.suffix == ".js":
            bare += [f"{p.relative_to(ROOT).as_posix()}: {m.group(1)}" for m in REL_IMPORT.finditer(txt) if not m.group(2)]
    return todo, bare


def main() -> int:
    token = digest()
    todo, bare = stale(token)
    if "--check" in sys.argv:
        for line in bare:
            print("표시 없는 import:", line)
        for p in todo:
            print("표시가 옛 값:", p.relative_to(ROOT).as_posix())
        return 1 if (todo or bare) else 0
    for p in todo:
        p.write_text(TOKEN.sub(lambda m: f"{m.group(1)}?v={token}", p.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    # 표시를 바꾸면 지문 대상 글자는 그대로(표시는 지문에서 빼므로)지만, 시험농장은 tailwind.css 원본 지문이 web 전체라 다시 만든다
    build_css = ROOT / "tools" / "build_css.py"
    if todo and build_css.exists():
        subprocess.run([sys.executable, str(build_css)], check=True)
    print(f"표시 ?v={token} — 고친 파일 {len(todo)}개" + (f" · 표시 없는 import {len(bare)}개(위 시험이 알려 줌)" if bare else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())

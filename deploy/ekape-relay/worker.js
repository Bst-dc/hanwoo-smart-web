// 축평원(eKAPE) OpenAPI 중계 — Cloudflare Worker.
//
// 왜: 2026-12 서버를 AWS 에서 집 미니PC 로 옮긴 뒤, 집 공인 IP 에서 data.ekape.or.kr 로의 연결이
// 낮 시간에 몇 분씩 막힌다 (같은 시각 다른 망에서는 열림). 축평원 호출만 Cloudflare 를 거쳐 나가게 한다.
//
// 앱은 http://data.ekape.or.kr/<경로>?<질의> 대신 https://<이 Worker>/<경로>?<질의> 를 부르고
// X-Relay-Secret 머리글을 붙인다. 이 Worker 는 경로·질의를 그대로 축평원에 넘기고 응답을 돌려준다.
// - 비밀값(RELAY_SECRET)이 맞지 않으면 403. 아무나 쓰는 공개 중계가 되지 않게 한다.
// - 축평원 OpenAPI 경로만 허용 (그 밖은 404).
// - 축평원이 응답하지 않으면 504 + X-Relay: upstream-fail (앱은 이것을 '축평원 연결 실패'로 본다).
// - 주소에 API 키가 들어 있으므로 주소를 기록(console.log)하지 않는다.

const UPSTREAM = "http://data.ekape.or.kr";
const ALLOW = /^\/openapi-data\/service\/user\/(grade|mtrace)\/[A-Za-z0-9/]+$/;
const TIMEOUT_MS = 9000;   // 앱의 요청 제한(10초)보다 조금 짧게 — 앱이 먼저 끊지 않고 504 를 받게

function same(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

export default {
  async fetch(request, env) {
    if (request.method !== "GET") return new Response("method not allowed", { status: 405 });
    if (!env.RELAY_SECRET || !same(request.headers.get("x-relay-secret"), env.RELAY_SECRET)) {
      return new Response("forbidden", { status: 403 });
    }
    const url = new URL(request.url);
    if (url.pathname === "/health") return new Response("ok");
    if (!ALLOW.test(url.pathname)) return new Response("not found", { status: 404 });
    try {
      const r = await fetch(UPSTREAM + url.pathname + url.search, {
        headers: { "user-agent": "hanwoo-consulting-relay" },
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
      return new Response(r.body, {
        status: r.status,
        headers: { "content-type": r.headers.get("content-type") || "text/xml;charset=UTF-8", "x-relay": "ok" },
      });
    } catch (e) {
      return new Response(`upstream ${e && e.name ? e.name : "error"}`, { status: 504, headers: { "x-relay": "upstream-fail" } });
    }
  },
};

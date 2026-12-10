// 축평원 조회 입력 나누기 — 화면(pages/shipment_input.js)이 쓰고, tests/js/lookup_split.test.mjs 가 Node 로 시험한다.
// 조회는 50두씩 나눠 차례로 보낸다(2026-12-11). 199두를 한 번에 물으면 서버가 130초쯤 걸리는데,
// Cloudflare 가 100초 넘게 답이 없으면 브라우저에 오류를 내고 끊어서 '막힌' 것처럼 보였다(서버는 끝까지 성공).
// 50두면 요청 하나가 35초 안팎이다. 나누는 규칙은 서버 split_input 과 같다(쉼표·줄바꿈, 8자 미만 버림, 같은 번호 한 번).
export const LOOKUP_CHUNK = 50;
export const LOOKUP_MAX = 200;   // 서버 ekape.MAX_LOOKUP 과 같게
export function splitForLookup(text, size = LOOKUP_CHUNK) {
  const raw = String(text || "").replace(/,/g, "\n").split("\n").map((t) => t.trim()).filter((t) => t.length >= 8);
  const seen = new Set(), nos = [];
  for (const t of raw) { const k = t.replace(/[\s-]/g, ""); if (!seen.has(k)) { seen.add(k); nos.push(t); } }
  const chunks = [];
  for (let i = 0; i < nos.length; i += size) chunks.push(nos.slice(i, i + size));
  return { nos, chunks, duplicates: raw.length - nos.length };
}


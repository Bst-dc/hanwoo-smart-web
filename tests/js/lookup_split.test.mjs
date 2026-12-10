// 축평원 조회 입력 나누기(web/lookup_split.js) 시험. 실행: node --test tests/js/lookup_split.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { LOOKUP_CHUNK, splitForLookup } from "../../web/lookup_split.js";

const no = (i) => `0021${String(i).padStart(8, "0")}`;

test("199두는 50·50·50·49 네 묶음", () => {
  const text = Array.from({ length: 199 }, (_, i) => no(i)).join("\n");
  const { nos, chunks, duplicates } = splitForLookup(text);
  assert.equal(LOOKUP_CHUNK, 50);
  assert.equal(nos.length, 199);
  assert.deepEqual(chunks.map((c) => c.length), [50, 50, 50, 49]);
  assert.equal(duplicates, 0);
  assert.deepEqual(chunks.flat(), nos);                 // 순서 그대로
});

test("서버 split_input 과 같은 규칙: 쉼표·줄바꿈, 8자 미만 버림, 같은 번호 한 번(띄어쓰기·- 무시)", () => {
  const { nos, duplicates } = splitForLookup(" 002100000001 , 0021-0000-0001\n\n1234\n002100000002\n002100000001");
  assert.deepEqual(nos, ["002100000001", "002100000002"]);
  assert.equal(duplicates, 2);
});

test("빈 입력", () => {
  assert.deepEqual(splitForLookup(""), { nos: [], chunks: [], duplicates: 0 });
});

"""출하성적에서 전국보다 못한 항목 옆에, 마지막 현장조사에서 함께 볼 기록을 붙인다 (2026-12-28).

원인을 단정하지 않는다. 관련 있을 수 있는 조사 칸을 모아 보여 주고, 안 적은 칸은 '다음 방문 때 확인할 것'으로 알린다.
"""
from . import report_data, surveys

_FEED = ["finisherFeedKg", "finisherForage", "forageQuality", "feedFrequency"]
_BARN = ["ventilation", "waterQuality", "headsPerPen", "fatteningPenDensity", "troughCleaning"]
# 비교표 항목(key) → 함께 볼 조사 칸
RELATED = {
    "carcass_weight": _BARN + ["finisherFeedKg", "calfSource"],
    "bms": _FEED + ["castrationAge", "calfSource"],
    "ribeye": ["calfSource", "finisherFeedKg", "castrationAge"],
    "backfat": ["finisherFeedKg", "finisherForage", "ultrasound"],
    "q1plus": _FEED + ["castrationAge", "calfSource"],
    "c_grade": ["finisherFeedKg", "ultrasound", "bizGoal"],
    "month_age": ["bizGoal", "ultrasound", "calfSource"],
}
BAD = {"미흡 (▼)", "개선필요", "개선필요 (▲)", "과비주의 (과다)", "지연출하"}


def build(visit: dict | None, comparison: list[dict]) -> dict | None:
    """comparison: shipments.build 의 비교표(key, item, diagnosis). 못한 항목이 없으면 None."""
    bad = [c for c in comparison if c["diagnosis"] in BAD]
    if not bad:
        return None
    raw = (visit or {}).get("survey_data")
    if not isinstance(raw, dict) or not raw:
        return {"visit": None, "items": []}
    skip = surveys.not_applicable(raw)
    old = surveys.FORM_KEY not in raw
    items = []
    for c in bad:
        known, missing = [], []
        for k in RELATED[c["key"]]:
            if k in skip:
                continue
            v = raw.get(k)
            label = report_data.SURVEY_FIELD_LABELS[k]
            if v in (None, "") or (old and k in report_data.OLD_ZERO_UNKNOWN and v == 0):
                missing.append(label)
            else:
                known.append({"label": label, "value": str(v)})
        items.append({"item": c["item"], "diagnosis": c["diagnosis"], "known": known, "missing": missing})
    return {"visit": {"number": visit["visit_number"], "date": visit["visit_date"]}, "items": items}

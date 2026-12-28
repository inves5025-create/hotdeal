"""톡방에 붙여 넣을 오늘의 글을 만든다: 가격이 내린 것을 확인한 실시간 핫딜 최대 3개와 사이트 주소
  python3 talk_post.py        아침 글을 화면에 적는다 (보내지는 않는다). 오늘 확인한 가격이 없으면 실패로 끝난다
  python3 talk_post.py 저녁    저녁 글: 3시간 안에 다시 확인한 실시간 핫딜만 쓰고, 아침에 쓴 1~3등 다음 상품부터 고른다
"""
import re
import sys
from datetime import datetime

from price_log import KST, day_of, key, load

SITE = "https://inves5025-create.github.io/hotdeal/talk/"


def pct(it):
    return int((it["was"] - it["price"]) / it["was"] * 100) if it.get("was", 0) > it["price"] else 0


def best_note(it, log):
    rows = log.get(key(it["name"]), {}).get(it["src"], [])[-30:]
    prices = [p for _, p in rows] + [it["price"]]
    return f" ✅ 확인한 {len(rows)}일 중 가장 싼 가격" if len(rows) >= 3 and it["price"] == min(prices) < max(prices) else ""


def post(hot, picks, log, now, evening=False):
    today = now.astimezone(KST).date().isoformat()
    items = [dict(i, src="p" if i.get("list") else "h", hot=True) for i in hot.get("items", []) if day_of(i["at"]) == today]
    chosen, seen = [], set()
    ranked = sorted(items, key=lambda i: (not i.get("hot"), -pct(i)))
    if evening:
        fresh = [i for i in ranked if (now - datetime.fromisoformat(i["at"].replace("Z", "+00:00"))).total_seconds() < 3 * 3600 and (pct(i) >= 10 or i.get("note"))]
        ranked = fresh[3:] + fresh[:3]
    # 실제로 내린 것을 확인한 실시간 핫딜만 쓴다. 모자라도 쿠팡 베스트로 채우지 않는다 (취소선 할인율은 근거가 되지 않음)
    for it in ranked:
        if (pct(it) >= 10 or it.get("note")) and key(it["name"]) not in seen and len(chosen) < 3:
            seen.add(key(it["name"]))
            chosen.append(it)
    if not chosen:
        return None
    d = now.astimezone(KST)
    out = [f"🌿 알짜 핫딜 {d.month}/{d.day}({'월화수목금토일'[d.weekday()]}){' 저녁' if evening else ''}", "방금 다시 확인했어요, 아직 살 수 있는 특가예요" if evening else "오늘 가격을 확인한 식품 특가예요", ""]
    for n, it in enumerate(chosen, 1):
        m = re.search(r"(\d+)\s*(개|캔|봉|팩|병|입)$", it["name"])
        unit = f", 1{m[2]}당 {round(it['price'] / int(m[1])):,}원" if m and int(m[1]) > 1 else ""
        why = f"{pct(it)}% 할인" if pct(it) >= 10 else it["note"]
        out += [f"{n}. {it['name']}", f"{it['price']:,}원 ({why}{unit}){best_note(it, log)}", ""]
    return "\n".join(out + ["나머지 특가는 여기 모아 뒀어요", SITE, "", "※ 가격은 바뀌거나 품절될 수 있어요. 링크로 구매하시면 운영자가 수수료를 받습니다."])


if __name__ == "__main__":
    text = post(load("coupang_hot.json"), load("coupang_picks.json"), load("price_log.json"), datetime.now(KST), sys.argv[1:] == ["저녁"])
    print(text or "오늘 확인한 할인 상품이 없어 글을 만들지 않았습니다.")
    sys.exit(not text)

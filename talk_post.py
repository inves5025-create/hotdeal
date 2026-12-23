"""톡방에 붙여 넣을 오늘의 글을 만든다: 할인율 높은 특가 3개와 사이트 주소
  python3 talk_post.py     글을 화면에 적는다 (보내지는 않는다). 오늘 확인한 가격이 없으면 실패로 끝난다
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


def post(hot, picks, log, now):
    today = now.astimezone(KST).date().isoformat()
    items = [dict(i, src="p" if i.get("list") else "h", hot=True) for i in hot.get("items", []) if day_of(i["at"]) == today]
    if picks.get("updated") and day_of(picks["updated"]) == today:
        items += [dict(i, src="p") for i in picks["items"]]
    chosen, seen = [], set()
    # 실시간 핫딜을 먼저, 모자라면 쿠팡 베스트에서 채운다. 할인율이 적힌 상품만 쓴다
    for it in sorted(items, key=lambda i: (not i.get("hot"), -pct(i))):
        if pct(it) >= 10 and key(it["name"]) not in seen and len(chosen) < 3:
            seen.add(key(it["name"]))
            chosen.append(it)
    if not chosen:
        return None
    d = now.astimezone(KST)
    out = [f"🌿 알짜 핫딜 {d.month}/{d.day}({'월화수목금토일'[d.weekday()]})", "오늘 가격을 확인한 식품 특가예요", ""]
    for n, it in enumerate(chosen, 1):
        m = re.search(r"(\d+)\s*(개|캔|봉|팩|병|입)$", it["name"])
        unit = f", 1{m[2]}당 {round(it['price'] / int(m[1])):,}원" if m and int(m[1]) > 1 else ""
        out += [f"{n}. {it['name']}", f"{it['price']:,}원 ({pct(it)}% 할인{unit}){best_note(it, log)}", ""]
    return "\n".join(out + ["나머지 특가는 여기 모아 뒀어요", SITE, "", "※ 가격은 바뀌거나 품절될 수 있어요. 링크로 구매하시면 운영자가 수수료를 받습니다."])


if __name__ == "__main__":
    text = post(load("coupang_hot.json"), load("coupang_picks.json"), load("price_log.json"), datetime.now(KST))
    print(text or "오늘 확인한 할인 상품이 없어 글을 만들지 않았습니다.")
    sys.exit(not text)

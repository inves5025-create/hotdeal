"""실시간 핫딜 저녁 확인: 품절과 가격만 다시 보고 내리거나 고친다 (새 상품은 찾지 않는다)
  python3 hot_recheck.py                 확인할 상품 페이지 주소를 적는다
  python3 hot_recheck.py apply 결과.json   결과를 coupang_hot.json 에 반영한다
  결과.json: {"상품 id": ["판매중", 16000, 29000, 0, "2026-12-24T10:45:00Z", 14900], ...}  (상태, 일반 가격, 할인 전 가격, 배송비, 본 시각, 와우회원가)
  와우회원가는 쿠팡 상품에만 있고, 없으면 0 이거나 적지 않는다
"""
import json
import sys
from datetime import datetime, timedelta, timezone

HOT = "coupang_hot.json"


def judge(it, state, price, was, ship, at, now, wow=0):
    """(남길 상품 또는 None, 설명). 확인하지 못한 상품은 그대로 둔다"""
    n = it["name"]
    if state == "품절":
        return None, f"내림 (품절): {n}"
    if state != "판매중" or type(price) is not int or not 100 <= price <= 1_000_000:
        return it, f"그대로 둠 (확인 못함): {n}"
    age = now - datetime.fromisoformat(at.replace("Z", "+00:00"))
    if not timedelta(minutes=-5) < age < timedelta(hours=3):
        raise SystemExit(f"{n}: 본 시각이 이상합니다 ({at})")
    if ship:
        return None, f"내림 (배송비 {ship:,}원이 생김): {n}"
    extra = {}
    if it.get("wow"):   # 와우회원가로 올린 상품은 와우회원가끼리 비교한다
        if not wow:
            return None, f"내림 (와우회원가가 끝남, 지금 {price:,}원): {n}"
        extra, price = {"normal": price}, wow
    new = {k: v for k, v in it.items() if k not in ("price", "was")} | {"price": price, "at": at} | extra
    if "vs" in it:
        if price > it["vs"] * 0.9:
            return None, f"내림 (다른 곳과 차이가 작아짐, 지금 {price:,}원): {n}"
        if type(was) is int and price < was:
            new["was"] = was
        return new, f"유지: {n}" if price == it["price"] else f"가격 고침 {it['price']:,} → {price:,}원: {n}"
    if "note" in it:
        if price > it["price"]:
            return None, f"내림 (가격 오름 {it['price']:,} → {price:,}원): {n}"
        if type(was) is int and price < was:
            new["was"] = was
    elif type(was) is int and price <= was * 0.7:
        new["was"] = was
    else:
        return None, f"내림 (할인이 30%보다 작아짐, 지금 {price:,}원): {n}"
    return new, f"유지: {n}" if price == it["price"] else f"가격 고침 {it['price']:,} → {price:,}원: {n}"


def apply(items, result, now):
    keep, log = [], []
    for it in items:
        new, why = judge(it, *result[it["id"]][:5], now, *result[it["id"]][5:6]) if it["id"] in result else (it, f"그대로 둠 (확인 못함): {it['name']}")
        log.append(why)
        if new:
            keep.append(new)
    return keep, log


if __name__ == "__main__":
    with open(HOT, encoding="utf-8") as f:
        items = json.load(f)["items"]
    if sys.argv[1:2] == ["apply"]:
        with open(sys.argv[2], encoding="utf-8") as f:
            items, log = apply(items, json.load(f), datetime.now(timezone.utc))
        with open(HOT, "w", encoding="utf-8") as f:
            f.write('{"items":[\n' + ",\n".join(json.dumps(i, ensure_ascii=False) for i in items) + "\n]}\n")
        print("\n".join(log + [f"남은 상품 {len(items)}개"]))
    else:
        for it in items:
            url = it["url"] if it.get("shop") else "https://www.coupang.com/vp/products/{}?itemId={}".format(*it["page"].split("/"))
            print(it["id"], url, it["name"], f"{'와우회원가 ' if it.get('wow') else ''}{it['price']:,}원", sep=" | ")

"""쿠팡 목록 점검기: 올리기 전에 coupang_hot.json(실시간 핫딜)과 coupang_picks.json(쿠팡 베스트)을 확인한다
  python3 coupang_check.py     문제가 있으면 이유를 적고 실패로 끝난다
"""
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from toss_best import is_household

DROP_NOTE = "평소보다 10% 이상 내린 가격"   # 가격 기록이나 폴센트로 실제 하락을 확인한 상품


# 실시간 핫딜에 올릴 수 있는 쇼핑몰과 상품 주소
SHOPS = {"G마켓": "gmarket.co.kr", "옥션": "auction.co.kr", "11번가": "11st.co.kr", "롯데온": "lotteon.com", "오늘의집": "ohou.se",
         "토스": "toss.shopping", "SSG": "ssg.com", "우체국쇼핑": "epost.go.kr", "떠리몰": "thirtymall.com"}


def on(url, domain):
    host = urlparse(str(url)).hostname or ""
    return str(url).startswith("https://") and (host == domain or host.endswith("." + domain))


def problems(items, least, now=None, need_at=False, need_stars=False, need_deal=False):
    now, bad, seen = now or datetime.now(timezone.utc), [], set()
    if len(items) < least:
        bad.append(f"{len(items)}개뿐입니다 (최소 {least}개)")
    for it in items:
        n = it.get("name") or "(이름 없음)"
        shop = it.get("shop")
        if shop:
            if not need_deal or shop not in SHOPS or not on(it.get("url"), SHOPS[shop]):
                bad.append(f"{n}: 쇼핑몰 이름이나 상품 주소가 맞지 않습니다")
            if not str(it.get("img")).startswith("https://"):
                bad.append(f"{n}: 사진이 없습니다")
        else:
            if not re.fullmatch(r"https://link\.coupang\.com/a/\w+", str(it.get("url"))):
                bad.append(f"{n}: 내 쿠팡 링크가 아닙니다")
            if not (urlparse(str(it.get("img"))).hostname or "").endswith(".coupangcdn.com"):
                bad.append(f"{n}: 쿠팡 사진이 없습니다")
        if it.get("wow") and (shop or not (type(it.get("normal")) is int and type(it.get("price")) is int and it["normal"] > it["price"])):
            bad.append(f"{n}: 와우회원가 상품은 일반 가격(normal)을 함께 적어야 합니다")
        cheaper = type(it.get("vs")) is int and type(it.get("price")) is int and it["price"] <= it["vs"] * 0.9
        if "vs" in it and not cheaper:
            bad.append(f"{n}: 다른 곳 최저가(vs)보다 10% 이상 싸지 않습니다")
        if type(it.get("price")) is not int or not 100 <= it["price"] <= 1_000_000:
            bad.append(f"{n}: 가격이 이상합니다")
        if "was" in it and not (type(it["was"]) is int and type(it.get("price")) is int and it["price"] < it["was"] <= it["price"] * 10):
            bad.append(f"{n}: 할인 전 가격이 이상합니다")
        if need_stars and not (type(it.get("stars")) in (int, float) and 4.5 <= it["stars"] <= 5 and re.fullmatch(r"[\d,]+\+?", str(it.get("reviews")))):
            bad.append(f"{n}: 별점이 4.5보다 낮거나 별점·후기 수가 없습니다")
        # 실시간 핫딜: 평소보다 10% 이상 내린 것을 확인했거나(DROP_NOTE), 30% 이상 할인이거나, 따로 살 때보다 30% 이상 싼 묶음(note)
        drop = it.get("note") == DROP_NOTE
        note = re.fullmatch(r"1개씩 살 때보다 1개당 (\d+)% 저렴", str(it.get("note", "")))
        if "note" in it and not drop and not (note and 30 <= int(note[1]) <= 90):
            bad.append(f"{n}: note 는 \"1개씩 살 때보다 1개당 41% 저렴\"(30% 이상) 또는 \"{DROP_NOTE}\" 여야 합니다")
        if need_deal and not shop and not re.fullmatch(r"\d+/\d+", str(it.get("page"))):
            bad.append(f"{n}: page 가 없습니다. 상품 페이지의 \"상품번호/itemId\"를 적어 주세요 (예 \"9545303197/28478844315\")")
        if need_deal and not note and not drop and not cheaper and not (type(it.get("was")) is int and type(it.get("price")) is int and it["price"] <= it["was"] * 0.7):
            bad.append(f"{n}: 할인이 30%보다 작고, 다른 곳보다 10% 이상 싸다는 비교(vs)도 없습니다")
        if it.get("sale") and not (type(it.get("was")) is int and type(it.get("price")) is int and it["price"] <= it["was"] * 0.6):
            bad.append(f"{n}: 채움 상품(sale)은 할인이 40% 이상이어야 합니다")
        if need_deal and not re.fullmatch(r"[^,()\n]{2,22}", str(it.get("short", ""))):
            bad.append(f"{n}: 톡방 글에 쓸 짧은 이름 short 가 필요합니다. 쉼표와 괄호 없이 22자 이내로, 전체 개수로 끝냅니다 (예 \"풀무원 점보핫도그 8개\", \"토레타 제로 900ml 12개\")")
        if is_household(n):
            bad.append(f"{n}: 생활용품으로 보입니다")
        if it.get("url") in seen:
            bad.append(f"{n}: 링크가 겹칩니다")
        seen.add(it.get("url"))
        if need_at:
            try:
                age = now - datetime.fromisoformat(it["at"].replace("Z", "+00:00"))
                ok = bool(it.get("id")) and timedelta(minutes=-5) < age < timedelta(hours=30)
            except (KeyError, ValueError, TypeError):
                ok = False
            if not ok:
                bad.append(f"{n}: id 또는 확인한 시각이 잘못됐습니다")
    return bad


if __name__ == "__main__":
    hot = json.load(open("coupang_hot.json", encoding="utf-8"))["items"]
    picks = json.load(open("coupang_picks.json", encoding="utf-8"))["items"]
    bad = ["실시간 핫딜 · " + b for b in problems(hot, 3, need_at=True, need_deal=True)] + ["쿠팡 베스트 · " + b for b in problems(picks, 10, need_stars=True)]
    print("\n".join(bad) or f"문제 없음: 실시간 핫딜 {len(hot)}개, 쿠팡 베스트 {len(picks)}개")
    sys.exit(bool(bad))

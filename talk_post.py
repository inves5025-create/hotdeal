"""톡방에 붙여 넣을 오늘의 글을 만든다: 가격이 내린 것을 확인한 실시간 핫딜 3~5개와 사이트 주소
  python3 talk_post.py        아침 글을 화면에 적는다 (보내지는 않는다). 오늘 확인한 가격이 없으면 실패로 끝난다
  python3 talk_post.py 저녁    저녁 글: 3시간 안에 다시 확인한 실시간 핫딜만 쓰고, 아침에 쓴 1~5등 다음 상품부터 고른다
"""
import re
import sys
from datetime import datetime

from price_log import KST, day_of, key, load

SITE = "https://inves5025-create.github.io/hotdeal/talk/"


def pct(it):
    return int((it["was"] - it["price"]) / it["was"] * 100) if it.get("was", 0) > it["price"] else 0


def vs_pct(it):
    return int((it["vs"] - it["price"]) / it["vs"] * 100) if it.get("vs", 0) > it["price"] else 0


def power(it):
    """다른 곳과 비교한 차이를 취소선 할인율보다 크게 본다"""
    return max(vs_pct(it) * 2, pct(it))


MOST, LEAST = 5, 3   # 글 하나에 넣는 상품 수
MANY = 8   # 오늘 확인한 핫딜이 이만큼 있으면 "많이 올라왔네요"라고 쓴다


def good(it):
    return pct(it) >= 10 or vs_pct(it) >= 10 or bool(it.get("note"))


def short(it):
    """톡방에 적을 짧은 이름. 상품에 short 가 없으면 이름에서 괄호와 쉼표만 뺀다"""
    return it.get("short") or re.sub(r"\s+", " ", re.sub(r"\([^)]*\)|,", " ", it["name"])).strip()


def post(hot, now, evening=False):
    today = now.astimezone(KST).date().isoformat()
    items = [dict(i) for i in hot.get("items", []) if day_of(i["at"]) == today]
    chosen, seen = [], set()
    ranked = sorted(items, key=lambda i: (bool(i.get("sale")), -power(i)))
    if evening:
        fresh = [i for i in ranked if (now - datetime.fromisoformat(i["at"].replace("Z", "+00:00"))).total_seconds() < 3 * 3600 and good(i)]
        ranked = fresh[MOST:] + fresh[:MOST]
    # 실제로 내린 것을 확인한 상품을 먼저 쓰고, 모자라면 할인율 40% 이상으로 채운 상품(sale)을 쓴다
    for it in ranked:
        if good(it) and key(it["name"]) not in seen and len(chosen) < MOST:
            seen.add(key(it["name"]))
            chosen.append(it)
    if len(chosen) < LEAST:   # 살 만한 특가가 적은 날에는 글을 만들지 않는다
        return None
    d = now.astimezone(KST)
    hello = "아까 못 보신 분들, 아직 살 수 있는 핫딜이에요" if evening else "오늘은 핫딜 좀 많이 올라왔네요" if len(items) >= MANY else "오늘 건진 핫딜이에요"
    out = [f"🌿 알짜 핫딜 {d.month}/{d.day}({'월화수목금토일'[d.weekday()]}){' 저녁' if evening else ''}", hello, ""]
    for it in chosen:   # 한 줄에 상품 하나: 짧은 이름과 가격만 적어 눈에 잘 보이게 한다
        out.append(f"{short(it)} {it['price']}원{' (와우회원가)' if it.get('wow') else ''}")
        out += [f"※ {it[k]}" for k in ("ship", "until") if it.get(k)]
    return "\n".join(out + ["", "실시간핫딜은 금방 품절되거나 가격변동되니", "올려드렸을때 바로 확인해보세요~", "", f"{SITE}?v={d:%m%d}"])   # 날짜를 붙여야 카카오톡이 그날의 새 그림을 보여 준다


if __name__ == "__main__":
    text = post(load("coupang_hot.json"), datetime.now(KST), sys.argv[1:] == ["저녁"])
    print(text or "오늘 확인한 할인 상품이 없어 글을 만들지 않았습니다. (특가가 3개보다 적은 날도 만들지 않습니다)")
    sys.exit(not text)

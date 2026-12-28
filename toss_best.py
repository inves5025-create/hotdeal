"""토스 BEST 목록 정리기: 과일·생활용품과 평점 4.5 미만·후기 100개 미만 자동 제외 + 가격 정보 제거
  python toss_best.py            지금 toss_best.json 을 점검해 과일·가격이 있으면 뺀다 (자동 수집 때마다 실행)
  python toss_best.py 새목록.json   새로 뽑은 목록으로 바꾸면서 같은 규칙을 적용한다
"""
import json
import re
import sys
from datetime import datetime, timedelta, timezone

NOTE = "과일은 직접 테스트해 보니 가격이 저렴해도 품질이 안 좋아서 싹 뺐습니다."
KEEP = ("rank", "name", "tacaItemId", "shortUrl", "thumbnailUrl", "low30", "arrive", "rating", "reviews")   # 이 외의 값(가격, 수수료율 등)은 저장하지 않는다
FRUIT = re.compile(
    r"과일|감귤|귤|한라봉|천혜향|레드향|황금향|카라향|오렌지|자몽|레몬|라임|사과|신고배|나주배|꿀배|햇배|원황배"
    r"|(?<![가-힣0-9A-Za-z])배(?![가-힣])|토마토|딸기|포도|샤인\s*머스[캣켓]|거봉|바나나|망고|복숭아|천도|자두|살구|수박|참외|멜론"
    r"|체리|키위|블루베리|라즈베리|산딸기|복분자|무화과|석류|파인애플|단감|대봉|홍시|용과|리치|아보카도")
# 과일 이름이 들어가도 과일이 아닌 가공식품·생활용품
PROCESSED = re.compile(
    r"주스|쥬스|즙|잼|우유|두유|요거트|요구르트|젤리|소스|케첩|케찹|퓨레|퓌레|음료|에이드|탄산|스파클링|사이다|콜라|워터|차\b|아이스티|식초|씨유|오일|와인"
    r"|과자|쿠키|파이|케이크|빵|초코|초콜릿|사탕|캔디|아이스크림|아이스바|시리얼|그래놀라|통조림|스파게티|파스타|카레|라면"
    r"|세제|유연제|샴푸|린스|바디|로션|크림|비누|치약|향|티슈|방향제|디퓨저|비타민|영양제|프로틴|단백질|식초")


HOUSEHOLD = re.compile(
    r"생리대|오버나이트|라이너|아이크림|크림,|로션|샴푸|린스|바디|비누|치약|칫솔|미스트|헤어|향수|디퓨저|방향제|탈취|세제|유연제"
    r"|키친타[월올]|화장지|휴지|물티슈|마스크|면도|양말|담요|베개|토퍼|매트|비타민|영양제|수건|행주|수세미")


def is_household(name):
    """생활용품은 지금 사이트에 보여 주지 않는다."""
    return bool(HOUSEHOLD.search(name or ""))


def is_fruit(name):
    # '한라봉향', '사과향' 의 '향'은 가공품이지만 천혜향·레드향 같은 품종 이름은 과일이다
    t = re.sub(r"(천혜|레드|황금|카라)향", "감귤", name or "")
    return bool(FRUIT.search(t)) and not PROCESSED.search(t)


MIN_RATING, MIN_REVIEWS, MAX_ITEMS = 4.5, 100, 20   # 평점이나 후기 수를 확인하지 못한 상품도 뺀다
INFO = {   # 토스 화면에 적힌 그대로일 때만 남긴다 (low30: "지금 30일 내 최저가예요" 표시)
    "low30": lambda v: v is True,
    "arrive": lambda v: v in ("오늘도착", "내일도착", "오늘출발", "내일출발"),
    "rating": lambda v: type(v) in (int, float) and 1 <= v <= 5,
    "reviews": lambda v: type(v) is int and v > 0,
}


def same_key(name):
    """용량과 개수를 뺀 상품 이름. 이것이 같으면 용량이나 개수만 다른 같은 상품으로 본다"""
    t = re.sub(r"\d+(?:\.\d+)?\s*(?:kg|g|ml|l|개입|매입|개|병|캔|봉|팩|입|구|포|박스|세트|미|p)(?![A-Za-z가-힣])", "", name, flags=re.I)
    return re.sub(r"[\s,]+", "", t).lower()


def clean(data):
    items = data if isinstance(data, list) else data.get("items", [])
    kept, dropped, seen = [], [], set()
    for it in items:
        if not it.get("name") or not str(it.get("shortUrl", "")).startswith("https://"):
            dropped.append(it.get("name") or "(이름 없음)")
        elif is_fruit(it["name"]) or is_household(it["name"]):
            dropped.append(it["name"])
        elif not INFO["rating"](it.get("rating")) or it["rating"] < MIN_RATING:
            dropped.append(f"{it['name']} (평점 {it.get('rating', '없음')})")
        elif not INFO["reviews"](it.get("reviews")) or it["reviews"] < MIN_REVIEWS:
            dropped.append(f"{it['name']} (후기 {it.get('reviews', '없음')})")
        elif same_key(it["name"]) in seen:
            dropped.append(f"{it['name']} (용량이나 개수만 다른 상품이 이미 있음, 다음 순위로 채워 주세요)")
        elif len(kept) < MAX_ITEMS:
            seen.add(same_key(it["name"]))
            kept.append({k: it[k] for k in KEEP if it.get(k) is not None and INFO.get(k, lambda v: True)(it[k])})
    for i, it in enumerate(kept, 1):
        it["rank"] = i
    return kept, dropped


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else "toss_best.json"
    with open(src, encoding="utf-8") as f:
        raw = json.load(f)
    items, dropped = clean(raw)
    if not items:
        sys.exit("남는 상품이 없어 저장하지 않았습니다. 입력 파일을 확인해 주세요.")
    if src == "toss_best.json" and items == raw.get("items") and raw.get("note") == NOTE:
        print(f"토스 BEST {len(items)}건: 고칠 것 없음")
        return
    now = datetime.now(timezone(timedelta(hours=9))).isoformat(timespec="seconds")
    updated = raw.get("updated") if src == "toss_best.json" else now
    out = {"updated": updated, "source": "sharelink.toss.im/links/best-ranking", "note": NOTE, "items": items}
    if any(k in it for it in items for k in INFO):
        out["infoAt"] = raw.get("infoAt") or now   # 최저가·도착·평점을 본 시각 (화면에는 하루 동안만 보인다)
    with open("toss_best.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"토스 BEST {len(items)}건 저장, 제외 {len(dropped)}건: {dropped}")


if __name__ == "__main__":
    main()

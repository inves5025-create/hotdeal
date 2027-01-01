"""방문자에게 보낼 파일만 _site 폴더에 모은다. 수집 원본, 가격 기록, 프로그램은 사이트에 올리지 않는다"""
import glob
import html
import json
import os
import shutil
from datetime import datetime, timedelta, timezone

OUT = "_site"
SITE = "https://inves5025-create.github.io/hotdeal/"
CHANNELS = {"talk": "톡방", "sns": "스레드·당근카페"}   # 채널별 주소: SITE + talk/ , SITE + sns/
OG_IMAGE = f'<meta property="og:image" content="{SITE}og.png?v=2">'
NEED = ("id", "title", "store", "verdict", "confirmed", "price", "img", "my_link", "category")


def load(name, empty):
    try:
        with open(name, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return empty


def public_deals(data):
    """가격을 확인했고 내 링크와 사진이 있는 쿠팡 식품만 남긴다 (화면의 isHot 과 같은 기준)"""
    ok = [d for d in data.get("deals", []) if d.get("store") == "coupang" and d.get("verdict") == "verified"
          and d.get("my_link") and d.get("img") and d.get("category") != "생활용품"]
    return {"updated": data.get("updated"), "deals": [{k: d[k] for k in NEED if k in d} for d in ok]}


def name_list(files):
    """검색 로봇이 읽을 수 있도록 상품 이름을 글로도 적는다. 가격은 검색 결과에 옛 값이 남을 수 있어 넣지 않는다"""
    out = []
    for name, title in (("coupang_hot.json", "실시간 핫딜"), ("coupang_picks.json", "쿠팡 베스트"),
                        ("toss_best.json", "토스 베스트"), ("singrun_best.json", "싱그런 베스트")):
        items = [html.escape(i["name"]) for i in files[name].get("items", []) if i.get("name")]
        if items:
            out.append(f"<h2>{title}</h2><p>{' · '.join(items)}</p>")
    return "<details><summary>오늘 모은 상품 이름 한눈에 보기</summary>" + "".join(out) + "</details>" if out else ""


def swap(page, old, new):
    if page.count(old) != 1:
        raise SystemExit(f"index.html 에서 바꿀 자리를 찾지 못했습니다: {old}")
    return page.replace(old, new)


def talk_preview(page, day):
    """톡방 링크 그림을 talk-og/ 의 그림으로 날마다 바꾼다. 카카오톡이 옛 그림을 기억하므로 주소에도 날짜(?v=0104)를 붙인다 (talk_post.py 와 같은 형식)"""
    cards = sorted(glob.glob("talk-og/*.png"))
    if not cards:
        return page
    v = f"{day:%m%d}"
    page = swap(page, OG_IMAGE, f'<meta property="og:image" content="{SITE}{cards[day.toordinal() % len(cards)]}?v={v}">')
    return swap(page, f'<meta property="og:url" content="{SITE}talk/">', f'<meta property="og:url" content="{SITE}talk/?v={v}">')


def write_pages(files):
    today = datetime.now(timezone(timedelta(hours=9))).date()
    with open("index.html", encoding="utf-8") as f:
        page = swap(f.read(), "<!--상품이름-->", name_list(files))
    with open(f"{OUT}/index.html", "w", encoding="utf-8") as f:
        f.write(page)
    for path, label in CHANNELS.items():
        os.mkdir(f"{OUT}/{path}")
        copy = swap(page, 'const FROM = "";', f'const FROM = "{label}";')
        copy = swap(copy, f'<meta property="og:url" content="{SITE}">', f'<meta property="og:url" content="{SITE}{path}/">')
        if path == "talk":
            copy = talk_preview(copy, today)
        with open(f"{OUT}/{path}/index.html", "w", encoding="utf-8") as f:
            f.write(copy)
    day = today.isoformat()
    with open(f"{OUT}/sitemap.xml", "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                f"<url><loc>{SITE}</loc><lastmod>{day}</lastmod></url></urlset>\n")


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    os.mkdir(OUT)
    shutil.copy("og.png", OUT)
    if os.path.isdir("talk-og"):
        shutil.copytree("talk-og", f"{OUT}/talk-og")
    # 지도 페이지(맛집 지도)도 사이트에 함께 올린다
    if os.path.isdir("map"):
        shutil.copytree("map", f"{OUT}/map")
    # 인스타 프로필용 링크 모음 페이지도 사이트에 함께 올린다
    if os.path.isdir("link"):
        shutil.copytree("link", f"{OUT}/link")
    # 구글·네이버 소유 확인 파일. 지우면 검색 등록이 풀린다
    for name in glob.glob("google*.html") + glob.glob("naver*.html"):
        shutil.copy(name, OUT)
    files = {"deals.json": public_deals(load("deals.json", {})), "coupang_best.json": load("coupang_best.json", {})}
    for name in ("toss_best.json", "coupang_picks.json", "coupang_hot.json", "singrun_best.json"):
        files[name] = load(name, {"items": []})
    for name, data in files.items():
        with open(f"{OUT}/{name}", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    write_pages(files)
    print("사이트 파일:", ", ".join(f"{n} {os.path.getsize(f'{OUT}/{n}') // 1024}KB" for n in sorted(os.listdir(OUT))))


if __name__ == "__main__":
    main()

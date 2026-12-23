"""방문자에게 보낼 파일만 _site 폴더에 모은다. 수집 원본, 가격 기록, 프로그램은 사이트에 올리지 않는다"""
import json
import os
import shutil

OUT = "_site"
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


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    os.mkdir(OUT)
    for name in ("index.html", "og.png"):
        shutil.copy(name, OUT)
    files = {"deals.json": public_deals(load("deals.json", {})), "coupang_best.json": load("coupang_best.json", {})}
    for name in ("toss_best.json", "coupang_picks.json", "coupang_hot.json", "singrun_best.json"):
        files[name] = load(name, {"items": []})
    for name, data in files.items():
        with open(f"{OUT}/{name}", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print("사이트 파일:", ", ".join(f"{n} {os.path.getsize(f'{OUT}/{n}') // 1024}KB" for n in sorted(os.listdir(OUT))))


if __name__ == "__main__":
    main()

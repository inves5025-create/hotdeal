"""토스 쉐어링크 자동 발급기 (고정 IP 서버에서 실행)
deals.json 에서 토스 딜을 찾아 내 쉐어링크를 발급하고 my_links.json 에 넣는다.
키는 이 서버의 ~/.toss_env 파일에만 있고, 저장소에는 올라가지 않는다.
"""
import json
import os
import time
from datetime import datetime

import requests

TOKEN_URL = "https://oauth2.cert.toss.im/token"
API = "https://sharelink.toss.im/openapi"
ACCESS = os.environ["TOSS_ACCESS_KEY"]
SECRET = os.environ["TOSS_SECRET_KEY"]
PUBLISHER = os.environ["TOSS_PUBLISHER_ID"]
LOG = os.path.expanduser("~/toss_log.json")   # 실패한 상품은 하루 동안 다시 시도하지 않음


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def get_token():
    r = requests.post(TOKEN_URL, timeout=15, data={
        "grant_type": "client_credentials", "client_id": ACCESS,
        "client_secret": SECRET, "scope": "sharelink:read sharelink:write"})
    r.raise_for_status()
    return r.json()["access_token"]


def issue(token, taca_id):
    r = requests.post(f"{API}/links", timeout=15,
                      headers={"Authorization": f"Bearer {token}"},
                      json={"landingType": "PRODUCT", "tacaId": taca_id, "publisherId": PUBLISHER})
    j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code == 200 and j.get("resultType") == "SUCCESS":
        return j["success"]["shortUrl"], None
    return None, f"HTTP {r.status_code} {json.dumps(j, ensure_ascii=False)[:200]}"


def wake_scraper():
    """GitHub 예약 실행이 자주 빠지므로, 15분마다 도는 이 서버가 수집을 직접 시작시킨다.
    토큰에 이 저장소의 Actions 쓰기 권한이 있어야 한다. 토큰 값은 출력하지 않는다."""
    try:
        age = time.time() - datetime.fromisoformat(load("deals.json", {})["updated"]).timestamp()
        if age < 10 * 60:
            print("수집 시작 요청: 방금 수집됨, 건너뜀")
            return
        token = os.environ.get("GITHUB_TOKEN")
        if not token:
            print("수집 시작 요청: GITHUB_TOKEN 없음")
            return
        r = requests.post(
            "https://api.github.com/repos/inves5025-create/hotdeal/actions/workflows/scrape.yml/dispatches",
            timeout=20, json={"ref": "main"},
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
        print(f"수집 시작 요청: HTTP {r.status_code}")
    except Exception as e:  # 여기서 실패해도 토스 링크 발급에는 영향이 없게 한다
        print(f"수집 시작 요청 실패: {type(e).__name__}")


def main():
    deals = load("deals.json", {}).get("deals", [])
    links = load("my_links.json", {})
    log = load(LOG, {})
    now = time.time()
    todo = [d for d in deals if d.get("store") == "toss" and d.get("taca_id")
            and d["id"] not in links
            and now - log.get(str(d["taca_id"]), {}).get("ts", 0) > 86400]
    if not todo:
        print("발급할 토스 딜 없음")
        return
    token = get_token()
    changed = 0
    for d in todo:
        url, err = issue(token, d["taca_id"])
        if url:
            links[d["id"]] = url
            if d.get("product_url"):
                links[d["product_url"]] = url
            changed += 1
            print("발급:", d["title"][:40], url)
        else:
            log[str(d["taca_id"])] = {"ts": now, "err": err, "title": d["title"][:60]}
            print("실패:", d["title"][:40], err)
        time.sleep(0.5)
    with open(LOG, "w", encoding="utf-8") as f:
        json.dump(log, f, ensure_ascii=False, indent=1)
    if changed:
        with open("my_links.json", "w", encoding="utf-8") as f:
            json.dump(links, f, ensure_ascii=False, indent=1)
    print(f"완료: {changed}건 발급")


if __name__ == "__main__":
    try:
        main()
    finally:
        wake_scraper()

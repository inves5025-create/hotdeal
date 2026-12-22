"""쿠팡 파트너스 자동 연동 (최종 승인 후 키를 넣으면 켜진다)
1) deals.json 의 쿠팡 딜을 내 파트너스 링크로 바꿔 my_links.json 에 넣는다.
2) 골드박스와 카테고리 베스트(식품·생활용품)를 하루 한 번 받아 coupang_best.json 에 넣는다.

키는 GitHub 저장소 Settings > Secrets 의 COUPANG_ACCESS_KEY / COUPANG_SECRET_KEY 에만 넣는다.
키가 없으면 아무 일도 하지 않고 끝난다. 직접 넣은 링크는 절대 덮어쓰지 않는다.
"""
import hashlib
import hmac
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone

import requests

HOST = "https://api-gateway.coupang.com"
BASE = "/v2/providers/affiliate_open_api/apis/openapi/v1"
CATEGORIES = {"1012": "식품", "1014": "생활용품"}
MAX_CALLS_PER_HOUR = 8    # 호출이 많으면 키가 정지될 수 있어 넉넉히 낮게 잡는다
BATCH = 20                # 한 번에 변환할 주소 수
BEST_LIMIT = 20
RETRY_HOURS = 24          # 변환에 실패한 주소를 다시 시도하기까지의 시간
KST = timezone(timedelta(hours=9))


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def dump(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def sign(method, path, query, access, secret, now=None):
    ts = (now or datetime.now(timezone.utc)).strftime("%y%m%dT%H%M%SZ")
    sig = hmac.new(secret.encode(), (ts + method + path + query).encode(), hashlib.sha256).hexdigest()
    return f"CEA algorithm=HmacSHA256, access-key={access}, signed-date={ts}, signature={sig}"


class Limit(Exception):
    pass


class Api:
    def __init__(self, access, secret, state):
        self.access, self.secret, self.state = access, secret, state

    def call(self, method, path, query="", body=None):
        now = time.time()
        if now < self.state.get("pause_until", 0):
            raise Limit("이전 호출이 거절되어 쉬는 중")
        calls = [t for t in self.state.get("calls", []) if now - t < 3600]
        if len(calls) >= MAX_CALLS_PER_HOUR:
            raise Limit("이번 시간 호출 한도 도달")
        self.state["calls"] = calls + [int(now)]
        full = BASE + path
        r = requests.request(
            method, HOST + full + (f"?{query}" if query else ""), timeout=20,
            headers={"Authorization": sign(method, full, query, self.access, self.secret),
                     "Content-Type": "application/json;charset=UTF-8"},
            data=json.dumps(body) if body is not None else None)
        if r.status_code in (401, 403, 429):
            self.state["pause_until"] = int(now + 6 * 3600)   # 거절당하면 6시간 쉰다
            raise Limit(f"HTTP {r.status_code} (6시간 쉼)")
        r.raise_for_status()
        j = r.json()
        if str(j.get("rCode")) != "0":
            raise RuntimeError(f"rCode {j.get('rCode')} {str(j.get('rMessage'))[:120]}")
        return j.get("data") or []


def convert(api, deals, links, state):
    """아직 내 링크가 없는 쿠팡 상품 주소를 변환한다."""
    now = time.time()
    failed = {u: t for u, t in state.get("failed", {}).items() if now - t < RETRY_HOURS * 3600}
    todo = {}
    for d in deals:
        u = d.get("product_url") or ""
        if d.get("store") != "coupang" or not re.match(r"https://(www|m)\.coupang\.com/", u):
            continue
        if d["id"] in links or u in failed:
            continue
        if u in links:
            continue
        todo.setdefault(u, []).append(d["id"])
    urls = list(todo)[:BATCH]
    done = 0
    if urls:
        got = {x.get("originalUrl"): x.get("shortenUrl") for x in api.call("POST", "/deeplink", body={"coupangUrls": urls})}
        for u in urls:
            short = got.get(u)
            if short and short.startswith("https://"):
                links[u] = short
                for i in todo[u]:
                    links[i] = short
                done += 1
            else:
                failed[u] = int(now)
    state["failed"] = failed
    return done


def slim(items):
    out = []
    for x in items:
        if not str(x.get("productUrl", "")).startswith("https://"):
            continue
        out.append(dict(name=x.get("productName"), price=x.get("productPrice"), img=x.get("productImage"),
                        url=x["productUrl"], rocket=bool(x.get("isRocket")), free=bool(x.get("isFreeShipping")),
                        category=x.get("categoryName")))
    return out


def refresh_best(api, best, now):
    """골드박스는 매일 오전 7시 30분에 바뀌므로 8시 이후 하루 한 번만 받는다."""
    day = (now - timedelta(hours=8)).strftime("%Y-%m-%d")
    done = best.setdefault("days", {})
    if done.get("goldbox") != day:
        best["goldbox"] = slim(api.call("GET", "/products/goldbox"))
        done["goldbox"] = day
        best["updated"] = now.isoformat()
    for cid, name in CATEGORIES.items():
        if done.get(cid) != day:
            best.setdefault("best", {})[name] = slim(
                api.call("GET", f"/products/bestcategories/{cid}", f"limit={BEST_LIMIT}"))
            done[cid] = day
            best["updated"] = now.isoformat()


def main():
    access, secret = os.environ.get("COUPANG_ACCESS_KEY"), os.environ.get("COUPANG_SECRET_KEY")
    if not (access and secret):
        print("쿠팡 키 없음: 건너뜀 (승인 후 Secrets 에 넣으면 자동으로 켜집니다)")
        return
    data = load("deals.json", {})
    deals = data.get("deals", [])
    links = load("my_links.json", {})
    state = load("coupang_state.json", {})
    best = load("coupang_best.json", {})
    api = Api(access, secret, state)
    for name, job in (("링크 변환", lambda: convert(api, deals, links, state)),
                      ("골드박스·베스트", lambda: refresh_best(api, best, datetime.now(KST)))):
        try:
            print(f"{name}: 완료 {job() or ''}")
        except (Limit, RuntimeError, requests.RequestException, ValueError) as e:
            print(f"{name}: 건너뜀 - {type(e).__name__} {e}")
    for d in deals:
        d["my_link"] = links.get(d["id"]) or links.get(d.get("product_url") or "")
    dump("my_links.json", links)
    dump("coupang_state.json", state)
    if best:
        dump("coupang_best.json", best)
    if deals:
        dump("deals.json", data)


if __name__ == "__main__":
    main()

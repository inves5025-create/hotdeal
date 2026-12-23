"""쿠팡 가격 기록장: 확인한 가격을 하루 한 칸씩 price_log.json 에 쌓는다
  python3 price_log.py              지금 목록(coupang_hot·picks·seen)의 가격을 기록한다
  - h: 상품 페이지에서 본 가격, p: 인플루언서 목록에서 본 가격. 쿠폰 차이로 값이 달라 섞어 비교하지 않는다
  - 하루에 여러 번 보면 가장 싼 값을 남기고, 90일이 지난 기록은 지운다
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone

KST, KEEP_DAYS, LOG = timezone(timedelta(hours=9)), 90, "price_log.json"


def key(name):
    return re.sub(r"[\s,()\[\]]+", "", str(name)).lower()


def day_of(at):
    return datetime.fromisoformat(str(at).replace("Z", "+00:00")).astimezone(KST).date().isoformat()


def add(log, item, src, at):
    """기록이 바뀌면 True. 값이나 시각이 이상하면 기록하지 않는다"""
    price = item.get("price")
    try:
        day = day_of(at)
    except ValueError:
        return False
    if type(price) is not int or not 100 <= price <= 1_000_000 or not item.get("name"):
        return False
    row = log.setdefault(key(item["name"]), {"name": item["name"]})
    days = dict(map(tuple, row.get(src, [])))
    if days.get(day, price + 1) <= price:
        return False
    days[day] = price
    row[src] = [list(x) for x in sorted(days.items())]
    return True


def prune(log, today):
    old = (datetime.fromisoformat(today) - timedelta(days=KEEP_DAYS)).date().isoformat()
    for k in list(log):
        for src in ("h", "p"):
            if src in log[k]:
                log[k][src] = [r for r in log[k][src] if r[0] > old]
                if not log[k][src]:
                    del log[k][src]
        if not ("h" in log[k] or "p" in log[k]):
            del log[k]


def record(log, hot=None, picks=None, seen=None):
    n = sum(add(log, it, "h", it.get("at")) for it in (hot or {}).get("items", []))
    for d in (picks, seen):
        n += sum(add(log, it, "p", (d or {}).get("updated")) for it in (d or {}).get("items", []))
    return n


def load(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(log):
    with open(LOG, "w", encoding="utf-8") as f:
        f.write("{\n" + ",\n".join(f"{json.dumps(k, ensure_ascii=False)}: {json.dumps(log[k], ensure_ascii=False)}" for k in sorted(log)) + "\n}\n")


if __name__ == "__main__":
    log = load(LOG)
    n = record(log, load("coupang_hot.json"), load("coupang_picks.json"), load("coupang_seen.json"))
    prune(log, datetime.now(KST).date().isoformat())
    save(log)
    print(f"가격 기록 {n}건 추가, 상품 {len(log)}개")

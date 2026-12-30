"""쿠팡 가격 기록장: 확인한 가격을 하루 한 칸씩 price_log.json 에 쌓는다
  python3 price_log.py              지금 목록(coupang_hot·picks·seen)의 가격을 기록한다
  python3 price_log.py drops        오늘 확인한 상품 중 최근 7일 최고가보다 많이 내린 순서로 적는다 (기록은 바꾸지 않는다)
  - h: 상품 페이지에서 본 가격, p: 인플루언서 목록에서 본 가격. 쿠폰 차이로 값이 달라 섞어 비교하지 않는다
  - o: 쿠팡이 아닌 쇼핑몰의 가격 (이름 앞에 쇼핑몰을 붙여 따로 기록한다)
  - 하루에 여러 번 보면 가장 싼 값을 남기고, 90일이 지난 기록은 지운다
"""
import json
import os
import re
import sys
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
        for src in ("h", "p", "o"):
            if src in log[k]:
                log[k][src] = [r for r in log[k][src] if r[0] > old]
                if not log[k][src]:
                    del log[k][src]
        if not any(src in log[k] for src in "hpo"):
            del log[k]


def named(it):
    """기록에 쓸 (이름을 붙인 상품, 종류). 와우회원가는 인플루언서 목록 가격과 같으므로 p 에 쌓는다"""
    if it.get("shop"):
        return dict(it, name=f"[{it['shop']}] {it['name']}"), "o"
    return it, "p" if it.get("list") or it.get("wow") else "h"


def record(log, hot=None, picks=None, seen=None):
    n = sum(add(log, *named(it), it.get("at")) for it in (hot or {}).get("items", []))
    for d in (picks, seen):
        n += sum(add(log, it, "p", (d or {}).get("updated")) for it in (d or {}).get("items", []))
    return n


def drops(log, today, days=7, least=3, percent=5):
    """[내린 비율, 이름, 7일 최고가, 오늘 가격, 확인한 날 수] 를 많이 내린 순서로"""
    start, out = (datetime.fromisoformat(today) - timedelta(days=days)).date().isoformat(), []
    for row in log.values():
        for src in ("h", "p", "o"):
            rec = [r for r in row.get(src, []) if r[0] >= start]
            if len(rec) < least or rec[-1][0] != today:
                continue
            top, now = max(p for _, p in rec), rec[-1][1]
            if (top - now) * 100 >= top * percent:
                out.append([round((top - now) / top * 100), row["name"], top, now, len(rec)])
    return sorted(out, key=lambda x: -x[0])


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
    if sys.argv[1:] == ["drops"]:
        rows = drops(log, datetime.now(KST).date().isoformat())
        print("\n".join(f"-{p}% {n}: {a:,}원 → {b:,}원 (7일 중 {d}일 확인)" for p, n, a, b, d in rows) or "아직 7일 비교를 할 만큼 기록이 쌓이지 않았거나 내린 상품이 없습니다.")
        sys.exit()
    n = record(log, load("coupang_hot.json"), load("coupang_picks.json"), load("coupang_seen.json"))
    prune(log, datetime.now(KST).date().isoformat())
    save(log)
    print(f"가격 기록 {n}건 추가, 상품 {len(log)}개")

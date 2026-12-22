"""알짜 핫딜 수집기
뽐뿌 / 루리웹 / 클리앙 핫딜 게시판을 긁어 와서
1) 종료·품절 제외  2) 추천·댓글 기준 통과  3) 다나와 최저가와 비교
한 결과를 deals.json 으로 저장한다. GitHub Actions 가 주기적으로 실행한다.
"""
import json
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urljoin
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

KST = timezone(timedelta(hours=9))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
S = requests.Session()
S.headers.update({"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})

# ── 기준값 (여기 숫자만 바꾸면 기준이 바뀝니다) ─────────────────
MIN_VOTES = {"뽐뿌": 3, "루리웹": 3, "클리앙": 3, "아카라이브": 3}   # 추천 수
MIN_COMMENTS = 10                                   # 또는 댓글 수
MAX_AGE_HOURS = 72                                  # 3일 지난 글은 제외
# 가격 비교 사이트에 묻는 횟수를 줄여 차단을 막는다
FRESH_HOURS = 12       # 비교 가격을 찾은 상품을 다시 묻는 간격
EMPTY_HOURS = 6        # 결과가 없던 상품을 다시 묻는 간격
FAIL_HOURS = 2         # 막혔거나 실패한 상품을 다시 묻는 간격
STALE_HOURS = 24       # 다시 묻지 못할 때 이전 비교 가격을 써도 되는 시간
MAX_LOOKUPS = 12       # 한 번 실행에 묻는 최대 횟수 (나머지는 다음 15분에)

KEEP_HOURS = 12        # 사이트가 막혔을 때 이전에 모은 딜을 유지하는 시간
MAX_GAP = 0.6          # 비교 가격보다 60% 넘게 싸면 비교 대상이 잘못됐을 가능성이 커서 '검증 완료'로 보지 않음

FOOD_KW = ("쌀10kg 쌀20kg 햅쌀 백미 현미 교자 고기 한우 한돈 돼지 삼겹 목살 닭 치킨 오리 만두 라면 진라면 열라면 신라면 국수 냉면 짜장 짬뽕 커피 아메리카노 원두 우유 두유 치즈 요거트 "
           "과일 사과 신고배 귤 감귤 한라봉 딸기 포도 키위 바나나 망고 수박 김치 생수 음료 콜라 펩시 사이다 토레타 주스 미에로화이바 제로 "
           "과자 스낵 초콜릿 아이스크림 빵 케이크 떡 즙 홍삼 영양제 비타민 유산균 견과 아몬드 계란 달걀 죠리퐁 "
           "연어 새우 오징어 고등어 갈치 굴 전복 조미김 김밥 미역 참치 햄 스팸 소시지 어묵 카레 소스 간장 고추장 "
           "된장 참기름 식용유 설탕 소금 밀키트 도시락 시리얼 씨리얼 꿀 녹차 보리차 국밥 곰탕 설렁탕 찌개 볶음밥 피자 햇반 "
           "말랭이 고구마 감자 양파 마늘 채소 샐러드 단백질 프로틴 식품").split()
LIFE_KW = ("휴지 화장지 물티슈 키친타올 키친타월 세제 섬유유연제 유연제 표백제 샴푸 린스 컨디셔너 트리트먼트 "
           "바디워시 바디로션 핸드워시 비누 치약 칫솔 가글 구강 기저귀 생리대 면도기 면도날 수세미 고무장갑 "
           "쓰레기봉투 종량제 지퍼백 위생백 위생장갑 랩 호일 탈취제 방향제 제습제 섬유탈취 클리너 청소포 "
           "물걸레 행주 마스크 건전지 휴지통 수건 타월 생활용품 세정제 락스 캡슐세제 디퓨저 손소독").split()


def fetch(url, timeout=20, tries=3):
    """시간 초과·연결 끊김·429·5xx 는 잠시 쉬었다 다시 시도한다. 403 은 차단이므로 다시 시도하지 않는다."""
    why = ""
    for i in range(tries):
        if i:
            time.sleep(3 * i)
        try:
            r = S.get(url, timeout=(10, timeout))
        except requests.Timeout:
            why = "응답 시간 초과"
            continue
        except requests.ConnectionError:
            why = "연결 실패"
            continue
        if r.status_code == 429 or r.status_code >= 500:
            why = f"HTTP {r.status_code}"
            continue
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}")
        return r
    raise RuntimeError(f"{why} ({tries}번 시도)")


def now_kst():
    return datetime.now(KST)


def to_int(s):
    m = re.search(r"\d[\d,]*", s or "")
    return int(m.group().replace(",", "")) if m else 0


def classify(title, src_cat=""):
    t = title + " " + src_cat
    if any(k in src_cat for k in ("식품", "음식")):
        return "식품"
    if "생활" in src_cat:
        return "생활용품"
    if any(k in t for k in LIFE_KW):
        return "생활용품"
    if any(k in t for k in FOOD_KW):
        return "식품"
    return None


def parse_price(title):
    """제목 괄호 안의 가격을 읽는다. 예) (29,950원/무배) → 29950"""
    groups = re.findall(r"\(([^()]*)\)", title)
    for g in reversed(groups):
        m = re.search(r"(\d{1,3}(?:,\d{3})+|\d{3,})\s*원?", g)
        if m:
            v = int(m.group(1).replace(",", ""))
            if v >= 100:
                return v
    m = re.search(r"(\d{1,3}(?:,\d{3})+)\s*원", title)
    return int(m.group(1).replace(",", "")) if m else None


def free_ship(title):
    return bool(re.search(r"무료|무배|무료배송|배송비\s*0", title))


# ── 뽐뿌 ─────────────────────────────────────────────────
def scrape_ppomppu(out):
    urls = [
        "https://www.ppomppu.co.kr/zboard/zboard.php?id=ppomppu&category=6&page=1",
        "https://www.ppomppu.co.kr/zboard/zboard.php?id=ppomppu&category=6&page=2",
        "https://www.ppomppu.co.kr/zboard/zboard.php?id=ppomppu&page=1",
        "https://www.ppomppu.co.kr/zboard/zboard.php?id=ppomppu&page=2",
        "https://www.ppomppu.co.kr/zboard/zboard.php?id=ppomppu&page=3",
    ]
    blocked = 0
    for url in urls:
        r = S.get(url, timeout=20)
        if r.status_code != 200:
            blocked += 1
            if blocked >= 2 and not out:
                raise RuntimeError(f"HTTP {r.status_code} 차단")
            continue
        html = r.content.decode("cp949", "replace")
        soup = BeautifulSoup(html, "html.parser")
        for tr in soup.select("tr.baseList"):
            a = tr.select_one("a.baseList-title")
            if not a:
                continue
            no = to_int(tr.select_one(".baseList-numb").get_text() if tr.select_one(".baseList-numb") else "")
            title = a.get_text(" ", strip=True)
            cat = (tr.select_one(".baseList-small").get_text(strip=True) if tr.select_one(".baseList-small") else "")
            rec = tr.select_one(".baseList-rec")
            votes = to_int(rec.get_text()) if rec else 0
            c = tr.select_one(".baseList-c")
            comments = to_int(c.get_text()) if c else 0
            ended = bool(tr.select_one(".end2")) or "end_icon" in str(tr)
            hot = "pop_icon" in str(tr)
            t_td = tr.find("td", attrs={"title": re.compile(r"\d{2}\.\d{2}\.\d{2}")})
            posted = None
            if t_td:
                try:
                    posted = datetime.strptime(t_td["title"], "%y.%m.%d %H:%M:%S").replace(tzinfo=KST)
                except ValueError:
                    pass
            thumb = tr.select_one("a.baseList-thumb img")
            img = ("https:" + thumb["src"]) if thumb and thumb.get("src", "").startswith("//") else None
            out.append(dict(source="뽐뿌", id=f"pp{no}", title=title, src_cat=cat,
                            url=urljoin("https://www.ppomppu.co.kr/zboard/", a["href"]),
                            votes=votes, comments=comments, ended=ended, hot_badge=hot,
                            posted=posted, img=img))
        time.sleep(1)


# ── 루리웹 ────────────────────────────────────────────────
def scrape_ruliweb(out):
    for cate in (12, 17):  # 12 음식, 17 생활용품
        for page in (1, 2):
            url = f"https://bbs.ruliweb.com/market/board/1020?cate={cate}&page={page}"
            soup = BeautifulSoup(fetch(url).text, "html.parser")
            for tr in soup.select("tr.table_body.blocktarget"):
                cls = tr.get("class", [])
                if "notice" in cls or "daewon_ad" in cls or "best" in cls:
                    continue
                a = tr.select_one("a.subject_link")
                if not a:
                    continue
                rid = to_int(tr.select_one("td.id").get_text() if tr.select_one("td.id") else "")
                rep = a.select_one(".num_reply")
                comments = to_int(rep.get_text()) if rep else 0
                if rep:
                    rep.extract()
                title = a.get_text(" ", strip=True)
                subj = tr.select_one("td.subject").get_text(" ", strip=True)
                ended = "[종료]" in subj or "품절" in subj
                cat = tr.select_one("td.divsn").get_text(strip=True) if tr.select_one("td.divsn") else ""
                votes = to_int(tr.select_one("td.recomd").get_text()) if tr.select_one("td.recomd") else 0
                tt = tr.select_one("td.time").get_text(strip=True) if tr.select_one("td.time") else ""
                posted = None
                try:
                    if re.fullmatch(r"\d{1,2}:\d{2}", tt):
                        h, m = map(int, tt.split(":"))
                        posted = now_kst().replace(hour=h, minute=m, second=0, microsecond=0)
                        if posted > now_kst():
                            posted -= timedelta(days=1)
                    elif re.fullmatch(r"\d{4}\.\d{2}\.\d{2}", tt):
                        posted = datetime.strptime(tt, "%Y.%m.%d").replace(tzinfo=KST)
                except ValueError:
                    pass
                out.append(dict(source="루리웹", id=f"ru{rid}", title=title, src_cat=cat,
                                url=a["href"].split("?")[0], votes=votes, comments=comments,
                                ended=ended, hot_badge=False, posted=posted, img=None))
            time.sleep(1)


# ── 클리앙 알뜰구매 ───────────────────────────────────────
def scrape_clien(out):
    for po in (0, 1, 2):
        url = f"https://www.clien.net/service/board/jirum?category=1000236&po={po}"
        r = fetch(url)
        soup = BeautifulSoup(r.text, "html.parser")
        for row in soup.select("div.list_item.symph_row"):
            subj = row.select_one("span.list_subject")
            a = (row.select_one('a[data-role="list-title-text"]')
                 or (subj.select_one('a[href*="/service/board/jirum/"]') if subj else None))
            if not (subj and a):
                continue
            href = a.get("href", "")
            sn = row.get("data-board-sn")
            if not sn:
                m_sn = re.search(r"/service/board/jirum/(\d+)", href)
                sn = m_sn.group(1) if m_sn else None
            if not sn:
                continue
            title = (subj.get("title") or a.get_text(" ", strip=True)).strip()
            if not title or "삭제된 게시물" in title:
                continue
            votes_el = row.select_one(".list_symph em, .list_symph span")
            votes = to_int(votes_el.get_text()) if votes_el else 0
            c_el = row.select_one(".rSymph05, .reply_symph")
            comments = to_int(row.get("data-comment-count") or (c_el.get_text() if c_el else "0"))
            ended = ("sold_out" in row.get("class", [])
                     or bool(re.search(r"종료|품절|마감", title)))
            ts = row.select_one(".timestamp")
            posted = None
            if ts:
                try:
                    posted = datetime.strptime(ts.get_text(strip=True), "%Y-%m-%d %H:%M:%S").replace(tzinfo=KST)
                except ValueError:
                    pass
            img_el = row.select_one(".list_thumbnail img")
            img = img_el.get("src") if img_el and img_el.get("src", "").startswith("https://") else None
            out.append(dict(source="클리앙", id=f"cl{sn}", title=title, src_cat="",
                            url=f"https://www.clien.net/service/board/jirum/{sn}",
                            votes=votes, comments=comments, ended=ended, hot_badge=False,
                            posted=posted, img=img))
        time.sleep(1)


# ── 아카라이브 핫딜 ───────────────────────────────────────
def scrape_arca(out):
    for p in (1, 2):
        url = f"https://arca.live/b/hotdeal?category=food&p={p}"
        r = fetch(url)
        soup = BeautifulSoup(r.text, "html.parser")
        for row in soup.select("div.vrow.hybrid"):
            a = row.select_one("a.title.hybrid-title")
            if not a:
                continue
            href = a.get("href", "")
            m_id = re.search(r"/b/hotdeal/(\d+)", href)
            if not m_id:
                continue
            sn = m_id.group(1)
            c_el = row.select_one(".comment-count")
            comments = to_int(c_el.get_text()) if c_el else 0
            if c_el:
                c_el.decompose()
            title = a.get_text(" ", strip=True)
            if not title:
                continue
            store_el = row.select_one(".deal-store")
            store_txt = store_el.get_text(strip=True) if store_el else ""
            price_el = row.select_one(".deal-price")
            price = to_int(price_el.get_text()) if price_el else None
            ship_txt = row.get_text(" ", strip=True)
            free = ("무료" in ship_txt) or ("무배" in ship_txt)
            v_el = row.select_one(".col-rate")
            votes = to_int(v_el.get_text()) if v_el else 0
            t_el = row.select_one("time[datetime]")
            posted = None
            if t_el:
                try:
                    posted = datetime.fromisoformat(t_el["datetime"].replace("Z", "+00:00")).astimezone(KST)
                except ValueError:
                    pass
            ended = bool(row.select_one(".deal-close, .close-deal")) or bool(re.search(r"종료|품절|마감", title))
            img_el = row.select_one(".vrow-preview img")
            img = img_el.get("src") if img_el and img_el.get("src", "").startswith(("http://", "https://", "//")) else None
            if img and img.startswith("//"):
                img = "https:" + img
            full_title = f"[{store_txt}] {title}" if store_txt and f"[{store_txt}]" not in title else title
            out.append(dict(source="아카라이브", id=f"ac{sn}", title=full_title, src_cat="식품",
                            url=f"https://arca.live/b/hotdeal/{sn}",
                            votes=votes, comments=comments, ended=ended, hot_badge=False,
                            posted=posted, img=img, price=price, free_ship=free))
        time.sleep(1)


# ── 다나와 최저가 비교 ─────────────────────────────────────
STOP = set("무료 무배 무료배송 카드 쿠폰 할인 특가 핫딜 역대급 최저가 행사 적용 등 외 및 택1 선택".split())


def clean_for_search(title):
    t = re.sub(r"\[[^\]]*\]", " ", title)
    t = re.sub(r"\([^)]*\)", " ", t)
    t = re.sub(r"\([^)]*$", " ", t)          # 제목이 잘려 괄호가 안 닫힌 가격도 검색어에서 뺀다
    t = re.sub(r"[^\w\s.x×*]", " ", t)
    words = [w for w in t.split() if w not in STOP]
    return " ".join(words[:8])


def norm(s):
    return re.sub(r"\s+", "", s.lower()).replace("×", "x").replace("*", "x")


DANAWA_OK = [True]   # 다나와가 한 번 막히면 이번 실행에서는 더 묻지 않고 바로 에누리로 간다


def danawa_lookup(query):
    """다나와 통합검색 결과를 읽는다. 403 등 차단 시 에누리 Schema.org JSON-LD로 대체한다."""
    if not DANAWA_OK[0]:
        return enuri_lookup(query)
    url = "https://search.danawa.com/dsearch.php?query=" + quote(query)
    try:
        r = S.get(url, timeout=(10, 25))
    except requests.RequestException:
        r = None
    if r is None or r.status_code != 200:
        DANAWA_OK[0] = False
    if r is not None and r.status_code == 200:
        t = r.text
        u = t.replace('\\\\\\"', '"').replace('\\"', '"')
        out = []
        for chunk in u.split('"prodType":')[1:]:
            head = re.match(r'(\d),"productSeq":"([^"]+)"', chunk)
            nm = re.search(r'"productName":"([^"]*)"', chunk)
            mp = re.search(r'"minPrice":(\d+)', chunk)
            tp = re.search(r'"totalPrice":(\d+)', chunk)
            if not (head and nm and mp) or int(mp.group(1)) <= 0:
                continue
            ptype, seq = head.groups()
            name = re.sub(r"\\u003c/?b\\u003e|<.*?>", "", nm.group(1)).strip()
            link = (f"https://prod.danawa.com/info/?pcode={seq}" if ptype == "1"
                    else "https://search.danawa.com/dsearch.php?query=" + quote(query))
            out.append(dict(code=seq, name=name, min=int(mp.group(1)),
                            total=int(tp.group(1)) if tp else int(mp.group(1)), url=link))
            if len(out) >= 15:
                break
        if out:
            return out
    return enuri_lookup(query)


def enuri_lookup(query):
    """에누리 검색 결과 내 Schema.org JSON-LD에서 최저가 상품 목록을 읽는다."""
    url = "https://www.enuri.com/search.jsp?keyword=" + quote(query)
    r = fetch(url, timeout=25, tries=2)
    out = []
    text = r.text.replace('\\"', '"')
    for m in re.finditer(
        r'"offers":\{[^}]*"price":(\d+)[^}]*\}.{0,600}?"name":"([^"]+)","sku":"([^"]+)"',
        text,
    ):
        price_s, name, sku = m.groups()
        price = int(price_s)
        if price <= 0:
            continue
        out.append(dict(
            code=f"en{sku}",
            name=name.strip(),
            min=price,
            total=price,
            url=f"https://price.enuri.com/catalog/{sku}",
        ))
        if len(out) >= 25:
            break
    if not out:
        for m in re.finditer(
            r'"@type":"Product","name":"([^"]+)","sku":"([^"]+)".{0,600}?"offers":\{[^}]*"price":(\d+)',
            text,
        ):
            name, sku, price_s = m.groups()
            price = int(price_s)
            if price <= 0:
                continue
            out.append(dict(
                code=f"en{sku}",
                name=name.strip(),
                min=price,
                total=price,
                url=f"https://price.enuri.com/catalog/{sku}",
            ))
            if len(out) >= 25:
                break
    return out


MEASURE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|g|ml|l|매|롤|장|정|캡슐|포|구|미)(?!(?!x\s*\d)[a-z])", re.I)
COUNT_RE = re.compile(r"(\d+)\s*(개입|개|입|봉지|봉|팩|병|캔|컵|박스|세트)|[x×*]\s*(\d+)(?!\s*(?:개|입|봉|팩|병|캔|컵|박스|세트|\d|\.|kg|g|ml|l))", re.I)
OPTION_RE = re.compile(r"골라\s*담기|택\s*\d|택일|중\s*선택|옵션\s*선택|\d+개\s*/\s*\d+개")


def measures(text):
    """용량·장수를 같은 단위로 맞춘다. 1kg = 1000g, 1.5L = 1500ml"""
    out = set()
    for num, unit in MEASURE_RE.findall(text):
        v, u = float(num), unit.lower()
        if u == "kg":
            v, u = v * 1000, "g"
        elif u == "l":
            v, u = v * 1000, "ml"
        out.add((round(v, 1), u))
    return out


def counts(text):
    """총 개수 후보. '12입 468g x 2개'는 2개로도 24개로도 볼 수 있어 둘 다 돌려준다."""
    whole = re.search(r"총\s*(\d+)\s*(?:개입|개|입|봉지|봉|팩|병|캔)", text)
    if whole:
        return {int(whole.group(1))}
    outer = total = 1
    for num, unit, mult in COUNT_RE.findall(text):
        n = int(num or mult)
        total *= n
        if unit not in ("입", "개입"):
            outer *= n
    return {outer, total}


def parts(text):
    """'라면 10개 + 즉석밥 5개'처럼 수량이 붙은 상품이 몇 가지인지 나눈다."""
    ps = [x for x in text.split("+") if x.strip()]
    return ps if sum(bool(measures(x) or COUNT_RE.search(x)) for x in ps) > 1 else [text]


def same_pack(title, name):
    """용량과 개수가 같은 상품인가. 다른 상품이 끼워진 묶음, 옵션 선택형은 다른 상품으로 본다."""
    if OPTION_RE.search(name) and not OPTION_RE.search(title):
        return False
    if "+" in title and "+" not in name or " + " in name and "+" not in title:
        return False
    tp, np_ = parts(title), parts(name)
    if len(tp) != len(np_):
        return False
    if not measures(title) <= measures(name):
        return False
    left = [counts(x) for x in np_]
    for want in (counts(x) for x in tp):
        hit = next((c for c in left if c & want), None)
        if hit is None:
            return False
        left.remove(hit)
    return True


def best_match(title, products, free):
    """같은 상품으로 볼 수 있는 것들 중 가장 싼 비교 가격을 고른다."""
    q_tokens = [w for w in clean_for_search(title).split() if len(w) > 1]
    if not q_tokens:
        return None
    head = re.sub(r"^\s*\[[^\]]*\]", " ", title)
    # 가격이 든 괄호만 지운다. (4캔) 같은 수량 괄호는 남긴다
    head = re.sub(r"\([^()]*(?:원|무료|무배)[^()]*\)?", " ", head)
    need = 0.6 if (measures(head) or COUNT_RE.search(head)) else 0.8   # 수량이 없는 제목은 이름이 더 많이 겹쳐야 한다
    best = None
    for p in products:
        pn = norm(p["name"])
        if not same_pack(head, p["name"]):
            continue
        score = sum(1 for w in q_tokens if norm(w) in pn) / len(q_tokens)
        if score < need:
            continue
        ref = p["total"] if free else p["min"]
        if best is None or ref < best["price"]:
            best = dict(name=p["name"], price=ref, url=p["url"], match=round(score, 2))
    return best


def load_cache():
    try:
        with open("danawa_cache.json", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


# ── 쇼핑몰 판별 · 상품 주소 · 내 링크 ────────────────────────
import base64
from urllib.parse import urlparse, parse_qs

STORES = [  # (코드, 제목 대괄호 키워드, 주소 도메인)
    ("coupang", ("쿠팡",), ("coupang.com", "coupa.ng")),
    ("toss", ("토스",), ("toss.shopping", "toss.im")),
    ("gmarket", ("지마켓", "G마켓", "g마켓", "gmarket"), ("gmarket.co.kr", "gmkt.kr")),
    ("auction", ("옥션",), ("auction.co.kr",)),
    ("naver", ("네이버", "스마트스토어", "N페이", "네페"), ("naver.com", "naver.me")),
    ("11st", ("11번가", "십일번가"), ("11st.co.kr",)),
]


def detect_store(title, url=""):
    host = urlparse(url).netloc.lower() if url else ""
    for code, _, domains in STORES:
        if host and any(host == d or host.endswith("." + d) for d in domains):
            return code
    m = re.match(r"\s*\[([^\]]+)\]", title)
    head = m.group(1) if m else title[:12]
    for code, words, _ in STORES:
        if any(w.lower() in head.lower() for w in words):
            return code
    return None


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def unwrap_ruliweb_url(url):
    """bbs.ruliweb.com/link?ol=... 및 unsafelink.com/... 래퍼 주소를 실제 쇼핑몰 URL로 푼다."""
    if not url:
        return url
    if url.startswith("https://unsafelink.com/"):
        url = url[len("https://unsafelink.com/"):]
    elif url.startswith("http://unsafelink.com/"):
        url = url[len("http://unsafelink.com/"):]
    if "bbs.ruliweb.com/link" not in url:
        return url
    qs = parse_qs(urlparse(url).query)
    ol = qs.get("ol", [""])[0]
    if ol and ol.startswith("http"):
        return ol
    try:
        r = S.get(url, timeout=10, allow_redirects=False)
        loc = r.headers.get("Location", "")
        if loc.startswith("http"):
            return loc
    except requests.RequestException:
        pass
    return url


def fetch_product_url(d):
    """게시글 본문에서 실제 쇼핑몰 주소를 꺼낸다."""
    if d["source"] == "뽐뿌":
        html = S.get(d["url"], timeout=20).content.decode("cp949", "replace")
        for m in re.finditer(r"s\.ppomppu\.co\.kr\?[^\"'\s>]*", html):
            q = parse_qs(urlparse("https://" + m.group(0).replace("&amp;", "&")).query)
            t = q.get("target", [""])[0]
            if t:
                try:
                    u = base64.b64decode(t + "=" * (-len(t) % 4)).decode("utf-8", "replace")
                    if u.startswith("http"):
                        return u
                except ValueError:
                    pass
        return None
    soup = BeautifulSoup(fetch(d["url"], tries=2).text, "html.parser")
    if d["source"] == "루리웹":
        a = soup.select_one(".source_url a[href^=http]")
        return unwrap_ruliweb_url(a["href"]) if a else None
    if d["source"] == "클리앙":
        for a in soup.select(".post_article a[href^=http]"):
            if "clien.net" not in a["href"]:
                return a["href"]
    if d["source"] == "아카라이브":
        for tr in soup.select("table tr"):
            th = tr.select_one("th, td")
            if th and "링크" in th.get_text(strip=True):
                a = tr.select_one('a[href^="http"]')
                if a:
                    return a["href"]
        for a in soup.select('.article-content a[href^="http"]'):
            href = a.get("href", "")
            if any(k in href for k in ("toss.shopping", "coupang", "naver.com", "11st", "gmarket", "auction", "ohou.se", "ssg.com", "lotteon")):
                return href
    return None


def toss_taca_id(url):
    """토스 주소(줄임 주소면 따라가서)에서 /t/숫자 를 꺼낸다."""
    if not url:
        return None
    m = re.search(r"toss\.shopping/t/(\d+)", url)
    if not m and re.search(r"toss\.(shopping|im)/_m/", url):
        try:
            r = S.get(url, timeout=15, allow_redirects=True)
            hist = [h.headers.get("Location", "") for h in r.history] + [r.url, r.text[:5000]]
            for h in hist:
                m = re.search(r"toss\.shopping/t/(\d+)", h or "")
                if m:
                    break
        except requests.RequestException:
            return None
    return int(m.group(1)) if m else None


# ── 메인 ─────────────────────────────────────────────────
def refresh_prices(queries, cache, now_ts, errors):
    """비교 가격이 필요한 상품만 골라 묻는다. 한 번도 못 찾은 상품이 먼저, 그다음 오래된 순서."""
    # 다나와가 막혀 있으면 6시간 동안은 묻지 않고 에누리로 간다
    block = cache.get("_danawa_block")
    DANAWA_OK[0] = not block or now_ts - block["ts"] > 6 * 3600
    due = []
    for q in dict.fromkeys(queries):
        c = cache.get(q)
        if c and now_ts - c.get("fail", 0) < FAIL_HOURS * 3600:
            continue
        if c and now_ts - c["ts"] < (FRESH_HOURS if c.get("products") else EMPTY_HOURS) * 3600:
            continue
        due.append((bool(c), c["ts"] if c else 0, q))
    due.sort()
    asked = blocked = 0
    for _, _, q in due[:MAX_LOOKUPS]:
        asked += 1
        try:
            cache[q] = {"ts": now_ts, "products": danawa_lookup(q)}
            blocked = 0
        except Exception as e:
            errors.append(f"가격 비교({q}): {e}")
            old = cache.get(q) or {"ts": now_ts, "products": []}
            cache[q] = {**old, "fail": now_ts}       # 이전에 찾은 가격은 지우지 않는다
            blocked += 1
            if blocked >= 2:                         # 연달아 막히면 이번 실행에서는 그만 묻는다
                break
        time.sleep(1.5)
    if not DANAWA_OK[0] and not (block and now_ts - block["ts"] <= 6 * 3600):
        cache["_danawa_block"] = {"ts": now_ts, "products": []}
    print(f"가격 비교: 필요 {len(due)}건 중 {asked}건 조회, 저장된 값 사용 {len(set(queries)) - len(due)}건")


CONFIRM_HOURS = 6      # 지금 가격을 확인한 뒤 '검증 완료'로 보여 주는 시간
LIVE_HOURS = 3         # 판매 페이지를 다시 읽는 간격
MAX_LIVE = 8           # 한 번 실행에 읽는 판매 페이지 수
# 자동으로 읽어 볼 쇼핑몰. 쿠팡·네이버·토스는 자동으로 읽지 않는다 (관리자가 직접 확인)
LIVE_HOSTS = ("www.lotteon.com", "item.gmarket.co.kr", "m.gmarket.co.kr", "store.kakao.com")


def read_live(html):
    """판매 페이지가 공개한 상품 정보(JSON-LD, 메타 태그)에서 현재 가격과 품절 여부를 읽는다. 못 읽으면 None."""
    soup = BeautifulSoup(html, "html.parser")
    found = []

    def walk(x):
        if isinstance(x, list):
            for y in x:
                walk(y)
        elif isinstance(x, dict):
            kind = x.get("@type")
            if kind == "Product" or (isinstance(kind, list) and "Product" in kind):
                offers = x.get("offers") or []
                for o in offers if isinstance(offers, list) else [offers]:
                    if isinstance(o, dict):
                        found.append((o.get("lowPrice") or o.get("price"), str(o.get("availability") or "")))
            walk(x.get("@graph") or [])

    for s in soup.select('script[type="application/ld+json"]'):
        try:
            walk(json.loads(s.string or ""))
        except ValueError:
            continue
    if not found:
        m = soup.select_one('meta[property="product:price:amount"], meta[property="og:price:amount"]')
        a = soup.select_one('meta[property="product:availability"], meta[property="og:availability"]')
        if m:
            found.append((m.get("content"), (a.get("content") or "") if a else ""))
    prices, sold = [], []
    for price, avail in found:
        try:
            v = int(float(str(price).replace(",", "")))
        except ValueError:
            continue
        if v > 0:
            prices.append(v)
            sold.append(bool(re.search(r"out\s*of\s*stock|sold\s*out|discontinued", avail, re.I)))
    if len(set(prices)) != 1:      # 옵션마다 가격이 다르면 어느 것인지 알 수 없으므로 판단하지 않는다
        return None
    return {"price": prices[0], "sold": all(sold)}


def robots_ok(host, url, seen={}):
    """쇼핑몰이 robots.txt 로 막아 둔 주소는 읽지 않는다. robots.txt 를 못 읽어도 읽지 않는다."""
    if host not in seen:
        rp = RobotFileParser()
        try:
            r = S.get(f"https://{host}/robots.txt", timeout=(10, 15))
            rp.parse(r.text.splitlines() if r.status_code == 200 else [] if r.status_code == 404 else ["User-agent: *", "Disallow: /"])
        except requests.RequestException:
            rp.parse(["User-agent: *", "Disallow: /"])
        seen[host] = rp
    return seen[host].can_fetch("*", url)


def check_live(deals, cache, now_ts, errors):
    """판매 페이지의 현재 가격을 확인해 d['live'] 에 넣는다."""
    asked, bad = 0, set()
    for d in deals:
        url = d.get("product_url") or ""
        host = urlparse(url).netloc
        if host not in LIVE_HOSTS or not (d["popular"] and d["price"]):
            continue
        key = "_live|" + url
        c = cache.get(key)
        if (not c or now_ts - c["ts"] > LIVE_HOURS * 3600) and host not in bad and asked < MAX_LIVE:
            asked += 1
            try:
                got = read_live(fetch(url, tries=1).text) if robots_ok(host, url) else None
                c = {"ts": now_ts, "products": [], "live": got}
                print(f"현재 가격 확인({host}): {got or '읽을 수 없음'}")
            except Exception as e:
                bad.add(host)                      # 막히면 이번 실행에서는 그 쇼핑몰을 더 열지 않는다
                errors.append(f"현재 가격({host}): {e}")
                c = {"ts": now_ts, "products": [], "live": None}
            cache[key] = c
            time.sleep(1.5)
        if c and c.get("live") and now_ts - c["ts"] < CONFIRM_HOURS * 3600:
            d["live"] = {**c["live"], "at": datetime.fromtimestamp(c["ts"], KST).isoformat()}


def judge(d, confirmed, now):
    """'검증 완료'는 지금 가격을 확인한 딜에만 붙인다."""
    ok = confirmed.get(d["id"]) or {}
    try:
        at = datetime.fromisoformat(ok["at"].replace("Z", "+00:00"))
        manual = timedelta(0) <= now - at + timedelta(minutes=10) and now - at < timedelta(hours=CONFIRM_HOURS)
    except (KeyError, ValueError, AttributeError, TypeError):
        manual = False
    live = d.pop("live", None)
    if manual:                                      # 관리자가 직접 본 가격이 가장 확실하다
        d["price"] = ok.get("price") or d["price"]
        d["confirmed"] = {"at": ok["at"], "by": "사람"}
        if str(ok.get("img", "")).startswith("https://"):
            d["img"] = ok["img"]                    # 커뮤니티 캡처 대신 쇼핑몰 상품 사진
    elif live and not live["sold"] and live["price"] <= d["price"]:
        d["price"] = live["price"]
        d["confirmed"] = {"at": live["at"], "by": "자동"}
    elif live:
        d["now"] = live                             # 품절이거나 표시 가격이 글보다 비쌈 (쿠폰 때문일 수도 있음)
    dn = d["danawa"]
    if dn:
        dn["diff"] = dn["price"] - d["price"]
        if dn["diff"] > dn["price"] * MAX_GAP:
            d["suspect"] = True
    if not d["popular"] and not manual:
        return "new"
    if dn and dn["diff"] <= 0:
        return "fake"
    if manual or (d.get("confirmed") and dn and not d.get("suspect")):
        return "verified"
    return "unverified"


def deal_key(d):
    """같은 상품인지 가리는 열쇠. 쿠팡은 상품 번호, 나머지는 상품 주소, 주소가 없으면 제목과 가격."""
    u = d.get("product_url") or ""
    m = re.search(r"coupang\.com/vp/products/(\d+)(?:\?.*?itemId=(\d+))?", u)
    if m:
        return f"cp{m.group(1)}-{m.group(2) or ''}"
    p = urlparse(u)
    if len(p.path) > 1:
        return p.netloc + p.path + "?" + p.query
    return norm(clean_for_search(d["title"])) + f"|{d.get('price')}"


def dedupe(deals):
    """같은 상품이 여러 번 올라오면 하나만 남긴다. 반응 좋은 글, 최근 글, 추천·댓글 순으로 고른다."""
    best = {}
    for d in deals:
        rank = (d["popular"], d["posted"].timestamp() if d["posted"] else 0, d["votes"] * 3 + d["comments"])
        k = deal_key(d)
        if k not in best or rank > best[k][0]:
            best[k] = (rank, d)
    return [d for _, d in best.values()]


def revive(old, raw, failed, now):
    """이번에 실패한 사이트의 이전 딜을 KEEP_HOURS 동안 유지한다. 이번에 읽힌 글(종료 포함)은 새 정보를 따른다."""
    fresh = {d["id"] for d in raw}
    kept = []
    for o in old.get("deals", []):
        if o.get("source") not in failed or o["id"] in fresh:
            continue
        seen_at = o.get("seen_at") or old.get("updated")
        if not seen_at or now - datetime.fromisoformat(seen_at) > timedelta(hours=KEEP_HOURS):
            continue
        d = {k: o.get(k) for k in ("source", "id", "title", "url", "votes", "comments", "img", "price", "free_ship")}
        d.update(src_cat=o.get("category") or "", ended=False, hot_badge=bool(o.get("popular")), seen_at=seen_at, kept=True,
                 posted=datetime.fromisoformat(o["posted"]) if o.get("posted") else None)
        if o.get("product_url"):
            d["known_url"] = o["product_url"]       # 이미 알아낸 상품 주소는 다시 읽지 않는다
        kept.append(d)
    return kept


def main():
    raw, errors, failed = [], [], set()
    old = load_json("deals.json", {})
    for name, fn in (("뽐뿌", scrape_ppomppu), ("루리웹", scrape_ruliweb), ("클리앙", scrape_clien), ("아카라이브", scrape_arca)):
        got = []
        try:
            fn(got)
            if not got:                       # 빈 페이지가 온 경우 한 번 더 읽어 본다
                time.sleep(5)
                fn(got)
            if not got:
                raise RuntimeError("0건 수집")
        except Exception as e:  # 한 사이트가 막혀도 나머지는 계속
            failed.add(name)
            errors.append(f"{name}: {e}" + (f" · {len(got)}건만 수집" if got else ""))
            print(f"{name} 실패: {e}")
        raw += got
        print(f"{name}: {len(got)}건")

    stamp = now_kst()
    for d in raw:
        d["seen_at"] = stamp.isoformat()
    kept = revive(old, raw, failed, stamp)
    if kept:
        print(f"이전 딜 유지: {len(kept)}건")
    raw += kept

    seen, deals = set(), []
    cutoff = now_kst() - timedelta(hours=MAX_AGE_HOURS)
    drop_stats = {}
    for d in raw:
        if d["id"] in seen:
            continue
        seen.add(d["id"])
        d["category"] = classify(d["title"], d["src_cat"])
        if not d["category"]:
            drop_stats[f"{d['source']}:키워드탈락"] = drop_stats.get(f"{d['source']}:키워드탈락", 0) + 1
            continue
        if d["ended"]:
            drop_stats[f"{d['source']}:종료"] = drop_stats.get(f"{d['source']}:종료", 0) + 1
            continue
        if d["posted"] and d["posted"] < cutoff:
            drop_stats[f"{d['source']}:오래됨"] = drop_stats.get(f"{d['source']}:오래됨", 0) + 1
            continue
        d["price"] = d.get("price") or parse_price(d["title"])
        d["free_ship"] = bool(d.get("free_ship") or free_ship(d["title"]))
        d["popular"] = (d["hot_badge"] or d["votes"] >= MIN_VOTES[d["source"]]
                        or d["comments"] >= MIN_COMMENTS
                        or (d["source"] == "아카라이브" and bool(d["price"]) and ("토스" in d["title"] or "쿠팡" in d["title"] or d["comments"] >= 2)))
        deals.append(d)
    print("필터 제외:", drop_stats)

    cache = load_cache()
    now_ts = time.time()
    want = [d for d in deals if d["popular"] and d["price"]]
    refresh_prices([clean_for_search(d["title"]) for d in want], cache, now_ts, errors)
    for d in deals:
        d["danawa"] = None
    for d in want:
        hit = cache.get(clean_for_search(d["title"])) or {}
        if not hit.get("products") or now_ts - hit["ts"] > STALE_HOURS * 3600:
            continue
        m = best_match(d["title"], hit["products"], d["free_ship"])
        if m:
            m["diff"] = m["price"] - d["price"]
            d["danawa"] = m

    # 반응 좋은 딜은 게시글에서 실제 쇼핑몰 주소를 가져온다 (한 번 읽은 글은 기억)
    posts = load_json("posts_cache.json", {})
    for d in deals:
        known = d.pop("known_url", None)
        if known and d["id"] not in posts:
            posts[d["id"]] = {"ts": now_ts, "product_url": known}
        # 이번에 막힌 사이트는 본문도 열리지 않으므로 묻지 않는다 (한 건마다 시간 초과를 기다리는 것을 막음)
        if d["id"] not in posts and d["popular"] and d["source"] not in failed:
            try:
                posts[d["id"]] = {"ts": now_ts, "product_url": fetch_product_url(d)}
                time.sleep(1)
            except Exception as e:
                errors.append(f"본문({d['id']}): {e}")
                if not re.search(r"HTTP (404|410)", str(e)):   # 삭제된 글이 아니라 막힌 것이면
                    failed.add(d["source"])                    # 이번 실행에서는 그 사이트 본문을 더 열지 않는다
        pu = unwrap_ruliweb_url((posts.get(d["id"]) or {}).get("product_url"))
        if d["id"] in posts and pu:
            posts[d["id"]]["product_url"] = pu
        d["product_url"] = pu
        d["store"] = detect_store(d["title"], pu or "")
        if d["store"] == "toss":
            if "taca_id" not in (posts.get(d["id"]) or {}):
                if d["id"] in posts:
                    posts[d["id"]]["taca_id"] = toss_taca_id(pu)
            d["taca_id"] = (posts.get(d["id"]) or {}).get("taca_id")
    posts = {k: v for k, v in posts.items() if now_ts - v["ts"] < 7 * 86400}
    with open("posts_cache.json", "w", encoding="utf-8") as f:
        json.dump(posts, f, ensure_ascii=False)

    n = len(deals)
    deals = dedupe(deals)
    if len(deals) < n:
        print(f"중복 정리: {n - len(deals)}건")

    # 내 링크(my_links.json): 글 번호나 상품 주소로 찾는다
    my = load_json("my_links.json", {})
    for d in deals:
        d["my_link"] = my.get(d["id"]) or (my.get(d["product_url"]) if d.get("product_url") else None)

    # 관리자가 끝났다고 표시한 딜과 판매 페이지에서 품절로 나온 딜은 내린다
    check_live(deals, cache, now_ts, errors)
    ended = my.get("_ended") or {}
    n = len(deals)
    deals = [d for d in deals if d["id"] not in ended and not (d.get("live") or {}).get("sold")]
    if len(deals) < n:
        print(f"품절·종료로 내림: {n - len(deals)}건")

    for d in deals:
        d["verdict"] = judge(d, my.get("_confirmed") or {}, stamp)
        d["posted"] = d["posted"].isoformat() if d["posted"] else None
        for k in ("ended", "hot_badge", "src_cat"):
            d.pop(k, None)

    order = {"verified": 0, "unverified": 1, "fake": 2, "new": 3}
    deals.sort(key=lambda d: (order[d["verdict"]], -(d["votes"] * 3 + d["comments"])))

    # 캐시는 최근 3일치만 남긴다
    cache = {k: v for k, v in cache.items() if now_ts - v["ts"] < 72 * 3600}
    with open("danawa_cache.json", "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False)
    with open("deals.json", "w", encoding="utf-8") as f:
        json.dump({"updated": now_kst().isoformat(), "errors": errors, "deals": deals},
                  f, ensure_ascii=False, indent=1)
    print(f"저장 완료: {len(deals)}건, 오류 {len(errors)}건")


if __name__ == "__main__":
    main()

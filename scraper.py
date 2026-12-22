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
DANAWA_CACHE_HOURS = 6                              # 같은 상품 다나와 재조회 간격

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
def scrape_ppomppu():
    out = []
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
    if not out:
        raise RuntimeError(f"0건 수집 (차단 {blocked}/{len(urls)})")
    return out


# ── 루리웹 ────────────────────────────────────────────────
def scrape_ruliweb():
    out = []
    for cate in (12, 17):  # 12 음식, 17 생활용품
        for page in (1, 2):
            url = f"https://bbs.ruliweb.com/market/board/1020?cate={cate}&page={page}"
            soup = BeautifulSoup(S.get(url, timeout=20).text, "html.parser")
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
    return out


# ── 클리앙 알뜰구매 ───────────────────────────────────────
def scrape_clien():
    out = []
    for po in (0, 1, 2):
        url = f"https://www.clien.net/service/board/jirum?category=1000236&po={po}"
        r = S.get(url, timeout=20)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}")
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
    return out


# ── 아카라이브 핫딜 ───────────────────────────────────────
def scrape_arca():
    out = []
    for p in (1, 2):
        url = f"https://arca.live/b/hotdeal?category=food&p={p}"
        r = S.get(url, timeout=20)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}")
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
    return out


# ── 다나와 최저가 비교 ─────────────────────────────────────
QTY_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:kg|g|ml|l|매|롤|입|개입|팩|병|봉|박스|구|포|정|캡슐|미|장|p)\b"
                    r"|[x×*]\s*\d+", re.I)
STOP = set("무료 무배 무료배송 카드 쿠폰 할인 특가 핫딜 역대급 최저가 행사 적용 등 외 및 택1 선택".split())


def clean_for_search(title):
    t = re.sub(r"\[[^\]]*\]", " ", title)
    t = re.sub(r"\([^)]*\)", " ", t)
    t = re.sub(r"[^\w\s.x×*]", " ", t)
    words = [w for w in t.split() if w not in STOP]
    return " ".join(words[:8])


def norm(s):
    return re.sub(r"\s+", "", s.lower()).replace("×", "x").replace("*", "x")


def danawa_lookup(query):
    """다나와 통합검색 결과를 읽는다. 403 등 차단 시 에누리 Schema.org JSON-LD로 대체한다."""
    url = "https://search.danawa.com/dsearch.php?query=" + quote(query)
    r = S.get(url, timeout=25)
    if r.status_code == 200:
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
    r = S.get(url, timeout=25)
    if r.status_code != 200:
        raise RuntimeError(f"다나와/에누리 HTTP {r.status_code}")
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


def best_match(title, products, free):
    """같은 상품으로 볼 수 있는 것들 중 가장 싼 다나와 가격을 고른다."""
    q_tokens = [w for w in clean_for_search(title).split() if len(w) > 1]
    if not q_tokens:
        return None
    head = title.split("(")[0]
    qty = [norm(x) for x in QTY_RE.findall(head)]
    multi_deal = re.search(r"[x×*]\s*\d|\d+\s*(개|팩|박스|세트)", head)
    best = None
    for p in products:
        pn = norm(p["name"])
        if qty and not all(x in pn for x in qty):
            continue  # 용량·수량이 다르면 다른 상품으로 본다
        if not multi_deal and re.search(r"[x×*]\s*\d|\+", p["name"]):
            continue  # 단품 딜을 묶음 상품과 비교하지 않는다
        score = sum(1 for w in q_tokens if norm(w) in pn) / len(q_tokens)
        if score < 0.6:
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
    soup = BeautifulSoup(S.get(d["url"], timeout=20).text, "html.parser")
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
def main():
    raw, errors = [], []
    for name, fn in (("뽐뿌", scrape_ppomppu), ("루리웹", scrape_ruliweb), ("클리앙", scrape_clien), ("아카라이브", scrape_arca)):
        try:
            got = fn()
            raw += got
            print(f"{name}: {len(got)}건")
        except Exception as e:  # 한 사이트가 막혀도 나머지는 계속
            errors.append(f"{name}: {e}")
            print(f"{name} 실패: {e}")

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
    for d in deals:
        d["danawa"] = None
        if not (d["popular"] and d["price"]):
            continue
        q = clean_for_search(d["title"])
        hit = cache.get(q)
        if not hit or not hit.get("products") or now_ts - hit["ts"] > DANAWA_CACHE_HOURS * 3600:
            try:
                hit = {"ts": now_ts, "products": danawa_lookup(q)}
                cache[q] = hit
                time.sleep(1.5)
            except Exception as e:
                errors.append(f"다나와({q}): {e}")
                continue
        m = best_match(d["title"], hit["products"], d["free_ship"])
        if m:
            m["diff"] = m["price"] - d["price"]
            d["danawa"] = m

    # 반응 좋은 딜은 게시글에서 실제 쇼핑몰 주소를 가져온다 (한 번 읽은 글은 기억)
    posts = load_json("posts_cache.json", {})
    for d in deals:
        if d["id"] not in posts and d["popular"]:
            try:
                posts[d["id"]] = {"ts": now_ts, "product_url": fetch_product_url(d)}
                time.sleep(1)
            except Exception as e:
                errors.append(f"본문({d['id']}): {e}")
                continue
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

    # 내 링크(my_links.json): 글 번호나 상품 주소로 찾는다
    my = load_json("my_links.json", {})
    for d in deals:
        d["my_link"] = my.get(d["id"]) or (my.get(d["product_url"]) if d.get("product_url") else None)

    for d in deals:
        if not d["popular"]:
            d["verdict"] = "new"          # 아직 반응이 적음
        elif d["danawa"] is None:
            d["verdict"] = "unverified"   # 반응 좋음, 다나와 비교 불가
        elif d["danawa"]["diff"] > 0:
            d["verdict"] = "verified"     # 반응 좋음 + 다나와보다 쌈
        else:
            d["verdict"] = "fake"         # 다나와가 같거나 더 쌈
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

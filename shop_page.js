// G마켓·옥션·롯데온·오늘의집·11번가 등 쿠팡이 아닌 상품 페이지에서 실행하는 읽기 도구. 화면을 바꾸거나 누르지 않는다
// 결과: [상태, 가격, 할인 전 가격, 배송비, 본 시각, 0, 사진 주소, 무료배송 조건, 화면 글자]. 앞의 다섯 칸을 hot_recheck.py 에 넣는다
// 누구나 받을 수 있는 상품 쿠폰가는 쓰고, 카드·간편결제·첫구매 할인가는 쓰지 않는다. 형식을 모르는 화면은 "확인못함"
(t => {
  t = t.replace(/\s*\n+\s*/g, " / ");
  const num = x => +String(x || "").replace(/[^\d]/g, ""), h = location.hostname, og = document.querySelector('meta[property="og:image"]');
  let a = 0, b = 0, m;
  if (/gmarket|auction/.test(h) && (m = t.match(/(?:기존가|원가) \/ ([\d,]+)원 \/ 가격 안내 레이어 열기 \/ ([\d,]+)원/))) { a = num(m[1]); b = num(m[2]); }
  else if (/lotteon/.test(h) && (m = t.match(/판매가 \/ ([\d,]+)원(?: \/ 할인전 가격 \/ ([\d,]+))?/))) { b = num(m[1]); a = num(m[2]); }
  else if (/ohou/.test(h) && (m = t.match(/리뷰 \/ \d+% \/ ([\d,]+)원 \/ ([\d,]+) \/ 원(?: \/ ([\d,]+) \/ 원 \/ 쿠폰 할인가)?/))) { a = num(m[1]); b = num(m[3] || m[2]); }
  const bot = /봇 확인|잠시만 기다리/.test(document.title + t.slice(0, 600)), k = Math.max(0, t.search(/원산지/)), s = t.slice(k, k + 1500);
  const out = /판매종료|판매중인 상품이 아닙니다|일시품절|품절된 상품/.test(s);
  const free = s.match(/무료배송(?: \(([^)]*이상[^)]*)\))?|배송비 무료/), fee = free ? 0 : num((s.match(/배송비 (?:\/ )?([\d,]+)원/) || [])[1]);
  const img = og ? og.content.split("?")[0].replace(/^\/\//, "https://") : "";
  return [bot ? "확인못함" : out ? "품절" : b ? "판매중" : "확인못함", b, a > b ? a : 0, fee, new Date().toISOString(), 0, img, free ? (free[1] || "무료배송") : "배송비 확인 필요", s.slice(0, 500)];
})(document.body.innerText)

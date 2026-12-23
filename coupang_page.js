// 쿠팡 상품 페이지에서 실행하는 읽기 도구 (저녁 확인용). 화면을 바꾸거나 누르지 않는다
// 결과: [상태, 일반 가격, 할인 전 가격, 배송비, 본 시각] 그대로 hot_recheck.py 에 넣는다. 상태는 "판매중" "품절" "확인못함"
(t => {
  t = t.replace(/\s*\n+\s*/g, " / ");
  const i = t.search(/[\d,]+\s*개 상품평/), end = t.indexOf("상품정보에 문제", i), s = i < 0 ? "" : t.slice(i, end > 0 ? Math.min(end, i + 1500) : i + 900);
  const num = x => +x.replace(/[^\d]/g, "");
  let price = 0, was = 0;
  const m = s.match(/(?:일반판매가|일반할인가) \/ ((?:\d+% \/ )?(?:[\d,]+원 \/ )?[\d,]+원)/);
  if (m) { const w = m[1].match(/[\d,]+원/g).map(num); price = w[w.length - 1]; was = w.length > 1 && w[0] > price ? w[0] : 0; }
  const ship = s.match(/ \/ 배송비 \/ ([\d,]+)원/);
  const out = /일시품절|현재 판매 중인 상품이 아닙니다|\/ 품절 \//.test(s + " /");
  return [out ? "품절" : price ? "판매중" : "확인못함", price, was, ship ? num(ship[1]) : 0, new Date().toISOString()];
})(document.body.innerText)

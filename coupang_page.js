// 쿠팡 상품 페이지에서 실행하는 읽기 도구. 화면을 바꾸거나 누르지 않는다
// 결과: [상태, 일반 가격, 할인 전 가격, 배송비, 본 시각, 와우회원가] 그대로 hot_recheck.py 에 넣는다. 상태는 "판매중" "품절" "확인못함"
// 와우회원가: 화면의 "와우 가입 쿠폰할인가"는 와우회원가에서 신규 가입 쿠폰 6,000원을 더 뺀 값이므로 6,000원을 되돌린다. 일반 가격과 같거나 알 수 없으면 0
(t => {
  t = t.replace(/\s*\n+\s*/g, " / ");
  const i = t.search(/[\d,]+\s*개 상품평/), end = t.indexOf("상품정보에 문제", i), s = i < 0 ? "" : t.slice(i, end > 0 ? Math.min(end, i + 1500) : i + 900);
  const num = x => +x.replace(/[^\d]/g, "");
  let price = 0, was = 0, coupon = 0;
  const m = s.match(/(?:일반판매가|일반할인가) \/ ((?:\d+% \/ )?(?:[\d,]+원 \/ )?[\d,]+원)/);
  if (m) {
    const w = m[1].match(/[\d,]+원/g).map(num); price = w[w.length - 1]; was = w.length > 1 && w[0] > price ? w[0] : 0;
    const c = s.match(/와우 가입 쿠폰할인가 \/ (?:\d+% \/ )?(?:[\d,]+원 \/ )?([\d,]+원)/); coupon = c ? num(c[1]) : 0;
  } else {   // 로켓프레시 화면: "46% / 할인 전 / 일반 가격 / (단위) / 쿠팡판매가 / 쿠폰 뺀 값 / (단위) / 와우쿠폰할인"
    const f = s.match(/\d+% \/ ([\d,]+원) \/ ([\d,]+원) \/ (?:\([^)]*\) \/ )?쿠팡판매가 \/ ([\d,]+원) \/ (?:\([^)]*\) \/ )?와우쿠폰할인/);
    if (f) { price = num(f[2]); was = num(f[1]) > price ? num(f[1]) : 0; coupon = num(f[3]); }
  }
  const wow = coupon > 0 && coupon + 6000 < price ? coupon + 6000 : 0;
  const ship = s.match(/ \/ 배송비 \/ ([\d,]+)원/);
  const out = /일시품절|현재 판매 중인 상품이 아닙니다|\/ 품절 \//.test(s + " /");
  return [out ? "품절" : price ? "판매중" : "확인못함", price, was, ship ? num(ship[1]) : 0, new Date().toISOString(), wow];
})(document.body.innerText)

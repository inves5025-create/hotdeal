// 쿠팡 인플루언서 상품 목록 화면에서 실행하는 읽기 도구 (아침 작업용). 화면을 바꾸거나 누르지 않는다
// 한 줄: 상품명 | 목록 가격 | 할인 전 가격 | 별점 | 후기 수 | 상품번호?itemId | 가격 확인 필요 여부
// "페이지확인": 목록 가격에 쿠폰이 섞였을 수 있으므로 상품 페이지의 일반 가격을 봐야 한다
[...document.querySelectorAll(".MuiRating-root")].map(r => {
  let f = r[Object.keys(r).find(k => k.startsWith("__reactFiber"))];
  for (let i = 0; f && i < 16; i++, f = f.return) {
    const p = f.memoizedProps && f.memoizedProps.product; if (!p || p.ratingCount == null) continue;
    const n = x => x ? x.units : 0, was = n(p.originPrice), now = n(p.discountedPrice) || n(p.salesPrice);
    return [p.title, now, was > now ? was : "", p.ratingAverage, p.ratingCount, p.productId + "/" + p.itemId, p.discountedPrice ? "페이지확인" : ""].join("|");
  }
}).filter(Boolean)

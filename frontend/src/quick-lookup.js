const normalize=value=>String(value??'').trim().toLowerCase();
export function exactCode(products,code){const key=normalize(code);return key?products.filter(p=>[p.barcode,p.sku].some(v=>normalize(v)===key)):[]}
export function canAddLookup(product,cart){return !!product&&product.terminal_allowed!==false&&product.active!==0&&Number(product.available)>(cart.find(x=>x.sku===product.sku)?.quantity||0)}
export function addLookupItem(cart,product,eventRate=0){
 if(!canAddLookup(product,cart))return cart;
 const existing=cart.find(x=>x.sku===product.sku);
 if(existing)return cart.map(x=>x.sku!==product.sku?x:{...x,quantity:x.quantity+1,discount:x.discountType==='percentual'?Math.round(x.unit_price*(x.quantity+1)*x.discountInput/100):x.discount,manualDiscount:x.discountType==='percentual'?Math.round(x.unit_price*(x.quantity+1)*x.discountInput/100):(x.manualDiscount??x.discount),promotion:''});
 const discount=Math.round(product.price*eventRate/100);
 return [...cart,{...product,quantity:1,unit_price:product.price,discount,discountType:eventRate?'percentual':'valor',discountInput:eventRate}];
}

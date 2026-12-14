const labels={pix:'Pix',dinheiro:'Dinheiro',debito:'Cartão de débito',credito:'Cartão de crédito',outro:'Outro'};
const money=n=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(n/100);
// Only persisted customer-facing fields; never include cost or managerial information.
export function receiptForPrint(d){
  const lines=d.items.map(x=>`${x.quantity} × ${x.name} | ${x.sku} | Unit.: ${money(x.unit_price)} | Desc.: ${money(x.discount)} | Líquido: ${money(x.quantity*x.unit_price-x.discount)}`);
  if(d.coupon_code)lines.push(`Cupom: ${d.coupon_code}`);
  lines.push(`Subtotal: ${money(d.items.reduce((a,x)=>a+x.quantity*x.unit_price,0))}`,`Descontos: ${money(d.items.reduce((a,x)=>a+x.discount,0))}`,...d.payments.map(x=>`${labels[x.method]||x.method}: ${money(x.amount)} (${x.installments}x)`));
  return {...d,title:'Venda',demo:d.mode==='demo',lines};
}

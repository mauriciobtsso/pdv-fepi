"""Normaliza exportação oficial CSV/XLSX com mapeamento explícito dos cabeçalhos."""
import argparse, csv, json, sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

def decimal(value):
    s=str(value).strip().replace('R$','').replace(' ','')
    if ',' in s: s=s.replace('.','').replace(',','.')
    d=Decimal(s)
    if not d.is_finite() or d<0: raise ValueError('Valor negativo ou inválido')
    return d

def normalize(rows, mapping):
    products=[]; seen=set()
    for i,row in enumerate(rows,2):
        if not any(v is not None and str(v).strip() for v in row.values()): continue
        try:
            sku=str(row[mapping['sku']] or '').strip(); name=str(row[mapping['name']] or '').strip()
            raw_barcode=row[mapping['barcode']] if mapping.get('barcode') else ''
            barcode=str(raw_barcode or '').strip()
            price=decimal(row[mapping['price']])*100; stock=decimal(row[mapping['stock']])
            if not sku or not name or sku in seen or price!=price.to_integral_value() or stock!=stock.to_integral_value(): raise ValueError('SKU ausente/duplicado, preço ou quantidade fracionária inválida')
            seen.add(sku); products.append(dict(sku=sku,barcode=barcode,name=name,price=int(price),stock=int(stock)))
        except (KeyError,ValueError,InvalidOperation) as exc: raise ValueError(f'Linha {i}: {exc}') from exc
    if not products: raise ValueError('Arquivo sem produtos')
    return products

def main():
    p=argparse.ArgumentParser();p.add_argument('input');p.add_argument('output');p.add_argument('--delimiter',default=';');p.add_argument('--sheet');
    for k in ['sku','barcode','name','price','stock']: p.add_argument('--'+k,required=k!='barcode')
    a=p.parse_args();path=Path(a.input)
    if path.suffix.lower()=='.xlsx':
        from openpyxl import load_workbook
        wb=load_workbook(path,read_only=True,data_only=True); ws=wb[a.sheet] if a.sheet else wb.active; it=ws.values; headers=next(it);rows=[dict(zip(headers,r)) for r in it]; wb.close()
    else:
        with path.open(encoding='utf-8-sig',newline='') as f: rows=list(csv.DictReader(f,delimiter=a.delimiter))
    result=normalize(rows,vars(a));Path(a.output).write_text(json.dumps({'products':result},ensure_ascii=False,indent=2),encoding='utf8');print(f'{len(result)} produtos normalizados. Confira SKUs e códigos com zeros iniciais.')
if __name__=='__main__': main()

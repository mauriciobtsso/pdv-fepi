"""Six independent ASGI clients, shared DB; simulated IPs/device user agents, not physical browsers."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET
import csv, io, json, sqlite3, zipfile
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from pdv import db, main, durability, exports, cash

DEVICES=[('MAC-01','Computador macOS','Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) Safari/605.1.15',0,'pix'),
 ('WIN-02','Computador Windows','Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130.0',500,'dinheiro'),
 ('IPAD-03','Tablet iPadOS','Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X) Safari/605.1.15',1000,'debito'),
 ('TAB-04','Tablet Android','Mozilla/5.0 (Linux; Android 14; Tablet) Chrome/130.0',1500,'credito'),
 ('IOS-05','Celular iOS','Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari/605.1.15',2000,'pix'),
 ('AND-06','Celular Android','Mozilla/5.0 (Linux; Android 14; Mobile) Chrome/130.0',3000,'dinheiro')]

def parallel(fn,indices=range(6)):
    indices=list(indices); start=Barrier(len(indices))
    def run(i):start.wait(timeout=15);return fn(i)
    with ThreadPoolExecutor(max_workers=len(indices)) as pool:return list(pool.map(run,indices))

def test_six_simultaneous_devices(tmp_path,monkeypatch):
    from pdv import connectivity
    monkeypatch.setattr(connectivity,'probe',lambda url:{'reachable':True,'responded':True,'http_status':200})
    path=tmp_path/'pdv.sqlite3'; dest=tmp_path/'drive_simulado';dest.mkdir()
    monkeypatch.setattr(db,'DB',path);monkeypatch.setattr(main,'DB',path)
    monkeypatch.setenv('PDV_ADMIN_PASSWORD','Test9!admin');monkeypatch.setenv('PDV_MODE','contingencia')
    monkeypatch.setenv('PDV_CONNECTIVITY_DISABLED','1');monkeypatch.setenv('PDV_REPORTS_DRIVE_DIR',str(dest))
    from cryptography.fernet import Fernet
    key=tmp_path/'key';key.write_bytes(Fernet.generate_key());monkeypatch.setenv('PDV_BACKUP_KEY_FILE',str(key))
    with TestClient(main.app) as admin:
        r=admin.post('/api/login',json={'username':'admin','password':'Test9!admin'});assert r.status_code==200,r.text
        admin.headers['Authorization']='Bearer '+r.json()['token']
        assert admin.post('/api/customers',json={'name':'Cliente teste seis PDVs'}).status_code==200
        r=admin.post('/api/catalog/import',json={'source':'marketup_export','products':[{'sku':'TEST-6','barcode':'9780000000001','name':'Livro de teste','price':3500,'stock':20,'unit_cost':1000}]});assert r.status_code==200,r.text
        clients=[]; ids=[]
        for i,(code,name,ua,rate,method) in enumerate(DEVICES):
            ip=f'192.0.2.{10+i}'; mac=f'02:00:00:00:00:{i+1:02X}'
            assert admin.post('/api/terminals',json={'code':code,'name':name,'event':'Feira simulada' if rate else '', 'discount_bps':rate,'mac':mac}).status_code==200
            assert admin.post('/api/users',json={'username':f'op{i}','password':'Oper9!test','role':'Operador'}).status_code==200
            c=TestClient(main.app,client=(ip,50000+i),headers={'User-Agent':ua});clients.append(c)
            login=c.post('/api/login',json={'username':f'op{i}','password':'Oper9!test','terminal_code':code,'device_id':f'device_test_{i:08d}'});assert login.status_code==200,login.text
            c.headers['Authorization']='Bearer '+login.json()['token'];ids.append(c.get('/api/me').json()['id'])
        try:
            opened=parallel(lambda i:clients[i].post('/api/cash/open',json={'amount':1000}))
            assert all(r.status_code==200 for r in opened),[r.text for r in opened]
            registers=[r.json()['id'] for r in opened];assert len(set(registers))==6
            # Double-login on the same terminal must be blocked before opening a register.
            dup=admin.post('/api/login',json={'username':'admin','password':'Test9!admin','terminal_code':DEVICES[0][0],'device_id':'device_duplicate_0001'});assert dup.status_code==409
            assert admin.get('/api/presence').json()['active']==6
            assert all(r.status_code==200 for r in parallel(lambda i:clients[i].post('/api/presence/heartbeat',json={})))
            def payload(i,q,phase):
                rate=DEVICES[i][3]; gross=3500*q; discount=(gross*rate+5000)//10000
                return {'id':f'six_device_sale_{i}_{phase}_001','customer_id':1,'seller_id':ids[i], 'lines':[{'sku':'TEST-6','quantity':q,'unit_price':3500,'discount':discount}], 'payments':[{'method':DEVICES[i][4],'amount':gross-discount,'installments':3 if DEVICES[i][4]=='credito' else 1}]}
            first=[payload(i,3,'first') for i in range(6)]
            initial=parallel(lambda i:clients[i].post('/api/sales',json=first[i]));assert all(r.status_code==200 and r.json()['protection']['state']=='done' for r in initial),[r.text for r in initial]
            retry=parallel(lambda i:clients[i].post('/api/sales',json=first[i]));assert all(r.status_code==200 and r.json()['id']==first[i]['id'] for i,r in enumerate(retry))
            assert clients[1].post('/api/sales',json=first[0]).status_code==409
            with db.connection() as c:assert c.execute("SELECT stock FROM products WHERE sku='TEST-6'").fetchone()[0]==2
            last=[payload(i,1,'last') for i in range(6)]
            competition=parallel(lambda i:clients[i].post('/api/sales',json=last[i]));accepted=[i for i,r in enumerate(competition) if r.status_code==200];blocked=[i for i,r in enumerate(competition) if r.status_code==409]
            assert len(accepted)==2 and len(blocked)==4,[r.text for r in competition]
            assert all('Estoque insuficiente' in competition[i].text for i in blocked)
            expected={i:[first[i]]+([last[i]] if i in accepted else []) for i in range(6)}
            amounts={i:sum(p['payments'][0]['amount'] for p in expected[i]) for i in range(6)}
            cash_counts={i:1000+(amounts[i] if DEVICES[i][4]=='dinheiro' else 0) for i in range(6)}
            closed=parallel(lambda i:clients[i].post('/api/cash/close',json={'amount':cash_counts[i]}))
            assert all(r.status_code==200 and r.json()['difference']==0 and r.json()['protection']['state']=='done' for r in closed),[r.text for r in closed]
            assert all(r.json()['protection']['drive']=='copied_local_cloud_unverified' for r in closed)
            day=datetime.now(exports.TZ).date();all_ids=set();all_fitids=set();summary=[]
            for i,r in enumerate(closed):
                info=r.json()['protection'];report=durability.root()/info['report']; assert (dest/report.name).read_bytes()==report.read_bytes()
                with zipfile.ZipFile(report) as outer:
                    details=json.loads(outer.read('fechamento.json'));assert details['register_id']==registers[i] and details['terminal_code']==DEVICES[i][0]
                    assert details['opening_ip']==details['closing_ip']==f'192.0.2.{10+i}' and details['terminal_mac']==f'02:00:00:00:00:{i+1:02X}'
                    with zipfile.ZipFile(io.BytesIO(outer.read('relatorio-diario.zip'))) as z:
                        manifest=json.loads(z.read('manifesto.json'));assert manifest['sales_count']==len(expected[i]) and manifest['sales_total_cents']==amounts[i]
                        wb=load_workbook(io.BytesIO(z.read('vendas_reconciliacao.xlsx')),read_only=True); rows=list(wb['Vendas'].values);wb.close()
                        records=[dict(zip(rows[0],x)) for x in rows[1:]];sale_ids={x['id'] for x in records}
                        assert sale_ids=={x['id'] for x in expected[i]} and not all_ids&sale_ids
                        assert all(x['terminal_code']==DEVICES[i][0] and x['device_ip']==f'192.0.2.{10+i}' and x['terminal_mac']==details['terminal_mac'] for x in records)
                        all_ids.update(sale_ids)
                        ofx=ET.fromstring(z.read('vendas_brutas.ofx')); fitids={x.text for x in ofx.findall('.//FITID')};assert not all_fitids&fitids;all_fitids.update(fitids)
                        assert sum(Decimal(x.text) for x in ofx.findall('.//TRNAMT'))==Decimal(amounts[i])/100
                for name,raw in durability.closing_files(report).items():assert (dest/name).read_bytes()==raw
                summary.append({'terminal':DEVICES[i][0],'device_simulated':DEVICES[i][1],'ip_simulated':f'192.0.2.{10+i}','mac_registered':details['terminal_mac'],'register':registers[i],'sales':len(expected[i]),'units':sum(x['lines'][0]['quantity'] for x in expected[i]),'total_cents':amounts[i],'difference_cents':0})
            assert len(all_ids)==len(all_fitids)==8
            with db.connection() as c:
                assert c.execute("SELECT stock FROM products WHERE sku='TEST-6'").fetchone()[0]==0
                assert c.execute("SELECT COUNT(*) FROM stock_movements WHERE kind='sale'").fetchone()[0]==8
                assert c.execute('SELECT COUNT(*) FROM registers WHERE closed IS NULL').fetchone()[0]==0
                assert c.execute("SELECT COUNT(*) FROM outbox WHERE status='pending_manual'").fetchone()[0]==8
                assert c.execute("SELECT COUNT(*) FROM durability_jobs WHERE state='done'").fetchone()[0]==14
                combined,manifest=exports.weekly(c,day,day)
                assert manifest['sales_count']==8 and manifest['units_sold']==20 and manifest['sales_total_cents']==sum(amounts.values())==manifest['payment_total_cents']
            with zipfile.ZipFile(io.BytesIO(combined)) as z:
                ofx=ET.fromstring(z.read('vendas_brutas.ofx'));assert {x.text for x in ofx.findall('.//FITID')}==all_fitids
                pending=load_workbook(io.BytesIO(z.read('vendas_pendentes_revisao.xlsx')),read_only=True);assert pending['Itens pendentes'].max_row==9;pending.close()
            assert cash.run_audit()==0
            assert len(list(dest.glob('*.ofx')))==6 and len(list(dest.glob('*vendas_reconciliacao.xlsx')))==6
            assert len(list(dest.glob('*.fernet')))==14
            for p in durability.root().glob('*.sqlite3'):
                with sqlite3.connect(p.resolve().as_uri()+'?mode=ro&immutable=1',uri=True) as check:assert check.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            output={'devices':summary,'sales_count':8,'units':20,'total_cents':sum(amounts.values()),'retries':6,'competition_accepted':2,'competition_blocked':4,'cash_closes':6,'backups':14,'audit_findings':0,'local_drive_only':True,'erp_pending':8,'presence_count_verified':6}
            print('SIX_DEVICE_RESULT='+json.dumps(output,ensure_ascii=False))
            path_out=__import__('os').environ.get('PDV_SIX_RESULT')
            if path_out:Path(path_out).write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf8')
        finally:
            for c in clients:c.close()

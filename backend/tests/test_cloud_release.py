"""Regressions for Drive receipts, restore, and MarketUP's assisted reconciliation."""
import base64
import hashlib
import json
from datetime import datetime, timezone
from io import BytesIO
import sqlite3

import httpx
import pytest
from fastapi import HTTPException
from openpyxl import Workbook
from cryptography.fernet import Fernet

from pdv import db, drive_delivery as drive, erp_intake as erp
from pdv.drive_restore import restore
from pdv.durability import snapshot, sha


@pytest.fixture
def fresh(tmp_path,monkeypatch):
    path=tmp_path/'pdv.sqlite3'
    monkeypatch.setattr(db,'DB',path)
    monkeypatch.setenv('PDV_ADMIN_PASSWORD','Sample9!pwd')
    monkeypatch.setenv('PDV_MODE','contingencia')
    monkeypatch.setenv('PDV_CONNECTIVITY_DISABLED','1')
    db.initialize()
    return path


def test_drive_uncertain_upload_reuses_id_and_verifies(fresh):
    raw=b'Fechamento de teste FEPI'
    drive.queue('teste.ofx','report',raw,'4')
    checksum=hashlib.sha256(raw).hexdigest()
    remote_id='filexx_123456abc'
    folder='reports_123456abc'
    calls=[]
    visible={}
    def respond(request):
        calls.append((request.method,request.url.path))
        if request.url.path=='/token':
            return httpx.Response(200,json={'access_token':'synthetic'})
        if request.url.path.endswith('/about'):
            return httpx.Response(200,json={'user':{'emailAddress':drive.ACCOUNT}})
        if request.url.path.endswith(folder):
            return httpx.Response(200,json={'id':folder,'mimeType':'application/vnd.google-apps.folder',
                                           'permissions':[{'type':'user','emailAddress':drive.ACCOUNT}],
                                           'capabilities':{'canAddChildren':True}})
        if request.url.path.endswith('generateIds'):
            return httpx.Response(200,json={'ids':[remote_id]})
        if request.method=='POST':
            assert raw in request.content and remote_id.encode() in request.content
            visible.update(id=remote_id,parents=[folder],name='teste.ofx',size=str(len(raw)),sha256Checksum=checksum)
            raise httpx.ReadTimeout('Transmission result unknown')
        return httpx.Response(200,json=visible) if visible else httpx.Response(404)
    def job():
        with db.connection() as c:
            return dict(c.execute('SELECT * FROM drive_deliveries').fetchone())
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        api=drive.Drive(client,{'report':folder})
        api.authenticate({})
        with pytest.raises(httpx.ReadTimeout):
            drive.deliver(api,job())
        assert job()['remote_id']==remote_id and job()['state']=='queued'
        drive.deliver(api,job())
        assert job()['state']=='verified'
    assert sum(method=='POST' and path.startswith('/upload') for method,path in calls)==1
    assert sum(path.endswith('generateIds') for method,path in calls)==1


def test_drive_checks_identity_permissions_and_checksum():
    def wrong(req):
        data=({'access_token':'synthetic'} if req.url.path=='/token'
              else {'user':{'emailAddress':'another@example.invalid'}})
        return httpx.Response(200,json=data)
    with httpx.Client(transport=httpx.MockTransport(wrong)) as client:
        adapter=drive.Drive(client,{'report':'approved_folder'})
        with pytest.raises(drive.DriveIssue,match='outra conta'):
            adapter.authenticate({})
    def public(req):
        return httpx.Response(200,json={'mimeType':'application/vnd.google-apps.folder','permissions':[{'type':'anyone'}]})
    with httpx.Client(transport=httpx.MockTransport(public)) as client:
        adapter=drive.Drive(client,{'report':'approved_folder'})
        with pytest.raises(drive.DriveIssue,match='acesso restrito'):
            adapter.folder('report')
        with pytest.raises(drive.DriveIssue,match='SHA-256'):
            adapter.confirm({'name':'f','parents':['approved_folder'],'size':'2','sha256Checksum':'no'},'f','approved_folder',2,'yes')


def test_restore_encrypted_snapshot(fresh,tmp_path):
    target=tmp_path/'source.sqlite3'
    snapshot(target)
    box=Fernet(Fernet.generate_key())
    enc=box.encrypt(target.read_bytes())
    out=tmp_path/'isolated.sqlite3'
    digest=hashlib.sha256(enc).hexdigest()
    with pytest.raises(drive.DriveIssue):
        restore(enc,'0'*64,out,box.decrypt)
    assert not out.exists()
    restore(enc,digest,out,box.decrypt)
    with sqlite3.connect(out) as c:
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert c.execute('SELECT count(*) FROM users').fetchone()[0]==1
        assert c.execute('SELECT count(*) FROM sessions').fetchone()[0]==0
    with pytest.raises(drive.DriveIssue,match='novo'):
        restore(enc,digest,out,box.decrypt)


def make_xlsx(header,rows):
    workbook=Workbook()
    workbook.properties.created=datetime.now(timezone.utc).replace(tzinfo=None)
    workbook.active.append(header)
    for row in rows:
        workbook.active.append(row)
    buf=BytesIO()
    workbook.save(buf)
    workbook.close()
    return buf.getvalue()


def test_marketup_stock_exact_and_no_double_deduction(fresh):
    product=make_xlsx([
        'Código de Barras','Tipo de Produto','Descrição','Preço de Custo','Preço Venda Varejo','A','B','C',
        'Ativo','Categoria do Produto','Subcategoria','Movimenta Estoque','Mínimo','Quantidade em Estoque','Marca'
    ],[['001234','Produto','Livro fictício',20,50,None,None,None,'Sim','Livro',None,'Sim',None,9,'Editora teste']])
    header=['Código sistema','Local de estoque','Código sistema produto','Código sistema produto grade',
            'Código de barras','Produto','a','b','Quantidade - Atual','Ajuste','Quantidade - Pendente entrega']
    principal=make_xlsx(header,[[1,'Estoque Padrão',10,0,'001234','Livro fictício',None,None,7,None,2]])
    consignado=make_xlsx(header,[[2,'Consignação',10,0,'001234','Livro fictício',None,None,2,None,0]])
    payload=[base64.b64encode(raw).decode() for raw in (product,principal,consignado)]
    preview=erp.apply_lot(erp.Lot(files=payload),{'id':1})
    assert (preview['available'],preview['consigned'],preview['due'])==(5,2,2)
    erp.apply_lot(erp.Lot(files=payload,preview_id=preview['preview_id'],confirmed=True),{'id':1})
    with db.connection() as c:
        row=c.execute("SELECT sku,price,stock FROM products").fetchone()
        assert tuple(row)==('001234',5000,5)
    with pytest.raises(HTTPException):
        erp.apply_lot(erp.Lot(files=payload,preview_id=preview['preview_id'],confirmed=True),{'id':1})


def test_marketup_evidence_rejects_mismatch_and_duplicate(fresh,monkeypatch):
    with db.connection(True) as c:
        for name in ('sale-a','sale-b'):
            c.execute("INSERT INTO sales(id,user_id,total,fingerprint,mode) VALUES (?,1,3500,?,'contingencia')",(name,name))
            c.execute("INSERT INTO outbox(id,sale_id,status) VALUES (?,?,'pending_manual')",(name,name))
    fake_report=base64.b64encode(b'test fixture for API').decode()
    data=erp.Evidence(file=fake_report,order='00042',checked=True)
    monkeypatch.setattr(erp,'orders',lambda raw:{'42':('finalizado','entregue','pago',3501)})
    with pytest.raises(HTTPException,match='valor incompatível'):
        erp.evidence('sale-a',data,{'id':1})
    monkeypatch.setattr(erp,'orders',lambda raw:{'42':('finalizado','entregue','pago',3500)})
    first=erp.evidence('sale-a',data,{'id':1})
    assert first==erp.evidence('sale-a',data,{'id':1})
    with pytest.raises(HTTPException,match='outra venda'):
        erp.evidence('sale-b',data,{'id':1})
    with db.connection() as c:
        assert c.execute("SELECT status FROM outbox WHERE sale_id='sale-b'").fetchone()[0]=='pending_manual'



def test_cloud_intake_is_restricted_to_its_folder(monkeypatch):
    from contextlib import contextmanager
    ids=['export_a_0123456789','export_b_0123456789','export_c_0123456789']
    samples={identifier:(identifier+'001').encode() for identifier in ids}
    wrong=set()
    def respond(request):
        identifier=request.url.path.rsplit('/',1)[-1]
        if identifier=='approved_inbox':
            return httpx.Response(200,json={'id':identifier,'mimeType':'application/vnd.google-apps.folder',
                'permissions':[{'type':'user','emailAddress':drive.ACCOUNT}]})
        raw=samples[identifier]
        if request.url.params.get('alt')=='media':
            return httpx.Response(200,content=raw)
        folder='other_folder' if identifier in wrong else 'approved_inbox'
        return httpx.Response(200,json={'id':identifier,'name':identifier+'.xlsx',
             'size':str(len(raw)),'parents':[folder],'sha256Checksum':hashlib.sha256(raw).hexdigest()})
    @contextmanager
    def mocked():
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            yield drive.Drive(client,{'import':'approved_inbox'})
    monkeypatch.setenv('PDV_DRIVE_OAUTH_FILE','/demo/unused.json')
    monkeypatch.setattr(drive,'remote',mocked)
    assert drive.import_catalog_files(ids)==list(samples.values())
    wrong.add(ids[1])
    with pytest.raises(drive.DriveIssue,match='pasta remota'):
        drive.import_catalog_files(ids)

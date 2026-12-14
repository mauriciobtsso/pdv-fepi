"""Desktop control window; starts a single local backend and opens the built web UI."""
import os, sys, threading, webbrowser, socket, sqlite3, queue, subprocess
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, simpledialog, filedialog
from recover_admin import default_base
import updates
from urllib.parse import urlsplit


def acquire_lock(base):
    lock=open(base/'desktop.lock','a+b')
    try:
        if sys.platform=='win32':
            import msvcrt
            if lock.seek(0,2)==0:lock.write(b'0');lock.flush()
            lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        return lock
    except OSError:
        lock.close();return None


def main():
    root=tk.Tk();root.title('PDV FEPI — Serviços');root.geometry('560x650')
    base=default_base();base.mkdir(parents=True,exist_ok=True)
    lock=acquire_lock(base)
    if lock is None:
        root.lift();root.attributes('-topmost',True)
        messagebox.showinfo('PDV FEPI','O PDV já está aberto nesta máquina. Utilize a central existente; não foi iniciado outro servidor.',parent=root);root.destroy();return
    child=None
    try:
        child=run_gui(root,base)
    finally:
        lock.close()
    if child:
        try:subprocess.Popen([str(child)],cwd=str(child.parent),close_fds=True,env=os.environ|{'PYINSTALLER_RESET_ENVIRONMENT':'1'})
        except OSError as exc:
            alert=tk.Tk();alert.withdraw();messagebox.showerror('Atualização',f'Não foi possível abrir a nova versão: {exc}',parent=alert);alert.destroy()


def validate_remote_url(value):
    url=urlsplit(value.strip())
    if url.scheme!='https' or not url.hostname or url.username or url.password or url.query or url.fragment or url.path not in ('','/'):
        raise ValueError('Informe o endereço HTTPS raiz fornecido pela administração, sem usuário, senha ou parâmetros.')
    if url.hostname in ('127.0.0.1','localhost','::1'):
        raise ValueError('Um terminal auxiliar deve usar o endereço do servidor central, não localhost.')
    try: port=url.port
    except ValueError: raise ValueError('Porta inválida.')
    return url.geturl().rstrip('/')+'/'

def remote_panel(root,base,label):
    path=base/'remote-terminal.json'
    old=''
    try:old=updates.read_json(path).get('url','')
    except Exception:pass
    addr=tk.StringVar(value=old)
    tk.Label(root,text='Terminal auxiliar • nenhum servidor local será iniciado',wraplength=470).pack(pady=10)
    tk.Entry(root,textvariable=addr,width=45).pack(pady=6)
    def open_remote():
        try:
            url=validate_remote_url(addr.get());updates.atomic_json(path,{'url':url});webbrowser.open(url)
            label.set('Acesso pelo navegador. Entre com o código de PDV autorizado. A presença será registrada no servidor central.')
        except Exception as exc:messagebox.showerror('Terminal remoto',str(exc),parent=root)
    tk.Button(root,text='Abrir PDV central',command=open_remote).pack(pady=8)
    tk.Button(root,text='Encerrar terminal',command=root.destroy).pack(pady=8)
    label.set('Informe o endereço HTTPS do servidor da FEPI. Nunca ignore avisos de certificado.')
    root.mainloop()
    return None

def run_gui(root,base):
    title=tk.Label(root,text='Livraria Ramiro Gama • FEPI',font=('Helvetica',18,'bold'));title.pack(pady=14)
    label=tk.StringVar(value='Verificando versão instalada…');tk.Label(root,textvariable=label,wraplength=470).pack(pady=8)
    root.update_idletasks()
    if sys.platform=='darwin':
        def reopen():
            root.deiconify();root.lift();root.focus_force()
            messagebox.showinfo('PDV FEPI','O PDV já está aberto. A central existente será utilizada.',parent=root)
        root.createcommand('::tk::mac::ReopenApplication',reopen)
    # Do not open an old build if a more recent one has already been activated.
    try:
        child=updates.next_application(base)
        if child:root.destroy();return child
    except Exception as exc:
        messagebox.showwarning('Atualização adiada',str(exc),parent=root)
        marker=base/'updates'/'active-release.json'
        if marker.exists():
            try:
                if updates.version_tuple(updates.read_json(marker)['release']['version'])>updates.version_tuple(updates.VERSION):
                    root.destroy();return None
            except Exception:
                root.destroy();return None
    central=messagebox.askyesnocancel('Modo de funcionamento','Este computador será o servidor CENTRAL do PDV?\nSim: servidor único da FEPI.\nNão: terminal auxiliar (acessa o servidor por HTTPS, sem criar outro estoque).\nCancelar: sair.',parent=root,default=messagebox.NO)
    if central is None:root.destroy();return None
    if not central:return remote_panel(root,base,label)
    real=messagebox.askyesno('Escolha do ambiente','Carregar o acervo fornecido pelo MarketUP para homologação local?\nSim: estoque real da planilha, sem integração online.\nNão: demonstração, com dados fictícios.',parent=root)
    mode='contingencia' if real else 'demo'
    db=base/('pdv-marketup.sqlite3' if real else 'pdv-demo.sqlite3')
    if real and not db.exists() and not messagebox.askyesno('Conferência obrigatória','O relatório é uma fotografia do estoque, não uma conexão em tempo real. Confira os preços e quantidades antes de usar. Criar banco de homologação?',parent=root):root.destroy();return
    os.environ['PDV_REQUIRE_DEVICE_ID']='1';os.environ['PDV_DB']=str(db);os.environ['PDV_MODE']=mode;os.environ['PDV_INITIAL_CATALOG']='1' if real else '0'
    with sqlite3.connect(db) as con:
        has_users=con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'").fetchone() and con.execute('SELECT 1 FROM users LIMIT 1').fetchone()
    if not has_users:
        from pdv.passwords import validate_password
        while True:
            password=simpledialog.askstring('Primeiro acesso — usuário admin','Usuário inicial: admin.\nCrie uma senha de 6 a 12 caracteres com maiúscula, número e símbolo:',show='*',parent=root)
            if password is None:root.destroy();return
            try:
                validate_password(password)
                confirm=simpledialog.askstring('Confirme a senha','Repita a senha do usuário admin:',show='*',parent=root)
                if confirm is None:root.destroy();return
                if password!=confirm:raise ValueError('As senhas não coincidem.')
                break
            except ValueError as exc:messagebox.showerror('Senha',str(exc),parent=root)
        os.environ['PDV_ADMIN_PASSWORD']=password
    from pdv.db import initialize
    try:initialize()
    except Exception as exc:messagebox.showerror('Erro de inicialização',str(exc),parent=root);root.destroy();return
    finally:os.environ.pop('PDV_ADMIN_PASSWORD',None)
    from pdv.main import app
    import uvicorn
    port=8000 if real else 8001
    sock=socket.socket()
    try:sock.bind(('127.0.0.1',port));sock.listen(128)
    except OSError:
        sock.close();messagebox.showerror('Porta ocupada',f'Porta {port} ocupada. Encerre a outra instância do PDV antes de iniciar.',parent=root);root.destroy();return
    server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,log_config=None,access_log=False))
    thread=threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True);thread.start()
    url=f'http://127.0.0.1:{port}/';label.set('Iniciando serviços…')
    btn=tk.Button(root,text='Abrir PDV',state='disabled',command=lambda:webbrowser.open(url));btn.pack(pady=5)
    update_label=tk.StringVar(value=f'Versão {updates.VERSION} • verificando atualizações…')
    tk.Label(root,textvariable=update_label,wraplength=470,justify='center').pack(pady=8)
    results=queue.Queue();busy=[False];closed=[False];child=[None];timer=[None]
    def check_updates():
        if busy[0] or closed[0]:return
        busy[0]=True
        if timer[0] is not None:
            root.after_cancel(timer[0]);timer[0]=None
        update_label.set(f'Versão {updates.VERSION} • conferindo canal…')
        def worker():
            try:results.put(updates.stage(base))
            except Exception as exc:results.put({'state':'error','message':str(exc)})
        threading.Thread(target=worker,daemon=True).start()
    def update_poll():
        if closed[0]:return
        try:r=results.get_nowait()
        except queue.Empty:pass
        else:
            busy[0]=False;update_label.set(f'Versão {updates.VERSION} • '+r['message'])
            try:updates.atomic_json(base/'update-status.json',r)
            except OSError:pass
            update_btn.config(state='normal' if r['state']=='ready' else 'disabled')
            timer[0]=root.after(300000 if r['state'] in ('error','unavailable') else 3600000,check_updates)
        root.after(500,update_poll)
    def authorize_admin():
        if not server.started:return False
        username=simpledialog.askstring('Administrador','Usuário administrador:',initialvalue='admin',parent=root)
        if not username:return False
        password=simpledialog.askstring('Administrador','Senha do administrador:',show='*',parent=root)
        if password is None:return False
        try:
            import httpx
            with httpx.Client(timeout=5,trust_env=False) as client:
                response=client.post(url+'api/login',json={'username':username,'password':password});response.raise_for_status();headers={'Authorization':'Bearer '+response.json()['token']}
                try:return client.get(url+'api/me',headers=headers).json().get('role')=='Administrador'
                finally:client.post(url+'api/logout',headers=headers)
        except Exception:return False
    def reports_folder():
        if not authorize_admin():messagebox.showerror('Relatórios','Autorização administrativa não confirmada.',parent=root);return
        folder=filedialog.askdirectory(title='Selecione a pasta PDV FEPI — Relatórios diários sincronizada pelo Drive',parent=root)
        if not folder:return
        selected=Path(folder).resolve()
        if selected==base.resolve() or base.resolve().is_relative_to(selected) or selected.is_relative_to(base.resolve()):messagebox.showerror('Relatórios','Não sincronize o banco ativo nem sua pasta.',parent=root);return
        from pdv.marketup_auto import atomic
        atomic(base/'reports-drive-folder.txt',str(selected).encode('utf8'))
        messagebox.showinfo('Relatórios','Pasta local configurada. A fila será retomada automaticamente; confira o envio no Google Drive.',parent=root)
    def backup_key():
        if not authorize_admin():messagebox.showerror('Backup','Autorização administrativa não confirmada.',parent=root);return
        from pdv.durability import backup_key_path
        from cryptography.fernet import Fernet
        from pdv.marketup_auto import atomic
        try:
            existing=backup_key_path()
            if existing:
                Fernet(Path(existing).expanduser().read_bytes().strip())
                messagebox.showinfo('Backup','Chave existente verificada. Não será substituída. Guarde uma cópia segura fora do Drive.',parent=root);return
            path=base/'backup-private.key'
            if not path.exists():
                fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                with os.fdopen(fd,'wb') as out:out.write(Fernet.generate_key())
            Fernet(path.read_bytes().strip())
            atomic(base/'backup-key-path.txt',str(path.resolve()).encode('utf8'))
            messagebox.showinfo('Backup','Chave local configurada. Guarde uma cópia segura FORA do Drive: '+str(path),parent=root)
        except Exception as exc:messagebox.showerror('Backup',str(exc),parent=root)
    def configure():
        if busy[0]:messagebox.showinfo('Atualizações','Aguarde a conferência atual.',parent=root);return
        if not server.started:messagebox.showinfo('Atualizações','Aguarde o serviço local iniciar.',parent=root);return
        username=simpledialog.askstring('Administrador','Usuário administrador:',initialvalue='admin',parent=root)
        if not username:return
        password=simpledialog.askstring('Administrador','Senha do administrador:',show='*',parent=root)
        if password is None:return
        try:
            import httpx
            with httpx.Client(timeout=5,trust_env=False) as client:
                response=client.post(url+'api/login',json={'username':username,'password':password})
                response.raise_for_status();headers={'Authorization':'Bearer '+response.json()['token']}
                try:
                    identity=client.get(url+'api/me',headers=headers);identity.raise_for_status()
                    if identity.json().get('role')!='Administrador':raise ValueError('Apenas o administrador pode configurar atualizações.')
                finally:client.post(url+'api/logout',headers=headers)
        except Exception:messagebox.showerror('Atualizações','Autorização administrativa não confirmada.',parent=root);return
        finally:password=None
        folder=filedialog.askdirectory(title='Selecione a pasta oficial sincronizada do Google Drive',parent=root)
        if not folder:return
        key=filedialog.askopenfilename(title='Selecione a chave pública Ed25519 oficial, conferida fora do Drive',parent=root,filetypes=[('Chave pública PEM','*.pem'),('Todos','*')])
        if not key:return
        if not messagebox.askyesno('Confiança','Confirma que a chave pública foi entregue pelo responsável autorizado, por canal independente do Drive?',parent=root):return
        auto=messagebox.askyesno('Atualização automática','Ativar versões assinadas automaticamente na próxima abertura, somente com todos os caixas fechados e backup conferido?',parent=root)
        try:
            fp=updates.configure(base,folder,key,auto);messagebox.showinfo('Canal configurado','Impressão digital da chave pública:\n'+fp,parent=root);check_updates()
        except Exception as exc:messagebox.showerror('Atualizações',str(exc),parent=root)
    tk.Button(root,text='Configurar chave privada de backup',command=backup_key).pack(pady=3)
    tk.Button(root,text='Configurar pasta de relatórios diários',command=reports_folder).pack(pady=3)
    reports_folder_id = os.environ.get('PDV_DRIVE_REPORT_FOLDER','')
    if reports_folder_id and reports_folder_id.isascii() and reports_folder_id.replace('-','').replace('_','').isalnum():
        reports_url = 'https://drive.google.com/drive/folders/'+reports_folder_id
        tk.Button(root,text='Abrir pasta de relatórios no Drive',command=lambda:webbrowser.open(reports_url)).pack(pady=3)
    tk.Button(root,text='Configurar pasta de atualizações',command=configure).pack(pady=3)
    if updates.FOLDER_URL:
        tk.Button(root,text='Abrir pasta oficial no Drive',command=lambda:webbrowser.open(updates.FOLDER_URL)).pack(pady=3)
    tk.Button(root,text='Verificar atualizações agora',command=check_updates).pack(pady=3)
    def poll():
        if server.started:label.set('Servidor local ativo • '+('acervo MarketUP em homologação' if real else 'demonstração'));btn.config(state='normal');webbrowser.open(url)
        elif not thread.is_alive():label.set('Falha ao iniciar o servidor')
        else:root.after(200,poll)
    def stop():
        server.should_exit=True;thread.join(timeout=15)
        if thread.is_alive():messagebox.showwarning('Serviços','Aguardando encerramento seguro. Tente novamente.',parent=root);return
        closed[0]=True;root.destroy()
    def install_now():
        try:updates.assert_closed(base)
        except Exception as exc:messagebox.showwarning('Atualização',str(exc),parent=root);return
        if busy[0]:return
        if not messagebox.askyesno('Atualização','Encerrar o serviço e aplicar a versão assinada? O banco será copiado antes da migração.',parent=root):return
        server.should_exit=True;thread.join(timeout=15)
        if thread.is_alive():messagebox.showwarning('Serviços','Aguardando encerramento seguro. Tente novamente.',parent=root);return
        try:
            child[0]=updates.next_application(base,manual=True)
        except Exception as exc:messagebox.showwarning('Atualização adiada',str(exc),parent=root)
        closed[0]=True;root.destroy()
    update_btn=tk.Button(root,text='Instalar versão verificada (caixa fechado)',state='disabled',command=install_now);update_btn.pack(pady=3)
    tk.Button(root,text='Encerrar serviços',command=stop).pack(pady=5);root.protocol('WM_DELETE_WINDOW',stop);root.after(200,poll);root.after(500,update_poll);root.after(1000,check_updates);root.mainloop()
    return child[0]

def self_test(result_path):
    import tempfile,json
    result=Path(result_path)
    try:
        with tempfile.TemporaryDirectory(prefix='pdv-fepi-smoke-') as tmp:
            os.environ.update(PDV_DB=str(Path(tmp)/'test.sqlite3'),PDV_MODE='demo',PDV_INITIAL_CATALOG='0',PDV_ADMIN_PASSWORD='Smoke9!test',PDV_DRE_FOLDER=str(Path(tmp)/'dre'),PDV_CONNECTIVITY_DISABLED='1',PDV_REQUIRE_DEVICE_ID='1')
            for key in ('PDV_REPORTS_DRIVE_DIR','PDV_BACKUP_KEY_FILE','PDV_DIREX_DIR'):
                os.environ.pop(key,None)
            from pdv.main import app
            from fastapi.testclient import TestClient
            import re
            with TestClient(app) as c:
                page=c.get('/');assert page.status_code==200 and '<html' in page.text.lower(), 'Frontend não servido pelo pacote'
                assets=re.findall(r'(?:src|href)="(/assets/[^"]+)"',page.text);assert assets,'Assets compilados ausentes'
                for asset in assets:assert c.get(asset).status_code==200,asset
                r=c.post('/api/login',json={'username':'admin','password':'Smoke9!test','device_id':'smoke_device_000001'});assert r.status_code==200,r.text
                h={'Authorization':'Bearer '+r.json()['token']};assert c.get('/api/products',headers=h).status_code==200
                assert c.get('/api/profit/dre',headers=h).status_code==200
                assert c.get('/api/consignments',headers=h).status_code==200
                assert c.post('/api/presence/heartbeat',headers=h,json={}).json()['active']==1
                assert c.get('/api/presence',headers=h).json()['active']==1
                assert c.get('/api/promotions',headers=h).status_code==200
            result.write_text(json.dumps({'ok':True,'version':app.version,'checks':['frontend HTML','assets compilados','API','login','DRE'],'isolated':True}),encoding='utf-8')
    except Exception as exc:
        result.write_text(json.dumps({'ok':False,'error':str(exc)},ensure_ascii=False),encoding='utf-8');raise SystemExit(1)

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--self-test':self_test(sys.argv[2])
    else:main()

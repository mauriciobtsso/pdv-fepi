"""Assistente de exportação: operador autenticado manualmente, sem gravar credenciais."""
import argparse
from pathlib import Path
from urllib.parse import urlparse

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--url',required=True);p.add_argument('--output',required=True);a=p.parse_args()
    u=urlparse(a.url)
    if u.scheme!='https' or not (u.hostname=='marketup.com' or (u.hostname or '').endswith('.marketup.com')): p.error('Use a URL HTTPS oficial do MarketUP')
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=False); context=browser.new_context(accept_downloads=True); page=context.new_page();page.goto(a.url)
        print('Faça login manualmente. Navegue até a exportação oficial de produtos/estoque. NÃO confirme vendas.')
        input('Quando estiver pronto para clicar no botão de exportação, pressione Enter aqui. ')
        print('Clique na exportação no navegador (prazo de 120 segundos).')
        with page.expect_download(timeout=120000) as d: pass
        download=d.value;out=Path(a.output);out.parent.mkdir(parents=True,exist_ok=True)
        if out.exists(): raise FileExistsError(out)
        download.save_as(out);print(f'Arquivo recebido: {out}');browser.close()
if __name__=='__main__': main()

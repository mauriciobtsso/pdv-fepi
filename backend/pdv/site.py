"""Read-only adapter for the existing FEPI public bookstore search."""
from decimal import Decimal, ROUND_HALF_UP
import httpx
from .service import fail

URL = 'https://fepiaui.org.br/livraria/api/busca/'

def lookup(query: str):
    try:
        with httpx.Client(timeout=8, follow_redirects=False) as client:
            response = client.get(URL, params={'q': query})
        if response.status_code == 404:
            return []
        response.raise_for_status()
        return [dict(barcode=str(p['codigo_barras']), name=p['descricao'],
                     price=int((Decimal(str(p['preco_venda']))*100).quantize(Decimal('1'), rounding=ROUND_HALF_UP)),
                     stock=int(p['quantidade_estoque']), publisher=p.get('editora'),
                     source='fepi_site_reference') for p in response.json()['produtos'][:15]]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        fail('Consulta pública da FEPI indisponível ou formato alterado', 502)

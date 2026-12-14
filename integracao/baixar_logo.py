"""Download the official public FEPI mark for offline use. No credentials."""
from pathlib import Path
from urllib.request import urlopen, Request

URL = 'https://fepiaui.org.br/static/img/logo.a5f7188a6b92.webp'
TARGET = Path(__file__).resolve().parents[1] / 'frontend/public/brand/logo-fepi.webp'

def main():
    if TARGET.is_file():
        print(f'Logomarca local já disponível: {TARGET}')
        return
    with urlopen(Request(URL, headers={'User-Agent':'PDV-FEPI/0.4'}), timeout=20) as response:
        if response.geturl() != URL:
            raise ValueError('Redirecionamento inesperado. Confirme o novo endereço oficial da marca.')
        data = response.read(2_000_001)
    if len(data) > 2_000_000 or data[:4] != b'RIFF' or data[8:12] != b'WEBP':
        raise ValueError('O arquivo não é uma imagem WebP válida no tamanho previsto.')
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    temp = TARGET.with_suffix('.tmp')
    temp.write_bytes(data)
    temp.replace(TARGET)
    print(f'Logomarca oficial salva em {TARGET}')

if __name__ == '__main__':
    main()

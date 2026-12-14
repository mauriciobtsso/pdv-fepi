"""Read-only classification by barcode; never infer a publisher from a title."""
import json
from pathlib import Path
from functools import lru_cache
@lru_cache(maxsize=1)
def catalog():
    return json.loads((Path(__file__).parent/'data'/'catalog_metadata.json').read_text(encoding='utf8'))
def metadata(sku,barcode):
    return catalog().get(str(barcode or sku),{'publisher':'Sem editora','category':'Sem categoria'}).copy()

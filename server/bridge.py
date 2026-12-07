from __future__ import annotations
import os
import app as package
from app import contract
from .config import FORMAT_EXTENSIONS

def process(source_path: str, client_name: str, fmt: str) -> tuple[dict, bytes | None, str]:
    out_path = source_path + '.clean' + FORMAT_EXTENSIONS[fmt]
    result = package.clean(source_path, out_path=out_path)
    result['file']['name'] = client_name
    package.validate_result(result, 'clean')
    failed = any((item['status'] == contract.ERROR for item in result['fields']))
    blob = None
    if not failed and os.path.exists(out_path) and (os.path.getsize(out_path) > 0):
        with open(out_path, 'rb') as handle:
            blob = handle.read()
    if blob is None and (not failed):
        raise RuntimeError('clean produced no output file')
    return (result, blob, fmt)

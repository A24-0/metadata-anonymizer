from __future__ import annotations
import logging
import signal
import sys
from .config import MAX_UPLOAD_BYTES
from .http import create_server

def main(argv: list[str] | None=None) -> int:
    import argparse
    parser = argparse.ArgumentParser(prog='python -m server')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--tmp', default=None)
    parser.add_argument('--ttl', type=int, default=None)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    server = create_server(args.host, args.port, args.tmp, args.ttl)
    host, port = (server.server_address[0], server.server_address[1])
    print(f'listening on http://{host}:{port} max_upload_bytes={MAX_UPLOAD_BYTES} tmp={server.store.root}')
    sys.stdout.flush()

    def _stop(_signum, _frame):
        server.shutdown()
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    try:
        server.serve_forever()
    finally:
        server.server_close()
    return 0
if __name__ == '__main__':
    raise SystemExit(main())

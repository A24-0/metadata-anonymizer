import threading
import pytest
from server.http import create_server

@pytest.fixture()
def server(tmp_path):
    tmp_root = tmp_path / 'tmp'
    instance = create_server('127.0.0.1', 0, str(tmp_root))
    thread = threading.Thread(target=instance.serve_forever, daemon=True)
    thread.start()
    try:
        yield (instance, instance.server_address[1], tmp_root)
    finally:
        instance.shutdown()
        instance.server_close()
        thread.join(timeout=5)

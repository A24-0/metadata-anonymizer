import http.client

def _get(port, path, method='GET'):
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=30)
    try:
        connection.request(method, path)
        response = connection.getresponse()
        return (response.status, response.getheader('Content-Type'), response.read())
    finally:
        connection.close()

def test_index_is_served(server):
    _instance, port, _tmp = server
    status, content_type, body = _get(port, '/')
    assert status == 200
    assert content_type.startswith('text/html')
    assert 'Анонимайзер метаданных'.encode() in body

def test_static_assets_are_served(server):
    _instance, port, _tmp = server
    for path, expected in (('/styles.css', 'text/css'), ('/app.js', 'application/javascript')):
        status, content_type, body = _get(port, path)
        assert status == 200, path
        assert content_type.startswith(expected), path
        assert body, path

def test_unknown_path_is_404(server):
    _instance, port, _tmp = server
    status, _content_type, _body = _get(port, '/nope.js')
    assert status == 404

def test_static_head_has_no_body(server):
    _instance, port, _tmp = server
    status, _content_type, body = _get(port, '/', method='HEAD')
    assert status == 200
    assert body == b''

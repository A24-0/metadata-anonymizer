from __future__ import annotations
import os
import tempfile
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MULTIPART_OVERHEAD_BYTES = 256 * 1024
ALLOWED_FORMATS = ('jpeg', 'png', 'pdf', 'docx')
FORMAT_EXTENSIONS = {'jpeg': '.jpg', 'png': '.png', 'pdf': '.pdf', 'docx': '.docx'}
MIMETYPES = {'jpeg': 'image/jpeg', 'png': 'image/png', 'pdf': 'application/pdf', 'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}
RESULT_TTL_SECONDS = 3600

def default_tmp_root() -> str:
    explicit = os.environ.get('KIBER_HIH_TMP')
    if explicit:
        return os.path.abspath(explicit)
    return tempfile.mkdtemp(prefix='kiber-hih-server-')

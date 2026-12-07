"""Local-only scanner bridge. Start manually; no external dependencies."""
import json
import secrets
import threading
import re
import shutil
import os

os.environ["OMP_THREAD_LIMIT"] = "1"
OCR_LIMIT = 20 * 1024 * 1024
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from scanner_batch_test import scan, ROOT

ORIGINS = {'http://localhost:5173', 'http://127.0.0.1:5173', 'https://paroskatoikia-web.onrender.com'}
TOKEN_FILE = ROOT / '.pairing-token'
ROOT.mkdir(parents=True, exist_ok=True)
try:
    with TOKEN_FILE.open('x', encoding='ascii') as f:
        f.write(secrets.token_urlsafe(32))
except FileExistsError:
    pass
TOKEN = TOKEN_FILE.read_text(encoding='ascii').strip()
if not re.fullmatch(r'[A-Za-z0-9_-]{43}', TOKEN):
    raise RuntimeError('Invalid pairing token file. Stop helper and delete .pairing-token to reset.')
LOCK = threading.Lock()
STATE = {'state': 'idle', 'files': [], 'error': None}

def worker():
    try:
        folder = scan()
        files = [{'name': p.name, 'path': f'/file/{folder.name}/{p.name}'} for p in sorted(folder.glob('invoice_*.jpg'))]
        STATE.update(state='ready', files=files, error=None)
    except Exception as exc:
        STATE.update(state='error', error=str(exc))
    finally:
        LOCK.release()

class Handler(BaseHTTPRequestHandler):
    def headers(self, code, mime, length):
        self.send_response(code)
        origin = self.headers.get('Origin')
        if origin in ORIGINS:
            self.send_header('Access-Control-Allow-Origin', origin)
            self.send_header('Vary', 'Origin')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(length))
        self.end_headers()
    def reply(self, code, obj):
        data = json.dumps(obj).encode()
        self.headers_response(code, 'application/json', len(data))
        self.wfile.write(data)
    # BaseHTTPRequestHandler already uses self.headers for request headers.
    def headers_response(self, code, mime, length):
        Handler.headers(self, code, mime, length)
    def authorized(self):
        if self.headers.get('Host') != '127.0.0.1:8765' or self.headers.get('Origin') not in ORIGINS:
            self.reply(403, {'error': 'Browser origin or host not allowed'}); return False
        if not secrets.compare_digest(self.headers.get('X-Scanner-Token', '').encode(), TOKEN.encode()):
            self.reply(403, {'error': 'Invalid pairing token. Reset pairing and enter the current helper token.'}); return False
        return True
    def do_OPTIONS(self):
        if self.headers.get('Host') != '127.0.0.1:8765' or self.headers.get('Origin') not in ORIGINS:
            self.reply(403, {'error':'Forbidden'}); return
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin', self.headers['Origin'])
        self.send_header('Vary', 'Origin')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'X-Scanner-Token, Content-Type')
        self.send_header('Access-Control-Allow-Private-Network', 'true')
        self.send_header('Content-Length', '0')
        self.end_headers()
    def do_POST(self):
        if not self.authorized(): return
        if self.path == '/ocr':
            self.recognize(); return
        if self.path != '/scan': self.reply(404, {'error':'Not found'}); return
        if self.headers.get('Content-Length', '0') != '0' or self.headers.get('Transfer-Encoding'):
            self.reply(400, {'error':'No body expected'}); return
        if not LOCK.acquire(blocking=False): self.reply(409, {'error':'Scanner busy'}); return
        STATE.update(state='scanning', files=[], error=None)
        threading.Thread(target=worker, daemon=False).start()
        self.reply(202, {'state':'scanning'})
    def recognize(self):
        if self.headers.get('Transfer-Encoding') or self.headers.get('Content-Type', '').split(';')[0] != 'application/octet-stream':
            self.reply(400, {'error': 'Expected raw document bytes'}); return
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            self.reply(400, {'error': 'Invalid length'}); return
        if not 0 < length <= OCR_LIMIT:
            self.reply(413, {'error': 'Document exceeds 20 MiB or is empty'}); return
        if not LOCK.acquire(blocking=False):
            self.reply(409, {'error': 'Scanner or OCR busy'}); return
        try:
            self.connection.settimeout(30)
            data = self.rfile.read(length)
            if len(data) != length or not data.startswith((b'%PDF-', b'\xff\xd8\xff', b'\x89PNG\r\n\x1a\n')):
                self.reply(400, {'error': 'Incomplete or unsupported document'}); return
            from django.conf import settings
            if not settings.configured:
                settings.configure(TESSERACT_CMD=os.environ.get('TESSERACT_CMD', r'C:\Program Files\Tesseract-OCR\tesseract.exe' if os.name == 'nt' else 'tesseract'))
            from core.invoice_ocr import document_words
            words = document_words(data)
            if len(words) > 20000:
                raise ValueError('Too many recognized words')
            self.reply(200, {'words': words})
        except (OSError, ValueError, RuntimeError) as exc:
            print('Local OCR failed:', type(exc).__name__, flush=True)
            self.reply(422, {'error': 'Local OCR failed. Check Tesseract and document format.'})
        except Exception as exc:
            print('Local OCR failed:', type(exc).__name__, flush=True)
            self.reply(500, {'error': 'Local OCR unavailable'})
        finally:
            LOCK.release()

    def do_GET(self):
        if not self.authorized(): return
        if self.path == '/status': self.reply(200, STATE.copy()); return
        if not re.fullmatch(r'/file/\d{8}_\d{6}_\d{6}/invoice_\d{3}\.jpg', self.path) or not any(f['path']==self.path for f in STATE['files']):
            self.reply(404, {'error':'Not found'}); return
        path = ROOT / self.path.removeprefix('/file/')
        with path.open('rb') as f:
            self.headers_response(200, 'image/jpeg', path.stat().st_size)
            shutil.copyfileobj(f, self.wfile, 65536)

if __name__ == '__main__':
    server = ThreadingHTTPServer(('127.0.0.1', 8765), Handler)
    print('Scanner helper listening on http://127.0.0.1:8765', flush=True)
    print('Persistent pairing token:', TOKEN, flush=True)
    print('Keep this terminal open. Ctrl+C to stop.', flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

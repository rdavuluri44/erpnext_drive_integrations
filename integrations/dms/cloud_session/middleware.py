import json
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.contrib.auth import logout
from . import emergency

OUT = 'https://erp.example.com/login?logged_out=1'
SCRIPT = Path(__file__).with_name('session.js').read_bytes()
FILE_CHECK = '/cloud-file-rule/file_check.py'
TURNS = threading.BoundedSemaphore(2)      # so many uploads are looked at together; the others wait a moment, then the check before the import does it
UPLOAD = re.compile(r'/api/documents/(post_document|\d+/update_version)/?')


def refused_file(request):
    """P17: the sentence when the table "which files nobody can send" refuses an uploaded document. So the person reads it at once; the check before
    the import (`virus_scan.py`) is the one that decides, so a check that fails here refuses nothing."""
    for file in request.FILES.getlist('document'):
        if not TURNS.acquire(timeout=3):
            break
        try:
            with tempfile.NamedTemporaryFile() as copy:
                path = getattr(file, 'temporary_file_path', lambda: None)()
                if not path:
                    for piece in file.chunks():
                        copy.write(piece)
                    copy.flush()
                file.seek(0)
                done = subprocess.run([sys.executable, '-B', FILE_CHECK, 'documents', path or copy.name, file.name], capture_output=True, timeout=30)
            if done.returncode == 0 and (text := json.loads(done.stdout)['text']):
                return text
        except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
            continue
        finally:
            TURNS.release()
    return ''


class WorkspaceSessionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
    def __call__(self, request):
        if request.path == '/cloud-session.js':
            response = HttpResponse(SCRIPT, content_type='application/javascript')
            response['Cache-Control'] = 'no-store'
            return response
        answer = emergency.respond(request)
        if answer is not None:
            return answer
        if request.user.is_authenticated:
            epoch = request.COOKIES.get('cloud_logout_epoch', '')
            previous = request.session.get('cloud_browser_epoch')
            if previous is None:
                request.session['cloud_browser_epoch'] = epoch
            elif previous != epoch:
                logout(request)
                if request.path.startswith('/api/'):
                    return JsonResponse({'detail': 'Signed out of workspace'}, status=401)
                return HttpResponseRedirect(OUT)
            if request.method == 'POST' and UPLOAD.fullmatch(request.path) and (text := refused_file(request)):
                return JsonResponse({'document': [text]}, status=400)
        response = self.get_response(request)
        if request.user.is_authenticated and not response.streaming and 'text/html' in response.get('Content-Type', '') and not response.get('Content-Encoding'):
            content = response.content
            if b'</body>' in content:
                response.content = content.replace(b'</body>', b'<script src="/cloud-session.js?v=20261229-account" defer></script></body>')
                response['Content-Length'] = str(len(response.content))
        return response

"""Private, persistent PaddleOCR service for isolated CPU page workers.

Only a local Unix socket is used; no source is sent to an external service.
The caller's existing asset selection/snapshot checks remain authoritative.
"""
import argparse
from contextlib import redirect_stdout
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import socket
import socketserver
import stat
import sys

from .config import file_hash, fingerprint

DETECTION = 'PP-OCRv5_server_det'
RECOGNITION = {'ar': 'arabic_PP-OCRv5_mobile_rec', 'en': 'en_PP-OCRv5_mobile_rec',
               'fr': 'latin_PP-OCRv5_mobile_rec', 'es': 'latin_PP-OCRv5_mobile_rec',
               'und': 'latin_PP-OCRv5_mobile_rec', 'mixed': 'arabic_PP-OCRv5_mobile_rec'}
MAX_MESSAGE = 32 * 1024 * 1024
SETTINGS = {'device': 'gpu:0', 'use_doc_orientation_classify': False,
            'use_doc_unwarping': False, 'use_textline_orientation': False,
            'return_word_box': False, 'text_det_limit_side_len': 3200,
            'text_det_limit_type': 'max'}


def receive(stream):
    data = stream.readline(MAX_MESSAGE + 1)
    if not data or len(data) > MAX_MESSAGE or not data.endswith(b'\n'):
        raise ValueError('Invalid or oversized GPU service message')
    value = json.loads(data)
    if not isinstance(value, dict):
        raise ValueError('Expected object')
    return value


def send(stream, value):
    payload = json.dumps(value, ensure_ascii=False, allow_nan=False).encode() + b'\n'
    if len(payload) > MAX_MESSAGE:
        raise ValueError('GPU service message too large')
    stream.write(payload)
    stream.flush()


def call(endpoint, request, timeout):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        sock.connect(str(endpoint))
        with sock.makefile('rwb') as stream:
            send(stream, request)
            response = receive(stream)
    if response.get('ok') is not True:
        raise RuntimeError('GPU service: ' + str(response.get('error', 'unknown failure')))
    return response['value']


def describe_models(root):
    files = {}
    for name in sorted({DETECTION, *RECOGNITION.values()}):
        directory = root / name
        if any(not (directory / part).is_file() for part in
               ('inference.json', 'inference.pdiparams', 'inference.yml')):
            raise FileNotFoundError(f'Missing complete local model: {directory}')
        files[name] = {p.relative_to(directory).as_posix(): file_hash(p)
                       for p in sorted(directory.rglob('*')) if p.is_file()}
    return {'models': files, 'packages': {p: version(p) for p in
            ('paddlepaddle-gpu', 'paddleocr', 'paddlex', 'PyMuPDF', 'numpy')},
            'settings': SETTINGS, 'language_models': RECOGNITION,
            'service_sha256': file_hash(Path(__file__))}


def normalize_output(output, width, height):
    """Convert line polygons to displayed-page normalized bboxes, not word boxes."""
    lines, scores = [], []
    for text, polygon, score in zip(output['rec_texts'], output['rec_polys'],
                                    output['rec_scores'], strict=True):
        points = [(float(x), float(y)) for x, y in polygon]
        score = float(score)
        if not points or not all(math.isfinite(v) for p in points for v in p) or not 0 <= score <= 1:
            raise ValueError('Invalid OCR geometry or confidence')
        xs, ys = zip(*points)
        bbox = [max(0., min(1., float(v) / d)) for v, d in zip(
            (min(xs), min(ys), max(xs), max(ys)), (width, height, width, height))]
        if not str(text).strip():
            continue
        if bbox[0] >= bbox[2] or bbox[1] >= bbox[3]:
            raise ValueError('Degenerate OCR line bbox')
        lines.append([{'text': str(text), 'bbox': bbox}])
        scores.append(score)
    return {'source_text': '\n'.join(line[0]['text'] for line in lines), 'lines': lines,
            'tables': [], 'headings': [], 'flowchart_edges': [],
            'diagnostics': {'geometry_granularities': ['lines'], 'backend': 'paddle_gpu',
                            'ocr_mean_line_confidence': sum(scores) / len(scores) if scores else None,
                            'ocr_line_confidences': scores, 'ocr_lines': len(lines)}}


class PaddleService:
    def __init__(self, model_root, source_root):
        self.model_root = model_root.resolve(strict=True)
        self.source_root = source_root.resolve(strict=True)
        self.description = describe_models(self.model_root)
        self.identity = fingerprint(self.description)
        self.model = None
        self.current = None

    def extract(self, request):
        import pymupdf
        import numpy as np
        if request.get('identity') != self.identity:
            raise ValueError('GPU service identity mismatch')
        path = Path(request['path']).resolve(strict=True)
        if not path.is_relative_to(self.source_root) or path.name != 'snapshot.pdf':
            raise ValueError('Only verified runner snapshots under source root are accepted')
        page_number, dpi, max_pixels = (request[k] for k in ('physical_page', 'dpi', 'max_pixels'))
        if any(type(v) is not int for v in (page_number, dpi, max_pixels)) or not (
            100 <= dpi <= 400 and 1 <= page_number and 100000 <= max_pixels <= 50000000):
            raise ValueError('Invalid page render settings')
        with pymupdf.open(path) as doc:
            if doc.is_encrypted or page_number > doc.page_count:
                raise ValueError('Encrypted PDF or invalid page')
            page = doc[page_number - 1]
            if math.ceil(page.rect.width * dpi / 72) * math.ceil(page.rect.height * dpi / 72) > max_pixels:
                raise ValueError('Raster limit exceeded')
            pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
            image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
        name = RECOGNITION.get(request['language'], RECOGNITION['und'])
        # One resident model per language family: avoid multiple detection models occupying GPU memory.
        if self.current != name:
            from paddleocr import PaddleOCR
            self.model = None
            self.current = None
            self.model = PaddleOCR(text_detection_model_name=DETECTION,
                                   text_detection_model_dir=str(self.model_root / DETECTION),
                                   text_recognition_model_name=name,
                                   text_recognition_model_dir=str(self.model_root / name), **SETTINGS)
            self.current = name
        [output] = self.model.predict(image[:, :, ::-1].copy())
        value = normalize_output(output, pix.width, pix.height)
        value['diagnostics'].update({'model_identity': self.identity, 'recognition_model': name,
                                     'raster_width': pix.width, 'raster_height': pix.height})
        return value

    def dispatch(self, request):
        if request.get('op') == 'describe':
            return {'identity': self.identity, 'description': self.description}
        if request.get('op') == 'ocr':
            return self.extract(request)
        raise ValueError('Unknown GPU service operation')


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(10)
        try:
            request = receive(self.rfile)
            value = self.server.service.dispatch(request)
            response = {'ok': True, 'value': value}
        except Exception as exc:
            print(f'GPU request failed: {type(exc).__name__}: {exc}', file=sys.stderr, flush=True)
            response = {'ok': False, 'error': type(exc).__name__}
        try:
            send(self.wfile, response)
        except OSError:
            pass  # Deadline/cancellation in caller; no output is committed.


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--socket', type=Path, required=True)
    parser.add_argument('--models', type=Path, required=True)
    parser.add_argument('--source-root', type=Path, required=True)
    args = parser.parse_args()
    endpoint = args.socket.absolute()
    parent = endpoint.parent
    if parent.is_symlink() or parent.stat().st_uid != os.getuid() or stat.S_IMODE(parent.stat().st_mode) != 0o700:
        parser.error('Socket parent must be a private, user-owned mode-0700 directory')
    if endpoint.exists() or endpoint.is_symlink():
        parser.error('Socket already exists; do not remove a live service socket')
    os.umask(0o077)
    with redirect_stdout(sys.stderr):
        import paddle
        if not paddle.is_compiled_with_cuda() or paddle.device.cuda.device_count() < 1:
            raise RuntimeError('Paddle CUDA GPU is required; CPU fallback is disabled')
        service = PaddleService(args.models, args.source_root)
        with socketserver.UnixStreamServer(str(endpoint), Handler) as server:
            server.service = service
            endpoint.chmod(0o600)
            print(f'GPU OCR ready: {endpoint} identity={service.identity}', file=sys.stderr, flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                endpoint.unlink(missing_ok=True)


if __name__ == '__main__':
    main()

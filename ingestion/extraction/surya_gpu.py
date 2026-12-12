"""Local persistent Surya 0.17 worker; geometry-only table evidence, no promotion."""
import argparse
from contextlib import redirect_stdout
from importlib.metadata import version
import math
import os
from pathlib import Path
import socketserver
import stat
import sys

from .config import file_hash, fingerprint
from .gpu_ocr import Handler

CHECKPOINTS = {'foundation': 'text_recognition/2025_09_23',
               'detection': 'text_detection/2025_05_07',
               'table': 'table_recognition/2025_02_18'}
SETTINGS = {'device': 'cuda', 'detection_batch_size': 1,
            'recognition_batch_size': 8, 'table_batch_size': 1,
            'math_mode': False, 'sort_lines': False}


def describe_models(root):
    models = {}
    for key, relative in CHECKPOINTS.items():
        directory = root / relative
        if not (directory / 'config.json').is_file() or not any(p.is_file() and p.stat().st_size > 0 for pattern in ('*.safetensors', 'pytorch_model*.bin') for p in directory.glob(pattern)):
            raise ValueError(f'Incomplete local Surya checkpoint: {directory}')
        models[key] = {'checkpoint': relative, 'files': {
            p.relative_to(directory).as_posix(): file_hash(p)
            for p in sorted(directory.rglob('*')) if p.is_file()}}
    packages = {p: version(p) for p in ('surya-ocr', 'torch', 'transformers', 'PyMuPDF', 'Pillow')}
    if packages['surya-ocr'] != '0.17.0':
        raise ValueError('This worker requires Surya 0.17.0')
    return {'models': models, 'packages': packages, 'settings': SETTINGS,
            'service_sha256': file_hash(Path(__file__)),
            'transport_sha256': file_hash(Path(__file__).with_name('gpu_ocr.py'))}


def crop_pixels(region, width, height):
    if (not isinstance(region, list) or len(region) != 4 or
            any(type(v) not in (int, float) or not math.isfinite(v) for v in region) or
            not (0 <= region[0] < region[2] <= 1 and 0 <= region[1] < region[3] <= 1)):
        raise ValueError('Invalid normalized region')
    return [math.floor(region[0]*width), math.floor(region[1]*height),
            math.ceil(region[2]*width), math.ceil(region[3]*height)]


def map_bbox(box, crop, width, height):
    x0, y0, x1, y1 = crop
    w, h = x1-x0, y1-y0
    if len(box) != 4 or not all(math.isfinite(float(v)) for v in box):
        raise ValueError('Invalid Surya box')
    a,b,c,d = map(float, box)
    # Permit only small boundary overshoot from model rounding.
    if a < -2 or b < -2 or c > w+2 or d > h+2:
        raise ValueError('Surya bbox outside crop')
    result = [(x0+max(0,a))/width, (y0+max(0,b))/height,
              (x0+min(w,c))/width, (y0+min(h,d))/height]
    if not (0 <= result[0] < result[2] <= 1 and 0 <= result[1] < result[3] <= 1):
        raise ValueError('Degenerate Surya box')
    return result


def ocr_output(result, width, height):
    lines, scores = [], []
    for line in result.text_lines:
        if not line.text.strip():
            continue
        bbox = map_bbox(line.bbox, [0,0,width,height], width, height)
        confidence = getattr(line, 'confidence', None)
        if confidence is not None:
            confidence = float(confidence)
            if not 0 <= confidence <= 1:
                raise ValueError('Invalid Surya OCR confidence')
        lines.append([{'text': line.text, 'bbox': bbox, 'confidence': confidence}])
        scores.append(confidence)
    return {'source_text': '\n'.join(line[0]['text'] for line in lines), 'lines': lines,
            'headings': [], 'tables': [], 'flowchart_edges': [],
            'diagnostics': {'backend': 'surya_gpu', 'geometry_granularities': ['lines'],
                            'ocr_lines': len(lines), 'ocr_line_confidences': scores,
                            'ocr_mean_line_confidence': (sum(scores)/len(scores)
                                if scores and all(s is not None for s in scores) else None)}}


def table_output(result, crop, width, height):
    def mapped(item):
        raw = item.model_dump(mode='json')
        raw['crop_bbox'] = list(item.bbox)
        raw['bbox'] = map_bbox(item.bbox, crop, width, height)
        # Polygon from model remains explicitly crop-relative.
        if 'polygon' in raw:
            raw['crop_polygon'] = raw.pop('polygon')
        return raw
    cells = [mapped(c) for c in result.cells]
    if len({c['cell_id'] for c in cells}) != len(cells):
        raise ValueError('Duplicate Surya cell IDs')
    return {'engine': 'surya_tables', 'status': 'needs_review', 'relationship_status': 'unverified',
            'retrieval_eligible': False, 'bbox': [crop[0]/width,crop[1]/height,crop[2]/width,crop[3]/height],
            'crop_pixels': crop, 'raster_size': [width,height],
            'cells': cells,
            'unmerged_cells': [mapped(c) for c in result.unmerged_cells],
            'rows': [mapped(c) for c in result.rows], 'cols': [mapped(c) for c in result.cols]}


class SuryaService:
    def __init__(self, model_root, source_root):
        self.model_root = model_root.resolve(strict=True)
        self.source_root = source_root.resolve(strict=True)
        self.description = describe_models(self.model_root)
        self.identity = fingerprint(self.description)
        self.rec = self.det = self.table = None

    def model_path(self, key):
        return str(self.model_root / CHECKPOINTS[key])

    def dispatch(self, request):
        if request.get('op') == 'describe':
            return {'identity': self.identity, 'description': self.description}
        if request.get('op') not in ('ocr', 'table') or request.get('identity') != self.identity:
            raise ValueError('Invalid operation or service identity')
        import pymupdf
        from PIL import Image
        import torch
        path = Path(request['path']).resolve(strict=True)
        if path.name != 'snapshot.pdf' or not path.is_relative_to(self.source_root):
            raise ValueError('Only verified runner snapshots under source root are accepted')
        number, dpi, limit = (request[k] for k in ('physical_page','dpi','max_pixels'))
        if any(type(v) is not int for v in (number,dpi,limit)) or not (
                number >= 1 and 100 <= dpi <= 400 and 100000 <= limit <= 50000000):
            raise ValueError('Invalid page render settings')
        with pymupdf.open(path) as doc:
            if doc.is_encrypted or number > doc.page_count:
                raise ValueError('Encrypted PDF or invalid page')
            page = doc[number-1]
            if math.ceil(page.rect.width*dpi/72)*math.ceil(page.rect.height*dpi/72) > limit:
                raise ValueError('Raster limit exceeded')
            pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
            if pix.width * pix.height > limit:
                raise ValueError('Raster limit exceeded')
            image = Image.frombytes('RGB', (pix.width,pix.height), pix.samples)
        width,height = image.size
        with torch.inference_mode():
            if request['op'] == 'ocr':
                if self.rec is None:
                    from surya.foundation import FoundationPredictor
                    from surya.recognition import RecognitionPredictor
                    from surya.detection import DetectionPredictor
                    self.det = DetectionPredictor(checkpoint=self.model_path('detection'), device='cuda')
                    self.rec = RecognitionPredictor(FoundationPredictor(checkpoint=self.model_path('foundation'), device='cuda'))
                [result] = self.rec([image], det_predictor=self.det, detection_batch_size=1,
                                    recognition_batch_size=8, math_mode=False, sort_lines=False)
                value = ocr_output(result, width, height)
            else:
                crop = crop_pixels(request['region'], width, height)
                if self.table is None:
                    from surya.table_rec import TableRecPredictor
                    self.table = TableRecPredictor(checkpoint=self.model_path('table'), device='cuda')
                [result] = self.table([image.crop(tuple(crop))], batch_size=1)
                value = {'source_text':'', 'lines':[], 'headings':[], 'tables':[], 'flowchart_edges':[],
                         'table_candidate':table_output(result,crop,width,height),
                         'diagnostics':{'backend':'surya_gpu_table'}}
        value['diagnostics'].update(model_identity=self.identity, raster_width=width, raster_height=height)
        return value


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
        parser.error('Socket already exists')
    os.umask(0o077)
    os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1', TORCH_DEVICE='cuda')
    with redirect_stdout(sys.stderr):
        import torch
        if not torch.cuda.is_available():
            raise RuntimeError('Surya GPU required; CPU fallback disabled')
        service = SuryaService(args.models,args.source_root)
        with socketserver.UnixStreamServer(str(endpoint), Handler) as server:
            server.service = service
            endpoint.chmod(0o600)
            print(f'Surya ready: {endpoint} identity={service.identity}', file=sys.stderr, flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                endpoint.unlink(missing_ok=True)


if __name__ == '__main__':
    main()

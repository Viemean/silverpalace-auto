"""Capture game window + local PP-OCRv6 OCR. Prints each text line with its click point
in the computer-use frame (screen px / SCALE). Usage: python look.py [region x0 y0 x1 y1 in client px]"""
import os, re, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import capture

SCALE = 2560 / 1456  # physical px per computer-use frame unit
HERE = os.path.dirname(os.path.abspath(__file__))
SHOT = os.path.join(tempfile.gettempdir(), 'sp_shot.png')

def clean(s):
    return re.sub(r'(?<=[^\x00-\x7f]) (?=[^\x00-\x7f])', '', s).strip()

_engine = None
_last_backend = None

def ocr_v6(path):
    """PP-OCRv6 small, without the angle classifier. Game labels are horizontal."""
    global _engine
    import cv2, logging, numpy as np
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr
    if _engine is None:
        _engine = ONNXPaddleOcr(use_angle_cls=False, use_gpu=False, det_limit_side_len=1600,
                                logger=logging.getLogger('silverpalace.ocr'))
    image = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError('Unreadable OCR input')
    return _engine.ocr(image, cls=False)[0]

def ocr(path, lang='zh-Hans-CN'):
    global _last_backend
    res = ocr_v6(path)
    _last_backend = 'PP-OCRv6'
    out = []
    for box, (t, conf) in res:
        xs = [p[0] for p in box]; ys = [p[1] for p in box]
        x, y = int(min(xs)), int(min(ys))
        out.append({'t': t, 'w': [{'t': t, 'x': x, 'y': y, 'w': int(max(xs)) - x, 'h': int(max(ys)) - y}]})
    return out

def look(region=None):
    path, box = capture.grab(SHOT)
    if region:
        from PIL import Image
        x0, y0, x1, y1 = region
        im = Image.open(path).crop(region); im = im.resize((im.width * 2, im.height * 2))
        im.save(path); f, ox, oy = 2, x0, y0
    else:
        f, ox, oy = 1, 0, 0
    lines = []
    res = [(l, 0) for l in ocr(path)]
    if not res and not region:  # Windows OCR sometimes returns nothing for a full frame; halves still read fine
        from PIL import Image
        im = Image.open(path); res = []
        for k, (a, b) in enumerate(((0, 540), (540, 1080))):
            hp = path.replace('.png', f'_h{k}.png'); im.crop((0, a, im.width, b)).save(hp)
            res += [(l, a) for l in ocr(hp)]
    for l, dy in res:
        ws = l['w']
        x0 = min(w['x'] for w in ws); y0 = min(w['y'] for w in ws) + dy
        x1 = max(w['x'] + w['w'] for w in ws); y1 = max(w['y'] + w['h'] for w in ws) + dy
        cx = ox + (x0 + x1) / 2 / f; cy = oy + (y0 + y1) / 2 / f
        if 'UID' in l['t'].upper() or (cx < 420 and cy > 1035): continue  # account id corner: never read or log it
        lines.append(dict(t=clean(l['t']), cx=int(cx), cy=int(cy),
                          fx=round((box['left'] + cx) / SCALE), fy=round((box['top'] + cy) / SCALE)))
    return lines, box

if __name__ == '__main__':
    reg = tuple(map(int, sys.argv[1:5])) if len(sys.argv) >= 5 else None
    lines, box = look(reg)
    for l in lines:
        print(f"[{l['fx']},{l['fy']}] c({l['cx']},{l['cy']}) {l['t']}")

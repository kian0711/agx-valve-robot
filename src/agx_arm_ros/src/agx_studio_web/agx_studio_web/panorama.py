"""Bounded, isolated OpenCV panorama jobs; never sends robot commands."""
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.panorama')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import uuid


class Panorama:
    def __init__(self, photos):
        self.photos = photos
        self.lock = threading.Lock()
        self.state = {'phase': 'idle'}

    def snapshot(self):
        with self.lock:
            return dict(self.state)

    def start(self, names):
        if not isinstance(names, list) or not 2 <= len(names) <= 8 or not all(isinstance(n, str) for n in names) or len(set(names)) != len(names):
            raise ValueError('请选择 2～8 张不同的原始照片')
        records = {p['name']: p for p in self.photos.list()}
        if any(n not in records or records[n]['source'] != 'color' or records[n].get('metadata', {}).get('kind') == 'panorama' for n in names):
            raise ValueError('只能拼接最近保存的相机原图')
        with self.lock:
            if self.state['phase'] == 'running':
                raise ValueError('已有全景正在拼接，请稍候')
            job = uuid.uuid4().hex
            self.state = {'phase': 'running', 'job': job, 'message': '正在匹配重叠区域并融合…'}
        threading.Thread(target=self._run, args=(names, job), daemon=True).start()
        return self.snapshot()

    def _run(self, names, job):
        try:
            with tempfile.TemporaryDirectory(prefix='valve-panorama-') as folder:
                paths = []
                for i, name in enumerate(names):
                    p = Path(folder) / f'{i}.jpg'
                    p.write_bytes(self.photos.read(name))
                    paths.append(str(p))
                output = str(Path(folder) / 'panorama.jpg')
                env = dict(os.environ, OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1')
                result = subprocess.run([sys.executable, __file__, output, *paths], capture_output=True, text=True, timeout=60, env=env)
                if result.returncode:
                    raise ValueError((result.stdout.strip() or '拼接失败：请增加画面重叠并避免模糊')[-400:])
                photo = self.photos.save(Path(output).read_bytes(), 'color', {'kind': 'panorama', 'input_photos': names})
            state = {'phase': 'done', 'job': job, 'photo': photo, 'message': '全景已保存到照片列表'}
        except subprocess.TimeoutExpired:
            state = {'phase': 'error', 'job': job, 'message': '拼接超过 60 秒，已终止；请减少照片数量'}
        except Exception as exc:
            _exception_logger.warning('panorama.Panorama._run: exception handled (details omitted)')
            state = {'phase': 'error', 'job': job, 'message': str(exc)}
        with self.lock:
            self.state = state


def stitch(output, paths):
    import cv2
    cv2.setNumThreads(1)
    images = []
    for p in paths:
        im = cv2.imread(p)
        if im is None:
            raise ValueError('照片解码失败')
        scale = min(1., 1280 / max(im.shape[:2]))
        images.append(cv2.resize(im, None, fx=scale, fy=scale) if scale < 1 else im)
    engine = cv2.Stitcher_create(cv2.Stitcher_PANORAMA)
    # Verify every adjacent input has enough geometric overlap before stitching.
    orb = cv2.ORB_create(2500)
    import numpy as np
    for a, b in zip(images, images[1:]):
        ka, da = orb.detectAndCompute(a, None)
        kb, db = orb.detectAndCompute(b, None)
        if da is None or db is None:
            raise ValueError('画面特征不足，请避开纯色区域')
        pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(da, db, k=2)
        good = [pair[0] for pair in pairs if len(pair) == 2 and pair[0].distance < .7 * pair[1].distance]
        if len(good) < 20:
            raise ValueError('相邻照片重叠不足，请补拍或移除不连续的照片')
        h, mask = cv2.findHomography(np.float32([ka[m.queryIdx].pt for m in good]), np.float32([kb[m.trainIdx].pt for m in good]), cv2.RANSAC, 3.)
        if h is None or mask is None or int(mask.sum()) < 15:
            raise ValueError('相邻照片无法可靠对齐，请保持相机位置并缓慢旋转')
    status, pano = engine.stitch(images)
    if status != cv2.Stitcher_OK:
        raise ValueError(f'无法形成连续全景（代码 {status}）：请保持 30%～50% 重叠，避免纯色区域、模糊和相机大幅平移')
    if pano.shape[1] <= max(pano.shape[0], max(i.shape[1] for i in images)*1.1):
        raise ValueError('结果不是横向全景，请沿左右方向补拍')
    if not cv2.imwrite(output, pano, [cv2.IMWRITE_JPEG_QUALITY, 92]):
        raise ValueError('全景编码失败')


if __name__ == '__main__':
    try:
        stitch(sys.argv[1], sys.argv[2:])
    except Exception as exc:
        _exception_logger.warning('panorama.<module>: exception handled (details omitted)')
        print(str(exc))
        sys.exit(1)

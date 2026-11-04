"""Persist camera snapshots independently of ROS installation/build files."""
from agx_studio_common import paths as _paths
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.photo_store')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)
import hashlib
import json
import math
import os
import re
import threading
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path

NAME = re.compile(r'photo_\d{8}_\d{6}_[0-9a-f]{12}\.jpg', re.ASCII)


class PhotoStore:
    def __init__(self, directory=str(_paths.workspace_path('data/web_photos'))):
        self.directory = Path(directory)
        self.lock = threading.RLock()

    def capture(self, jpeg, source, frame_age_s, metadata=None):
        if not math.isfinite(frame_age_s) or not 0<=frame_age_s<=2:
            raise ValueError('当前画面已过期，请等待相机和识别恢复后再拍照')
        return self.save(jpeg,source,{**(metadata or {}),'frame_age_s':round(frame_age_s,3)})

    def save(self, jpeg, source, metadata=None):
        if source not in ('color', 'valve'): raise ValueError('照片来源无效')
        if not jpeg or len(jpeg)>16*1024*1024 or not jpeg.startswith(b'\xff\xd8') or not jpeg.endswith(b'\xff\xd9'):
            raise ValueError('当前 JPEG 画面无效')
        now=datetime.now(timezone(timedelta(hours=8)))
        name=f"photo_{now:%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:12]}.jpg"
        record={'name':name,'captured_at':now.isoformat(timespec='seconds'),'source':source,
                'bytes':len(jpeg),'sha256':hashlib.sha256(jpeg).hexdigest(),
                'url':'/api/photos/file/'+name,'download_url':'/api/photos/file/'+name+'?download=1',
                'metadata':metadata or {}}
        with self.lock:
            self.directory.mkdir(parents=True,exist_ok=True)
            image=self.directory/name;sidecar=image.with_suffix('.json')
            try:
                with image.open('xb') as stream: stream.write(jpeg)
                temp=sidecar.with_suffix('.json.tmp')
                temp.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
                os.replace(temp,sidecar)
            except Exception:
                _exception_logger.warning('photo_store.PhotoStore.save: exception handled (details omitted)')
                image.unlink(missing_ok=True)
                raise
        return record

    def list(self, limit=60):
        with self.lock:
            if not self.directory.exists(): return []
            photos=[]
            for p in sorted(self.directory.glob('photo_*.json'),reverse=True):
                try:
                    if p.is_symlink(): continue
                    record=json.loads(p.read_text(encoding='utf-8'))
                    name=record['name']
                    if not NAME.fullmatch(name) or p.stem!=Path(name).stem: continue
                    image=self.directory/name
                    if image.is_symlink() or not image.is_file():continue
                    photos.append(record)
                    if len(photos)>=limit:break
                except (OSError,ValueError,KeyError,TypeError):continue
            return photos

    def read(self, name):
        if not NAME.fullmatch(name):raise ValueError('照片名称无效')
        p=self.directory/name
        if p.is_symlink() or p.resolve().parent!=self.directory.resolve():raise ValueError('照片路径无效')
        return p.read_bytes()

    def _move_photo(self, name, restoring=False):
        if not isinstance(name,str) or not NAME.fullmatch(name):raise ValueError('照片名称无效')
        with self.lock:
            trash=self.directory/'.deleted'
            if trash.is_symlink():raise ValueError('照片回收目录无效')
            trash.mkdir(parents=True,exist_ok=True)
            source,destination=(trash,self.directory) if restoring else (self.directory,trash)
            image=source/name;meta=image.with_suffix('.json')
            target=destination/name;target_meta=target.with_suffix('.json')
            for p in (image,meta,target,target_meta):
                if p.is_symlink():raise ValueError('照片路径无效')
            if not image.is_file() or not meta.is_file():raise ValueError('照片不存在或已删除')
            if target.exists() or target_meta.exists():raise ValueError('目标照片已存在，未覆盖')
            os.replace(image,target)
            try:os.replace(meta,target_meta)
            except Exception:
                _exception_logger.warning('photo_store.PhotoStore._move_photo: exception handled (details omitted)')
                os.replace(target,image)
                raise

    def delete(self, name):
        self._move_photo(name)

    def restore(self, name):
        self._move_photo(name,restoring=True)

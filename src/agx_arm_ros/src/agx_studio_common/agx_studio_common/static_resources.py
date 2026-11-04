"""Read installed UTF-8 fragments without normalizing their bytes."""
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=None)
def static_text(name, package='valve_detector'):
    from ament_index_python.packages import get_package_share_directory
    if Path(name).name != name or name in ('', '.', '..'):
        raise ValueError('invalid static resource name')
    return (Path(get_package_share_directory(package)) / 'static' / name).read_bytes().decode('utf-8')

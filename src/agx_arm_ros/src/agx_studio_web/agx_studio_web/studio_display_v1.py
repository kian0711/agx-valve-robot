"""Optional /studio read-only section. No changes to legacy routes or login."""
from urllib.parse import urlsplit

from agx_studio_common.static_resources import static_text


_PREFIX = "/studio/display-v1/"
_MODULES = {_PREFIX + name: name for name in (
    "studio_display_v1.mjs", "display_panel_v1.mjs", "watched_tasks_v1.mjs", "state_v1.mjs",
)}
_ANCHOR = b'<details class="card result-card" id="detection">'
_SECTION = ("""<section class="card" id="studio-display-v1" aria-labelledby="studio-display-heading" style="grid-column:1/-1;overflow-wrap:anywhere">
<h2 id="studio-display-heading">设备状态（只读）</h2>
<p id="studio-display-values">未知</p>
<small>仅供查看。请按原有安全提示和控制反馈操作。</small>
</section>
<script type="module">
import { mountStudioDisplay } from '/studio/display-v1/studio_display_v1.mjs';
mountStudioDisplay();
</script>
""").encode("utf-8")


class StudioDisplay:
    """The injected lookup must verify current login without extending its TTL."""

    def __init__(self, security, verify_login):
        if not callable(verify_login):
            raise ValueError("read-only login verification required")
        self.security = security
        self.verify_login = verify_login

    @staticmethod
    def check_assets():
        """Check the same installed resources that serve() will return."""
        for name in _MODULES.values():
            if not static_text(name, "agx_studio_web").strip():
                raise ValueError("empty display module")

    @staticmethod
    def attach(raw):
        if raw.count(_ANCHOR) != 1 or b'id="studio-display-v1"' in raw:
            return raw
        return raw.replace(_ANCHOR, _SECTION + _ANCHOR, 1)

    def _allowed(self, headers):
        for name in ("Host", "Origin", "Sec-Fetch-Site", "Cookie", "Authorization"):
            if len(headers.get_all(name, [])) > 1:
                return False
        origin, site = headers.get("Origin"), headers.get("Sec-Fetch-Site")
        if site not in (None, "same-origin") or (origin is None and site is None):
            return False
        if not self.security.origin_allowed(headers, required=site is None):
            return False
        host = headers.get("Host", "").lower()
        return any(host == urlsplit(value).netloc.lower() and origin in (None, value)
                   for value in self.security.allowed_origins)

    def serve(self, handler):
        """Called after the host's GET gate. Only this dedicated namespace is ours."""
        if not handler.path.startswith(_PREFIX):
            return False
        status, data = 403, b""
        try:
            if self._allowed(handler.headers):
                status = 401
                if self.verify_login(handler.headers) is True:
                    status = 404
                    name = _MODULES.get(handler.path)
                    if name:
                        data = static_text(name, "agx_studio_web").encode("utf-8")
                        status = 200
        except Exception:
            # Missing installation or failed verifier: no diagnostics or login headers.
            status, data = 503, b""
        handler.send_response(status)
        handler.send_header("Content-Type", "text/javascript; charset=utf-8" if status == 200
                            else "text/plain; charset=utf-8")
        handler.send_header("Content-Length", str(len(data)))
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("X-Content-Type-Options", "nosniff")
        handler.end_headers()
        if data:
            handler.wfile.write(data)
        return True

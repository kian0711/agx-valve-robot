"""Demand JPEG output for already-authorized Web requests, never ROS callbacks."""
import logging
import select

WRITE_TIMEOUT = 2.0
POLL_SECONDS = 0.08
log = logging.getLogger(__name__)


def read_frame(media, name, *, live=False):
    """A conversion failure must not return an earlier JPEG as a fresh image."""
    try:
        return media.get(name, live=live)
    except Exception:
        # cv_bridge and OpenCV expose different conversion exceptions.
        log.warning("Cannot convert %s camera frame", name)
        return None, 0.0


def send_frame(handler, node, name, *, multipart=False):
    """One HTTP writer per client. Never hold the node lock while encoding or sending."""
    connection = handler.connection
    previous_timeout = connection.gettimeout()
    try:
        connection.settimeout(WRITE_TIMEOUT)
        live = not multipart and name == "color" and "live=" in handler.path
        raw, at = read_frame(node.media, name, live=live)
        if not raw:
            handler.send_error(503, "Camera frame unavailable")
            return
        handler.send_response(200)
        if not multipart:
            handler.send_header("Content-Type", "image/jpeg")
            handler.send_header("Cache-Control", "no-store")
            handler.send_header("Content-Length", str(len(raw)))
            handler.end_headers()
            handler.wfile.write(raw)
            return

        handler.close_connection = True
        handler.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        handler.send_header("Cache-Control", "no-cache")
        handler.send_header("Connection", "close")
        handler.end_headers()
        sent = None
        while raw and not getattr(node, "_closing", False):
            if sent is None or at > sent:
                prefix = (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                          + str(len(raw)).encode() + b"\r\n\r\n")
                handler.wfile.write(prefix + raw + b"\r\n")
                handler.wfile.flush()
                sent = at
            # A streaming connection has no more requests. Detect EOF even when
            # the source goes idle, and let stale/bad media end the stream.
            if select.select([connection], [], [], POLL_SECONDS)[0]:
                return
            if getattr(node, "_closing", False):
                return
            raw, at = read_frame(node.media, name)
    except OSError:
        handler.close_connection = True
    finally:
        connection.settimeout(previous_timeout)

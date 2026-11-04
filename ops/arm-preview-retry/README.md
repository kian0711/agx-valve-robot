# Arm preview retry repair

Live backend returned valid JPEG (22,307 bytes, 41ms with a cache-busting query). Existing browser loop downloaded via detached Image then assigned the same no-store URL to the visible image; timeout rejection did not abort the image network request. Replace the exact live function block with one abortable same-origin fetch per refresh, blob decode and local blob display. Cancel after seven seconds; distinguish login redirects/401, HTTP status, content type and empty frames. Keep last frame on errors, release object URLs, and back off to 1.5 seconds on failure. No robot commands or new camera stream.

Files old.js and nginx.before.conf were synchronized from live running response/config. Installer performs baseline comparison, backup, nginx syntax test and reload only. It modifies only the known camera loop in returned HTML, leaving existing control callbacks intact. Install with sudo python3 /home/dog/arm_preview_retry_20261104/install.py. Pending administrator install and real browser visual acceptance.

Tests passed: one HTTP fetch per frame, timeout abort and cleanup, login failure message, Node syntax, real isolated Nginx syntax plus live /studio response replacement. No motion tests. This addresses confirmed request handling defects; actual VPN latency and the specific browser failure remain subject to post-install observation.

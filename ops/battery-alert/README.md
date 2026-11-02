# Global low-battery alert

Reads authenticated GET /api/dog-ops/state every 10 seconds on visible control pages. Uses data.connected and numeric data.battery_percent (0..100); null/invalid/offline values never become zero. Threshold is strictly <20. Initial low battery opens a nonmodal alert with a dismiss button. Dismissal survives page navigation in the same browser tab/origin using sessionStorage. Battery >=25 rearms for the next low episode, avoiding 19/20 fluctuation spam. A displayed warning is hidden on a valid >=20 reading. Missing telemetry changes an open warning to an explicit unknown-current-data message.

All HTML behind the existing authenticated location / receives the same deferred script: studio, dog-ops, network and motor pages. Login page stays outside this scope because battery telemetry requires login. No automatic login, charging command, motor command, stop command or robot-service restart is implemented. This is a charging reminder, not a safety shutdown.

Deployment: `sudo python3 /home/dog/battery_alert_20261103/install.py`. It compares the live Nginx baseline, backs up existing files, preserves the login checks, adds an authenticated asset path, runs nginx -t and reloads only Nginx. Rollback restores the backup nginx.conf to /etc/nginx/sites-available/agx-studio, then nginx -t and reload. Installation is pending sudo authentication at time of commit.

Tests: `node test.js` covers 20/19.9/0, invalid/offline values, repeated warnings, hysteresis and rearming. Live chassis is disconnected, so real low-voltage activation cannot yet be accepted. No device battery value was changed or simulated on the production service.

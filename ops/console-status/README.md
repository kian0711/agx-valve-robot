# Behavior-preserving console status

Scope: add a read-only status explanation panel on authenticated control pages. Original buttons, event handlers, endpoints, speed values, login, startup, homing and motion interlocks remain untouched. No migration/removal of existing proxy fixes is attempted while parallel uncommitted arm work exists.

The panel reads arm/status and dog-ops/state, at most one pair concurrently, with six-second deadlines and five-second delay after completion. Hidden pages stop polling; errors discard old badge data rather than showing stale green states. Distinguishes chassis connection, localization, numeric battery, fresh arm feedback, backend execution readiness, boot verification, and limit-recovery/planning diagnostics. It preserves potentially conflicting failure records instead of declaring them historical without evidence. It is explanatory, not a replacement safety gate.

Tests: node --check status.js; node test.js. Covered null/invalid battery, zero battery, stale feedback with execution_ready=true, and retained failed recovery alongside ready feedback. Tests do not issue robot commands. Existing frontend/browser regression across every control is not claimed; implementation is isolated to new DOM and read-only GETs.

Install: sudo python3 /home/dog/console_status_20261103/install.py. Adds one authenticated static script endpoint and one script tag to the existing shared HTML injection, preserving all prior directives. Compares baseline, backs up to /var/backups, nginx -t, reload only Nginx, rollback on failure. No robot-service restart. Pending administrator installation and visual verification at commit time.

Rollback: restore the backed-up nginx.conf to /etc/nginx/sites-available/agx-studio; nginx -t and systemctl reload nginx. The unused script file may remain inert. Actual status at audit: battery 1%, chassis connected but no valid localization; other ongoing arm changes were intentionally left untouched.

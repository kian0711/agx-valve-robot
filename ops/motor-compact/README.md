# Compact motor layout (CSS only)

Root cause: .card:nth-of-type(1/2) placement counted the new status section, placing the connection card in column 2 and leaving column 1 empty. Use :has(#motorId) and :has(#feedback) to place the actual cards, independent of inserted sections. Full-width heading/status/task/maintenance, desktop connection and feedback columns; one column below 900px. Reduce spacing and log heights, retain all text and scrollable parameter data, keep touch buttons >=44px.

Only selectors scoped to .motor-page are added. No DOM, script, button callback, input value, safety prompt, motor command or service is changed. The live page was read before editing. Install with sudo python3 /home/dog/motor_compact_20261103/install.py; baseline guard, backup, syntax validation and nginx-only reload. Rollback: restore backup nginx.conf and validate/reload Nginx.

Static verification: target IDs exist in the delivered page; all CSS selectors are motor-scoped (apart from media wrappers). Offline HTML preview removes all script blocks so it cannot issue motor commands. Browser automation rejected file-protocol previews, so visual screenshot acceptance has not been completed. No attempt was made to bypass that restriction.

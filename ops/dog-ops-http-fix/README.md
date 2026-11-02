# Plain HTTP dog operations initialization

Live page directly invoked crypto.randomUUID at top level. It is unavailable in ordinary insecure HTTP contexts, stopping initialization before login handlers and polling are installed. Replace only the return-session identifier generation with a feature-detected randomUUID or 128-bit crypto.getRandomValues fallback. These IDs are not authentication credentials. Existing motion admission, authentication, return sequence and stop semantics stay unchanged.

Actual source was synchronized before modification. Installer performs a targeted replacement in source and installed resource and injects the same one-line substitution into cached HTML via Nginx, avoiding robot-service restart. Baseline check, backups, nginx syntax validation and rollback are included. Run sudo python3 /home/dog/dog_ops_http_fix_20261103/install.py then refresh dog-ops.

node test.js reproduces failure without randomUUID and verifies both secure-context and HTTP fallback initialization plus whole-page script syntax. Production browser verification remains pending installation. Live backend independently returned connected=true and 16% battery; navigation localization was not valid. No motion was sent.

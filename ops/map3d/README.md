# SDK-backed 3D map viewer

Uses the supplied NavClient.maps_3d_map(map_id) interface from src/hrsnav/fishnav_sdk/fishnav_sdk. Read-only map export, no navigation commands and no maps_show_3d activation. Credentials are read on the device from its private chassis-login file, never embedded in HTML or Git. SDK login is required for exports; data are cached for 60 seconds, up to three maps.

Actual map 11 export is binary PCD with x/y/z/intensity, 49,421 points, 790,924 bytes. The viewer draws the original XYZ point cloud with orthographic 3D rotation, zoom, fit and top view, colored by height. Displays at most 60,000 sampled points for larger maps. Supports ordinary binary and ASCII PCD; compressed or other encodings report an error rather than rendering the 2D image as 3D. Export limit 64 MB, coordinate numeric validation and truncated-file checks included.

The left map pane is replaced visually by an isolated same-origin iframe, while existing DOM remains hidden to preserve the independent arm viewer and existing map selection logic. It follows the map ID from the live map title or selection. No live robot/waypoint overlay is asserted until point-cloud and navigation frame registration is verified. This is a genuine static 3D map, not a live lidar stream.

Install: sudo python3 /home/dog/map3d_20261103/install.py. Adds an authenticated /map3d/ proxy to a dog-owned loopback-only service on 8099 and injects embed.js. Existing auth checks retained. Nginx baseline guard, backups and rollback included. Starts only the new read-only viewer service; no robot service restart or motion. Pending administrator install and browser visual acceptance at commit time.

Validation: four PCD tests (binary bounds, ASCII, truncation, invalid coordinates), parsing of the actual map 11, front-end JavaScript compilation, installer py_compile. Local map exports remain outside Git. When no map is selected, choose a map in the normal selector. Existing arm and task controls are unchanged.

Update: viewer now reads the existing authenticated /api/chassis/map/{id} endpoint, validates matching map IDs and finite XYZ/yaw, and overlays actual saved waypoints with IDs, names, orientation arrows and point-focused views. Map 11 was verified to contain seven waypoints (82–88), including start and valve 1/2/3. Recorded routes were empty, so no fabricated connecting line is drawn. Live robot position remains excluded. test_viewer.js verifies initialization and rejection of cross-map points. Existing viewer HTML and embed script can be updated without restarting services.

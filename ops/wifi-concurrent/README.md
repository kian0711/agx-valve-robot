# Jetson concurrent Wi-Fi and AP, 2026-11-02
Live baseline: wlan0 disconnected; hrs_dog AP profile on wlan0, autoconnect=no, IPv4 shared. Ethernet 192.168.123.99/24 preserved.
Root-only original NetworkManager backup: /root/wifi-backup-20261102/system-connections.
Created saved kian station profile on wlan0 (autoconnect priority 100), and cloned hrs_dog to hrs_dog-concurrent on ap0, shared address 10.42.0.1/24. Original hotspot credentials retained; no credentials are stored here.
Install script to /usr/local/sbin and units to /etc/systemd/system, then enable jetson-wifi-concurrent.timer. Timer checks every 30 seconds after the previous run and follows the station channel. Initial hotspot startup requires a connected station. No reboot test was performed. Standalone fallback without external Wi-Fi is not implemented.
Verified live: wlan0 station kian and ap0 AP hrs_dog both on channel 11, eth0 unchanged; HTTPS request returned 200. Client DHCP/internet and long-term stability need a phone-side test.
Rollback: disable --now jetson-wifi-concurrent.timer; stop jetson-wifi-concurrent.service; nmcli con down hrs_dog-concurrent; iw dev ap0 del. Original hrs_dog profile remains available. To restore original profiles completely use the root-only backup, accounting for any subsequent user changes.

## Standalone control hotspot update (2026-11-03)
The hotspot now starts without an external Wi-Fi connection. The timer starts after 5 seconds and reconciles every 10 seconds; actual readiness depends on NetworkManager and driver startup. Retains the last configured channel when offline. The address is 10.42.0.1/24; SSID and original hotspot password are unchanged.
Control: http://10.42.0.1/studio ; network setup: http://10.42.0.1/network . Nginx and backend explicitly allow these origins: 10.42.0.1, 192.168.123.99, and the existing 30.22.129.136. Existing origin protections remain enabled.
Live helper /usr/local/sbin/agx-jetson-wifi was imported before modification. The UI snapshot is from the actual running source /home/dog/agx_arm_accept_20261020/src/agx_arm_ros/src/agx_studio_web/static/jetson_network_ui-1.html (the old agx_arm_ws valve_detector copy is not the running implementation). Deploy the HTML to that source, used by the editable installed package. Deploy the service drop-in to /home/dog/.config/systemd/user/agx-web.service.d/zzzz-primary-entry.conf and reload/restart only agx-web.service.
Web Wi-Fi changes operate only on wlan0. ap0 is reserved. The helper serializes against hotspot maintenance, briefly stops the AP to permit a channel change, then restores the AP even on connection failure. Saved web Wi-Fi profiles have priority 200. A phone may need to reconnect to hrs_dog after setup.
Backup before this update: /root/wifi-backup-20261103. Credentials remain exclusively in device NetworkManager files and root-only backups.
Verified without upstream Wi-Fi: deleted/recreated ap0, hotspot restored, wlan0 disconnected, /studio and /network returned HTTP 200, status API available. This simulates interface recreation, not a full robot reboot. No robot motion commands were issued.
Verified actual web API scan and connect to kian: job=done, station and hotspot both connected again, /network HTTP 200. Phone-side association and a full power-cycle remain untested.

## Offline association repair (2026-11-16)

The current policy supersedes the remembered-channel fallback above. With no associated upstream station, `hrs_dog` prefers standalone 5 GHz channel 149 only when `iw list` explicitly permits initiating transmissions there (not disabled, no-IR or radar/DFS). Otherwise it uses 2.4 GHz channel 6. It never changes the regulatory domain or transmit power. If the 5 GHz activation fails, it tries channel 6 and remembers that successful fallback in `/run/jetson-wifi-concurrent.fallback-2g` until an upstream association or reboot, avoiding a retry/restart loop. An associated station still selects the shared channel required by this radio. A station association already in progress gets at most six seconds to settle before choosing the offline fallback.

The manager records only `online` or `offline` in `/run/jetson-wifi-concurrent.state`. A transition restarts our AP once, even when both modes happen to use channel 6, to clear stale association/address state. The configured channel, active profile and `10.42.0.1/24` address must agree before recording success. An unchanged healthy AP is left running, and another profile assigned to ap0 is never taken over. The actual-channel check already present on the device has also been synchronized into the tracked script.

The RTL8822CE driver omits the ap0 channel from `iw dev ap0 info` when its station is disconnected. An independent client scan confirmed real beacons on channel 6 despite that missing field. Treating the empty field as a wrong channel made the old device script restart the AP repeatedly. Standalone mode now tolerates **only an absent** channel reading; a reported wrong channel still fails validation. When the station is associated, the actual driver channel must match as before.

The lock remains compatible with `/usr/local/sbin/agx-jetson-wifi`; provisioning temporarily owns the radio while switching networks. No passwords, station profiles, Ethernet settings, G11 programs or robot control services are changed by this manager. The timer retains its five-second initial delay and ten-second retry interval. The oneshot now has a 100-second systemd deadline (including the bounded 5 GHz-to-2.4 GHz activation fallback), so a hung helper cannot block all future reconciliations indefinitely.

Offline verification with inert commands:

```sh
python3 -m unittest discover -s ops/wifi-concurrent -p 'test_*.py' -v
bash -n ops/wifi-concurrent/jetson-wifi-concurrent
```

The 17 tests cover permitted/restricted standalone 5 GHz, activation fallback without repeated restarts, clearing runtime fallback on upstream association, an unavailable station, previous 5 GHz settings, interface recreation, association settling and bounded waits, stale driver state, a missing standalone channel without a restart loop, missing AP address, online/offline transitions, failed activation/verification, no takeover of another profile, and contention with Wi-Fi provisioning.

The arm and chassis browser panels also used `navigator.onLine === false` to stop status polling and refuse local control connections. That browser flag is an Internet/network heuristic, not a reliable check of the robot's local endpoint ([MDN](https://developer.mozilla.org/en-US/docs/Web/API/Navigator/onLine)). Both panels now probe their existing same-origin HTTP/WebSocket endpoints even when that flag is false. An offline event still releases a held control and cancels arm preparation first; reconnection never replays the old press. Page exit, actual request failure, stale feedback and backend admission checks retain their existing behavior. No new movement, enable, preparation or recovery command is sent by a connectivity probe.

```sh
node src/agx_arm_ros/src/valve_detector/test/test_arm_lan_ui.cjs
node src/agx_arm_ros/src/valve_detector/test/test_chassis_lan_ui.cjs
```

The new browser tests execute production connection, polling and lifecycle functions against a simulated local endpoint with `navigator.onLine=false`, covering read-only recovery and stop-before-reconnect without motion replay. Existing network handover, return, dog operations, product console, passwordless UI and independent speed scripts are also checked. Three existing Node harnesses needed their browser/action/timer globals stubbed; production chassis actions and product-console code are unchanged.

For live verification, first back up the installed script/unit and NetworkManager profiles in a root-only directory and verify all robot controls are idle. Schedule a separate timed station-recovery job **before** disconnecting the upstream network; recovery must hold the same lock, stop the AP, restore the original saved station profile, release the lock and reconcile the AP. During the offline interval, check AP channel/address, a real client's association, DHCP and the control page. Restore the upstream network and verify the AP follows its channel again. Local HTTP checks alone do not establish that a phone can associate. A controlled disconnect test does not replace a full power-cycle test.

The 2026-11-16 task records and sanitized results are under `/home/dog/jetson-hotspot-offline-20261116/`; original system files and credential-bearing NetworkManager backups stay in `/root/jetson-hotspot-offline-20261116/`. Never upload that backup directory. No robot motion is needed for installation or validation.

During initial validation, the AP post-check/restart loop and missing browser harness stubs failed before correction; original logs remain under the local task's `reports/`. The original arm-only frontend check also correctly found two remaining chassis Internet guards in the assembled page, which were subsequently fixed. A final deployed-page check requires zero such guards in the actual served page, not only in one source fragment. Only the Web process is reloaded for the browser change; G11 app/font/settings, arm driver/planning/Servo, motor and video services retain their versions.

A real desktop Wi-Fi client verified standalone channel 149 while `wlan0` was disconnected: DHCP and the authenticated public `/studio` entry worked with the test browser also reporting `navigator.onLine=false`. The forced channel-6 trial transferred a 1.66 MB file at about 0.37 MiB/s; standalone channel 149 measured 1.93–2.21 MiB/s on three transfers in this environment. This is a local measurement, not a range or throughput guarantee. Temporary power-save changes did not establish a consistent browser improvement and were not added to the manager. Browser checks use only status, connectivity and model loading; they issue no robot movement. Existing unavailable arm-camera frame endpoints returned HTTP 503 both before and during offline tests and are outside this repair.

Final standalone verification kept the ten-second maintenance timer running and bypassed browser cache: all 24 samples over 96 seconds showed live arm feedback (error 0), the realtime control connection and normal chassis status, with all eight model meshes loaded by the second sample (8 seconds). No browser console errors occurred in that run. The existing gimbal pose endpoint also returned an HTTP 503 during the observation; camera/gimbal availability is separate from the confirmed arm/chassis control connection. A full robot power-cycle and motion test were not performed.

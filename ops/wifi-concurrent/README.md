# Jetson concurrent Wi-Fi and AP, 2026-11-02
Live baseline: wlan0 disconnected; hrs_dog AP profile on wlan0, autoconnect=no, IPv4 shared. Ethernet 192.168.123.99/24 preserved.
Root-only original NetworkManager backup: /root/wifi-backup-20261102/system-connections.
Created saved kian station profile on wlan0 (autoconnect priority 100), and cloned hrs_dog to hrs_dog-concurrent on ap0, shared address 10.42.0.1/24. Original hotspot credentials retained; no credentials are stored here.
Install script to /usr/local/sbin and units to /etc/systemd/system, then enable jetson-wifi-concurrent.timer. Timer checks every 30 seconds after the previous run and follows the station channel. Initial hotspot startup requires a connected station. No reboot test was performed. Standalone fallback without external Wi-Fi is not implemented.
Verified live: wlan0 station kian and ap0 AP hrs_dog both on channel 11, eth0 unchanged; HTTPS request returned 200. Client DHCP/internet and long-term stability need a phone-side test.
Rollback: disable --now jetson-wifi-concurrent.timer; stop jetson-wifi-concurrent.service; nmcli con down hrs_dog-concurrent; iw dev ap0 del. Original hrs_dog profile remains available. To restore original profiles completely use the root-only backup, accounting for any subsequent user changes.

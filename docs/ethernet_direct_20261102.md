# Jetson direct Ethernet repair — 2026-11-02

Observed live profile: Profile 1 (74cf5a15-e3bd-46f8-93e4-f3adb507b7c4), eth0.
Before: ipv4.method=auto, ipv4.addresses=192.168.123.99/24; gateway, DNS and routes empty.
NetworkManager repeatedly failed DHCP after approximately 45 seconds and restarted the connection.

The operator applied these commands through an authenticated SSH terminal:

```sh
sudo nmcli con mod 'Profile 1' ipv4.method manual ipv4.addresses 192.168.123.99/24
sudo nmcli con up 'Profile 1'
```

Verified live: ipv4.method=manual, address=192.168.123.99/24, eth0 state=100 (connected).
Windows peer: 192.168.123.10/24. SSH: dog@192.168.123.99.
This profile is for direct Ethernet; it provides no default gateway or Internet service.
No robot motion or application source changes were performed.

To restore the previous DHCP-plus-static behavior when required by a different network:

```sh
sudo nmcli con mod 'Profile 1' ipv4.method auto
sudo nmcli con up 'Profile 1'
```

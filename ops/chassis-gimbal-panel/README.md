# Chassis gimbal panel

User selected the right-hand image above the gimbal controls, formerly labelled 机械狗实时画面. Rename this exact panel to 底盘云台实时画面, update loading/alt text, and fetch /api/gimbal/frame rather than /api/chassis/camera.jpg. Increase its image-request timeout to 4.5 seconds. Keep motion, home poses, authentication and other control handlers unchanged.

Source synchronized from live device before editing. Installer applies only exact replacements to source and installed resource, preserving unrelated changes. Nginx substitutes the same strings for already-cached running HTML without restarting robot services. Baseline guard, backups and rollback are included. Run sudo python3 /home/dog/chassis_gimbal_panel_20261103/install.py and refresh studio. Pending administrator installation; no physical motion validation claimed.

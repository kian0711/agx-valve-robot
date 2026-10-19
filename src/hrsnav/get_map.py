import requests

BASE_URL = "http://127.0.0.1:9001/api/nav"
MAP_ID = 1

resp = requests.get(f"{BASE_URL}/maps/{MAP_ID}/3d_map", timeout=30)
resp.raise_for_status()

with open("map.pcd", "wb") as f:
    f.write(resp.content)

print("saved to map.pcd")

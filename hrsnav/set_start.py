import requests

BASE_URL = "http://127.0.0.1:9001/api/nav"
MAP_ID = 1

resp = requests.post(
    f"{BASE_URL}/nav/set_start_point",
    json={"map_id": MAP_ID},
    timeout=30,
)
resp.raise_for_status()

print(resp.json())

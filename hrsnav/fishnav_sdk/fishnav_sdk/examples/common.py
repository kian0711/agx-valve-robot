from __future__ import annotations

from nav_sdk import NavClient


# Change these values for your robot and account.
BASE_URL = "http://127.0.0.1:8888/api/nav"
USERNAME = "admin"
PASSWORD = __import__('os').environ.get('AGX_PASSWORD', '')


def client() -> NavClient:
    nav = NavClient(BASE_URL)
    nav.login(USERNAME, PASSWORD)
    return nav

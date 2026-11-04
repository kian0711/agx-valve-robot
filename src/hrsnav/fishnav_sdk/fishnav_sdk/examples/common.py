from __future__ import annotations

from nav_sdk import NavClient


# Change these values for your robot and account.
BASE_URL = "http://127.0.0.1:8888/api/nav"
USERNAME = "admin"
PASSWORD = "password"


def client() -> NavClient:
    nav = NavClient(BASE_URL)
    nav.login(USERNAME, PASSWORD)
    return nav

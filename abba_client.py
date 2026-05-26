import logging

import requests

import config

logger = logging.getLogger(__name__)

_session = requests.Session()


def search(title: str) -> list[dict]:
    """GET /api/search — returns list of {"title", "link", ...}"""
    try:
        resp = _session.get(
            f"{config.ABBA_URL}/api/search",
            params={"q": title},
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("warning"):
            logger.warning("ABBA search warning: %s", data["warning"])
        return data.get("results", [])
    except requests.RequestException as e:
        logger.error("ABBA search error: %s", e)
        return []


def download(link: str, title: str) -> None:
    """POST /api/download — ABBA extracts magnet + sends to qBittorrent."""
    resp = _session.post(
        f"{config.ABBA_URL}/api/download",
        json={"link": link, "title": title},
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    if not data.get("success"):
        raise RuntimeError(f"ABBA download failed: {data.get('error') or data}")
    logger.info("ABBA download accepted: %s → %s", title, data.get("save_path"))

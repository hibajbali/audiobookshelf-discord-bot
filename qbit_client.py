import logging
import time

import requests

import config

logger = logging.getLogger(__name__)

AUDIO_EXTENSIONS = {".mp3", ".m4b", ".m4a", ".flac"}
ABBA_CATEGORY = "audiobooks"


def login() -> requests.Session:
    session = requests.Session()
    resp = session.post(
        f"{config.QBIT_URL}/api/v2/auth/login",
        data={"username": config.QBIT_USERNAME, "password": config.QBIT_PASSWORD},
        headers={"Referer": config.QBIT_URL},
        timeout=10,
    )
    if resp.status_code not in (200, 204):
        raise RuntimeError(f"qBittorrent login failed: HTTP {resp.status_code} {resp.text!r}")
    if resp.status_code == 200 and "Fails" in resp.text:
        raise RuntimeError("qBittorrent login failed: mauvais identifiants")
    return session


def _authed(method: str, path: str, **kwargs):
    session = login()
    resp = session.request(method, f"{config.QBIT_URL}{path}", **kwargs)
    resp.raise_for_status()
    return resp


def find_recent_torrent(category: str = ABBA_CATEGORY, max_wait: int = 15) -> str:
    """Poll qBittorrent until a torrent appears in the category; return its hash."""
    deadline = time.time() + max_wait
    while time.time() < deadline:
        resp = _authed(
            "GET",
            "/api/v2/torrents/info",
            params={"category": category, "sort": "added_on", "reverse": "true", "limit": 1},
            timeout=10,
        )
        torrents = resp.json()
        if torrents:
            return torrents[0]["hash"]
        time.sleep(2)
    raise RuntimeError(f"Aucun torrent trouvé dans la catégorie '{category}' après {max_wait}s")


def get_torrents() -> list[dict]:
    """Retourne tous les torrents avec hash, name, progress, size."""
    resp = _authed("GET", "/api/v2/torrents/info", timeout=10)
    return resp.json()


def get_torrent_info(torrent_hash: str) -> dict | None:
    """Retourne le dict complet du torrent (progress, dlspeed, eta, total_size, ...)."""
    resp = _authed("GET", "/api/v2/torrents/info", params={"hashes": torrent_hash}, timeout=10)
    torrents = resp.json()
    return torrents[0] if torrents else None


def get_progress(torrent_hash: str) -> float:
    info = get_torrent_info(torrent_hash)
    return info["progress"] if info else -1.0


def wait_for_completion(
    torrent_hash: str,
    poll_interval: int = 10,
    timeout: int = 3600,
) -> list[str]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        progress = get_progress(torrent_hash)
        if progress >= 1.0:
            break
        time.sleep(poll_interval)
    else:
        raise TimeoutError(f"Téléchargement dépassé ({timeout}s) pour {torrent_hash}")

    resp = _authed("GET", "/api/v2/torrents/files", params={"hash": torrent_hash}, timeout=10)
    files = resp.json()
    return [
        f["name"]
        for f in files
        if any(f["name"].lower().endswith(ext) for ext in AUDIO_EXTENSIONS)
    ]


def delete_torrent(torrent_hash: str, delete_files: bool = False) -> None:
    _authed(
        "POST",
        "/api/v2/torrents/delete",
        data={"hashes": torrent_hash, "deleteFiles": str(delete_files).lower()},
        timeout=10,
    )
    logger.info("Torrent %s supprimé (fichiers=%s)", torrent_hash, delete_files)

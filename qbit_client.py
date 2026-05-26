import logging
import time

import requests

import config

logger = logging.getLogger(__name__)

AUDIO_EXTENSIONS = {".mp3", ".m4b", ".m4a", ".flac"}
ABBA_CATEGORY = "audiobooks"

# Session persistante — recréée si le cookie expire
_session: requests.Session | None = None


def _get_session() -> requests.Session:
    """Retourne la session authentifiée, en reloggant si nécessaire."""
    global _session
    if _session is None:
        _session = _login()
    return _session


def _login() -> requests.Session:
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
    logger.info("qBittorrent session créée")
    return session


def _authed(method: str, path: str, **kwargs):
    """Exécute une requête authentifiée, relogin automatiquement si cookie expiré."""
    global _session
    for attempt in range(2):
        session = _get_session()
        resp = session.request(method, f"{config.QBIT_URL}{path}", **kwargs)
        if resp.status_code in (401, 403) and attempt == 0:
            logger.warning("Session qBittorrent expirée, reconnexion...")
            _session = None
            continue
        resp.raise_for_status()
        return resp
    raise RuntimeError("Impossible de s'authentifier à qBittorrent")


def get_hashes(category: str = ABBA_CATEGORY) -> set[str]:
    """Retourne les hashes actuels des torrents dans la catégorie."""
    resp = _authed(
        "GET",
        "/api/v2/torrents/info",
        params={"category": category},
        timeout=10,
    )
    return {t["hash"] for t in resp.json()}


def find_new_torrent(known_hashes: set[str], category: str = ABBA_CATEGORY, max_wait: int = 15) -> str:
    """Poll qBittorrent jusqu'à trouver un hash absent de known_hashes ; retourne ce hash."""
    deadline = time.time() + max_wait
    while time.time() < deadline:
        current = get_hashes(category)
        new = current - known_hashes
        if new:
            return next(iter(new))
        time.sleep(2)
    raise RuntimeError(f"Aucun nouveau torrent trouvé dans la catégorie '{category}' après {max_wait}s")


def get_torrents() -> list[dict]:
    """Retourne tous les torrents avec hash, name, progress, size."""
    resp = _authed("GET", "/api/v2/torrents/info", timeout=10)
    return resp.json()


def get_torrent_info(torrent_hash: str) -> dict | None:
    """Retourne le dict complet du torrent (progress, dlspeed, eta, total_size, ...)."""
    resp = _authed("GET", "/api/v2/torrents/info", params={"hashes": torrent_hash}, timeout=10)
    torrents = resp.json()
    return torrents[0] if torrents else None


def delete_torrent(torrent_hash: str, delete_files: bool = False) -> None:
    _authed(
        "POST",
        "/api/v2/torrents/delete",
        data={"hashes": torrent_hash, "deleteFiles": str(delete_files).lower()},
        timeout=10,
    )
    logger.info("Torrent %s supprimé (fichiers=%s)", torrent_hash, delete_files)

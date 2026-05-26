# Audiobook Bot

Discord bot that searches AudioBookBay via [ABBA](https://github.com/ekwoodrich/audiobookbay-automated-api), downloads via qBittorrent, and makes audiobooks available in Audiobookshelf — used on AudioBooth on iPhone.

---

## Architecture

```
Discord (/search)
    ↓
audiobook-bot (Python)
    ↓ GET /api/search + POST /api/download
audiobook-backend / ABBA (Flask)
    ↓ magnet link
audiobook-qbittorrent
    ↓
/audiobooks (NAS volume)
    ↓
audiobookshelf → AudioBooth (iPhone)
```

---

## Project Structure

```
.
├── bot.py               # Entry point — Discord bot, slash commands, download loop
├── abba_client.py       # HTTP client for ABBA (/api/search, /api/download)
├── qbit_client.py       # HTTP client for qBittorrent (login, torrent tracking, deletion)
├── docker_utils.py      # Recreates audiobook-backend container with a new ABB_HOSTNAME
├── config.py            # Loads environment variables from .env
├── storage.py           # Persists download stats in data/settings.json
├── Dockerfile           # Python image for audiobook-bot
├── docker-compose.yml   # Orchestrates the 4 containers
├── requirements.txt     # Python dependencies
└── .env.example         # Configuration template
```

### File descriptions

**`bot.py`**
Core of the bot. Defines the 3 Discord commands (`/search`, `/delete`, `/domaine`), the `SearchView` dropdown, and `_execute_download` which orchestrates the full flow: send to ABBA → wait for torrent in qBittorrent → progress loop → cleanup.

**`abba_client.py`**
Two functions: `search(title)` calls `GET /api/search` on ABBA and returns the results list. `download(link, title)` calls `POST /api/download` to trigger the download.

**`qbit_client.py`**
Handles everything related to qBittorrent: login with session cookie, `find_recent_torrent` to get the hash of the torrent added by ABBA, `get_torrent_info` to track progress, `delete_torrent` to clean up after download.

**`docker_utils.py`**
Used by `/domaine`. Stops the `audiobook-backend` container, recreates it via the Docker API with the new `ABB_HOSTNAME` value, and restarts it. Requires the Docker socket to be mounted in the bot container.

**`config.py`**
Loads the `.env` via `python-dotenv` and exposes constants used across all other modules.

**`storage.py`**
Saves the total number of downloads and the last downloaded book in `data/settings.json`. Called after each successful download.

---

## Discord Commands

| Command | Description |
|---|---|
| `/search <title>` | Search AudioBookBay, shows a dropdown to pick and download |
| `/delete` | Lists active torrents and allows deleting one |
| `/domaine <domain>` | Changes the AudioBookBay domain used by ABBA (e.g. `audiobookbay.lu`) |

---

## Deployment on Synology NAS

### 1. Prepare directories

```bash
mkdir -p /your/path/audiobooks/qbit-config
mkdir -p /your/path/audiobooks/data
mkdir -p /your/path/audiobooks/audiobookshelf-config
mkdir -p /your/path/audiobooks/audiobookshelf-metadata
mkdir -p /your/audiobooks/library
chmod 777 /your/audiobooks/library
```

### 2. Configure `.env`

```bash
cp .env.example .env
nano .env
```

Fill in:
- `DISCORD_TOKEN` — Discord bot token
- `DISCORD_GUILD_ID` — Discord server ID (right-click server → Copy ID)
- `ABB_HOSTNAME` — current AudioBookBay domain (e.g. `audiobookbay.lu`)
- `QBIT_PASSWORD` — qBittorrent password (set after first launch, see below)

### 3. Create the Discord bot

1. [discord.com/developers](https://discord.com/developers/applications) → New Application → Bot → copy the token
2. Enable **Message Content Intent** in the Bot tab
3. OAuth2 → URL Generator → scopes `bot` + `applications.commands` → invite to your server
4. Get the **Guild ID**: right-click your server → Copy ID

### 4. Start the containers

```bash
sudo docker compose up -d --build
```

### 5. Configure qBittorrent

On first launch, qBittorrent sets a random default password. Retrieve it from the logs:

```bash
sudo docker logs audiobook-qbittorrent --tail 30
```

Look for a line like `A temporary password is provided for this session: XXXXXXXX`.

Then open `http://<NAS-IP>:8085` → Tools → Options → Web UI → Authentication → set a new password.

Update `QBIT_PASSWORD` in `.env`, then recreate the bot container to reload it:

```bash
sudo docker compose up -d audiobook-bot
```

> ⚠️ `docker compose restart` does **not** reload `.env`. Always use `docker compose up -d` after changing `.env`.

### 6. Configure Audiobookshelf

Open Audiobookshelf → Settings → Libraries → Add Library:
- **Name**: Audiobooks
- **Type**: Book
- **Folder**: `/audiobooks`

Settings → Metadata Providers → enable **Audible** as the first provider.

### 7. External access (optional)

To access qBittorrent or Audiobookshelf from outside your local network:

- Configure **port forwarding** on your router: forward the relevant ports (e.g. 8085, 6882) to your NAS IP
- Or set up a **reverse proxy** (e.g. via DSM → Application Portal → Reverse Proxy) with WebSocket support enabled for Audiobookshelf
- If DSM firewall is active: DSM → Control Panel → Security → Firewall → add rules to allow the ports

---

---

## 🛠 Troubleshooting

---

### ABB: expired SSL certificate

**Symptom**: `ABBA search error: SSL certificate verify failed`

**Cause**: The `audiobookbay.is` domain has an expired certificate.

**Fix**: Use `/domaine audiobookbay.lu` in Discord, or update `ABB_HOSTNAME` in `.env` and recreate the container:
```bash
sudo docker compose up -d audiobook-backend
```

---

### qBittorrent not accessible from outside

**Symptom**: The qBittorrent WebUI doesn't respond from an external network despite port forwarding being configured.

**Cause**: qBittorrent rejects requests where the Host header doesn't match `localhost`.

**Fix**: Add these lines to `qbit-config/qBittorrent/qBittorrent.conf`:
```
WebUI\CSRFProtection=false
WebUI\HostHeaderValidation=false
```
Then restart: `sudo docker compose restart audiobook-qbittorrent`

---

### All torrents in error state (0 seeds)

**Symptom**: Torrents are added but immediately go to `error` state with 0 seeders.

**Cause**: The destination folder is not writable by qBittorrent (runs as UID 1000).

**Fix**:
```bash
chmod 777 /your/audiobooks/library
```

---

### qBittorrent config folder permissions

**Symptom**: qBittorrent loses its config on restart.

**Fix**:
```bash
chown -R User:users /your/path/audiobooks/qbit-config
chmod 777 /your/path/audiobooks/qbit-config
```

---

### ABBA_URL with triple slash

**Symptom**: `Invalid URL 'http:///audiobook-backend:5078': No host supplied`

**Cause**: Typo in `.env` — `ABBA_URL` has `http:///` instead of `http://`.

**Fix**: Correct in `.env`:
```
ABBA_URL=http://audiobook-backend:5078
```

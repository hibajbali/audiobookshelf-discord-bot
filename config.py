from dotenv import load_dotenv
import os

load_dotenv()

DISCORD_TOKEN: str = os.environ["DISCORD_TOKEN"]
DISCORD_GUILD_ID: int = int(os.environ["DISCORD_GUILD_ID"])

ABBA_URL: str = os.getenv("ABBA_URL", "http://audiobook-backend:5078")

QBIT_URL: str = os.getenv("QBIT_URL", "http://audiobook-qbittorrent:8080")
QBIT_USERNAME: str = os.getenv("QBIT_USERNAME", "admin")
QBIT_PASSWORD: str = os.getenv("QBIT_PASSWORD", "adminadmin")

AUDIOBOOKS_PATH: str = os.getenv("AUDIOBOOKS_PATH", "/audiobooks")
DOWNLOAD_TIMEOUT: int = int(os.getenv("DOWNLOAD_TIMEOUT", 3600))

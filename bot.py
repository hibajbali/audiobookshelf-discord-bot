import asyncio
import logging

import discord
from discord import app_commands

import abba_client
import config
import docker_utils
import qbit_client
import storage

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def _progress_bar(pct: float, width: int = 20) -> str:
    filled = round(pct * width)
    bar = "█" * filled + "░" * (width - filled)
    return f"`{bar}` {pct * 100:.0f}%"


def _fmt_speed(bps: int) -> str:
    if bps <= 0:
        return "0 B/s"
    if bps < 1024 * 1024:
        return f"{bps / 1024:.1f} KB/s"
    return f"{bps / (1024 * 1024):.1f} MB/s"


def _fmt_eta(seconds: int) -> str:
    if seconds < 0 or seconds > 86400 * 7:
        return "∞"
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60} min"
    h, m = divmod(seconds, 3600)
    return f"{h}h{m // 60:02d}"


bot = discord.Client(intents=discord.Intents.default())
tree = app_commands.CommandTree(bot)


@bot.event
async def on_ready():
    await tree.sync(guild=discord.Object(id=config.DISCORD_GUILD_ID))
    logger.info("Bot prêt : %s", bot.user)


# ---------------------------------------------------------------------------
# Logique de téléchargement
# ---------------------------------------------------------------------------

async def _execute_download(interaction: discord.Interaction, book: dict) -> None:
    async def edit(msg: str):
        await interaction.edit_original_response(content=msg, embed=None, view=None)

    torrent_hash = None
    try:
        await edit(f"⬇️ Envoi de **{book['title']}** à ABBA...")
        await asyncio.to_thread(abba_client.download, book["link"], book["title"])

        await edit(f"Téléchargement de **{book['title']}** en cours")
        torrent_hash = await asyncio.to_thread(qbit_client.find_recent_torrent)

        completed = False
        deadline = asyncio.get_event_loop().time() + 3600
        while True:
            await asyncio.sleep(5)
            info = await asyncio.to_thread(qbit_client.get_torrent_info, torrent_hash)
            if not info:
                break
            if info.get("state") in ("error", "missingFiles", "unknown"):
                raise RuntimeError(f"Torrent en erreur ({info.get('state')}) — pas de seeders ?")
            pct = info["progress"]
            if pct >= 1.0:
                completed = True
                break
            if asyncio.get_event_loop().time() > deadline:
                raise TimeoutError("Téléchargement dépassé (> 1h)")
            speed = _fmt_speed(info.get("dlspeed", 0))
            eta = _fmt_eta(info.get("eta", -1))
            await edit(
                f"Téléchargement de **{book['title']}** en cours\n"
                f"\n{_progress_bar(pct)}\n"
                f"\n{speed}\n"
                f"{eta}"
            )

        if not completed:
            torrent_hash = None
            await edit(f"Téléchargement de **{book['title']}** annulé.")
            return

        await asyncio.to_thread(qbit_client.delete_torrent, torrent_hash, False)
        torrent_hash = None
        await asyncio.to_thread(storage.increment_stats, book["title"])
        await edit(f"**{book['title']}** est prêt.")

    except Exception as e:
        logger.exception("Erreur download")
        await edit(f"❌ Erreur : {e}")
        if torrent_hash:
            try:
                await asyncio.to_thread(qbit_client.delete_torrent, torrent_hash, False)
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Vue de recherche avec menu déroulant
# ---------------------------------------------------------------------------

class SearchView(discord.ui.View):
    def __init__(self, results: list[dict]):
        super().__init__(timeout=120)
        options = []
        for i, r in enumerate(results[:25]):
            parts = [p for p in [r.get("format"), r.get("file_size")] if p]
            desc = " · ".join(parts) if parts else None
            options.append(discord.SelectOption(
                label=r["title"][:100],
                description=desc[:100] if desc else None,
                value=str(i),
            ))
        self._results = results
        select = discord.ui.Select(placeholder="Choisir un livre...", options=options)
        select.callback = self._on_select
        self.add_item(select)

    async def _on_select(self, interaction: discord.Interaction):
        idx = int(interaction.data["values"][0])
        await interaction.response.defer()
        await _execute_download(interaction, self._results[idx])


# ---------------------------------------------------------------------------
# /search  — affiche tous les résultats, sélection cliquable
# ---------------------------------------------------------------------------

@tree.command(
    name="search",
    description="Cherche sur AudioBookBay et affiche tous les résultats pour choisir",
    guild=discord.Object(id=config.DISCORD_GUILD_ID),
)
@app_commands.describe(titre="Titre à chercher")
async def cmd_search(interaction: discord.Interaction, titre: str):
    await interaction.response.send_message(f"🔍 Recherche de **{titre}** en cours...")
    try:
        results = await asyncio.to_thread(abba_client.search, titre)
        if not results:
            await interaction.edit_original_response(content=f"❌ Aucun résultat pour « {titre} ».")
            return
        view = SearchView(results)
        await interaction.edit_original_response(content="", view=view)
    except Exception as e:
        logger.exception("Erreur /search")
        await interaction.edit_original_response(content=f"❌ Erreur : {e}")


# ---------------------------------------------------------------------------
# /delete
# ---------------------------------------------------------------------------

class DeleteView(discord.ui.View):
    def __init__(self, torrents: list[dict]):
        super().__init__(timeout=60)
        self.torrents = torrents

        options = []
        for t in torrents[:25]:
            pct = f"{t['progress'] * 100:.0f}%"
            size_mb = t.get("total_size", 0) / (1024 * 1024)
            size_str = f"{size_mb / 1024:.1f} GB" if size_mb >= 1024 else f"{size_mb:.0f} MB"
            options.append(discord.SelectOption(
                label=t["name"][:100],
                description=f"{pct} - {size_str}",
                value=t["hash"],
            ))

        select = discord.ui.Select(placeholder="Choisir un torrent à supprimer...", options=options)
        select.callback = self._on_select
        self.add_item(select)

    async def _on_select(self, interaction: discord.Interaction):
        torrent_hash = interaction.data["values"][0]
        name = next((t["name"] for t in self.torrents if t["hash"] == torrent_hash), torrent_hash)
        await interaction.response.defer()
        try:
            await asyncio.to_thread(qbit_client.delete_torrent, torrent_hash, False)
            await interaction.edit_original_response(
                content=f"**{name}** supprimé.",
                view=None,
            )
        except Exception as e:
            await interaction.edit_original_response(content=f"Erreur : {e}", view=None)


@tree.command(
    name="delete",
    description="Affiche les torrents en cours et permet d'en supprimer un",
    guild=discord.Object(id=config.DISCORD_GUILD_ID),
)
async def cmd_delete(interaction: discord.Interaction):
    await interaction.response.send_message("Récupération des torrents...")
    try:
        torrents = await asyncio.to_thread(qbit_client.get_torrents)
        if not torrents:
            await interaction.edit_original_response(content="Aucun torrent dans qBittorrent.")
            return

        await interaction.edit_original_response(content="", view=DeleteView(torrents))
    except Exception as e:
        logger.exception("Erreur /delete")
        await interaction.edit_original_response(content=f"❌ Erreur : {e}")


# ---------------------------------------------------------------------------
# /domaine
# ---------------------------------------------------------------------------

@tree.command(
    name="domaine",
    description="Change le domaine AudioBookBay utilisé par ABBA",
    guild=discord.Object(id=config.DISCORD_GUILD_ID),
)
@app_commands.describe(domaine="Nouveau domaine (ex: audiobookbay.lu)")
async def cmd_domaine(interaction: discord.Interaction, domaine: str):
    await interaction.response.send_message(f"Mise à jour du domaine vers **{domaine}**...")
    try:
        await asyncio.to_thread(docker_utils.update_abba_hostname, domaine)
        await interaction.edit_original_response(content=f"Domaine mis à jour : **{domaine}**")
    except Exception as e:
        logger.exception("Erreur /domaine")
        await interaction.edit_original_response(content=f"❌ Erreur : {e}")


bot.run(config.DISCORD_TOKEN)

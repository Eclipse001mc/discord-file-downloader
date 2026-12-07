
import os
import asyncio
import tempfile
from pathlib import Path
from urllib.parse import urlparse, unquote

import discord
from discord import app_commands
from aiohttp import web
import aiohttp
import gdown
import yt_dlp

TOKEN = os.environ["DISCORD_TOKEN"]
MAX_SIZE = 19 * 1024 * 1024

ALLOWED_HOSTS = {
    "drive.google.com",
    "docs.google.com",
    "mediafire.com",
    "www.mediafire.com",
    "dropbox.com",
    "www.dropbox.com",
    "dl.dropboxusercontent.com",
}

intents = discord.Intents.default()
client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)


def valid_url(url):
    try:
        p = urlparse(url)
        host = (p.hostname or "").lower()
        return p.scheme == "https" and host in ALLOWED_HOSTS
    except Exception:
        return False


async def download_file(url, folder):
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()

    if host in {"drive.google.com", "docs.google.com"}:
        output = folder / "downloaded_file"
        result = await asyncio.to_thread(
            gdown.download,
            url,
            str(output),
            quiet=True,
            fuzzy=True
        )
        if not result:
            raise RuntimeError("Google Drive download failed.")
        return Path(result)

    options = {
        "outtmpl": str(folder / "%(title).80s.%(ext)s"),
        "max_filesize": MAX_SIZE,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 30,
    }

    def run_ytdlp():
        with yt_dlp.YoutubeDL(options) as ydl:
            ydl.download([url])

    await asyncio.to_thread(run_ytdlp)

    files = [p for p in folder.iterdir() if p.is_file()]
    if not files:
        raise RuntimeError("No downloadable file found.")

    return files[0]


@tree.command(
    name="download",
    description="Download a supported public file"
)
@app_commands.describe(url="Paste your file link")
async def download_command(
    interaction: discord.Interaction,
    url: str
):
    if not interaction.guild:
        await interaction.response.send_message(
            "Use this command inside a server.",
            ephemeral=True
        )
        return

    if not interaction.user.guild_permissions.manage_guild:
        await interaction.response.send_message(
            "You need Manage Server permission.",
            ephemeral=True
        )
        return

    if not valid_url(url):
        await interaction.response.send_message(
            "Unsupported HTTPS link.",
            ephemeral=True
        )
        return

    await interaction.response.defer(thinking=True)

    try:
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)

            file_path = await asyncio.wait_for(
                download_file(url, folder),
                timeout=240
            )

            if not file_path.is_file():
                raise RuntimeError("File not found.")

            if file_path.stat().st_size > MAX_SIZE:
                raise RuntimeError("File exceeds 19 MB.")

            await interaction.followup.send(
                content="Download complete!",
                file=discord.File(file_path)
            )

    except asyncio.TimeoutError:
        await interaction.followup.send(
            "Download timed out. Try another link."
        )

    except Exception as error:
        print(f"Download error: {error}")
        await interaction.followup.send(
            f"Download failed: {str(error)[:200]}"
        )


async def health(request):
    return web.Response(text="Discord downloader is running!")


async def main():
    app = web.Application()
    app.router.add_get("/", health)

    runner = web.AppRunner(app)
    await runner.setup()

    port = int(os.environ.get("PORT", "10000"))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()

    try:
        await client.start(TOKEN)
    finally:
        await runner.cleanup()


asyncio.run(main())

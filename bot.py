
import os
import asyncio
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import discord
from discord import app_commands
from aiohttp import web
import gdown
import yt_dlp

TOKEN = os.environ["DISCORD_TOKEN"]
MAX_SIZE = 19 * 1024 * 1024

ALLOWED_HOSTS = (
    "drive.google.com",
    "docs.google.com",
    "mediafire.com",
    "dropbox.com",
    "dl.dropboxusercontent.com",
)

def valid_url(url):
    p = urlparse(url)
    host = (p.hostname or "").lower()

    return (
        p.scheme == "https"
        and any(host == h or host.endswith("." + h)
                for h in ALLOWED_HOSTS)
    )

def download(url, folder):
    p = urlparse(url)
    host = (p.hostname or "").lower()
    output = folder / "downloaded_file"

    if host in ("drive.google.com", "docs.google.com"):
        result = gdown.download(
            url, str(output), quiet=True, fuzzy=True
        )
        if not result:
            raise RuntimeError("Google Drive download failed.")
        return Path(result)

    options = {
        "outtmpl": str(folder / "%(title).100s.%(ext)s"),
        "max_filesize": MAX_SIZE,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 30,
    }

    with yt_dlp.YoutubeDL(options) as ydl:
        ydl.download([url])

    files = [f for f in folder.iterdir() if f.is_file()]
    if not files:
        raise RuntimeError("No file was downloaded.")

    return files[0]


intents = discord.Intents.default()
client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)

@tree.command(
    name="download",
    description="Download a supported public file link"
)
@app_commands.describe(url="Paste your file link")
async def download_command(
    interaction: discord.Interaction, url: str
):
    if not interaction.guild:
        await interaction.response.send_message(
            "Use this command inside a server.", ephemeral=True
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
            "Unsupported link. Use an approved HTTPS provider.",
            ephemeral=True
        )
        return

    await interaction.response.defer(thinking=True)

    try:
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)

            file_path = await asyncio.to_thread(
                download, url, folder
            )

            if not file_path.is_file():
                raise RuntimeError("Download failed.")

            if file_path.stat().st_size > MAX_SIZE:
                raise RuntimeError("File is larger than 19 MB.")

            await interaction.followup.send(
                content="Download complete!",
                file=discord.File(file_path)
            )

    except Exception as error:
        await interaction.followup.send(
            f"Download failed: {str(error)[:250]}"
        )


async def health(request):
    return web.Response(text="Discord downloader is running!")

async def main():
    await client.login(TOKEN)
    await tree.sync()

    app = web.Application()
    app.router.add_get("/", health)
    runner = web.AppRunner(app)
    await runner.setup()

    port = int(os.environ.get("PORT", "10000"))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()

    await client.connect()

asyncio.run(main())

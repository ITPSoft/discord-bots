import asyncio
import hashlib
from io import BytesIO
from pathlib import Path
from typing import Literal

import disnake
from disnake.ext import commands
from PIL import Image, ImageOps

from common.constants import Channel
from common.persistence import load_pickle, save_pickle_async
from common.utils import get_gids

CACHE_FILE = Path(__file__).parents[2] / "data" / "šimek" / "meme_hashes.pkl"
FORMATS = ("PNG", "JPEG", "WEBP")
MAX_BYTES = 16 * 1024 * 1024
MAX_PIXELS = 16_000_000


def image_hash(data: bytes) -> bytes | None:
    with Image.open(BytesIO(data), formats=FORMATS) as image:
        if image.width * image.height > MAX_PIXELS or getattr(image, "is_animated", False):
            return None
        ImageOps.exif_transpose(image, in_place=True)
        pixels = image.convert("RGBA").resize((256, 256), Image.Resampling.LANCZOS)
        return hashlib.sha256(pixels.tobytes()).digest()


async def read_hash(attachment: disnake.Attachment) -> bytes | None:
    if attachment.size > MAX_BYTES:
        return None
    try:
        return await asyncio.to_thread(image_hash, await attachment.read())
    except disnake.HTTPException, OSError, ValueError, SyntaxError, Image.DecompressionBombError:
        return None


def images(message: disnake.Message):
    if message.author.bot:
        return
    for attachment in message.attachments:
        if Path(attachment.filename).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            yield attachment


class MemeDuplicates(commands.Cog):
    def __init__(self) -> None:
        self.hashes: dict[bytes, tuple[int, str]]
        self.enabled, self.hashes = load_pickle(CACHE_FILE, default=(True, {}))
        self.lock = asyncio.Lock()

    def save(self):
        save_pickle_async(CACHE_FILE, (self.enabled, dict(self.hashes)))

    def remember(self, digest: bytes, message: disnake.Message) -> str | None:
        original = self.hashes.get(digest)
        if original is None or message.id < original[0]:
            self.hashes[digest] = (message.id, message.jump_url)
        elif message.id > original[0]:
            return original[1]
        return None

    @commands.Cog.listener()
    async def on_message(self, message: disnake.Message):
        if not self.enabled or message.channel.id != Channel.MEMES_SHITPOSTING or message.guild.id not in get_gids():
            return
        matches: dict[str, None] = {}
        async with self.lock:
            changed = False
            for attachment in images(message):
                digest = await read_hash(attachment)
                if not self.enabled:
                    break
                if digest is None:
                    continue
                if link := self.remember(digest, message):
                    matches[link] = None
                else:
                    changed = True
            if changed:
                self.save()
        if matches and self.enabled:
            await message.reply("Repost! " + " ".join(matches), mention_author=False)

    @commands.slash_command(description="Control meme duplicate detection", guild_ids=get_gids())
    @commands.default_member_permissions(administrator=True)
    async def meme_listener(self, inter: disnake.ApplicationCommandInteraction, action: Literal["on", "off", "status"]):
        if inter.channel_id != Channel.MEMES_SHITPOSTING:
            await inter.response.send_message("Use this in #memes-shitposting.", ephemeral=True)
            return
        if action != "status":
            self.enabled = action == "on"
            self.save()
        await inter.response.send_message(
            f"Listener {'on' if self.enabled else 'off'}. {len(self.hashes)} unique images.", ephemeral=True
        )

    @commands.slash_command(description="Index the latest meme images without replying", guild_ids=get_gids())
    @commands.default_member_permissions(administrator=True)
    async def index_memes(self, inter: disnake.ApplicationCommandInteraction, count: int = commands.Param(ge=1)):
        if inter.channel_id != Channel.MEMES_SHITPOSTING:
            await inter.response.send_message("Use this in #memes-shitposting.", ephemeral=True)
            return
        await inter.response.defer(ephemeral=True)
        indexed = skipped = 0
        try:
            async for message in inter.channel.history(limit=None, oldest_first=False):
                for attachment in images(message):
                    async with self.lock:
                        digest = await read_hash(attachment)
                        if digest is None:
                            skipped += 1
                            continue
                        self.remember(digest, message)
                        indexed += 1
                    if indexed == count:
                        break
                if indexed == count:
                    break
        finally:
            self.save()
        await inter.followup.send(f"Indexed {indexed} images. Skipped {skipped}. {len(self.hashes)} unique images.")

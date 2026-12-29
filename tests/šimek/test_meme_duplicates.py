from io import BytesIO
from unittest.mock import AsyncMock, MagicMock

import pytest
from disnake.ext import commands
from PIL import Image

from common.constants import Channel, Server
from šimek import main, meme_duplicates


@pytest.fixture
def listener(monkeypatch, tmp_path):
    monkeypatch.setattr(meme_duplicates, "CACHE_FILE", tmp_path / "memes.pkl")
    cog = meme_duplicates.MemeDuplicates()
    commands.InteractionBot().add_cog(cog)
    return cog


@pytest.fixture
def interaction():
    inter = MagicMock(channel_id=Channel.MEMES_SHITPOSTING)
    inter.response = AsyncMock()
    inter.followup = AsyncMock()
    return inter


def attachment(fmt="PNG", colour="red", size=32, orientation=1):
    image = Image.new("RGB", (size, size), colour)
    if orientation != 1:
        image.paste("black", (0, 0, size, size // 2))
    exif = Image.Exif()
    exif[274] = orientation
    buffer = BytesIO()
    image.save(buffer, fmt, lossless=True, exif=exif)
    return MagicMock(filename=f"image.{fmt}", size=buffer.tell(), read=AsyncMock(return_value=buffer.getvalue()))


def post(number, *attachments):
    message = MagicMock(
        id=number, attachments=attachments, jump_url=f"https://discord.com/channels/1/2/{number}", content=""
    )
    message.channel.id = Channel.MEMES_SHITPOSTING
    message.guild.id = Server.KOUZELNICI
    message.author.bot = False
    message.reply = AsyncMock()
    return message


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP"])
async def test_exact_repost(listener, fmt):
    original = post(1, attachment(fmt), attachment(fmt))
    duplicate = post(2, attachment(fmt), attachment(fmt))
    await listener.on_message(original)
    await listener.on_message(duplicate)
    original.reply.assert_not_awaited()
    duplicate.reply.assert_awaited_once_with(f"Repost! {original.jump_url}", mention_author=False)


async def test_normalization(listener):
    await listener.on_message(post(1, attachment()))
    duplicate = post(2, attachment("WEBP", size=64))
    await listener.on_message(duplicate)
    duplicate.reply.assert_awaited_once()
    for number, item in enumerate([attachment(colour="blue"), attachment(orientation=3), attachment(orientation=6)], 3):
        different = post(number, item)
        await listener.on_message(different)
        different.reply.assert_not_awaited()
    assert len(listener.hashes) == 4


async def test_ignored_messages(listener):
    item = attachment()
    bot = post(1, item)
    bot.author.bot = True
    elsewhere = post(2, item)
    elsewhere.channel.id = Channel.GENERAL
    await listener.on_message(bot)
    await listener.on_message(elsewhere)
    item.read.assert_not_awaited()
    item.read.return_value = b"invalid"
    await listener.on_message(post(3, item))
    assert not listener.hashes


async def test_commands(listener, interaction, monkeypatch):
    assert main.client.get_slash_command("meme_listener")
    assert main.client.get_slash_command("index_memes")
    saved = MagicMock()
    monkeypatch.setattr(meme_duplicates, "save_pickle_async", saved)
    await listener.meme_listener(interaction, "off")
    item = attachment()
    await listener.on_message(post(1, item))
    item.read.assert_not_awaited()
    monkeypatch.setattr(meme_duplicates, "load_pickle", MagicMock(return_value=saved.call_args.args[1]))
    restored = meme_duplicates.MemeDuplicates()
    commands.InteractionBot().add_cog(restored)
    await restored.meme_listener(interaction, "status")
    interaction.response.send_message.assert_awaited_with("Listener off. 0 unique images.", ephemeral=True)
    await restored.meme_listener(interaction, "on")
    await restored.on_message(post(2, item))
    item.read.assert_awaited_once()


async def test_history(listener, interaction):
    old = post(2, attachment(), attachment(colour="blue"))
    ignored = post(1, attachment(colour="green"))
    interaction.channel.history.return_value.__aiter__.return_value = [post(4), post(3, attachment()), old, ignored]
    await listener.index_memes(interaction, 3)
    await listener.index_memes(interaction, 3)
    ignored.attachments[0].read.assert_not_awaited()
    old.reply.assert_not_awaited()
    assert len(listener.hashes) == 2
    new = post(5, attachment())
    await listener.on_message(new)
    new.reply.assert_awaited_once_with(f"Repost! {old.jump_url}", mention_author=False)


async def test_controls_outside_channel(listener, interaction):
    interaction.channel_id = Channel.GENERAL
    await listener.meme_listener(interaction, "off")
    await listener.index_memes(interaction, 10)
    assert listener.enabled
    interaction.channel.history.assert_not_called()


async def test_image_limits(listener, monkeypatch):
    item = attachment()
    item.size = meme_duplicates.MAX_BYTES + 1
    await listener.on_message(post(1, item))
    item.read.assert_not_awaited()
    monkeypatch.setattr(meme_duplicates, "MAX_PIXELS", 100)
    await listener.on_message(post(2, attachment()))
    assert not listener.hashes

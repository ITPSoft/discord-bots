"""Tests for NetHack module functionality."""

from unittest.mock import MagicMock, patch

import disnake
import pexpect
import pytest
from disnake.ext import commands
from PIL import Image

from grossmann import nethack_module
from tests.grossmann.conftest import TEST_ADMIN_ROLE_ID, TEST_ALLOWED_CHANNEL_ID


@pytest.fixture
async def bot():
    """Create a test bot instance with NetHack commands."""
    intents = disnake.Intents.all()
    intents.message_content = True

    bot = commands.InteractionBot(intents=intents)

    # Setup NetHack commands
    nethack_module.setup_nethack_commands(bot, [])

    yield bot


async def test_nethack_start_command_admin(bot, mock_admin_interaction):
    """Test NetHack start command with admin permissions."""
    # Mock the allowed channel and admin role IDs
    with (
        patch.object(nethack_module, "ADMIN_ROLE_ID", TEST_ADMIN_ROLE_ID),
        patch("grossmann.nethack_module.start_nethack") as mock_start,
    ):
        mock_start.return_value = "NetHack started successfully"

        # Execute the command
        nethack_cmd = bot.get_slash_command("nethack")
        start_cmd = None
        for cmd in nethack_cmd.children.values():
            if cmd.name == "start":
                start_cmd = cmd
                break

        assert start_cmd is not None

        await start_cmd(mock_admin_interaction)

        mock_admin_interaction.response.defer.assert_called_once()
        mock_start.assert_called_once()


async def test_nethack_start_command_wrong_channel(bot, mock_wrong_channel_interaction):
    """Test NetHack start command in wrong channel."""
    # Set a different allowed channel ID
    nethack_cmd = bot.get_slash_command("nethack")
    start_cmd = None
    for cmd in nethack_cmd.children.values():
        if cmd.name == "start":
            start_cmd = cmd
            break

    await start_cmd(mock_wrong_channel_interaction)

    mock_wrong_channel_interaction.response.send_message.assert_called_with(
        "This command can only be used in the designated NetHack channel.", ephemeral=True
    )


async def test_nethack_start_command_no_admin(bot, mock_interaction):
    """Test NetHack start command without admin permissions."""
    with patch.object(nethack_module, "ADMIN_ROLE_ID", TEST_ADMIN_ROLE_ID):
        nethack_cmd = bot.get_slash_command("nethack")
        start_cmd = None
        for cmd in nethack_cmd.children.values():
            if cmd.name == "start":
                start_cmd = cmd
                break

        await start_cmd(mock_interaction)

        mock_interaction.response.send_message.assert_called_with(
            "You do not have permission to start NetHack.", ephemeral=True
        )


async def test_nethack_key_command(bot, mock_interaction):
    """Test NetHack key command."""
    with patch("grossmann.nethack_module.send_key") as mock_send_key:
        mock_send_key.return_value = Image.new("RGB", (100, 100))

        nethack_cmd = bot.get_slash_command("nethack")
        key_cmd = None
        for cmd in nethack_cmd.children.values():
            if cmd.name == "key":
                key_cmd = cmd
                break

        await key_cmd(mock_interaction, "h", "none")

        mock_interaction.response.defer.assert_called_once()
        mock_send_key.assert_called_with("h", "none")


async def test_nethack_status_command(bot, mock_interaction):
    """Test NetHack status command."""
    with patch("grossmann.nethack_module.nethack_proc", None):
        nethack_cmd = bot.get_slash_command("nethack")
        status_cmd = None
        for cmd in nethack_cmd.children.values():
            if cmd.name == "status":
                status_cmd = cmd
                break

        await status_cmd(mock_interaction)

        mock_interaction.response.defer.assert_called_once()
        mock_interaction.followup.send.assert_called_with("NetHack is not running.")


def test_is_admin():
    """Test admin role checking."""
    with patch.object(nethack_module, "ADMIN_ROLE_ID", TEST_ADMIN_ROLE_ID):
        # Mock interaction with admin role
        mock_inter = MagicMock()
        admin_role = MagicMock()
        admin_role.id = TEST_ADMIN_ROLE_ID
        mock_inter.author.roles = [admin_role]

        assert nethack_module.is_admin(mock_inter) is True

        # Mock interaction without admin role
        mock_inter.author.roles = []
        assert nethack_module.is_admin(mock_inter) is False


def test_is_correct_channel(mock_is_correct_channel):
    """Test channel checking."""
    mock_inter = MagicMock()
    mock_inter.channel_id = TEST_ALLOWED_CHANNEL_ID

    assert nethack_module.is_correct_channel(mock_inter) is True

    mock_inter.channel_id = 999999
    assert nethack_module.is_correct_channel(mock_inter) is False


async def test_terminal_session(bot, mock_admin_interaction, monkeypatch):
    process = MagicMock()
    process.read_nonblocking.side_effect = ["┌─┐", "\r\n\x1b(0x x\x1b(B"]
    for name in ("nethack_proc", "nethack_screen", "nethack_stream"):
        monkeypatch.setattr(nethack_module, name, None)
    monkeypatch.setattr(nethack_module, "ADMIN_ROLE_ID", TEST_ADMIN_ROLE_ID)
    commands = bot.get_slash_command("nethack").children
    with (
        patch.object(pexpect, "spawn", return_value=process) as spawn,
        patch("grossmann.nethack_module.asyncio.sleep"),
        patch("grossmann.nethack_module.render_screen", return_value="screen"),
    ):
        await commands["start"](mock_admin_interaction)
        assert spawn.call_args.kwargs["encoding"] == "utf-8"
        assert nethack_module.nethack_screen.display[0].strip() == "┌─┐"
        await commands["key"](mock_admin_interaction, "h", "none")
        process.send.assert_called_once_with("h")
        assert nethack_module.nethack_screen.display[1].strip() == "│ │"
        await commands["stop"](mock_admin_interaction)
        process.terminate.assert_called_once_with(force=True)
        assert nethack_module.nethack_proc is None
        assert nethack_module.nethack_screen is None
        assert nethack_module.nethack_stream is None


async def test_send_key_with_modifier():
    """Test key sending with modifiers."""
    mock_process = MagicMock()
    mock_process.sendcontrol = MagicMock()
    mock_process.send = MagicMock()
    mock_process.read_nonblocking.return_value = "output"

    with (
        patch("grossmann.nethack_module.nethack_proc", mock_process),
        patch("grossmann.nethack_module.render_screen") as mock_render,
        patch("grossmann.nethack_module.nethack_stream"),
    ):
        mock_render.return_value = "rendered"

        # Test CTRL modifier
        await nethack_module.send_key("c", "CTRL")
        mock_process.sendcontrol.assert_called_with("c")

        # Test ALT modifier
        await nethack_module.send_key("h", "ALT")
        mock_process.send.assert_called_with("\x1bh")


async def test_send_output_to_channel_image(mock_interaction):
    """Test sending image output to channel."""
    test_image = Image.new("RGB", (100, 100))

    await nethack_module.send_output_to_channel(mock_interaction, test_image)

    mock_interaction.followup.send.assert_called_once()
    # Check that a file was sent
    _, kwargs = mock_interaction.followup.send.call_args
    assert "file" in kwargs


async def test_send_output_to_channel_text(mock_interaction):
    """Test sending text output to channel."""
    await nethack_module.send_output_to_channel(mock_interaction, "Test message")

    mock_interaction.followup.send.assert_called_with("Test message")


async def test_missing_game(bot, mock_admin_interaction, monkeypatch):
    monkeypatch.setattr(nethack_module, "ADMIN_ROLE_ID", TEST_ADMIN_ROLE_ID)
    with patch.object(pexpect, "spawn", side_effect=pexpect.ExceptionPexpect("missing executable")):
        await bot.get_slash_command("nethack").children["start"](mock_admin_interaction)
    mock_admin_interaction.followup.send.assert_awaited_once_with("Error starting NetHack: missing executable")
    assert nethack_module.nethack_screen is None


async def test_nethack_png_dimensions(bot, mock_admin_interaction, monkeypatch):
    process = MagicMock()
    process.read_nonblocking.return_value = "┌─┐\x1b[34;120Hg"
    monkeypatch.setattr(nethack_module, "ADMIN_ROLE_ID", TEST_ADMIN_ROLE_ID)
    for name in ("nethack_proc", "nethack_screen", "nethack_stream"):
        monkeypatch.setattr(nethack_module, name, None)

    async def check_png(*, file):
        with Image.open(file.fp) as image:
            assert image.format == "PNG"
            assert image.size == (1216, 662)
            assert len(image.crop((1198, 635, 1208, 654)).getcolors()) > 1
            assert len(image.crop((0, 654, 1216, 662)).getcolors()) == 1

    mock_admin_interaction.followup.send.side_effect = check_png
    with patch.object(pexpect, "spawn", return_value=process), patch("grossmann.nethack_module.asyncio.sleep"):
        await bot.get_slash_command("nethack").children["start"](mock_admin_interaction)
    mock_admin_interaction.followup.send.assert_awaited_once()

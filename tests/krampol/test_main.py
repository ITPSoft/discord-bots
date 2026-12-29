"""Basic smoke tests for Krampol Discord bot."""

from unittest.mock import AsyncMock, MagicMock, patch

from krampol.automaton import Automaton

# Mock the automaton module
mock_automaton = MagicMock()
with patch.dict("sys.modules", {"automaton": mock_automaton}), patch("disnake.ext.commands.Bot"):
    from krampol import main


async def test_work_loop_empty():
    """Test work_loop handles empty job list."""
    result = await main.work_loop([])
    assert result is None


async def test_process_command():
    """Test process_command function."""
    mock_channel = AsyncMock()
    mock_message = AsyncMock()

    with patch.object(main.client, "get_channel", return_value=mock_channel):
        mock_channel.send = AsyncMock(return_value=mock_message)
        mock_message.delete = AsyncMock()

        await main.process_command("$", "testcommand-itpero")

        main.client.get_channel.assert_called_once()
        mock_channel.send.assert_called_once()
        mock_message.delete.assert_called_once()


async def test_scheduled_command_without_channel(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "jobslock.json").write_text("{}")
    (tmp_path / "cronjobs").write_text("@weekly decimbot2 ping\n")
    scheduler = Automaton()
    scheduler.parse_cronjobs()
    channel = AsyncMock()
    with patch.object(main.client, "get_channel", return_value=channel) as get_channel:
        await main.work_loop(scheduler.precheck_jobs())
        await main.work_loop(scheduler.precheck_jobs())
    get_channel.assert_called_once_with(932301697836003358)
    channel.send.assert_awaited_once_with("$ping")
    channel.send.return_value.delete.assert_awaited_once()

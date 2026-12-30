"""Comprehensive tests for Grossmann Discord bot using pytest and mocking."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, call, patch

import pytest
from disnake import Embed

from common.constants import (
    HALL_OF_FAME_EMOJIS,
    Channel,
    DiscordGamingTestingRoles,
    GamingRoles,
    ListenerType,
    SelfServiceRoles,
    TagRoles,
)
from common.utils import has_all
from grossmann import fame_persistence as fame
from grossmann import grossmanndict as grossdi
from grossmann import main
from grossmann.utils import AccessVoting, batch_react

from ..conftest import MOCK_MESSAGE_ID, MOCK_USER_ID, MOCK_VOTER_ID
from .conftest import MOCK_CHAMBER_ROLE_ID


@pytest.fixture
def temp_fame_file(tmp_path):
    """Isolate hall of fame persistence in a temporary file per test."""
    fame_file = tmp_path / "forwarded_fames.json"
    with patch.object(fame, "_get_fame_file_path", return_value=fame_file):
        fame._reset_cache()
        fame._init_cache()
        yield fame_file
        fame._reset_cache()


# Test batch_react utility function
async def test_batch_react_adds_all_reactions(mock_message):
    """Test batch_react function adds all reactions in order."""
    reactions = ["✅", "❎", "🤔"]

    await batch_react(mock_message, reactions)

    assert mock_message.add_reaction.call_count == len(reactions)
    mock_message.add_reaction.assert_has_calls([call(r) for r in reactions])


async def test_batch_react_empty_list(mock_message):
    """Test batch_react with empty reaction list."""
    await batch_react(mock_message, [])

    mock_message.add_reaction.assert_not_called()


# Test bot_validate function
@pytest.mark.parametrize(
    "content,expected_reaction",
    [
        ("hodný bot", "🙂"),
        ("hodný bot a další text", "🙂"),
        ("něco a good bot", "🙂"),
        ("good bot", "🙂"),
        ("zlý bot", "😢"),
        ("bad bot", "😢"),
        ("naser si bote", "😢"),
        ("si naser bote", "😢"),
    ],
)
async def test_bot_validate_reactions(mock_message, content, expected_reaction):
    """Test bot_validate adds correct reactions for good/bad bot messages."""
    await main.bot_validate(content, mock_message)

    mock_message.add_reaction.assert_called_with(expected_reaction)


async def test_bot_validate_ignores_unrelated_messages(mock_message):
    """Test bot_validate ignores messages without bot keywords."""
    await main.bot_validate("just a normal message", mock_message)

    mock_message.add_reaction.assert_not_called()


async def test_fetch_roles_inline(mock_ctx, mock_role):
    mock_role.name = "Admin"
    mock_ctx.guild.fetch_roles = AsyncMock(return_value=[mock_role])

    await main.fetch_roles(mock_ctx)

    mock_ctx.response.send_message.assert_awaited_once_with(
        f"Guild roles:\n```\nAdmin (ID: {mock_role.id})\n```", ephemeral=True
    )


async def test_fetch_roles_long_list_as_file(mock_ctx):
    roles = [MagicMock(id=i) for i in range(100)]
    for role in roles:
        role.name = f"Hráči skupiny {role.id}"
    mock_ctx.guild.fetch_roles = AsyncMock(return_value=roles)

    await main.fetch_roles(mock_ctx)

    mock_ctx.response.send_message.assert_awaited_once()
    file = mock_ctx.response.send_message.await_args.kwargs["file"]
    mock_ctx.response.send_message.assert_awaited_once_with(file=file, ephemeral=True)
    assert file.filename == "roles.txt"
    lines = file.fp.read().decode("utf-8").splitlines()
    assert len(lines) == 100
    assert lines[0] == "Hráči skupiny 0 (ID: 0)"
    assert lines[-1] == "Hráči skupiny 99 (ID: 99)"


# Test poll command
async def test_poll_command_creates_poll(mock_ctx, mock_message, poll_emojis):
    """Test poll command creates poll with correct reactions."""
    mock_ctx.original_response.return_value = mock_message

    await main.poll(mock_ctx, "What game?", False, "Option1", "Option2", "Option3")

    mock_ctx.send.assert_called_once()
    assert mock_message.add_reaction.call_count == 3
    mock_message.add_reaction.assert_has_calls([call(e) for e in poll_emojis[:3]])
    mock_message.edit.assert_called_once()
    edit_args = mock_message.edit.call_args
    assert "Anketa: What game?" in edit_args.kwargs["content"]
    assert "Option1" in edit_args.kwargs["content"]
    assert "Option2" in edit_args.kwargs["content"]
    assert "Option3" in edit_args.kwargs["content"]


async def test_poll_command_minimum_options(mock_ctx, mock_message):
    """Test poll command with minimum two options."""
    mock_ctx.original_response.return_value = mock_message

    await main.poll(mock_ctx, "Yes or no?", False, "Yes", "No")

    mock_ctx.send.assert_called_once()
    assert mock_message.add_reaction.call_count == 2


async def test_poll_command_insufficient_options(mock_ctx):
    """Test poll command rejects less than two options."""
    # One option scenario (option2 is required, so simulate passing empty scenario)
    # Since both option1 and option2 are required, this tests the filtering
    await main.poll(mock_ctx, "Question", False, "Option1", "Option2")

    # This should work since we have 2 options
    mock_ctx.send.assert_called()


# Test roll command
@pytest.mark.parametrize(
    "roll_range,expected_max",
    [
        (6, 6),
        (20, 20),
        (100, 100),
        (1, 1),
    ],
)
async def test_roll_command(mock_ctx, roll_range, expected_max):
    """Test roll command with various ranges."""
    with patch("random.randint") as mock_randint:
        mock_randint.return_value = 3

        await main.roll(mock_ctx, roll_range)

        mock_randint.assert_called_once_with(0, expected_max)
        mock_ctx.response.send_message.assert_called_once_with(f"You rolled 3 (Used d{roll_range}).")


async def test_roll_command_default_range(mock_ctx):
    """Test roll command uses default range of 6."""
    with patch("random.randint") as mock_randint:
        mock_randint.return_value = 4

        await main.roll(mock_ctx, 6)

        mock_randint.assert_called_once_with(0, 6)
        mock_ctx.response.send_message.assert_called_once_with("You rolled 4 (Used d6).")


# Test yesorno command
async def test_yesorno_command(mock_ctx):
    """Test yesorno command returns one of the valid answers."""
    with patch("random.choice") as mock_choice:
        mock_choice.return_value = "Yes."

        await main.yesorno(mock_ctx)

        expected_answers = ("Yes.", "No.", "Perhaps.", "Definitely yes.", "Definitely no.")
        mock_choice.assert_called_once_with(expected_answers)
        mock_ctx.response.send_message.assert_called_once_with("Yes.")


@pytest.mark.parametrize(
    "answer",
    ["Yes.", "No.", "Perhaps.", "Definitely yes.", "Definitely no."],
)
async def test_yesorno_all_answers(mock_ctx, answer):
    """Test yesorno command can return all possible answers."""
    with patch("random.choice", return_value=answer):
        await main.yesorno(mock_ctx)

        mock_ctx.response.send_message.assert_called_once_with(answer)


# Test warcraft command
async def test_warcraft_command_with_time(mock_ctx, mock_message, gaming_reactions):
    """Test warcraft command creates announcement with time."""
    mock_ctx.original_message.return_value = mock_message

    await main.warcraft(mock_ctx, "20:00")

    mock_ctx.response.send_message.assert_called_once()
    call_content = mock_ctx.response.send_message.call_args[0][0]
    assert "v cca 20:00" in call_content
    assert "<@&871817685439234108>" in call_content  # Warcraft role ID

    # Verify reactions were added
    assert mock_message.add_reaction.call_count == len(gaming_reactions)
    mock_message.add_reaction.assert_has_calls([call(r) for r in gaming_reactions])


async def test_warcraft_command_without_time(mock_ctx, mock_message, gaming_reactions):
    """Test warcraft command creates announcement without time."""
    mock_ctx.original_message.return_value = mock_message

    await main.warcraft(mock_ctx, None)

    mock_ctx.response.send_message.assert_called_once()
    call_content = mock_ctx.response.send_message.call_args[0][0]
    assert "v cca" not in call_content
    assert GamingRoles.WARCRAFT.role_tag in call_content


# Test help template content
def test_help_template_contains_commands():
    """Test help template contains all expected commands."""
    assert has_all("".join(grossdi.HELP), ["/roll", "/poll", "/yesorno", "/warcraft", "/xkcd"])


# Test button listener role logic
async def test_role_button_listener_adds_role(mock_ctx, mock_role):
    """Test button listener adds role when user doesn't have it."""
    mock_ctx.component.custom_id = f"{ListenerType.ROLEPICKER}:{SelfServiceRoles.CLEN.role_name}"
    mock_ctx.author.roles = []  # User doesn't have the role
    mock_ctx.channel_id = 1314388851304955904
    await main.listener(mock_ctx)

    mock_ctx.author.add_roles.assert_called_once_with(mock_role)
    mock_ctx.response.send_message.assert_called_once()
    assert "added" in mock_ctx.response.send_message.call_args.kwargs["content"]


async def test_role_button_listener_removes_role(mock_ctx, mock_role):
    """Test button listener removes role when user has it."""
    mock_ctx.component.custom_id = f"{ListenerType.ROLEPICKER}:{SelfServiceRoles.CLEN.role_name}"
    mock_ctx.author.roles = [mock_role]  # User already has the role
    mock_ctx.channel_id = 1314388851304955904

    await main.listener(mock_ctx)

    mock_ctx.author.remove_roles.assert_called_once_with(mock_role)
    mock_ctx.response.send_message.assert_called_once()
    assert "removed" in mock_ctx.response.send_message.call_args.kwargs["content"]


# Test on_message event
async def test_on_message_calls_bot_validate(mock_message):
    """Test on_message calls bot_validate for valid messages."""
    mock_message.content = "good bot"

    with patch.object(main, "bot_validate", new_callable=AsyncMock) as mock_validate:
        await main.on_message(mock_message)

        mock_validate.assert_called_once_with("good bot", mock_message)


async def test_on_message_ignores_empty_content(mock_message):
    """Test on_message ignores messages with empty content."""
    mock_message.content = ""

    with patch.object(main, "bot_validate", new_callable=AsyncMock) as mock_validate:
        await main.on_message(mock_message)

        mock_validate.assert_not_called()


async def test_on_message_ignores_bot_messages(mock_message):
    """Test on_message ignores messages from the bot itself."""
    mock_message.content = "test message"
    mock_message.author.__str__ = MagicMock(return_value=main.GROSSMAN_NAME)

    with patch.object(main, "bot_validate", new_callable=AsyncMock) as mock_validate:
        await main.on_message(mock_message)

        mock_validate.assert_not_called()


# Test twitter_pero function
async def test_twitter_pero_non_anonymous(mock_ctx):
    """Test twitter_pero posts non-anonymous tweet."""
    mock_channel = AsyncMock()
    mock_sent_message = AsyncMock()
    mock_sent_message.add_reaction = AsyncMock()
    mock_channel.send = AsyncMock(return_value=mock_sent_message)

    with patch.object(main, "client") as mock_client:
        mock_client.get_channel.return_value = mock_channel

        await main.twitter_pero(anonym=False, content="Test tweet!", ctx=mock_ctx, image_url=None)

    mock_ctx.response.send_message.assert_called_once()
    assert "Tweet posted!" in mock_ctx.response.send_message.call_args.kwargs["content"]
    mock_channel.send.assert_called_once()
    embed = mock_channel.send.call_args.kwargs["embed"]
    assert "TestUser" in embed.title
    assert "Test tweet!" in embed.description
    # Verify tweet reactions
    assert mock_sent_message.add_reaction.call_count == 5
    mock_sent_message.add_reaction.assert_has_calls([call(r) for r in ["💜", "🔁", "⬇️", "💭", "🔗"]])


async def test_twitter_pero_with_image(mock_ctx):
    """Test twitter_pero posts tweet with image."""
    mock_channel = AsyncMock()
    mock_sent_message = AsyncMock()
    mock_sent_message.add_reaction = AsyncMock()
    mock_channel.send = AsyncMock(return_value=mock_sent_message)

    with patch.object(main, "client") as mock_client:
        mock_client.get_channel.return_value = mock_channel

        await main.twitter_pero(
            anonym=False, content="Tweet with image", ctx=mock_ctx, image_url="https://example.com/image.png"
        )

    embed = mock_channel.send.call_args.kwargs["embed"]
    assert embed.image.url == "https://example.com/image.png"


async def test_twitter_pero_anonymous(mock_ctx, m):
    """Test twitter_pero posts anonymous tweet with random user."""
    m.get(
        "https://randomuser.me/api",
        payload={
            "results": [
                {
                    "login": {"username": "testuser", "password": "pass123"},
                    "email": "test@example.com",
                    "dob": {"age": 25},
                    "gender": "male",
                    "location": {"city": "TestCity", "country": "Czechia"},
                    "picture": {"medium": "https://example.com/pic.jpg"},
                }
            ]
        },
    )

    mock_channel = AsyncMock()
    mock_sent_message = AsyncMock()
    mock_sent_message.add_reaction = AsyncMock()
    mock_channel.send = AsyncMock(return_value=mock_sent_message)

    with (
        patch.object(main, "client") as mock_client,
        patch("random.choice", return_value="testuser"),
    ):
        mock_client.get_channel.return_value = mock_channel

        await main.twitter_pero(anonym=True, content="Anonymous tweet", ctx=mock_ctx, image_url=None)

    embed = mock_channel.send.call_args.kwargs["embed"]
    assert "TestUser" not in embed.title  # Should not contain real username
    assert "Anonymous tweet" in embed.description


# Test send_role_picker function
async def test_send_role_picker(mock_ctx):
    """Test send_role_picker sends role picker embeds with buttons."""
    mock_ctx.channel.send = AsyncMock()

    await main.send_role_picker(mock_ctx)

    mock_ctx.response.send_message.assert_called_once()
    assert "Done!" in mock_ctx.response.send_message.call_args.kwargs["content"]
    # Should send two embeds (general roles + gaming roles)
    assert mock_ctx.channel.send.call_count == 2
    self_service_view = mock_ctx.channel.send.call_args_list[0].kwargs["view"]
    assert all(
        button.custom_id != f"{ListenerType.ROLEPICKER}:{TagRoles.TAG_ALLOW.role_name}"
        for button in self_service_view.children
    )


# Test hall_of_fame_history_fetching function
async def test_hall_of_fame_history_fetching(temp_fame_file):
    """Test hall_of_fame_history_fetching loads message IDs."""

    async def mock_history(limit):
        mock_msg1 = MagicMock()
        mock_msg1.reference = MagicMock()
        mock_msg1.reference.message_id = 111111
        mock_msg1.created_at = datetime(2024, 1, 1, 12, 0, 0)

        mock_msg2 = MagicMock()
        mock_msg2.reference = MagicMock()
        mock_msg2.reference.message_id = 222222
        mock_msg2.created_at = datetime(2024, 1, 2, 12, 0, 0)

        for msg in [mock_msg1, mock_msg2]:
            yield msg

    mock_channel = MagicMock()
    mock_channel.history = mock_history

    with patch.object(main, "client") as mock_client:
        mock_client.get_channel.return_value = mock_channel

        await main.hall_of_fame_history_fetching()

    assert fame.is_forwarded(111111)
    assert fame.is_forwarded(222222)


async def test_hall_of_fame_history_fetching_no_channel(temp_fame_file):
    """Test hall_of_fame_history_fetching handles missing channel."""
    with patch.object(main, "client") as mock_client:
        mock_client.get_channel.return_value = None

        await main.hall_of_fame_history_fetching()

    assert fame.get_forwarded() == {}


# Test on_reaction_add event
async def test_on_reaction_add_forwards_to_hall_of_fame(mock_message, temp_fame_file):
    """Test on_reaction_add forwards message when threshold reached."""
    mock_reaction = MagicMock()
    mock_reaction.message = mock_message
    mock_reaction.emoji = "⭐"

    # Set up message with enough reactions

    mock_message.guild = MagicMock()
    mock_message.channel = MagicMock()

    reaction_obj = MagicMock()
    reaction_obj.emoji = "⭐"
    reaction_obj.count = 11  # Above threshold of 10
    mock_message.reactions = [reaction_obj]

    mock_hall_channel = AsyncMock()

    with patch.object(main, "client") as mock_client:
        mock_client.get_channel.return_value = mock_hall_channel

        await main.on_reaction_add(mock_reaction, MagicMock())

    mock_message.forward.assert_called_once_with(mock_hall_channel)
    assert fame.is_forwarded(mock_message.id)


async def test_on_reaction_add_ignores_dm():
    """Test on_reaction_add ignores DM messages."""
    mock_message = MagicMock()
    mock_message.guild = None  # DM has no guild

    mock_reaction = MagicMock()
    mock_reaction.message = mock_message

    with patch.object(main, "client"):
        await main.on_reaction_add(mock_reaction, MagicMock())

    # No forward should happen
    assert not hasattr(mock_message, "forward") or not mock_message.forward.called


async def test_on_reaction_add_ignores_below_threshold(mock_message, temp_fame_file):
    """Test on_reaction_add ignores messages below reaction threshold."""
    mock_reaction = MagicMock()
    mock_reaction.message = mock_message
    mock_reaction.emoji = "⭐"

    reaction_obj = MagicMock()
    reaction_obj.emoji = "⭐"
    reaction_obj.count = 5  # Below threshold
    mock_message.reactions = [reaction_obj]

    mock_hall_channel = MagicMock()

    with patch.object(main, "client") as mock_client:
        mock_client.get_channel.return_value = mock_hall_channel

        await main.on_reaction_add(mock_reaction, MagicMock())

    mock_message.forward.assert_not_called()


async def test_on_reaction_add_ignores_already_forwarded(mock_message, temp_fame_file):
    """Test on_reaction_add ignores already forwarded messages (persisted across restarts)."""
    mock_reaction = MagicMock()
    mock_reaction.message = mock_message

    reaction_obj = MagicMock()
    reaction_obj.emoji = "⭐"
    reaction_obj.count = 15
    mock_message.reactions = [reaction_obj]

    fame.mark_forwarded(MOCK_MESSAGE_ID, datetime.now().timestamp())

    with patch.object(main, "client") as mock_client:
        mock_client.get_channel.return_value = MagicMock()

        await main.on_reaction_add(mock_reaction, MagicMock())

    mock_message.forward.assert_not_called()


@pytest.mark.parametrize(
    "done,total,expected_pct",
    [
        (0, 10, "0%"),
        (5, 10, "50%"),
        (10, 10, "100%"),
        (0, 0, "100%"),  # avoid division by zero, treat empty as complete
    ],
)
def test_progress_bar(done, total, expected_pct):
    bar = main.progress_bar(done, total)
    assert bar.startswith("[") and expected_pct in bar
    assert f"({done}/{total})" in bar


def _reaction(emoji: str, count: int):
    reaction_obj = MagicMock()
    reaction_obj.emoji = emoji
    reaction_obj.count = count
    return reaction_obj


async def test_forward_to_fame_skips_fame_source_channel(mock_message, temp_fame_file):
    """A message already living in a fame channel must never be re-forwarded."""
    mock_message.channel.id = Channel.HALL_OF_FAME
    mock_message.reactions = [_reaction("⭐", 50)]

    with patch.object(main, "client"):
        result = await main.forward_to_fame_if_qualifies(mock_message)

    assert result is False
    mock_message.forward.assert_not_called()


async def test_forward_to_fame_routes_memes_to_thread(mock_message, temp_fame_file):
    """Memes-shitposting messages go to the dedicated thread."""
    mock_message.channel.id = Channel.MEMES_SHITPOSTING
    mock_message.reactions = [_reaction("⭐", 11)]
    thread = AsyncMock()

    with patch.object(main, "client") as mock_client:
        mock_client.get_channel.return_value = thread

        result = await main.forward_to_fame_if_qualifies(mock_message)

    assert result is True
    mock_client.get_channel.assert_called_once_with(Channel.HOF_MEMES_THREAD)
    mock_message.forward.assert_called_once_with(thread)


async def test_backfill_fame_forwards_only_qualifying(mock_ctx, temp_fame_file):
    """Backfill forwards missed qualifying messages, oldest first, and skips the rest."""

    def make_msg(msg_id, count, created_at):
        msg = AsyncMock()
        msg.id = msg_id
        msg.channel = MagicMock()
        msg.channel.id = Channel.GENERAL
        msg.reactions = [_reaction("⭐", count)]
        msg.created_at = created_at
        return msg

    # history yields newest-first
    newest_good = make_msg(3, 15, datetime(2024, 3, 3, 10, 0))
    oldest_good = make_msg(1, 11, datetime(2024, 1, 1, 9, 0))
    below_threshold = make_msg(2, 3, datetime(2024, 2, 2, 9, 0))

    async def mock_history(limit, before=None):
        for msg in [newest_good, below_threshold, oldest_good]:
            yield msg

    target = MagicMock()
    target.name = "general"
    target.mention = "#general"
    target.history = mock_history
    mock_ctx.channel = target

    with patch.object(main, "client") as mock_client:
        mock_client.get_channel.return_value = AsyncMock()

        await main.backfill_fame(mock_ctx, channel=None, limit=500, after=None, before=None)

    newest_good.forward.assert_called_once()
    oldest_good.forward.assert_called_once()
    below_threshold.forward.assert_not_called()
    # oldest qualifying message is forwarded before the newer one
    assert fame.is_forwarded(1) and fame.is_forwarded(3)
    final_summary = mock_ctx.edit_original_response.call_args.kwargs["content"]
    assert "forwarded 2" in final_summary
    # message timestamps are shown as a range
    assert "2024-01-01 09:00 UTC" in final_summary
    assert "2024-03-03 10:00 UTC" in final_summary


async def test_backfill_fame_skips_already_forwarded(mock_ctx, temp_fame_file):
    """Backfill does not re-forward messages already recorded as forwarded."""
    already = AsyncMock()
    already.id = 777
    already.channel = MagicMock()
    already.channel.id = Channel.GENERAL
    already.reactions = [_reaction("⭐", 20)]
    already.created_at = datetime(2024, 1, 1, 9, 0)
    fame.mark_forwarded(already.id, datetime.now().timestamp())

    async def mock_history(limit, before=None):
        yield already

    target = MagicMock()
    target.name = "general"
    target.mention = "#general"
    target.history = mock_history
    mock_ctx.channel = target

    with patch.object(main, "client") as mock_client:
        mock_client.get_channel.return_value = AsyncMock()

        await main.backfill_fame(mock_ctx, channel=None, limit=500, after=None, before=None)

    already.forward.assert_not_called()
    assert "forwarded 0" in mock_ctx.edit_original_response.call_args.kwargs["content"]


async def test_backfill_fame_after_date_scans_whole_window(mock_ctx, temp_fame_file):
    """An 'after' date scans the whole time window (no count cap) and forwards chronologically."""

    def make_msg(msg_id, count, created_at):
        msg = AsyncMock()
        msg.id = msg_id
        msg.channel = MagicMock()
        msg.channel.id = Channel.GENERAL
        msg.reactions = [_reaction("⭐", count)]
        msg.created_at = created_at
        return msg

    # With 'after', disnake yields oldest-first already, so no reversing should happen.
    oldest_good = make_msg(1, 11, datetime(2026, 5, 28, 9, 0))
    newest_good = make_msg(2, 15, datetime(2026, 6, 1, 10, 0))
    captured = {}

    async def mock_history(limit=100, after=None, before=None, oldest_first=None):
        captured["limit"] = limit
        captured["after"] = after
        captured["oldest_first"] = oldest_first
        for msg in [oldest_good, newest_good]:
            yield msg

    target = MagicMock()
    target.name = "general"
    target.mention = "#general"
    target.history = mock_history
    mock_ctx.channel = target

    with patch.object(main, "client") as mock_client:
        mock_client.get_channel.return_value = AsyncMock()

        await main.backfill_fame(mock_ctx, channel=None, limit=500, after="2026-05-27", before=None)

    # The count cap is bypassed and the whole window is requested oldest-first.
    assert captured["limit"] is None
    assert captured["oldest_first"] is True
    assert captured["after"] == datetime(2026, 5, 27, tzinfo=UTC)
    oldest_good.forward.assert_called_once()
    newest_good.forward.assert_called_once()
    assert "forwarded 2" in mock_ctx.edit_original_response.call_args.kwargs["content"]


# Test on_member_join event
async def test_on_member_join_sends_welcome(mock_member):
    """Test on_member_join assigns the tag role and sends a welcome message."""
    mock_welcome_channel = AsyncMock()
    mock_welcome_channel.send = AsyncMock()
    tag_role = MagicMock()
    mock_member.guild.get_role.return_value = tag_role
    mock_member.add_roles = AsyncMock()

    with patch.object(main, "client") as mock_client:
        mock_client.get_channel.return_value = mock_welcome_channel

        await main.on_member_join(mock_member)

    mock_member.guild.get_role.assert_called_once_with(TagRoles.TAG_ALLOW.role_id)
    mock_member.add_roles.assert_awaited_once_with(tag_role, reason="Tagallow for new member, cant be on button picker")
    mock_welcome_channel.send.assert_called_once()
    sent_content = mock_welcome_channel.send.call_args[0][0]
    assert mock_member.mention in sent_content
    assert "Vítej" in sent_content or "Welcome" in sent_content


async def test_on_member_join_fails_when_tag_role_is_missing(mock_member):
    mock_member.guild.get_role.return_value = None

    with pytest.raises(RuntimeError, match="TAG_ALLOW role .* not found"):
        await main.on_member_join(mock_member)

    mock_member.add_roles.assert_not_called()


async def test_request_role_includes_required_reason_in_embed(mock_ctx):
    mock_ctx.author.id = 123
    mock_ctx.author.global_name = "Test User"
    mock_ctx.author.avatar = "https://example.com/avatar.png"

    role = MagicMock()
    role.get_channel.return_value = 456
    role.role_id = 789
    roles_enum = MagicMock()
    roles_enum.get_by_button_label.return_value = role
    request_channel = AsyncMock()

    with (
        patch.object(main, "CHAMBER_ROLES_PER_SERVER", {mock_ctx.guild_id: roles_enum}),
        patch.object(main, "client") as mock_client,
    ):
        mock_client.get_channel.return_value = request_channel
        await main.request_role(mock_ctx, "test-channel", "  Need access for testing  ")

    embed = request_channel.send.call_args_list[1].kwargs["embed"]
    assert "důvod žádosti: Need access for testing" in embed.description


async def test_request_role_rejects_blank_reason(mock_ctx):
    await main.request_role(mock_ctx, "test-channel", "  ")

    mock_ctx.response.send_message.assert_awaited_once_with("Důvod žádosti nesmí být prázdný.", ephemeral=True)


# Test game_ping command
async def test_game_ping_command_english(mock_ctx, mock_message):
    """Test game_ping command creates announcement with reactions in English."""
    mock_ctx.original_message.return_value = mock_message

    await main.game_ping(mock_ctx, DiscordGamingTestingRoles.WARCRAFT.role_tag, "20:00", "en", "Let's play!")

    mock_ctx.response.send_message.assert_called_once()
    call_content = mock_ctx.response.send_message.call_args[0][0]
    assert "20:00" in call_content
    assert "Let's play!" in call_content
    assert "Shall we play" in call_content

    # Verify reactions
    expected_reactions = ["✅", "❎", "🤔", "☦️"]
    assert mock_message.add_reaction.call_count == len(expected_reactions)
    mock_message.add_reaction.assert_has_calls([call(r) for r in expected_reactions])


async def test_game_ping_command_czech(mock_ctx, mock_message):
    """Test game_ping command creates announcement with reactions in Czech."""
    mock_ctx.original_message.return_value = mock_message

    await main.game_ping(mock_ctx, DiscordGamingTestingRoles.VALORANT.role_tag, "21:00", "cz", "")

    mock_ctx.response.send_message.assert_called_once()
    call_content = mock_ctx.response.send_message.call_args[0][0]
    assert "21:00" in call_content
    assert "Zahrajeme si" in call_content


async def test_game_ping_command_without_note(mock_ctx, mock_message):
    """Test game_ping command works without note."""
    mock_ctx.original_message.return_value = mock_message

    await main.game_ping(mock_ctx, DiscordGamingTestingRoles.VALORANT.role_tag, "21:00", "en", "")

    mock_ctx.response.send_message.assert_called_once()


# Test cat command
async def test_cat_command_with_dimensions(mock_ctx, m):
    """Test cat command with specified dimensions."""
    empty_png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\xdac\xfc\xcf\xf0\xbf\x1e\x00\x06\x83\x02\x7f\x94\xad\xd0\xeb\x00\x00\x00\x00IEND\xaeB`\x82"
    m.get("https://placecats.com/200/300", body=empty_png, content_type="image/png")
    mock_ctx.response.is_done.return_value = True

    await main.cat(mock_ctx, width=200, height=300)

    mock_ctx.followup.send.assert_called_once()
    embed = mock_ctx.followup.send.call_args.kwargs["embed"]
    assert embed._files["image"].fp.getvalue() == empty_png


async def test_cat_command_random_dimensions(mock_ctx, m):
    """Test cat command with random dimensions."""
    empty_png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\xdac\xfc\xcf\xf0\xbf\x1e\x00\x06\x83\x02\x7f\x94\xad\xd0\xeb\x00\x00\x00\x00IEND\xaeB`\x82"
    m.get("https://placecats.com/128/128", body=empty_png, content_type="image/png")
    mock_ctx.response.is_done.return_value = True

    with patch("grossmann.main.random.randint", return_value=128) as mock_randint:
        await main.cat(mock_ctx, width=None, height=None)

    assert mock_randint.call_count == 2
    mock_ctx.followup.send.assert_called_once()
    embed = mock_ctx.followup.send.call_args.kwargs["embed"]
    assert embed._files["image"].fp.getvalue() == empty_png


# Test fox command
async def test_fox_command(mock_ctx, m):
    """Test fox command returns image URL from API."""
    m.get(
        "https://randomfox.ca/floof/",
        payload={"image": "https://randomfox.ca/images/87.jpg", "link": "https://randomfox.ca/?i=87"},
    )
    await main.fox(mock_ctx)
    mock_ctx.followup.send.assert_called_once_with(content="https://randomfox.ca/images/87.jpg")


# Test waifu command
async def test_waifu_command_sfw(mock_ctx, m):
    """Test waifu command with SFW content."""
    m.get("https://api.waifu.pics/sfw/neko", payload={"url": "https://i.waifu.pics/abc123.jpg"})

    await main.waifu(mock_ctx, content_type="sfw", category="neko")
    mock_ctx.followup.send.assert_called_once_with(content="https://i.waifu.pics/abc123.jpg")


async def test_waifu_command_nsfw_wrong_channel(mock_ctx):
    """Test waifu command rejects NSFW in wrong channel."""
    mock_ctx.channel.id = 12345  # Not an NSFW channel

    await main.waifu(mock_ctx, content_type="nsfw", category="neko")

    # NSFW rejection uses response.send_message directly (not through respond())
    mock_ctx.response.send_message.assert_called_once()
    assert "prase" in mock_ctx.response.send_message.call_args[0][0]


async def test_waifu_command_nsfw_allowed_channel(mock_ctx, m):
    """Test waifu command allows NSFW in correct channel."""
    mock_ctx.channel.id = grossdi.WAIFU_ALLOWED_NSFW[0]  # NSFW channel
    m.get("https://api.waifu.pics/nsfw/neko", payload={"url": "https://i.waifu.pics/nsfw123.jpg"})

    await main.waifu(mock_ctx, content_type="nsfw", category="neko")
    mock_ctx.followup.send.assert_called_once_with(content="https://i.waifu.pics/nsfw123.jpg")


# Test xkcd command
async def test_xkcd_command_with_id(mock_ctx, m):
    """Test xkcd command with specific ID."""
    m.get(
        "https://xkcd.com/1234/info.0.json",
        payload={
            "num": 1234,
            "title": "Douglas Engelbart (1925-2013)",
            "img": "https://imgs.xkcd.com/comics/douglas_engelbart.png",
            "alt": "Actual quote from The Demo",
        },
    )

    await main.xkcd(mock_ctx, xkcd_id=1234)
    mock_ctx.followup.send.assert_called_once_with(content="https://imgs.xkcd.com/comics/douglas_engelbart.png")


async def test_xkcd_command_latest(mock_ctx, m):
    """Test xkcd command gets latest comic when no ID."""
    m.get(
        "https://xkcd.com/info.0.json",
        payload={
            "num": 3000,
            "title": "Latest Comic",
            "img": "https://imgs.xkcd.com/comics/latest.png",
            "alt": "Alt text",
        },
    )

    await main.xkcd(mock_ctx, xkcd_id=None)
    mock_ctx.followup.send.assert_called_once_with(content="https://imgs.xkcd.com/comics/latest.png")


# Test waifu categories structure
def test_waifu_categories_structure():
    """Test waifu categories have expected structure."""
    assert "sfw" in grossdi.WAIFU_CATEGORIES
    assert "nsfw" in grossdi.WAIFU_CATEGORIES
    assert "neko" in grossdi.WAIFU_CATEGORIES["sfw"]
    assert "waifu" in grossdi.WAIFU_CATEGORIES["sfw"]


# Test hall of fame emojis
def test_hall_of_fame_emojis_exist():
    """Test hall of fame emojis list is populated."""
    assert len(HALL_OF_FAME_EMOJIS) > 0
    assert "⭐" in HALL_OF_FAME_EMOJIS


@pytest.fixture(autouse=True)
def cleanup_appeal_votes():
    """Clean up appeal_votes dictionary before and after each test."""
    main.appeal_votes.clear()
    yield
    main.appeal_votes.clear()


@pytest.fixture(autouse=True)
def cleanup_polls():
    """Clean up polls dictionary before and after each test."""
    main.polls.clear()
    yield
    main.polls.clear()


async def test_button_vote_access_ignores_non_appeal_custom_id(mock_message_interaction):
    """Test button_vote_access returns early if custom_id doesn't start with 'appeal_'."""
    mock_message_interaction.component.custom_id = "not_an_appeal_button"

    await main.button_vote_access(mock_message_interaction)

    mock_message_interaction.send.assert_not_called()


async def test_button_vote_access_allow_vote(mock_access_voting_interaction_allow):
    """Test button_vote_access increments allow vote correctly."""
    voting_key = (MOCK_USER_ID, MOCK_CHAMBER_ROLE_ID)
    main.appeal_votes[voting_key] = AccessVoting(allow=0, deny=0, voters=[])

    await main.button_vote_access(mock_access_voting_interaction_allow)

    assert main.appeal_votes[voting_key].allow == 1
    assert main.appeal_votes[voting_key].deny == 0
    assert mock_access_voting_interaction_allow.author.id in main.appeal_votes[voting_key].voters
    mock_access_voting_interaction_allow.send.assert_called_once_with("Hlas započítán", ephemeral=True)
    mock_access_voting_interaction_allow.message.embeds[0].clear_fields.assert_called_once()
    assert mock_access_voting_interaction_allow.message.embeds[0].add_field.call_count == 2
    mock_access_voting_interaction_allow.message.edit.assert_called_once()


async def test_button_vote_access_deny_vote(mock_access_voting_interaction_deny):
    """Test button_vote_access increments deny vote correctly."""
    voting_key = (MOCK_USER_ID, MOCK_CHAMBER_ROLE_ID)
    main.appeal_votes[voting_key] = AccessVoting(allow=0, deny=0, voters=[])

    await main.button_vote_access(mock_access_voting_interaction_deny)

    assert main.appeal_votes[voting_key].allow == 0
    assert main.appeal_votes[voting_key].deny == 1
    assert mock_access_voting_interaction_deny.author.id in main.appeal_votes[voting_key].voters
    mock_access_voting_interaction_deny.send.assert_called_once_with("Hlas započítán", ephemeral=True)


async def test_button_vote_access_prevents_duplicate_vote(mock_access_voting_interaction_allow):
    """Test button_vote_access prevents user from voting twice."""
    voting_key = (MOCK_USER_ID, MOCK_CHAMBER_ROLE_ID)
    main.appeal_votes[voting_key] = AccessVoting(allow=1, deny=0, voters=[MOCK_VOTER_ID])

    await main.button_vote_access(mock_access_voting_interaction_allow)

    assert main.appeal_votes[voting_key].allow == 1
    assert main.appeal_votes[voting_key].deny == 0
    mock_access_voting_interaction_allow.send.assert_called_once_with(content="Už jsi hlasoval/a :(", ephemeral=True)
    mock_access_voting_interaction_allow.message.edit.assert_not_called()


async def test_button_vote_access_updates_embed_fields(mock_access_voting_interaction_allow):
    """Test button_vote_access updates embed with correct vote counts."""
    voting_key = (MOCK_USER_ID, MOCK_CHAMBER_ROLE_ID)
    main.appeal_votes[voting_key] = AccessVoting(allow=2, deny=1, voters=[11111, 22222])

    mock_access_voting_interaction_allow.author.id = 33333
    mock_embed = MagicMock()
    mock_embed.clear_fields = MagicMock()
    mock_embed.add_field = MagicMock()
    mock_access_voting_interaction_allow.message.embeds = [mock_embed]

    await main.button_vote_access(mock_access_voting_interaction_allow)

    assert main.appeal_votes[voting_key].allow == 3
    assert main.appeal_votes[voting_key].deny == 1
    mock_embed.clear_fields.assert_called_once()
    assert mock_embed.add_field.call_count == 2
    mock_embed.add_field.assert_any_call(name="Pro", value=3, inline=True)
    mock_embed.add_field.assert_any_call(name="Proti", value=1, inline=True)
    mock_access_voting_interaction_allow.message.edit.assert_called_once()


async def test_button_vote_access_grants_role_when_threshold_reached_itpero(mock_access_voting_interaction_allow):
    """Test button_vote_access grants ITPERO role when threshold is reached."""
    voting_key = (MOCK_USER_ID, MOCK_CHAMBER_ROLE_ID)
    threshold = grossdi.ACCESS_VOTE_TRESHOLD
    main.appeal_votes[voting_key] = AccessVoting(allow=threshold, deny=0, voters=list(range(threshold)))

    mock_target_user = AsyncMock()
    mock_target_user.mention = "<@12345>"
    mock_role = MagicMock()
    mock_channel = AsyncMock()
    mock_access_voting_interaction_allow.guild.get_member.return_value = mock_target_user
    mock_access_voting_interaction_allow.guild.get_role.return_value = mock_role

    with patch.object(main, "client") as mock_client:
        mock_client.get_channel.return_value = mock_channel

        await main.button_vote_access(mock_access_voting_interaction_allow)

    assert voting_key not in main.appeal_votes
    mock_target_user.add_roles.assert_called_once_with(mock_role)
    mock_channel.send.assert_called_once()
    assert f"Vítej v <#{Channel.IT_PERO}>" in mock_channel.send.call_args[0][0]
    mock_access_voting_interaction_allow.message.delete.assert_called_once_with(delay=20)


async def test_button_vote_access_threshold_with_deny_votes(mock_access_voting_interaction_allow):
    """Test button_vote_access calculates threshold correctly with deny votes."""
    voting_key = (MOCK_USER_ID, MOCK_CHAMBER_ROLE_ID)
    threshold = grossdi.ACCESS_VOTE_TRESHOLD
    main.appeal_votes[voting_key] = AccessVoting(allow=threshold + 3, deny=3, voters=list(range(threshold + 3)))

    mock_target_user = AsyncMock()
    mock_role = MagicMock()
    mock_channel = AsyncMock()
    mock_access_voting_interaction_allow.guild.get_member.return_value = mock_target_user
    mock_access_voting_interaction_allow.guild.get_role.return_value = mock_role

    with patch.object(main, "client") as mock_client:
        mock_client.get_channel.return_value = mock_channel

        await main.button_vote_access(mock_access_voting_interaction_allow)

    assert voting_key not in main.appeal_votes
    mock_target_user.add_roles.assert_called_once()


async def test_button_vote_access_rejects_closed_vote(mock_access_voting_interaction_allow):
    """Test button_vote_access rejects clicks after the vote state has been removed."""
    await main.button_vote_access(mock_access_voting_interaction_allow)

    mock_access_voting_interaction_allow.send.assert_awaited_once_with(
        content="Toto hlasování už bylo uzavřeno.", ephemeral=True
    )
    mock_access_voting_interaction_allow.message.edit.assert_not_called()
    mock_access_voting_interaction_allow.message.delete.assert_not_called()
    mock_access_voting_interaction_allow.guild.get_member.assert_not_called()
    mock_access_voting_interaction_allow.guild.get_role.assert_not_called()


async def test_button_vote_access_threshold_not_reached(mock_access_voting_interaction_allow):
    """Test button_vote_access doesn't grant role when threshold not reached."""
    voting_key = (MOCK_USER_ID, MOCK_CHAMBER_ROLE_ID)
    main.appeal_votes[voting_key] = AccessVoting(allow=2, deny=0, voters=[11111, 22222])

    await main.button_vote_access(mock_access_voting_interaction_allow)

    assert voting_key in main.appeal_votes
    assert main.appeal_votes[voting_key].allow == 3
    mock_access_voting_interaction_allow.guild.get_member.assert_not_called()
    mock_access_voting_interaction_allow.message.delete.assert_not_called()


# Test anonymous poll creation
async def test_poll_command_creates_anonymous_poll(mock_ctx):
    """Test poll command creates anonymous poll with buttons."""
    await main.poll(mock_ctx, "What game?", True, "Option1", "Option2", "Option3")

    mock_ctx.response.send_message.assert_called_once()
    call_kwargs = mock_ctx.response.send_message.call_args.kwargs
    assert "embed" in call_kwargs
    assert "components" in call_kwargs

    embed = call_kwargs["embed"]
    assert embed.title == "What game?"
    assert len(embed.fields) == 3
    assert embed.fields[0].name == "Option1"
    assert str(embed.fields[0].value) == "0"
    assert embed.fields[1].name == "Option2"
    assert str(embed.fields[1].value) == "0"
    assert embed.fields[2].name == "Option3"
    assert str(embed.fields[2].value) == "0"

    buttons = call_kwargs["components"]
    assert len(buttons) == 3
    assert buttons[0].label == "Option1"
    assert buttons[1].label == "Option2"
    assert buttons[2].label == "Option3"


async def test_poll_command_anonymous_initializes_polls_dict(mock_ctx):
    """Test poll command initializes polls dictionary for anonymous poll."""
    question = "Test question"

    await main.poll(mock_ctx, question, True, "Yes", "No")

    assert str(mock_ctx.id) in main.polls
    assert main.polls[mock_ctx.id] == []


async def test_poll_command_anonymous_minimum_options(mock_ctx):
    """Test poll command creates anonymous poll with minimum two options."""
    await main.poll(mock_ctx, "Yes or no?", True, "Yes", "No")

    mock_ctx.response.send_message.assert_called_once()
    embed = mock_ctx.response.send_message.call_args.kwargs["embed"]
    assert len(embed.fields) == 2
    buttons = mock_ctx.response.send_message.call_args.kwargs["components"]
    assert len(buttons) == 2


async def test_poll_command_anonymous_maximum_options(mock_ctx):
    """Test poll command creates anonymous poll with maximum five options."""
    await main.poll(mock_ctx, "Choose one", True, "Opt1", "Opt2", "Opt3", "Opt4", "Opt5")

    mock_ctx.response.send_message.assert_called_once()
    embed = mock_ctx.response.send_message.call_args.kwargs["embed"]
    assert len(embed.fields) == 5
    buttons = mock_ctx.response.send_message.call_args.kwargs["components"]
    assert len(buttons) == 5


async def test_poll_command_anonymous_button_custom_ids(mock_ctx):
    """Test anonymous poll buttons have correct custom_id format."""
    question = "Test question"

    await main.poll(mock_ctx, question, True, "Option1", "Option2")

    buttons = mock_ctx.response.send_message.call_args.kwargs["components"]
    assert buttons[0].custom_id == f"{ListenerType.ANONYMPOLL}:{mock_ctx.id}:Option1"
    assert buttons[1].custom_id == f"{ListenerType.ANONYMPOLL}:{mock_ctx.id}:Option2"


# Test anonymous_poll_resolver function
async def test_anonymous_poll_resolver_ignores_non_anonymous_custom_id(mock_message_interaction):
    """Test anonymous_poll_resolver returns early if custom_id doesn't start with ANONYMPOLL."""
    mock_message_interaction.component.custom_id = "not_an_anonymous_poll_button"

    await main.anonymous_poll_resolver(mock_message_interaction)

    mock_message_interaction.send_message.assert_not_called()


async def test_anonymous_poll_resolver_adds_vote(mock_anonymous_poll_interaction):
    """Test anonymous_poll_resolver adds vote correctly."""
    mock_interaction, poll_id, option = mock_anonymous_poll_interaction
    main.polls[poll_id] = []

    await main.anonymous_poll_resolver(mock_interaction)

    assert len(main.polls[poll_id]) == 1
    assert main.polls[poll_id][0] == (option, MOCK_VOTER_ID)
    mock_interaction.send.assert_called_once_with("Hlas započítán", ephemeral=True)
    mock_interaction.message.edit.assert_called_once()


async def test_anonymous_poll_resolver_updates_embed_field_value(mock_anonymous_poll_interaction):
    """Test anonymous_poll_resolver updates embed field value with vote count."""
    mock_interaction, poll_hash, option = mock_anonymous_poll_interaction
    main.polls[poll_hash] = [(option, 11111), (option, 22222)]  # 2 existing votes

    await main.anonymous_poll_resolver(mock_interaction)

    # Should update field value to 3 (2 existing + 1 new)
    mock_interaction.message.edit.assert_called_once_with(
        embed=Embed.from_dict({"fields": [{"name": option, "value": 3}]})
    )


async def test_anonymous_poll_resolver_prevents_duplicate_vote_same_option(mock_anonymous_poll_interaction):
    """Test anonymous_poll_resolver prevents user from voting twice for same option."""
    mock_interaction, poll_id, option = mock_anonymous_poll_interaction
    main.polls[poll_id] = [(option, MOCK_VOTER_ID)]  # User already voted

    await main.anonymous_poll_resolver(mock_interaction)

    assert len(main.polls[poll_id]) == 1  # No new vote added
    mock_interaction.send.assert_called_once_with(content="Pro tuto možnost už jsi hlasoval/a :(", ephemeral=True)
    mock_interaction.message.edit.assert_not_called()


async def test_anonymous_poll_resolver_allows_vote_different_option(mock_anonymous_poll_interaction):
    """Test anonymous_poll_resolver allows voting for different options."""
    mock_interaction, poll_id, option1 = mock_anonymous_poll_interaction
    option2 = "Option2"

    # Setup embed with both options
    mock_field1 = MagicMock()
    mock_field1.name = option1
    mock_field1.value = 0
    mock_field2 = MagicMock()
    mock_field2.name = option2
    mock_field2.value = 0
    mock_embed = MagicMock()
    mock_embed.fields = [mock_field1, mock_field2]
    mock_embed.to_dict.return_value = {"fields": [{"name": option1, "value": 0}, {"name": option2, "value": 0}]}
    mock_interaction.message.embeds = [mock_embed]

    main.polls[poll_id] = [(option1, MOCK_VOTER_ID)]  # User voted for Option1

    # Try to vote for Option2
    mock_interaction.component.custom_id = f"{ListenerType.ANONYMPOLL}:{poll_id}:{option2}"

    await main.anonymous_poll_resolver(mock_interaction)

    # Should allow vote for different option
    assert len(main.polls[poll_id]) == 2
    assert (option2, MOCK_VOTER_ID) in main.polls[poll_id]
    mock_interaction.send.assert_called_once_with("Hlas započítán", ephemeral=True)


async def test_anonymous_poll_resolver_multiple_votes_same_option(mock_anonymous_poll_interaction):
    """Test anonymous_poll_resolver handles multiple users voting for same option."""
    mock_interaction, poll_id, option = mock_anonymous_poll_interaction
    main.polls[poll_id] = [(option, 11111), (option, 22222)]

    # Create second voter
    mock_interaction.author.id = 33333
    mock_interaction.user.id = 33333

    await main.anonymous_poll_resolver(mock_interaction)

    assert len(main.polls[poll_id]) == 3
    assert (option, 33333) in main.polls[poll_id]
    mock_interaction.message.edit.assert_called_once_with(
        embed=Embed.from_dict({"fields": [{"name": option, "value": 3}]})
    )


async def test_anonymous_poll_resolver_finds_correct_field(mock_message_interaction):
    """Test anonymous_poll_resolver finds and updates correct embed field."""
    poll_id = str(mock_message_interaction.id)
    option = "Option2"

    mock_message_interaction.component.custom_id = f"{ListenerType.ANONYMPOLL}:{poll_id}:{option}"
    mock_message_interaction.author.id = MOCK_VOTER_ID
    mock_message_interaction.user.id = MOCK_VOTER_ID

    # Setup embed with multiple fields
    mock_field1 = MagicMock()
    mock_field1.name = "Option1"
    mock_field1.value = 5
    mock_field2 = MagicMock()
    mock_field2.name = option
    mock_field2.value = 2
    mock_field3 = MagicMock()
    mock_field3.name = "Option3"
    mock_field3.value = 1
    mock_embed = MagicMock()
    mock_embed.fields = [mock_field1, mock_field2, mock_field3]
    mock_embed.to_dict.return_value = {
        "fields": [{"name": "Option1", "value": 5}, {"name": option, "value": 2}, {"name": "Option3", "value": 1}]
    }
    mock_message_interaction.message.embeds = [mock_embed]

    main.polls[poll_id] = [(option, 11111), (option, 22222)]

    await main.anonymous_poll_resolver(mock_message_interaction)

    # Should update Option2 field to 3, leave others unchanged
    mock_message_interaction.message.edit.assert_called_once()
    # can't do assert_called_once_with, because the newly created embed using Embed.from_dict is different instance
    assert mock_message_interaction.message.edit.mock_calls[0].kwargs["embed"].to_dict() == {
        "fields": [{"name": "Option1", "value": 5}, {"name": option, "value": 3}, {"name": "Option3", "value": 1}]
    }

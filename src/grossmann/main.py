import logging
import os
import random
import textwrap
from collections import defaultdict
from datetime import UTC, datetime
from io import BytesIO

import disnake
from disnake import (
    ApplicationCommandInteraction,
    ButtonStyle,
    Colour,
    Embed,
    Intents,
    Member,
    Message,
    MessageInteraction,
    Reaction,
    User,
)
from disnake.ext import tasks
from disnake.ext.commands import InteractionBot, Param, default_member_permissions
from disnake.ui import Button, View
from dotenv import load_dotenv

from common import discord_logging
from common.constants import (
    CHAMBER_ROLES_PER_SERVER,
    GAMING_ROLES_PER_SERVER,
    GROSSMAN_NAME,
    HALL_OF_FAME_EMOJIS,
    HALL_OF_FAME_MIN_REACTIONS,
    Channel,
    GamingRoles,
    KouzelniciChamberRoles,
    ListenerType,
    SelfServiceRoles,
    TagRoles,
)
from common.http import (
    close_http_session,
    get_http_session,
)
from common.utils import (
    get_gids,
    get_paused_role_id,
    has_any,
    ping_content,
    ping_function,
)
from grossmann import fame_persistence
from grossmann import grossmanndict as grossdi
from grossmann.grossmanndict import GAME_CZ, GAME_EN, WAIFU_ALLOWED_NSFW, WAIFU_CATEGORIES, WELCOME
from grossmann.nethack_module import setup_nethack_commands
from grossmann.pause_persistence import (
    add_paused_user,
    get_paused_users,
    get_user_pause,
    remove_expired_pauses,
)
from grossmann.utils import (
    AccessVoting,
    batch_react,
    role_tag2id,
    send_http_response,
    validate_game_role,
    validate_image_url,
    validate_waifu_category,
)

# preload all useful stuff
load_dotenv()
TOKEN = os.getenv("GROSSMANN_DISCORD_TOKEN")

# needed setup to be able to read message contents
intents = Intents.all()
intents.message_content = True
client = InteractionBot(intents=intents)

discord_logging.configure_logging(client)

logger = logging.getLogger(__name__)

appeal_votes: dict[tuple[int, int], AccessVoting] = {}


# Poll vote: option - user casting the vote
type PollVote = tuple[str, int]
polls: defaultdict[str, list[PollVote]] = defaultdict(list)

setup_nethack_commands(client, get_gids())


async def bot_validate(content: str, m: Message):
    if content.startswith("hodný bot") or "good bot" in content:
        await m.add_reaction("🙂")
    if content.startswith("zlý bot") or has_any(content, ["bad bot", "naser si bote", "si naser bote"]):
        await m.add_reaction("😢")


async def twitter_pero(anonym: bool, content: str, ctx: ApplicationCommandInteraction, image_url: str | None):
    twitterpero = client.get_channel(Channel.TWITTERPERO)
    sent_from = f"Sent from #{ctx.channel.name}"

    if anonym:
        random_city = "Void"
        random_name = "Jan Jelen"
        result = None

        try:
            async with get_http_session().get("https://randomuser.me/api") as api_call:
                if api_call.status == 200:
                    result = (await api_call.json())["results"][0]
                    age = str(result["dob"]["age"])
                    randomizer_opt = [
                        result["login"]["username"],
                        result["email"].split("@")[0],
                        result["login"]["password"] + age,
                        result["gender"] + "goblin" + age,
                        "lil" + result["location"]["country"].lower() + "coomer69",
                    ]
                    random_name = f"@{random.choice(randomizer_opt)}"
                    random_city = result["location"]["city"]
                else:
                    logger.error(f"Failed to get random user, api returned {api_call.status}")
        except Exception as e:
            logger.error("Failed to get random user", exc_info=e)

        embed = Embed(title=f"{random_name} tweeted:", description=f"{content}", color=Colour.dark_purple())
        if result is not None:
            embed.set_thumbnail(url=result["picture"]["medium"])
        sent_from = f"Sent from {random_city} (#{ctx.channel.name})"
    else:
        embed = Embed(title=f"{ctx.author.display_name} tweeted:", description=f"{content}", color=Colour.dark_purple())
        embed.set_thumbnail(url=ctx.author.avatar)

    if image_url is not None:
        embed.set_image(url=image_url)
    embed.add_field(name="_", value=sent_from, inline=True)
    await ctx.response.send_message(content="Tweet posted! 👍", ephemeral=True)
    m = await twitterpero.send(embed=embed)
    await batch_react(m, ["💜", "🔁", "⬇️", "💭", "🔗"])


async def send_role_picker(ctx: ApplicationCommandInteraction):
    embed = Embed(
        title="Role picker",
        description="Here you can pick your roles:",
        color=Colour.light_gray(),
    )
    embed.add_field(
        name=textwrap.dedent("""
        Dejte si roli člen, abyste viděli do většiny kanálů.
        Dále jsou zde role na přístup do různých tematických chatů, neboli 'pér', které jsou oddělené od role člen.
        """),
        value="_",
    )

    gamingembed = Embed(
        title="Gaming Roles", description="Here you can pick your gaming tag roles:", color=Colour.dark_purple()
    )
    gamingembed.add_field(name="Zde jsou role na získání tagovacích rolí na hry.", value="_")

    role_rows = [
        [SelfServiceRoles.CLEN],
        [SelfServiceRoles.PRAZAK, SelfServiceRoles.OSTRAVAK, SelfServiceRoles.BRNAK],
        [
            SelfServiceRoles.CARFAG,
            SelfServiceRoles.KNIZNI_KLUB,
            SelfServiceRoles.MAGIC_THE_GATHERING,
        ],  # další péra strkejte sem, max 5 na řádek
    ]
    row_colors = [
        ButtonStyle.red,
        ButtonStyle.green,
        ButtonStyle.blurple,
    ]
    role_rows_inv = {role: row for row, roles in enumerate(role_rows) for role in roles}
    self_service_buttons = [
        Button(
            label=role.button_label,
            style=row_colors[role_rows_inv[role]],
            custom_id=f"{ListenerType.ROLEPICKER}:{role.role_name}",
            row=role_rows_inv[role],
        )
        for role in SelfServiceRoles
    ]
    # view needs to be used so rows have some effect
    view = View()
    for b in self_service_buttons:
        view.add_item(b)

    await ctx.channel.send(embed=embed, view=view)

    # Build gaming role buttons dynamically from the server's gaming roles enum
    gaming_roles_enum = GAMING_ROLES_PER_SERVER.get(ctx.guild_id, GamingRoles)
    gaming_buttons = [
        Button(
            label=role.button_label, style=ButtonStyle.blurple, custom_id=f"{ListenerType.ROLEPICKER}:{role.role_name}"
        )
        for role in gaming_roles_enum
    ]
    # discord limits 25 components per message
    if len(gaming_buttons) <= 25:
        await ctx.channel.send(embed=gamingembed, components=gaming_buttons)
    elif 25 < len(gaming_buttons) <= 50:
        chunk1 = gaming_buttons[:25]
        chunk2 = gaming_buttons[25:]

        await ctx.channel.send(embed=gamingembed, components=chunk1)
        await ctx.channel.send(components=chunk2)
    else:
        logger.error("Jste se posrali, mít víc než 50 rolí, ne?")

    await ctx.response.send_message(content="Done!", ephemeral=True)


#########################
#         events        #
#########################


# on_ready event - happens when bot connects to Discord API
@client.event
async def on_ready():
    # Seed the forwarded-message cache from channel history (covers messages
    # forwarded before persistence existed and before the current process).
    await hall_of_fame_history_fetching()
    # Restore paused roles for users who were paused before restart
    await restore_paused_users()
    # Start the background task to check for expired pauses
    if not check_expired_pauses.is_running():
        check_expired_pauses.start()
    logger.info(f"{client.user} has connected to Discord!")


async def hall_of_fame_history_fetching():
    # Both the main hall of fame channel and the memes thread receive forwards.
    for channel_id in (Channel.HALL_OF_FAME, Channel.HOF_MEMES_THREAD):
        channel = client.get_channel(channel_id)
        if not channel:
            continue
        async for msg in channel.history(limit=50):
            # Forwarded messages reference the original message they came from.
            if msg.reference and msg.reference.message_id:
                fame_persistence.mark_forwarded(msg.reference.message_id, msg.created_at.timestamp())


async def restore_paused_users():
    """Restore paused roles for users who were paused before bot restart."""
    paused_users = get_paused_users()

    for pause in paused_users:
        # Skip already expired pauses (they'll be cleaned up by the task)
        if pause.is_expired():
            continue

        guild = client.get_guild(pause.guild_id)
        if not guild:
            continue

        role_id = get_paused_role_id(pause.guild_id)
        role = guild.get_role(role_id)
        if not role:
            logger.warning(f"Paused role not found in guild {pause.guild_id}")
            continue

        try:
            member = await guild.fetch_member(pause.user_id)
            if role not in member.roles:
                await member.add_roles(role, reason="Restoring pause after bot restart")
                logger.info(f"Restored paused role for user {pause.user_id} in guild {pause.guild_id}")
        except disnake.NotFound:
            logger.warning(f"User {pause.user_id} not found in guild {pause.guild_id}")
        except disnake.Forbidden:
            logger.error(f"No permission to add paused role to user {pause.user_id}")


@tasks.loop(minutes=1)
async def check_expired_pauses():
    """Background task to check and remove expired pauses."""
    expired = remove_expired_pauses()

    for pause in expired:
        if not (guild := client.get_guild(pause.guild_id)):
            continue

        role_id = get_paused_role_id(pause.guild_id)
        if not (role := guild.get_role(role_id)):
            continue

        try:
            member = await guild.fetch_member(pause.user_id)
            if role in member.roles:
                await member.remove_roles(role, reason="Pause period expired")
                logger.info(f"Removed expired pause for user {pause.user_id} in guild {pause.guild_id}")
        except disnake.NotFound:
            logger.warning(f"User {pause.user_id} not found in server {pause.guild_id}")
        except disnake.Forbidden:
            logger.error(f"No permission to remove paused role from user {pause.user_id}")


@client.event
async def on_message(m: Message):
    content = m.content.lower()
    if m.guild and m.guild.id not in get_gids():
        return
    if not content or str(m.author) == GROSSMAN_NAME:
        return
    else:
        await bot_validate(content, m)


# Channels that receive forwards and must never be treated as a forwarding source.
FAME_CHANNELS = frozenset({Channel.HALL_OF_FAME, Channel.HOF_MEMES_THREAD})


def qualifies_for_fame(message: Message) -> bool:
    # Anything interesting enough to gather more than the threshold of a single
    # hall of fame emoji belongs in the hall of fame.
    return any(str(r.emoji) in HALL_OF_FAME_EMOJIS and r.count > HALL_OF_FAME_MIN_REACTIONS for r in message.reactions)


def fame_destination(message: Message) -> disnake.TextChannel | disnake.Thread:
    # Memes get their own thread, everything else goes to the main channel.
    channel_id = Channel.HOF_MEMES_THREAD if message.channel.id == Channel.MEMES_SHITPOSTING else Channel.HALL_OF_FAME
    channel = client.get_channel(channel_id)
    assert channel is not None, f"Hall of fame channel {channel_id!r} not found"
    return channel


def progress_bar(done: int, total: int, width: int = 20) -> str:
    ratio = done / total if total else 1.0
    filled = int(ratio * width)
    return f"[{'█' * filled}{'░' * (width - filled)}] {int(ratio * 100)}% ({done}/{total})"


def _fmt_time(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M UTC")


def _parse_backfill_date(value: str | None) -> datetime | None:
    # Interpret a YYYY-MM-DD date as midnight UTC so history() gets a tz-aware bound.
    if value is None:
        return None
    return datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=UTC)


async def forward_to_fame_if_qualifies(message: Message) -> bool:
    """Forward a message to its hall of fame destination if it qualifies and wasn't sent yet.

    Returns True when a forward happened. Shared by the live reaction listener and the backfill command.
    """
    # Skip the fame channels themselves, and avoid duplicate forwarding by checking if already sent.
    # The persistence cache is a dict lookup, much faster than fetching channel history.
    if message.channel.id in FAME_CHANNELS or fame_persistence.is_forwarded(message.id):
        return False
    if not qualifies_for_fame(message):
        return False

    # Mark BEFORE forwarding so simultaneous reactions only forward once.
    fame_persistence.mark_forwarded(message.id, datetime.now().timestamp())
    await message.forward(fame_destination(message))
    return True


# on reaction add event - hall of fame functionality
@client.event
async def on_reaction_add(reaction: Reaction, user: Member | User):
    message = reaction.message
    # Ensure the message is on server (not a DM)
    if not message.guild:
        return
    await forward_to_fame_if_qualifies(message)


# on_member_join - happens when a new member joins guild
@client.event
async def on_member_join(member: Member):
    if member.guild.id not in get_gids():
        return

    role = member.guild.get_role(TagRoles.TAG_ALLOW.role_id)
    if role is None:
        raise RuntimeError(f"TAG_ALLOW role {TagRoles.TAG_ALLOW.role_id} not found in guild {member.guild.id}")

    await member.add_roles(role, reason="Tagallow for new member, cant be on button picker")
    welcome_channel = client.get_channel(Channel.WELCOMEPERO)
    await welcome_channel.send(WELCOME.substitute(member=member.mention))


@client.listen("on_button_click")
async def listener(ctx: MessageInteraction):
    if ctx.guild and ctx.guild.id not in get_gids():
        return

    listener_type, _ = ctx.component.custom_id.split(":", 1)

    match listener_type:
        case ListenerType.ROLEPICKER:
            await button_role_picker(ctx)
        case ListenerType.ACCESSPOLL:
            await button_vote_access(ctx)
        case ListenerType.ANONYMPOLL:
            await anonymous_poll_resolver(ctx)


async def button_role_picker(ctx: MessageInteraction):
    gaming_roles_enum = GAMING_ROLES_PER_SERVER.get(ctx.guild_id, GamingRoles)
    _, role_id_str = ctx.component.custom_id.split(":", 1)  # omit listener type, get only role id
    role_id = SelfServiceRoles.get_role_id_by_name(role_id_str) or gaming_roles_enum.get_role_id_by_name(role_id_str)
    logger.info(f"Role ID: {role_id=}, {ctx.component.custom_id=}, {ctx.author.name=}")

    if role_id is not None:
        role = ctx.guild.get_role(role_id)
        if role.position > ctx.me.top_role.position:
            raise PermissionError(f"Role `{ctx.component.custom_id}` is higher than bot role, something is messed up")
        if role in ctx.author.roles:
            await ctx.author.remove_roles(role)
            await ctx.response.send_message(content=f"Role `{ctx.component.custom_id}` removed!", ephemeral=True)
        else:
            await ctx.author.add_roles(role)
            await ctx.response.send_message(content=f"Role `{ctx.component.custom_id}` added!", ephemeral=True)
    else:
        raise ValueError(f"Unknown role ID for custom ID `{ctx.component.custom_id}`")


async def button_vote_access(ctx: MessageInteraction):
    cid = ctx.component.custom_id
    if not cid.startswith(ListenerType.ACCESSPOLL):
        return

    # {ListenerType.ACCESSPOLL}:{role_id}:{ctx.author.id}:{allow/deny}
    _, role_id_str, user_id_str, vote_str = cid.split(":", 3)
    user_id = int(user_id_str)
    role_id = int(role_id_str)

    voting_key = (user_id, role_id)
    if voting_key not in appeal_votes:
        await ctx.send(content="Toto hlasování už bylo uzavřeno.", ephemeral=True)
        return

    if ctx.author.id in appeal_votes[voting_key].voters:
        await ctx.send(content="Už jsi hlasoval/a :(", ephemeral=True)
        return

    match vote_str:
        case "allow":
            appeal_votes[voting_key].allow += 1
        case "deny":
            appeal_votes[voting_key].deny += 1
        case _:
            raise ValueError(f"Unknown action `{vote_str}`")

    await ctx.send("Hlas započítán", ephemeral=True)
    appeal_votes[voting_key].voters.append(ctx.author.id)

    embed = ctx.message.embeds[0]
    embed.clear_fields()
    embed.add_field(name="Pro", value=appeal_votes[voting_key].allow, inline=True)
    embed.add_field(name="Proti", value=appeal_votes[voting_key].deny, inline=True)
    await ctx.message.edit(embed=embed)

    if appeal_votes[voting_key].allow - appeal_votes[voting_key].deny >= grossdi.ACCESS_VOTE_TRESHOLD:
        target_user = ctx.guild.get_member(user_id)
        chamber_roles_enum = CHAMBER_ROLES_PER_SERVER.get(ctx.guild_id, KouzelniciChamberRoles)
        role = chamber_roles_enum.get_by_role_id(role_id)
        channel_id = role.get_channel()
        assert role is not None, f"Unknown role ID for custom ID `{ctx.component.custom_id}`"
        await target_user.add_roles(ctx.guild.get_role(role_id))
        channel = client.get_channel(channel_id)
        await channel.send(f"Vítej v <#{channel_id.value}>, {target_user.mention}")

        await ctx.message.delete(delay=20)
        appeal_votes.pop(voting_key)


async def anonymous_poll_resolver(ctx: MessageInteraction):
    cid = ctx.component.custom_id
    if not cid.startswith(ListenerType.ANONYMPOLL):
        return

    # {ListenerType.ANONYMPOLL}:{ctx.id}:{option}
    _, ctx_id, option = cid.split(":", 2)

    this_option_votes = [item for item in polls[ctx_id] if item[0] == option]

    if ctx.user.id in [item[1] for item in this_option_votes]:
        await ctx.send(content="Pro tuto možnost už jsi hlasoval/a :(", ephemeral=True)
        return

    embed = ctx.message.embeds[0].to_dict()  # embeds are immutable, doing dict workaround
    field = [item for item in embed["fields"] if item["name"] == option]

    total_votes = len(this_option_votes) + 1
    field[0]["value"] = total_votes
    await ctx.message.edit(embed=Embed.from_dict(embed))
    polls[ctx_id].append((option, ctx.author.id))
    await ctx.send("Hlas započítán", ephemeral=True)


#########################
#        commands       #
#########################


## User commands here ->
# Show all available commands
@client.slash_command(description="Show all available commands", guild_ids=get_gids())
async def help(ctx: ApplicationCommandInteraction):
    help_embed = Embed(
        title="Grossman help",
        description="[argument] je povinný, {argument} je volitelný",
        color=disnake.Colour.teal(),
    )
    for command_help in grossdi.HELP:
        help_embed.add_field(name=command_help, value=grossdi.HELP[command_help], inline=False)
    await ctx.response.send_message(embed=help_embed, delete_after=60)


# poll creation, takes up to five arguments
@client.slash_command(
    name="poll",
    description="Creates a poll with given arguments. Each user can select multiple answers.",
    guild_ids=get_gids(),
)
async def poll(
    ctx: ApplicationCommandInteraction,
    question: str,
    anonymous: bool,
    option1: str,
    option2: str,
    option3: str | None = None,
    option4: str | None = None,
    option5: str | None = None,
):
    options = [option for option in [option1, option2, option3, option4, option5] if option]
    if len(options) < 2:
        await ctx.send("You must provide at least two options.", ephemeral=True)
        return

    if anonymous:
        await anonymous_poll(ctx, question, options)
        return

    poll_mess = f"Anketa: {question}\n"
    await ctx.send("Creating poll...", ephemeral=False)
    m = await ctx.original_response()
    emoji_list = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣"]
    for i, option in enumerate(options):
        poll_mess += f"{emoji_list[i]} = {option}\n"
        await m.add_reaction(emoji_list[i])
    await m.edit(content=poll_mess)


# sends embedded message for anonymous voting
# author and question are hashed not for cryptography reasons,
# but for implementing distinguished identifier among other polls
async def anonymous_poll(ctx: ApplicationCommandInteraction, question: str, options: list[str]) -> None:
    poll_identifier = ctx.id
    embed = Embed(title=question, color=disnake.Colour.dark_green())
    buttons = []

    for option in options:
        embed.add_field(name=option, value=0, inline=True)
        buttons.append(
            Button(
                label=option,
                style=ButtonStyle.primary,
                custom_id=f"{ListenerType.ANONYMPOLL}:{poll_identifier}:{option}",
            )
        )

    polls[str(poll_identifier)] = []
    await ctx.response.send_message(embed=embed, components=buttons)


# rolls a dice
@client.slash_command(name="roll", description="Rolls a dice with given range.", guild_ids=get_gids())
async def roll(
    ctx: ApplicationCommandInteraction,
    roll_range: int = Param(default=6, gt=0, description="Enter a positive integer (1 or higher, default 6)"),
):
    await ctx.response.send_message(f"You rolled {random.randint(0, roll_range)} (Used d{roll_range}).")


# "twitter" functionality
# works as intended, tested thoroughly
@client.slash_command(name="tweet", description="Posts a 'tweet' in #twitter-pero channel.", guild_ids=get_gids())
async def tweet(
    ctx: ApplicationCommandInteraction,
    content: str,
    media: str | None = Param(
        default=None, converter=validate_image_url("media"), max_length=2000, description="Image URL (PNG, JPG, etc.)"
    ),
    anonym: bool = Param(default=False, description="Post as anonymous under random username"),
):
    await twitter_pero(anonym, content, ctx, media)


@client.slash_command(name="yesorno", description="Answers with a random yes/no answer.", guild_ids=get_gids())
async def yesorno(ctx: ApplicationCommandInteraction):
    answers = ("Yes.", "No.", "Perhaps.", "Definitely yes.", "Definitely no.")
    await ctx.response.send_message(f"{random.choice(answers)}")


@client.slash_command(
    name="warcraft_ping", description="Pings Warcraft role and open planning menu", guild_ids=get_gids()
)
async def warcraft(
    ctx: ApplicationCommandInteraction,
    start_time: str | None = Param(default=None, description="Time to start playing"),
):
    # send z templaty
    message_content = grossdi.WARCRAFTY_CZ.substitute(time=f" v cca {start_time}" if start_time else "")

    await ctx.response.send_message(message_content)
    m = await ctx.original_message()
    # přidání reakcí
    await batch_react(m, ["✅", "❎", "🤔", "1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "❓"])


@client.slash_command(name="game_ping", description="Pings any game", guild_ids=get_gids())
async def game_ping(
    ctx: ApplicationCommandInteraction,
    game_role: str = Param(
        converter=validate_game_role("game_role"), description="Game role tag: @rolename, use discord suggestions."
    ),
    time: str = Param(description="Time to start playing"),
    lang: str = Param(name="lang", choices=["cz", "en"], default="cz", description="Message language"),
    note: str = Param(default="", description="Additional note"),
):
    role = GAMING_ROLES_PER_SERVER[ctx.guild_id].get_by_role_id(role_tag2id(game_role))
    template = GAME_CZ if lang == "cz" else GAME_EN
    message_content = template.substitute(role_id=role.role_id, game=role.role_name, time=time, note=note)

    await ctx.response.send_message(message_content)
    m = await ctx.original_message()
    await batch_react(m, ["✅", "❎", "🤔", "☦️"])


@client.slash_command(name="iwantcat", description="Sends a random cat image.", guild_ids=get_gids())
async def cat(
    ctx: ApplicationCommandInteraction,
    width: int | None = Param(default=None, gt=60, lt=1000, description="Enter width"),
    height: int | None = Param(default=None, gt=60, lt=1000, description="Enter height"),
):
    w = random.randint(64, 640) if width is None else width
    h = random.randint(64, 640) if height is None else height
    await send_http_response(
        ctx, f"https://placecats.com/{w}/{h}", "image", "Server connection error :( No cat image for you."
    )


@client.slash_command(name="iwantfox", description="Sends a random fox image.", guild_ids=get_gids())
async def fox(ctx: ApplicationCommandInteraction):
    await send_http_response(
        ctx, "https://randomfox.ca/floof/", "image", "Server connection error :( No fox image for you."
    )


WAIFU_DEFAULT_TYPE = "sfw"


@client.slash_command(name="waifu", description="Sends a random waifu image.", guild_ids=get_gids())
async def waifu(
    ctx: ApplicationCommandInteraction,
    content_type: str = Param(name="type", choices=list(WAIFU_CATEGORIES.keys()), default=WAIFU_DEFAULT_TYPE),
    category: str = Param(converter=validate_waifu_category("category"), default="neko"),
):
    # Validate the channel based on content_type
    if content_type == "nsfw" and ctx.channel.id not in WAIFU_ALLOWED_NSFW:
        await ctx.response.send_message(
            f"S {content_type} {category} anime ženami jdi do <#{WAIFU_ALLOWED_NSFW[0]}>, ty prase.",
            ephemeral=False,  # public shaming
        )
        return
    url = f"https://api.waifu.pics/{content_type}/{category}"
    await send_http_response(ctx, url, "url", "Server connection error :( No waifu image for you.")


@waifu.autocomplete("category")
async def category_autocomplete(ctx: disnake.ApplicationCommandInteraction, current: str):
    # Get the selected category from the interaction
    category = ctx.options.get("type", WAIFU_DEFAULT_TYPE)

    if not category or category not in WAIFU_CATEGORIES:
        return []  # No category selected yet

    # Filter subcategories by current input
    categories = WAIFU_CATEGORIES[category]
    filtered = [category for category in categories if current.lower() in category.lower()]

    return filtered[:25]  # Discord limits to 25 choices


# sends an xkcd comic
@client.slash_command(
    name="xkcd", description="Sends an xkcd comic by ID or the latest one if no ID is provided.", guild_ids=get_gids()
)
async def xkcd(
    ctx: ApplicationCommandInteraction,
    xkcd_id: int | None = Param(default=None, gt=0, description="Enter an XKCD strip number."),
):
    if xkcd_id:
        url = f"https://xkcd.com/{xkcd_id}/info.0.json"
    else:
        url = "https://xkcd.com/info.0.json"
    await send_http_response(ctx, url, "img", "No such xkcd comics with this ID found.")


@client.slash_command(
    name="pause_me",
    description="Give yourself pause from this server for few hours. THERE IS NO WAY BACK UNTIL TIME EXPIRES.",
    guild_ids=get_gids(),
)
async def pause_me(
    ctx: ApplicationCommandInteraction,
    hours: int = Param(gt=0, le=24 * 60, description="Number of hours to pause."),
):
    """Assign the Paused role to a user for a specified duration."""
    logger.info(f"Pause requested by {ctx.author.name} in server {ctx.guild_id}")
    role_id = get_paused_role_id(ctx.guild_id)
    role = ctx.guild.get_role(role_id)
    user = ctx.author

    if not role:
        await ctx.response.send_message("Paused role not configured for this server.", ephemeral=True)
        return

    if role.position >= ctx.me.top_role.position:
        await ctx.response.send_message("I cannot manage the Paused role (it's higher than my role).", ephemeral=True)
        return

    # Check if user is already paused
    existing_pause = get_user_pause(user.id, ctx.guild_id)
    if existing_pause:
        await ctx.response.send_message(
            f"{user.mention} is already paused until {existing_pause.expires_at_datetime().strftime('%Y-%m-%d %H:%M:%S')}. ",
            ephemeral=True,
        )
        return

    # Add the role and persist
    await user.add_roles(role, reason=f"Paused themselves for {hours} hours")
    expires_at = add_paused_user(user.id, ctx.guild_id, hours)

    await ctx.response.send_message(
        f"✅ You have been paused until {expires_at.strftime('%Y-%m-%d %H:%M:%S')} ({hours} hours).",
        ephemeral=True,
    )
    logger.info(f"User {user.id} decided to take pause for {hours} hours in server {ctx.guild_id}")


@client.slash_command(
    name="request_role", description="Sends a request for particular channel access.", guild_ids=get_gids()
)
async def request_role(
    ctx: ApplicationCommandInteraction,
    requested_channel: str = Param(name="channel"),
    reason: str = Param(description="Reason for requesting access"),
):
    reason = reason.strip()
    if not reason:
        await ctx.response.send_message("Důvod žádosti nesmí být prázdný.", ephemeral=True)
        return

    chamber_roles_enum = CHAMBER_ROLES_PER_SERVER.get(ctx.guild_id, KouzelniciChamberRoles)
    role = chamber_roles_enum.get_by_button_label(requested_channel)
    assert role is not None, f"Unknown role name `{requested_channel}`"
    channel_id = role.get_channel()
    assert channel_id is not None, f"Unknown channel name `{requested_channel}`"
    channel = client.get_channel(channel_id) or await client.fetch_channel(channel_id)

    if ctx.guild.get_role(role.role_id) in ctx.author.roles:
        await ctx.response.send_message("Tuto roli už máš...", ephemeral=True)
        return

    appeal_vote_requests = appeal_votes.get((ctx.author.id, role.role_id))
    if appeal_vote_requests is not None:
        await ctx.send("O tuto roli už jsi žádal(a), počkej prosím na potvrzení.", ephemeral=True)
        return

    await ctx.send("Žádost podána, počkej prosím na potvrzení.", ephemeral=True)

    embed = Embed(
        title="Žádost o přístup",
        description=textwrap.dedent(
            f"""{ctx.author.mention} požádal/a o přístup, je potřeba o {grossdi.ACCESS_VOTE_TRESHOLD} hlasů Pro více než Proti.
            důvod žádosti: {reason}
            Hlasujte nyní."""
        ),
        color=Colour.magenta(),
    )
    embed.set_author(name=ctx.author.global_name, icon_url=ctx.author.avatar)
    embed.add_field(name="Pro", value=0, inline=True)
    embed.add_field(name="Proti", value=0, inline=True)

    buttons = [
        Button(
            label="Povolit",
            style=ButtonStyle.success,
            custom_id=f"{ListenerType.ACCESSPOLL}:{role.role_id}:{ctx.author.id}:allow",
        ),
        Button(
            label="Zamítnout",
            style=ButtonStyle.danger,
            custom_id=f"{ListenerType.ACCESSPOLL}:{role.role_id}:{ctx.author.id}:deny",
        ),
    ]

    appeal_votes[(ctx.author.id, role.role_id)] = AccessVoting(allow=0, deny=0, voters=[])
    await channel.send("@here")
    await channel.send(embed=embed, components=buttons)


@request_role.autocomplete("channel")
async def chamber_roles_autocomplete(
    ctx: ApplicationCommandInteraction, _: str
):  # abusing autocomplete to have per-server defaults
    chamber_roles_enum = CHAMBER_ROLES_PER_SERVER.get(ctx.guild_id, KouzelniciChamberRoles)
    return chamber_roles_enum.get_channel_names()


## Admin commands here ->


# debug command
@client.slash_command(description="Show ids of posts forwarded to fame", guild_ids=get_gids())
@default_member_permissions(administrator=True)
async def show_forwarded_fames(ctx: ApplicationCommandInteraction):
    response = forwarded_fames()
    await ctx.response.send_message(response)


BACKFILL_CHANNEL = Param(default=None, description="Channel to scan (defaults to current)")


@client.slash_command(
    name="backfill_fame",
    description="Scan channel history and forward any missed hall of fame messages (admin only).",
    guild_ids=get_gids(),
)
@default_member_permissions(administrator=True)
async def backfill_fame(
    ctx: ApplicationCommandInteraction,
    channel: disnake.TextChannel | None = BACKFILL_CHANNEL,
    limit: int = Param(
        default=500,
        gt=0,
        le=5000,
        description="How many recent messages to scan (mutually exclusive with after/before)",
    ),
    after: str | None = Param(
        default=None, description="Scan the whole window after this UTC date (YYYY-MM-DD); overrides limit"
    ),
    before: str | None = Param(
        default=None, description="Scan the whole window before this UTC date (YYYY-MM-DD); overrides limit"
    ),
):
    """Two mutually exclusive modes:

    - Count mode (default): scan the most recent `limit` messages, newest-first.
    - Date-range mode: pass `after` and/or `before` (YYYY-MM-DD, UTC) to scan the entire
      time window regardless of count. Setting either date ignores `limit`.
    """
    await ctx.response.defer(ephemeral=True)
    target = channel or ctx.channel

    after_dt = _parse_backfill_date(after)
    before_dt = _parse_backfill_date(before)

    # Date-range mode: scan the whole window (no count cap) oldest-first; disnake already
    # yields chronologically so no reverse is needed. Otherwise scan the most recent `limit`
    # messages newest-first and reverse before forwarding.
    if after_dt is not None or before_dt is not None:
        history = target.history(limit=None, after=after_dt, before=before_dt, oldest_first=True)
        scan_target = None
    else:
        history = target.history(limit=limit)
        scan_target = limit

    # Phase 1: scan history, reporting progress.
    candidates = []
    scanned = 0
    async for message in history:
        scanned += 1
        if qualifies_for_fame(message):
            candidates.append(message)
        if scanned % 100 == 0:
            progress = progress_bar(scanned, scan_target) if scan_target else f"scanned {scanned}"
            await ctx.edit_original_response(
                content=f"Scanning {target.mention}… {progress}\nFound {len(candidates)} candidate(s) so far."
            )
    # Forward oldest-first so the hall of fame stays chronological.
    if scan_target is not None:
        candidates.reverse()

    # Phase 2: forward candidates, reporting progress and the message's own timestamp.
    forwarded_times: list[datetime] = []
    total = len(candidates)
    for i, message in enumerate(candidates, start=1):
        if await forward_to_fame_if_qualifies(message):
            forwarded_times.append(message.created_at)
        if i % 5 == 0 or i == total:
            await ctx.edit_original_response(
                content=f"Forwarding to hall of fame… {progress_bar(i, total)}\nLast message from {_fmt_time(message.created_at)}."
            )

    forwarded = len(forwarded_times)
    logger.info(f"Backfill of #{target.name} by {ctx.author.name}: forwarded {forwarded} messages")

    summary = (
        f"Backfill of {target.mention} complete: forwarded {forwarded} new message(s) "
        f"out of {total} candidate(s) in the last {scanned} scanned."
    )
    if forwarded_times:
        summary += f"\nMessages from {_fmt_time(min(forwarded_times))} to {_fmt_time(max(forwarded_times))}."
    await ctx.edit_original_response(content=summary)


def forwarded_fames() -> str:
    response = "Last messages forwarded to hall of fame ids and times:\n"
    for message_id, sent_ts in fame_persistence.get_forwarded().items():
        sent_time = datetime.fromtimestamp(sent_ts).strftime("%Y-%m-%d %H:%M:%S")
        response += f"{message_id}: {sent_time}\n"
    return response


def paused_users() -> str:
    response = "Paused users:\n"
    paused = get_paused_users()
    if not paused:
        response += "No users are currently paused.\n"
    else:
        for pause in paused:
            expires_at = pause.expires_at_datetime().strftime("%Y-%m-%d %H:%M:%S")
            response += f"User ID {pause.user_id} in guild {pause.guild_id}: expires at {expires_at}\n"
    return response


@client.slash_command(name="debug_grossmann", description="check šimek latency", guild_ids=get_gids())
@default_member_permissions(administrator=True)
async def debug_dump(ctx: ApplicationCommandInteraction):
    response = textwrap.dedent(f"""
        {ping_content(client)}
        {get_gids()=}
        {forwarded_fames()}
        {paused_users()}
    """)
    max_message_length = 1_900
    await ctx.response.send_message(response[:max_message_length])
    for offset in range(max_message_length, len(response), max_message_length):
        await ctx.followup.send(response[offset : offset + max_message_length])


# debug command/trolling
@client.slash_command(description="Say something as the bot (admin only)", guild_ids=get_gids())
@default_member_permissions(administrator=True)
async def say(ctx: ApplicationCommandInteraction, message: str):
    await ctx.response.send_message("Message sent!")
    await ctx.channel.send(message)


@client.slash_command(name="ping_grossmann", description="check grossmann latency", guild_ids=get_gids())
@default_member_permissions(administrator=True)
async def ping(ctx: ApplicationCommandInteraction):
    await ping_function(client, ctx)


@client.slash_command(name="fetchrole", description="Fetch guild roles (admin only)", guild_ids=get_gids())
@default_member_permissions(administrator=True)
async def fetch_roles(ctx: ApplicationCommandInteraction):
    # useful for debugging, quickly gives IDs
    roles = await ctx.guild.fetch_roles()
    role_list = "\n".join([f"{role.name} (ID: {role.id})" for role in roles])
    content = f"Guild roles:\n```\n{role_list}\n```"
    if len(content) > 2000:
        file = disnake.File(BytesIO(role_list.encode("utf-8")), filename="roles.txt")
        await ctx.response.send_message(file=file, ephemeral=True)
    else:
        await ctx.response.send_message(content, ephemeral=True)


@client.slash_command(name="createrolewindow", description="Posts a role picker window.", guild_ids=get_gids())
@default_member_permissions(administrator=True)
async def command(ctx: ApplicationCommandInteraction):
    await send_role_picker(ctx)


#########################
#       disconnect      #
#########################


async def cleanup():
    """Clean up resources when bot shuts down"""
    await close_http_session()


# Register cleanup to run when bot shuts down
@client.event
async def on_disconnect():
    await cleanup()


if __name__ == "__main__":
    try:
        client.run(TOKEN)
    finally:
        # Ensure cleanup runs even if there's an exception
        import asyncio

        asyncio.run(cleanup())

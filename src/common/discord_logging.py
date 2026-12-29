import logging
import os
import socket
import sys
from typing import Any

from discord_handler import DiscordHandler
from disnake import ApplicationCommandInteraction
from disnake.ext.commands import CommandError, Context, InteractionBot, UserInputError

fs = f"%(asctime)s:{socket.gethostname()}:%(name)s:%(levelname)s:%(message).200s"  # max 200 chars of message


class DiscordFormatter(logging.Formatter):
    def __init__(self, fmt: str | None = None, max_size: int = 1_900):
        super().__init__(fmt)
        self.max_size = max_size

    def format(self, record: logging.LogRecord) -> str:
        formatted = super().format(record)

        exception_text = getattr(record, "exc_text", None)
        if exception_text:
            traceback_rows = exception_text.splitlines()
            if len(traceback_rows) > 15:
                traceback_text = "\n".join((*traceback_rows[:5], "...", *traceback_rows[-10:]))
            else:
                traceback_text = exception_text
            formatted = formatted.replace(exception_text, traceback_text)

        return formatted[: self.max_size]


def configure_logging(client: InteractionBot, level=logging.INFO):
    try:
        webhook = os.getenv("DISCORD_MONITORING_WEBHOOK", "")
        # excluding developers machines (WA-7WFYKN3)
        if not webhook or socket.gethostname() in ["WA-7WFYKN3"]:
            handler = None
        else:
            handler = DiscordHandler(webhook, "Discord bots logging", emit_as_code_block=True, max_size=1_900)
            handler.setLevel(logging.ERROR)
            # discord handler must have the message less than 2000 characters, so I'm trimming this here
            # formatter copied from basicConfig
            handler.setFormatter(DiscordFormatter(fs, max_size=1_900))
    except ImportError:
        handler = None

    stream_handler = logging.StreamHandler(sys.stdout)
    handlers = [stream_handler]

    if handler is not None:
        handlers.append(handler)

    logging.basicConfig(
        level=level,
        format=fs,
        handlers=handlers,
    )

    sys.excepthook = exception_hook

    if handler is None:
        logger.info("Logging configured without discord")
    else:
        logger.info("Logging configured including discord")

    # we need to set all error kinds
    # https://docs.disnake.dev/en/latest/ext/commands/api/bots.html#disnake.ext.commands.Bot

    @client.event
    async def on_error(event_method: str, *args: Any, **kwargs: Any):
        logger.exception(f"Uncaught exception in event {event_method=}, {args=}, {kwargs=}")

    @client.event
    async def on_command_error(context: Context, error: CommandError):
        logger.exception(
            f"Uncaught exception in command in channel {context.channel.name=}, {context=}", exc_info=error
        )

    @client.event
    async def on_gateway_error(event: str, data: Any, shard_id: int | None, exc: Exception):
        logger.exception(f"Uncaught exception in event {event}", exc_info=exc)

    @client.event
    async def on_message_command_error(ctx: ApplicationCommandInteraction, exception: CommandError):
        logger.exception(
            f"Uncaught exception in on_message_command_error in channel {ctx.channel.name=}, {ctx}", exc_info=exception
        )

    @client.event
    async def on_slash_command_error(ctx: ApplicationCommandInteraction, error: CommandError):
        if isinstance(error, UserInputError):  # not handling validation errors
            await ctx.response.send_message(f"❌ Invalid input: {error}", ephemeral=True)
            return
        logger.exception(
            f"Uncaught exception in on_slash_command_error in channel {ctx.channel.name=}, {ctx=}", exc_info=error
        )

    @client.event
    async def on_user_command_error(ctx: ApplicationCommandInteraction, error: CommandError):
        logger.exception(
            f"Uncaught exception in on_user_command_error in channel {ctx.channel.name=}, {ctx=}", exc_info=error
        )


logger = logging.getLogger(__name__)


def exception_hook(exc_type, exc_value, exc_traceback):
    # propagating all exceptions into discord webhook
    logger.error("Uncaught exception", exc_info=(exc_type, exc_value, exc_traceback))

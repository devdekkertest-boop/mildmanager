"""Logs automáticos de mensagens apagadas e editadas."""
from __future__ import annotations

import logging

import discord
from discord.ext import commands

from utils.audit import send_log
from utils.embeds import COLOR_WARNING

log = logging.getLogger("mildmanager.logs")


def _clip(text: str, limit: int = 1000) -> str:
    text = text or ""
    if not text:
        return "[sem texto]"
    return text if len(text) <= limit else text[: limit - 1] + "…"


class Logs(commands.Cog):
    """Registra eventos de mensagens no canal de staff-logs."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot:
            return
        if self.bot.user is not None and message.author.id == self.bot.user.id:
            return
        attachments = ", ".join(a.filename for a in message.attachments) or "nenhum"
        await send_log(
            self.bot,
            message.guild,
            "Mensagem apagada",
            description=_clip(message.content),
            fields=[
                ("Autor", f"{message.author.mention}\n`{message.author.id}`", True),
                ("Canal", message.channel.mention, True),
                ("Anexos", attachments[:1000], False),
            ],
            color=COLOR_WARNING,
        )

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if after.guild is None or after.author.bot or before.content == after.content:
            return
        await send_log(
            self.bot,
            after.guild,
            "Mensagem editada",
            fields=[
                ("Autor", f"{after.author.mention}\n`{after.author.id}`", True),
                ("Canal", after.channel.mention, True),
                ("Antes", _clip(before.content), False),
                ("Depois", _clip(after.content), False),
                ("Link", f"[ir para a mensagem]({after.jump_url})", False),
            ],
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Logs(bot))

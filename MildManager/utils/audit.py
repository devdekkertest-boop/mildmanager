"""Envio centralizado de logs para o canal de staff."""
from __future__ import annotations

import logging
from typing import Iterable

import discord

from config import COLOR_ERROR, COLOR_PRIMARY, LOG_CHANNEL_NAME
from database import Database
from utils.embeds import brand_embed

log = logging.getLogger("mildmanager.audit")


def resolve_log_channel(bot: discord.Client, guild: discord.Guild) -> discord.TextChannel | None:
    """Encontra o canal de logs: configuração salva primeiro, depois pelo nome."""
    db: Database = bot.db  # type: ignore[attr-defined]
    channel_id = db.get_int("log_channel_id", 0)
    if channel_id:
        channel = guild.get_channel(channel_id)
        if isinstance(channel, discord.TextChannel):
            return channel
    for channel in guild.text_channels:
        if channel.name == LOG_CHANNEL_NAME:
            return channel
    return None


async def send_log(
    bot: discord.Client,
    guild: discord.Guild | None,
    event: str,
    *,
    title: str | None = None,
    description: str = "",
    fields: Iterable[tuple[str, str, bool]] | None = None,
    color: int = COLOR_PRIMARY,
    footer: str | None = None,
    file: discord.File | None = None,
) -> None:
    """Envia um embed de log. Falhas são registradas no log do processo."""
    if guild is None:
        return
    channel = resolve_log_channel(bot, guild)
    if channel is None:
        log.debug("Canal de logs não encontrado para o evento %s", event)
        return
    embed = brand_embed(
        title=f"{event}" if not title else f"{event} • {title}",
        description=description or None,
        color=color,
        fields=fields,
        footer=footer or None,
    )
    try:
        perms = channel.permissions_for(guild.me)
        if not (perms.send_messages and perms.embed_links):
            log.warning("Sem permissão para escrever embeds em #%s", channel.name)
            return
        if file is not None:
            await channel.send(embed=embed, file=file)
        else:
            await channel.send(embed=embed)
    except discord.HTTPException:
        log.exception("Falha ao enviar log do evento %s", event)


async def send_error_log(bot: discord.Client, guild: discord.Guild | None, where: str, error: str) -> None:
    """Registra um erro importante do bot no canal de logs."""
    await send_log(
        bot,
        guild,
        "Erro do bot",
        title=where,
        description=f"```\n{error[:1500]}\n```",
        color=COLOR_ERROR,
    )

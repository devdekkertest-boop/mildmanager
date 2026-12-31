"""Identidade visual: construção padronizada de embeds."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable

import discord

from config import (
    COLOR_ERROR,
    COLOR_PRIMARY,
    COLOR_SUCCESS,
    COLOR_WARNING,
    FOOTER_TEXT,
)

MAX_FIELD_VALUE = 1024


def brand_embed(
    title: str | None = None,
    description: str | None = None,
    *,
    color: int = COLOR_PRIMARY,
    fields: Iterable[tuple[str, str, bool]] | None = None,
    footer: str | None = FOOTER_TEXT,
    timestamp: bool = True,
    thumbnail: str | None = None,
    image: str | None = None,
) -> discord.Embed:
    """Cria um embed com o padrão visual do MildManager."""
    embed = discord.Embed(
        title=title,
        description=description,
        color=color,
        timestamp=datetime.now(timezone.utc) if timestamp else None,
    )
    for name, value, inline in fields or ():
        embed.add_field(name=name, value=_clip(str(value)) or "—", inline=inline)
    if footer:
        embed.set_footer(text=footer)
    if thumbnail:
        embed.set_thumbnail(url=thumbnail)
    if image:
        embed.set_image(url=image)
    return embed


def _clip(text: str, limit: int = MAX_FIELD_VALUE) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def ok(description: str, title: str | None = None, **kwargs) -> discord.Embed:
    """Embed de sucesso (branco)."""
    return brand_embed(title, description, color=COLOR_SUCCESS, **kwargs)


def err(description: str, title: str | None = None, **kwargs) -> discord.Embed:
    """Embed de erro (cinza escuro)."""
    return brand_embed(title, description, color=COLOR_ERROR, **kwargs)


def warn(description: str, title: str | None = None, **kwargs) -> discord.Embed:
    """Embed de aviso (cinza claro)."""
    return brand_embed(title, description, color=COLOR_WARNING, **kwargs)


def info(description: str, title: str | None = None, **kwargs) -> discord.Embed:
    """Embed informativo (branco suave)."""
    return brand_embed(title, description, color=COLOR_PRIMARY, **kwargs)

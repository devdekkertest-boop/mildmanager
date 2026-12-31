"""Boas-vindas e saídas de membros."""
from __future__ import annotations

import logging

import discord
from discord.ext import commands

from config import SERVER_NAME, WELCOME_CHANNEL_NAME
from utils.audit import send_log
from utils.checks import find_role
from utils.blueprint import MEMBER
from utils.embeds import brand_embed, ok

log = logging.getLogger("mildmanager.welcome")


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


class Welcome(commands.Cog):
    """Atribui o cargo Member e anuncia entradas e saídas."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    def _welcome_channel(self, guild: discord.Guild) -> discord.TextChannel | None:
        channel_id = self.bot.db.get_int("welcome_channel_id", 0)  # type: ignore[attr-defined]
        channel = guild.get_channel(channel_id) if channel_id else None
        if isinstance(channel, discord.TextChannel):
            return channel
        return discord.utils.get(guild.text_channels, name=WELCOME_CHANNEL_NAME)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        guild = member.guild
        db = self.bot.db  # type: ignore[attr-defined]

        # 1) Cargo automático de membro
        role = find_role(guild, db.get_int("member_role_id", 0), MEMBER)
        if role is not None and not role.is_default() and guild.me and guild.me.top_role > role:
            try:
                await member.add_roles(role, reason="Entrada automática no servidor")
            except discord.Forbidden:
                log.warning("Sem permissão para dar o cargo %s a %s", role.name, member)
            except discord.HTTPException:
                log.exception("Falha ao dar cargo de membro")

        # 2) Embed de boas-vindas
        channel = self._welcome_channel(guild)
        if channel is not None and guild.me and channel.permissions_for(guild.me).send_messages:
            template = db.get_setting("welcome_message") or ""
            count = guild.member_count or len(guild.members)
            text = (
                template.replace("{mention}", member.mention)
                .replace("{name}", member.display_name)
                .replace("{server}", guild.name or SERVER_NAME)
                .replace("{count}", str(count))
            )
            embed = brand_embed(
                title=f"👋 Bem-vindo(a) ao {guild.name}",
                description=text,
                thumbnail=member.display_avatar.url,
                fields=[
                    ("Membro", f"{member.mention}\n`{member.id}`", True),
                    ("Membros no servidor", f"**{count}**", True),
                ],
            )
            try:
                await channel.send(content=member.mention, embed=embed, allowed_mentions=discord.AllowedMentions(users=True, everyone=False, roles=False))
            except discord.HTTPException:
                log.exception("Falha ao enviar boas-vindas")

        # 3) Log de entrada
        created = member.created_at.strftime("%d/%m/%Y %H:%M UTC")
        await send_log(
            self.bot,
            guild,
            "Entrada de membro",
            description=f"{member.mention} entrou no servidor.",
            fields=[
                ("Usuário", f"{member}\n`{member.id}`", False),
                ("Conta criada em", created, False),
                ("Membros agora", str(guild.member_count or len(guild.members)), False),
            ],
            thumbnail=member.display_avatar.url,
        )

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        guild = member.guild
        joined = member.joined_at.strftime("%d/%m/%Y %H:%M UTC") if member.joined_at else "desconhecido"
        roles = [role.mention for role in member.roles if not role.is_default()]
        await send_log(
            self.bot,
            guild,
            "Saída de membro",
            description=f"{member} saiu do servidor.",
            fields=[
                ("Usuário", f"{member}\n`{member.id}`", False),
                ("Entrou em", joined, False),
                ("Cargos", _clip(" ".join(roles) or "nenhum", 1000), False),
            ],
            thumbnail=member.display_avatar.url,
        )



async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Welcome(bot))

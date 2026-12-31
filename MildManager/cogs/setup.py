"""Comando /setup: monta cargos, categorias, canais e permissões do servidor.

Regras:
- Nunca apaga canais, cargos ou mensagens.
- Nunca duplica: procura por nome antes de criar.
- Só cria o que falta; o que já existe é mantido como está.
"""
from __future__ import annotations

import logging
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from config import LOG_CHANNEL_NAME, SERVER_NAME, WELCOME_CHANNEL_NAME
from utils.blueprint import (
    BETA,
    BETA_ROLES,
    CATEGORIES,
    DESIRED_POSITIONS,
    DEV_ROLES,
    MEMBER,
    MODERATOR,
    ROLES,
    STAFF_ROLES,
    SUPPORT,
    SUPPORT_ROLES,
)
from utils.embeds import err, info, ok
from utils.audit import send_log

log = logging.getLogger("mildmanager.setup")


def _pw(**kwargs: bool) -> discord.PermissionOverwrite:
    return discord.PermissionOverwrite(**kwargs)


def _staff_allow(**extra: bool) -> discord.PermissionOverwrite:
    base = dict(view_channel=True, send_messages=True, attach_files=True, embed_links=True)
    base.update(extra)
    return _pw(**base)


def category_overwrites(guild: discord.Guild, roles: dict[str, discord.Role], mode: str) -> dict[Any, discord.PermissionOverwrite]:
    """Permissões aplicadas à categoria inteira."""
    everyone = guild.default_role
    ow: dict[Any, discord.PermissionOverwrite] = {}
    if mode == "beta_post":
        ow[everyone] = _pw(view_channel=False, send_messages=False)
        for name in BETA_ROLES:
            ow[roles[name]] = _staff_allow()
    elif mode == "staff_chat":
        ow[everyone] = _pw(view_channel=False)
        for name in STAFF_ROLES:
            ow[roles[name]] = _staff_allow()
    return ow


def channel_overwrites(guild: discord.Guild, roles: dict[str, discord.Role], mode: str) -> dict[Any, discord.PermissionOverwrite]:
    """Permissões completas de um canal (substituem a herança da categoria)."""
    everyone = guild.default_role
    me = guild.me
    ow: dict[Any, discord.PermissionOverwrite] = {}

    if mode in ("open", "voice"):
        return ow

    if mode == "read_only":
        ow[everyone] = _pw(view_channel=True, send_messages=False, create_public_threads=False, create_private_threads=False)
        for name in SUPPORT_ROLES:
            ow[roles[name]] = _staff_allow()
        if me is not None:
            ow[me] = _staff_allow()
    elif mode == "beta_read":
        ow[everyone] = _pw(view_channel=False, send_messages=False, create_public_threads=False, create_private_threads=False)
        for name in SUPPORT_ROLES:
            ow[roles[name]] = _staff_allow()
        ow[roles[BETA]] = _pw(view_channel=True, send_messages=False)
        if me is not None:
            ow[me] = _staff_allow()
    elif mode == "beta_post":
        ow[everyone] = _pw(view_channel=False, send_messages=False)
        for name in BETA_ROLES:
            ow[roles[name]] = _staff_allow()
        if me is not None:
            ow[me] = _staff_allow()
    elif mode == "staff_chat":
        ow[everyone] = _pw(view_channel=False)
        for name in STAFF_ROLES:
            ow[roles[name]] = _staff_allow()
        # Support Team também conversa no staff-chat
        ow[roles[SUPPORT]] = _staff_allow()
        if me is not None:
            ow[me] = _staff_allow()
    elif mode == "staff_news":
        ow[everyone] = _pw(view_channel=False)
        for name in STAFF_ROLES:
            ow[roles[name]] = _pw(view_channel=True, send_messages=False, create_public_threads=False, create_private_threads=False)
        # Support Team lê, mas não publica
        ow[roles[SUPPORT]] = _pw(view_channel=True, send_messages=False, create_public_threads=False, create_private_threads=False)
        if me is not None:
            ow[me] = _staff_allow()
    elif mode == "staff_read":
        ow[everyone] = _pw(view_channel=False)
        for name in STAFF_ROLES:
            ow[roles[name]] = _pw(view_channel=True, send_messages=False, create_public_threads=False, create_private_threads=False)
        # Support Team não acessa logs internos
        ow[roles[SUPPORT]] = _pw(view_channel=False)
        if me is not None:
            ow[me] = _staff_allow()
    elif mode == "dev_chat":
        ow[everyone] = _pw(view_channel=False)
        for name in STAFF_ROLES:
            allowed = name in DEV_ROLES
            ow[roles[name]] = _staff_allow() if allowed else _pw(view_channel=False)
        # Support Team não acessa o dev-chat
        ow[roles[SUPPORT]] = _pw(view_channel=False)
        if me is not None:
            ow[me] = _staff_allow()
    return ow


async def build_server(guild: discord.Guild, db: Any) -> dict[str, list[str]]:
    """Cria o que falta e devolve um relatório do que foi criado e mantido."""
    reason = "Setup automático do MildManager"
    summary: dict[str, list[str]] = {
        "roles_created": [],
        "roles_existing": [],
        "channels_created": [],
        "channels_existing": [],
        "categories_created": [],
        "categories_existing": [],
    }

    # 1) Cargos
    roles: dict[str, discord.Role] = {}
    for spec in ROLES:
        role = discord.utils.get(guild.roles, name=spec.name)
        if role is None:
            role = await guild.create_role(
                name=spec.name,
                colour=discord.Colour(spec.color),
                permissions=discord.Permissions(**spec.permissions),
                hoist=spec.hoist,
                mentionable=False,
                reason=reason,
            )
            summary["roles_created"].append(spec.name)
            log.info("Cargo criado: %s", spec.name)
        else:
            summary["roles_existing"].append(spec.name)
        roles[spec.name] = role

    # 2) Hierarquia (tenta ajustar; se falhar, apenas registra)
    if summary["roles_created"]:
        try:
            await guild.edit_role_positions(
                positions={roles[name]: pos for name, pos in DESIRED_POSITIONS.items()},
                reason=reason,
            )
        except discord.HTTPException:
            log.warning("Não foi possível reordenar os cargos automaticamente.", exc_info=True)

    # 3) Categorias e canais
    for cat_spec in CATEGORIES:
        category = discord.utils.get(guild.categories, name=cat_spec.name)
        if category is None:
            category = await guild.create_category(
                name=cat_spec.name,
                overwrites=category_overwrites(guild, roles, cat_spec.mode),
                reason=reason,
            )
            summary["categories_created"].append(cat_spec.name)
        else:
            summary["categories_existing"].append(cat_spec.name)

        for ch in cat_spec.channels:
            existing = next((c for c in category.channels if c.name == ch.name), None)
            if existing is None:
                existing = discord.utils.get(guild.channels, name=ch.name)
            if existing is not None:
                summary["channels_existing"].append(ch.name)
                continue

            # Sem overwrites (canais abertos) o discord.py exige MISSING, não None.
            overwrites = channel_overwrites(guild, roles, ch.mode) or discord.utils.MISSING
            if ch.kind == "voice":
                await guild.create_voice_channel(name=ch.name, category=category, overwrites=overwrites, reason=reason)
            else:
                await guild.create_text_channel(name=ch.name, category=category, overwrites=overwrites, reason=reason)
            summary["channels_created"].append(ch.name)
            log.info("Canal criado: %s", ch.name)

    # 4) Salva referências no banco para os outros módulos
    welcome = discord.utils.get(guild.text_channels, name=WELCOME_CHANNEL_NAME)
    logs = discord.utils.get(guild.text_channels, name=LOG_CHANNEL_NAME)
    if welcome is not None:
        db.set_setting("welcome_channel_id", welcome.id)
    if logs is not None:
        db.set_setting("log_channel_id", logs.id)
    db.set_setting("member_role_id", roles[MEMBER].id)
    db.set_setting("beta_role_id", roles[BETA].id)
    db.set_setting("support_role_id", roles[SUPPORT].id)
    db.set_setting("moderator_role_id", roles[MODERATOR].id)
    return summary


class Setup(commands.Cog):
    """Monta a estrutura completa do servidor."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="setup", description="Monta cargos, canais e permissões do servidor (não apaga nada).")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    async def setup(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        assert guild is not None
        user = interaction.user
        if not isinstance(user, discord.Member) or not (
            user.id == guild.owner_id or user.guild_permissions.administrator
        ):
            await interaction.response.send_message(
                embed=err("Você precisa da permissão **Administrador** para usar este comando."),
                ephemeral=True,
            )
            return
        if guild.me is None or not guild.me.guild_permissions.administrator:
            await interaction.response.send_message(
                embed=err(
                    "Para montar o servidor eu preciso da permissão **Administrador**.\n"
                    "Coloque meu cargo acima dos outros cargos e me dê Administrador."
                ),
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            summary = await build_server(guild, self.bot.db)  # type: ignore[attr-defined]
        except discord.Forbidden:
            await interaction.followup.send(
                embed=err("Não tenho permissão suficiente. Me dê **Administrador** e tente novamente."),
                ephemeral=True,
            )
            return
        except discord.HTTPException as exc:
            log.exception("Falha no /setup")
            await interaction.followup.send(
                embed=err(f"O Discord rejeitou uma operação durante o setup.\n`{exc}`"),
                ephemeral=True,
            )
            return

        created = (
            len(summary["roles_created"])
            + len(summary["categories_created"])
            + len(summary["channels_created"])
        )
        embed = ok(
            f"Estrutura do servidor **{SERVER_NAME}** verificada.",
            title="Setup concluído",
            fields=[
                ("Cargos criados", str(len(summary["roles_created"])) + _names(summary["roles_created"]), False),
                ("Categorias criadas", str(len(summary["categories_created"])) + _names(summary["categories_created"]), False),
                ("Canais criados", str(len(summary["channels_created"])) + _names(summary["channels_created"]), False),
                ("Já existiam", f"{len(summary['roles_existing'])} cargos, {len(summary['categories_existing'])} categorias, {len(summary['channels_existing'])} canais", False),
                ("Próximos passos", "Use `/ticket painel`, `/painel` e `/config status` para configurar o bot.", False),
            ],
        )
        if created == 0:
            embed.description = "Tudo já estava montado. Nada foi duplicado."
        await interaction.followup.send(embed=embed, ephemeral=True)
        await send_log(
            self.bot,
            guild,
            "Setup executado",
            description=f"Executado por {user.mention} (`{user.id}`).",
            fields=[
                ("Criados", f"{len(summary['roles_created'])} cargos, {len(summary['categories_created'])} categorias, {len(summary['channels_created'])} canais", False),
            ],
        )


def _names(items: list[str]) -> str:
    if not items:
        return ""
    shown = ", ".join(items[:15])
    extra = f" e mais {len(items) - 15}" if len(items) > 15 else ""
    return f"\n{shown}{extra}"


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Setup(bot))

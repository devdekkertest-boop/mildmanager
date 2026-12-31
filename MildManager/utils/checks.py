"""Verificações de permissão, hierarquia e resolução de cargos."""
from __future__ import annotations

import discord

from utils.blueprint import (
    ADMIN,
    COOWNER,
    DEVELOPER,
    MEMBER,
    MODERATOR,
    NEW,
    OWNER,
    PRIVILEGED_ROLES,
    SUPPORT,
    SUPPORT_ROLES,
)


def authorized_role_ids(bot: discord.Client) -> set[int]:
    """Lê os IDs de cargos autorizados salvos no banco."""
    db = bot.db  # type: ignore[attr-defined]
    raw = db.get_setting("authorized_role_ids", "")
    result: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if part.isdigit():
            result.add(int(part))
    return result


def find_role(guild: discord.Guild, role_id: int, fallback_name: str = "") -> discord.Role | None:
    """Busca um cargo por ID salvo; se vazio/ausente, procura pelo nome."""
    if role_id:
        role = guild.get_role(role_id)
        if role is not None:
            return role
    if fallback_name:
        return discord.utils.get(guild.roles, name=fallback_name)
    return None


def has_role_name(member: discord.Member, names: list[str] | tuple[str, ...]) -> bool:
    return any(role.name in names for role in member.roles)


def is_guild_owner(member: discord.Member) -> bool:
    return member.id == member.guild.owner_id


def is_admin(member: discord.Member) -> bool:
    return is_guild_owner(member) or member.guild_permissions.administrator


def role_of_member(member: discord.Member, name: str) -> discord.Role | None:
    return discord.utils.get(member.roles, name=name)


def hierarchy_error(bot: discord.Client, actor: discord.Member, target: discord.Member) -> str | None:
    """Retorna o motivo pelo qual `actor` não pode moderar `target`, ou None."""
    guild = actor.guild
    if target.id == guild.owner_id:
        return "Não é possível aplicar ações ao dono do servidor."
    if actor.id == target.id:
        return "Você não pode aplicar essa ação em si mesmo."
    if actor.id != guild.owner_id and actor.top_role <= target.top_role:
        return "Você não pode agir sobre um membro com cargo igual ou superior ao seu."
    me = guild.me
    if me is None or me.top_role <= target.top_role:
        return "Meu cargo precisa estar acima do cargo do alvo para executar essa ação."
    return None


def role_hierarchy_error(bot: discord.Client, actor: discord.Member, role: discord.Role) -> str | None:
    """Valida se `actor` e o bot podem gerenciar `role`."""
    guild = actor.guild
    if role.is_default() or role.managed:
        return "Esse cargo é gerenciado pelo Discord e não pode ser alterado manualmente."
    me = guild.me
    if me is None or me.top_role <= role:
        return "Meu cargo precisa estar acima desse cargo."
    if actor.id != guild.owner_id and actor.top_role <= role:
        return "Você não pode gerenciar um cargo igual ou superior ao seu."
    if role.name in PRIVILEGED_ROLES and actor.id != guild.owner_id:
        return "Somente o dono do servidor pode gerenciar cargos administrativos."
    return None


def can_use_role_commands(member: discord.Member, authorized_role_ids: set[int]) -> bool:
    """Quem pode usar /addrole, /removerole e /beta.

    Dono e administradores sempre podem. Se houver cargos autorizados definidos
    em /config cargos, só eles (além do dono/administrador) podem. Caso contrário,
    vale a permissão Gerenciar Cargos.
    """
    if is_guild_owner(member) or member.guild_permissions.administrator:
        return True
    if authorized_role_ids:
        return any(role.id in authorized_role_ids for role in member.roles)
    return member.guild_permissions.manage_roles


def has_support_access(member: discord.Member, bot: discord.Client) -> bool:
    """Suporte/equipe: dono, administrador ou cargos de suporte/moderação."""
    guild = member.guild
    if is_guild_owner(member) or member.guild_permissions.administrator:
        return True
    if member.guild_permissions.manage_messages:
        return True
    db = bot.db  # type: ignore[attr-defined]
    for key, fallback in (("support_role_id", SUPPORT), ("moderator_role_id", MODERATOR)):
        role = find_role(guild, db.get_int(key, 0), fallback)
        if role is not None and role in member.roles:
            return True
    return has_role_name(member, SUPPORT_ROLES)


__all__ = [
    "ADMIN",
    "COOWNER",
    "DEVELOPER",
    "MEMBER",
    "MODERATOR",
    "NEW",
    "OWNER",
    "can_use_role_commands",
    "find_role",
    "has_role_name",
    "has_support_access",
    "hierarchy_error",
    "is_admin",
    "is_guild_owner",
    "role_hierarchy_error",
    "role_of_member",
]

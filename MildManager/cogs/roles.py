"""Sistema de cargos: /addrole, /removerole, /roleinfo e /beta."""
from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from config import DEFAULT_SETTINGS
from utils.audit import send_log
from utils.blueprint import BETA
from utils.checks import (
    authorized_role_ids,
    can_use_role_commands,
    find_role,
    role_hierarchy_error,
)
from utils.embeds import COLOR_PRIMARY, brand_embed, err, ok

log = logging.getLogger("mildmanager.roles")


class Roles(commands.Cog):
    """Gerenciamento de cargos com validação de hierarquia."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    # ─────────────────────────── Helpers ───────────────────────────
    async def _check_author(self, interaction: discord.Interaction) -> discord.Member | None:
        member = interaction.user
        if not isinstance(member, discord.Member):
            await interaction.response.send_message(embed=err("Use este comando dentro do servidor."), ephemeral=True)
            return None
        if not can_use_role_commands(member, authorized_role_ids(self.bot)):
            await interaction.response.send_message(
                embed=err("Você não está autorizado a gerenciar cargos."), ephemeral=True
            )
            return None
        return member

    def _beta_role(self, guild: discord.Guild) -> discord.Role | None:
        db = self.bot.db  # type: ignore[attr-defined]
        return find_role(guild, db.get_int("beta_role_id", 0), BETA)

    async def _change_role(self, interaction: discord.Interaction, member: discord.Member, role: discord.Role, add: bool) -> None:
        author = await self._check_author(interaction)
        if author is None:
            return
        guild = interaction.guild
        assert guild is not None

        problem = role_hierarchy_error(self.bot, author, role)
        if problem:
            await interaction.response.send_message(embed=err(problem), ephemeral=True)
            return
        if author.id != guild.owner_id and author.top_role <= member.top_role and author.id != member.id:
            await interaction.response.send_message(
                embed=err("Você não pode alterar cargos de um membro com cargo igual ou superior ao seu."),
                ephemeral=True,
            )
            return
        if guild.me is None or guild.me.top_role <= member.top_role:
            await interaction.response.send_message(
                embed=err("Meu cargo precisa estar acima do cargo do membro."), ephemeral=True
            )
            return

        if add and role in member.roles:
            await interaction.response.send_message(
                embed=err(f"{member.mention} já possui o cargo {role.mention}."), ephemeral=True
            )
            return
        if not add and role not in member.roles:
            await interaction.response.send_message(
                embed=err(f"{member.mention} não possui o cargo {role.mention}."), ephemeral=True
            )
            return

        action = "Cargo adicionado" if add else "Cargo removido"
        try:
            if add:
                await member.add_roles(role, reason=f"{action} por {author} ({author.id})")
            else:
                await member.remove_roles(role, reason=f"{action} por {author} ({author.id})")
        except discord.Forbidden:
            await interaction.response.send_message(
                embed=err("O Discord negou a alteração. Verifique as permissões e a hierarquia."), ephemeral=True
            )
            return
        except discord.HTTPException as exc:
            await interaction.response.send_message(embed=err(f"Falha ao alterar o cargo: `{exc}`"), ephemeral=True)
            return

        verb = "recebeu" if add else "perdeu"
        await interaction.response.send_message(
            embed=ok(f"{member.mention} {verb} o cargo {role.mention}."), ephemeral=True
        )
        await send_log(
            self.bot,
            guild,
            "Alteração de cargos",
            description=f"{member.mention} {verb} o cargo {role.mention}.",
            fields=[
                ("Autor", f"{author.mention}\n`{author.id}`", True),
                ("Membro", f"{member}\n`{member.id}`", True),
                ("Cargo", f"{role.name}\n`{role.id}`", True),
            ],
        )

    # ─────────────────────────── Comandos ───────────────────────────
    @app_commands.command(name="addrole", description="Adiciona um cargo a um membro.")
    @app_commands.guild_only()
    @app_commands.describe(membro="Membro que receberá o cargo", cargo="Cargo a adicionar")
    async def addrole(self, interaction: discord.Interaction, membro: discord.Member, cargo: discord.Role) -> None:
        await self._change_role(interaction, membro, cargo, add=True)

    @app_commands.command(name="removerole", description="Remove um cargo de um membro.")
    @app_commands.guild_only()
    @app_commands.describe(membro="Membro que perderá o cargo", cargo="Cargo a remover")
    async def removerole(self, interaction: discord.Interaction, membro: discord.Member, cargo: discord.Role) -> None:
        await self._change_role(interaction, membro, cargo, add=False)

    @app_commands.command(name="roleinfo", description="Mostra informações sobre um cargo.")
    @app_commands.guild_only()
    @app_commands.describe(cargo="Cargo consultado")
    async def roleinfo(self, interaction: discord.Interaction, cargo: discord.Role) -> None:
        perms = [name for name, value in cargo.permissions if value]
        key_perms = [
            "administrator", "manage_guild", "manage_roles", "manage_channels", "kick_members",
            "ban_members", "moderate_members", "manage_messages", "read_message_history", "view_audit_log",
        ]
        shown = [p for p in key_perms if p in perms] or perms[:10]
        everyone = interaction.guild.default_role if interaction.guild else None
        members = 0
        if interaction.guild is not None:
            members = sum(1 for m in interaction.guild.members if cargo in m.roles)
        embed = brand_embed(
            title=f"Informações do cargo • {cargo.name}",
            description=(
                f"**ID:** `{cargo.id}`\n"
                f"**Cor:** `#{cargo.colour.value:06X}`\n"
                f"**Posição:** {cargo.position}\n"
                f"**Membros com o cargo:** {members}\n"
                f"**Exibido separadamente:** {'sim' if cargo.hoist else 'não'}\n"
                f"**Mencionável:** {'sim' if cargo.mentionable else 'não'}\n"
                f"**Gerenciado pelo Discord:** {'sim' if cargo.managed else 'não'}\n"
                f"**Criado em:** <t:{int(cargo.created_at.timestamp())}:d>"
            ),
            fields=[("Permissões principais", ", ".join(shown) or "nenhuma", False)],
            color=COLOR_PRIMARY if everyone is None else (cargo.colour.value or COLOR_PRIMARY),
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # /beta adicionar e /beta remover
    beta = app_commands.Group(name="beta", description="Gerencia o cargo de Beta Tester.")

    async def _beta_change(self, interaction: discord.Interaction, membro: discord.Member, add: bool) -> None:
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(embed=err("Use este comando dentro do servidor."), ephemeral=True)
            return
        role = self._beta_role(guild)
        if role is None:
            await interaction.response.send_message(
                embed=err("Cargo de Beta Tester não encontrado. Rode `/setup` ou configure com `/config cargos`."),
                ephemeral=True,
            )
            return
        await self._change_role(interaction, membro, role, add=add)

    @beta.command(name="adicionar", description="Adiciona o cargo de Beta Tester a um membro.")
    @app_commands.guild_only()
    @app_commands.describe(membro="Membro que se tornará Beta Tester")
    async def beta_adicionar(self, interaction: discord.Interaction, membro: discord.Member) -> None:
        await self._beta_change(interaction, membro, add=True)

    @beta.command(name="remover", description="Remove o cargo de Beta Tester de um membro.")
    @app_commands.guild_only()
    @app_commands.describe(membro="Membro que deixará de ser Beta Tester")
    async def beta_remover(self, interaction: discord.Interaction, membro: discord.Member) -> None:
        await self._beta_change(interaction, membro, add=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Roles(bot))

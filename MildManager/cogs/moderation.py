"""Sistema de moderação: punições, avisos, canais e anti-spam."""
from __future__ import annotations

import logging
import time
from collections import defaultdict, deque
from datetime import timedelta
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from utils.audit import send_log
from utils.checks import hierarchy_error, is_admin, is_guild_owner
from utils.embeds import COLOR_ERROR, brand_embed, err, info, ok, warn

log = logging.getLogger("mildmanager.moderation")


def _has_perm(member: discord.Member, **perms: bool) -> bool:
    if is_guild_owner(member):
        return True
    return all(getattr(member.guild_permissions, k, False) for k, v in perms.items() if v)


async def _deny(interaction: discord.Interaction, message: str) -> None:
    if interaction.response.is_done():
        await interaction.followup.send(embed=err(message), ephemeral=True)
    else:
        await interaction.response.send_message(embed=err(message), ephemeral=True)


class Moderation(commands.Cog):
    """Comandos de moderação e proteção anti-spam."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._spam_hits: dict[int, deque[float]] = defaultdict(deque)
        self._spam_cooldown: dict[int, float] = {}
        self._locked_previous: dict[int, bool | None] = {}

    # ─────────────────────────── Ajuda interna ───────────────────────────
    async def _check_target(self, interaction: discord.Interaction, target: discord.Member, perm: str, perm_name: str) -> bool:
        guild = interaction.guild
        actor = interaction.user
        assert guild is not None and isinstance(actor, discord.Member)
        if not _has_perm(actor, **{perm: True}):
            await _deny(interaction, f"Você precisa da permissão **{perm_name}** para usar este comando.")
            return False
        if target.id == self.bot.user.id:  # type: ignore[union-attr]
            await _deny(interaction, "Não posso aplicar essa ação em mim mesmo.")
            return False
        problem = hierarchy_error(self.bot, actor, target)
        if problem:
            await _deny(interaction, problem)
            return False
        if guild.me is None or not getattr(guild.me.guild_permissions, perm, False):
            await _deny(interaction, f"Eu não tenho a permissão **{perm_name}**. Peça a um administrador.")
            return False
        return True

    async def _record(self, interaction: discord.Interaction, target: discord.Member, kind: str, reason: str) -> None:
        guild = interaction.guild
        assert guild is not None
        self.bot.db.add_punishment(guild.id, target.id, interaction.user.id, kind, reason)  # type: ignore[attr-defined]

    async def _notify_target(self, target: discord.Member, text: str) -> None:
        try:
            await target.send(embed=info(text, title="Mild Launcher • Moderação", footer=None))
        except discord.HTTPException:
            pass

    # ─────────────────────────── Ban ───────────────────────────
    @app_commands.command(name="ban", description="Bane um membro do servidor.")
    @app_commands.guild_only()
    @app_commands.default_permissions(ban_members=True)
    @app_commands.describe(membro="Membro a ser banido", motivo="Motivo do banimento")
    async def ban(self, interaction: discord.Interaction, membro: discord.Member, motivo: str = "Não informado") -> None:
        guild = interaction.guild
        assert guild is not None
        if not await self._check_target(interaction, membro, "ban_members", "Banir Membros"):
            return
        reason = f"{interaction.user} ({interaction.user.id}): {motivo}"
        await self._notify_target(membro, f"Você foi **banido** do servidor **{guild.name}**.\nMotivo: {motivo}")
        try:
            await guild.ban(membro, reason=reason)
        except discord.Forbidden:
            await _deny(interaction, "O Discord negou o banimento. Verifique minhas permissões e a hierarquia.")
            return
        except discord.HTTPException as exc:
            await _deny(interaction, f"Falha ao banir: `{exc}`")
            return
        await self._record(interaction, membro, "ban", motivo)
        await interaction.response.send_message(
            embed=ok(f"{membro} (`{membro.id}`) foi banido.\n**Motivo:** {motivo}", title="Banimento aplicado"),
            ephemeral=True,
        )
        await send_log(
            self.bot, guild, "Moderação • Banimento",
            description=f"{membro.mention} foi banido por {interaction.user.mention}.",
            fields=[("Usuário", f"{membro}\n`{membro.id}`", False), ("Motivo", motivo[:1000], False)],
            color=COLOR_ERROR,
        )

    # ─────────────────────────── Kick ───────────────────────────
    @app_commands.command(name="kick", description="Expulsa um membro do servidor.")
    @app_commands.guild_only()
    @app_commands.default_permissions(kick_members=True)
    @app_commands.describe(membro="Membro a ser expulso", motivo="Motivo da expulsão")
    async def kick(self, interaction: discord.Interaction, membro: discord.Member, motivo: str = "Não informado") -> None:
        guild = interaction.guild
        assert guild is not None
        if not await self._check_target(interaction, membro, "kick_members", "Expulsar Membros"):
            return
        await self._notify_target(membro, f"Você foi **expulso** do servidor **{guild.name}**.\nMotivo: {motivo}")
        try:
            await membro.kick(reason=f"{interaction.user} ({interaction.user.id}): {motivo}")
        except discord.Forbidden:
            await _deny(interaction, "O Discord negou a expulsão. Verifique minhas permissões e a hierarquia.")
            return
        except discord.HTTPException as exc:
            await _deny(interaction, f"Falha ao expulsar: `{exc}`")
            return
        await self._record(interaction, membro, "kick", motivo)
        await interaction.response.send_message(
            embed=ok(f"{membro} (`{membro.id}`) foi expulso.\n**Motivo:** {motivo}", title="Expulsão aplicada"),
            ephemeral=True,
        )
        await send_log(
            self.bot, guild, "Moderação • Expulsão",
            description=f"{membro.mention} foi expulso por {interaction.user.mention}.",
            fields=[("Usuário", f"{membro}\n`{membro.id}`", False), ("Motivo", motivo[:1000], False)],
            color=COLOR_ERROR,
        )

    # ─────────────────────────── Timeout / Untimeout ───────────────────────────
    @app_commands.command(name="timeout", description="Silencia temporariamente um membro (castigo).")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(membro="Membro a ser castigado", minutos="Duração em minutos (1 a 40320)", motivo="Motivo do castigo")
    async def timeout(
        self, interaction: discord.Interaction, membro: discord.Member, minutos: app_commands.Range[int, 1, 40320], motivo: str = "Não informado"
    ) -> None:
        guild = interaction.guild
        assert guild is not None
        if not await self._check_target(interaction, membro, "moderate_members", "Gerenciar Membros (castigo)"):
            return
        try:
            await membro.timeout(timedelta(minutes=minutos), reason=f"{interaction.user} ({interaction.user.id}): {motivo}")
        except discord.Forbidden:
            await _deny(interaction, "O Discord negou o castigo. O alvo pode ter permissão de administrador.")
            return
        except discord.HTTPException as exc:
            await _deny(interaction, f"Falha ao aplicar o castigo: `{exc}`")
            return
        await self._record(interaction, membro, "timeout", f"{motivo} ({minutos} min)")
        await interaction.response.send_message(
            embed=ok(f"{membro.mention} ficou de castigo por **{minutos} minuto(s)**.\n**Motivo:** {motivo}", title="Castigo aplicado"),
            ephemeral=True,
        )
        await send_log(
            self.bot, guild, "Moderação • Castigo",
            description=f"{membro.mention} recebeu castigo de {minutos} minuto(s).",
            fields=[
                ("Autor", f"{interaction.user.mention}", False),
                ("Usuário", f"{membro}\n`{membro.id}`", False),
                ("Motivo", motivo[:1000], False),
            ],
            color=COLOR_ERROR,
        )

    @app_commands.command(name="untimeout", description="Remove o castigo (timeout) de um membro.")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(membro="Membro que terá o castigo removido", motivo="Motivo da remoção")
    async def untimeout(self, interaction: discord.Interaction, membro: discord.Member, motivo: str = "Não informado") -> None:
        guild = interaction.guild
        assert guild is not None
        if not await self._check_target(interaction, membro, "moderate_members", "Gerenciar Membros (castigo)"):
            return
        try:
            await membro.timeout(None, reason=f"{interaction.user} ({interaction.user.id}): {motivo}")
        except discord.Forbidden:
            await _deny(interaction, "O Discord negou a remoção do castigo.")
            return
        except discord.HTTPException as exc:
            await _deny(interaction, f"Falha ao remover o castigo: `{exc}`")
            return
        await self._record(interaction, membro, "untimeout", motivo)
        await interaction.response.send_message(
            embed=ok(f"O castigo de {membro.mention} foi removido.\n**Motivo:** {motivo}", title="Castigo removido"),
            ephemeral=True,
        )
        await send_log(
            self.bot, guild, "Moderação • Castigo removido",
            description=f"Castigo de {membro.mention} removido por {interaction.user.mention}.",
            fields=[("Usuário", f"{membro}\n`{membro.id}`", False), ("Motivo", motivo[:1000], False)],
        )

    # ─────────────────────────── Warn / Warnings ───────────────────────────
    @app_commands.command(name="warn", description="Adverte um membro e registra no histórico.")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(membro="Membro a ser advertido", motivo="Motivo da advertência")
    async def warn_member(self, interaction: discord.Interaction, membro: discord.Member, motivo: str) -> None:
        guild = interaction.guild
        actor = interaction.user
        assert guild is not None and isinstance(actor, discord.Member)
        if not _has_perm(actor, manage_messages=True):
            await _deny(interaction, "Você precisa da permissão **Gerenciar Mensagens** para advertir membros.")
            return
        if membro.id == self.bot.user.id or membro.id == actor.id:  # type: ignore[union-attr]
            await _deny(interaction, "Você não pode advertir esse usuário.")
            return
        problem = hierarchy_error(self.bot, actor, membro)
        if problem:
            await _deny(interaction, problem)
            return
        db = self.bot.db  # type: ignore[attr-defined]
        warning_id = db.add_warning(guild.id, membro.id, actor.id, motivo)
        total = db.count_warnings(guild.id, membro.id)
        await self._record(interaction, membro, "warn", motivo)
        await self._notify_target(membro, f"Você recebeu uma **advertência** no servidor **{guild.name}**.\n**Motivo:** {motivo}")
        await interaction.response.send_message(
            embed=ok(
                f"{membro.mention} foi advertido.\n**Motivo:** {motivo}\n**Advertência:** #{warning_id} • **Total:** {total}",
                title="Advertência registrada",
            ),
            ephemeral=True,
        )
        await send_log(
            self.bot, guild, "Moderação • Advertência",
            description=f"{membro.mention} recebeu uma advertência de {actor.mention}.",
            fields=[
                ("Usuário", f"{membro}\n`{membro.id}`", False),
                ("Motivo", motivo[:1000], False),
                ("Total de advertências", str(total), True),
            ],
        )

    @app_commands.command(name="warnings", description="Mostra o histórico de advertências de um membro.")
    @app_commands.guild_only()
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(membro="Membro consultado")
    async def warnings(self, interaction: discord.Interaction, membro: discord.Member) -> None:
        guild = interaction.guild
        assert guild is not None
        rows = self.bot.db.get_warnings(guild.id, membro.id)  # type: ignore[attr-defined]
        if not rows:
            await interaction.response.send_message(
                embed=ok(f"{membro.mention} não tem advertências registradas."), ephemeral=True
            )
            return
        lines = []
        for row in rows[:10]:
            lines.append(f"**#{row['id']}** • <t:{_ts(row['created_at'])}:d> • <@{row['moderator_id']}>\n{row['reason'][:200]}")
        embed = brand_embed(
            title=f"Advertências de {membro}",
            description="\n\n".join(lines),
            fields=[("Total", str(len(rows)), True), ("Usuário", f"{membro.mention}\n`{membro.id}`", True)],
            thumbnail=membro.display_avatar.url,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ─────────────────────────── Clear ───────────────────────────
    @app_commands.command(name="clear", description="Apaga mensagens recentes deste canal.")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.describe(quantidade="Quantidade de mensagens (1 a 100)", membro="Apagar somente mensagens deste membro")
    async def clear(
        self, interaction: discord.Interaction, quantidade: app_commands.Range[int, 1, 100], membro: discord.Member | None = None
    ) -> None:
        guild = interaction.guild
        channel = interaction.channel
        assert guild is not None
        if not _has_perm(interaction.user, manage_messages=True):  # type: ignore[arg-type]
            await _deny(interaction, "Você precisa da permissão **Gerenciar Mensagens**.")
            return
        if not isinstance(channel, discord.TextChannel):
            await _deny(interaction, "Use este comando em um canal de texto.")
            return
        perms = channel.permissions_for(guild.me)
        if not (perms.manage_messages and perms.read_message_history):
            await _deny(interaction, "Preciso de **Gerenciar Mensagens** e **Ver Histórico** neste canal.")
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            deleted = await channel.purge(
                limit=quantidade,
                check=(lambda m: m.author.id == membro.id) if membro else None,
                reason=f"Limpeza por {interaction.user} ({interaction.user.id})",
            )
        except discord.HTTPException as exc:
            await interaction.followup.send(embed=err(f"Falha ao apagar mensagens: `{exc}`"), ephemeral=True)
            return
        await interaction.followup.send(
            embed=ok(f"**{len(deleted)}** mensagem(ns) apagada(s) em {channel.mention}."), ephemeral=True
        )
        await send_log(
            self.bot, guild, "Moderação • Limpeza",
            description=f"{interaction.user.mention} apagou **{len(deleted)}** mensagem(ns).",
            fields=[("Canal", channel.mention, True), ("Filtro", membro.mention if membro else "nenhum", True)],
        )

    # ─────────────────────────── Lock / Unlock / Slowmode ───────────────────────────
    @app_commands.command(name="lock", description="Bloqueia o envio de mensagens de membros neste canal.")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_channels=True)
    @app_commands.describe(canal="Canal a ser bloqueado (padrão: atual)")
    async def lock(self, interaction: discord.Interaction, canal: discord.TextChannel | None = None) -> None:
        guild = interaction.guild
        assert guild is not None
        if not _has_perm(interaction.user, manage_channels=True):  # type: ignore[arg-type]
            await _deny(interaction, "Você precisa da permissão **Gerenciar Canais**.")
            return
        target = canal or interaction.channel
        if not isinstance(target, discord.TextChannel):
            await _deny(interaction, "Escolha um canal de texto.")
            return
        if not target.permissions_for(guild.me).manage_channels:
            await _deny(interaction, "Preciso da permissão **Gerenciar Canais** neste canal.")
            return
        everyone = guild.default_role
        current = target.overwrites.get(everyone)
        self._locked_previous[target.id] = None if current is None else current.send_messages
        try:
            await target.set_permissions(everyone, send_messages=False, reason=f"Canal bloqueado por {interaction.user}")
        except discord.HTTPException as exc:
            await _deny(interaction, f"Falha ao bloquear: `{exc}`")
            return
        await interaction.response.send_message(embed=ok(f"Canal {target.mention} bloqueado."), ephemeral=True)
        await send_log(
            self.bot, guild, "Moderação • Canal bloqueado",
            description=f"{interaction.user.mention} bloqueou {target.mention}.",
        )

    @app_commands.command(name="unlock", description="Desbloqueia o envio de mensagens neste canal.")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_channels=True)
    @app_commands.describe(canal="Canal a ser desbloqueado (padrão: atual)")
    async def unlock(self, interaction: discord.Interaction, canal: discord.TextChannel | None = None) -> None:
        guild = interaction.guild
        assert guild is not None
        if not _has_perm(interaction.user, manage_channels=True):  # type: ignore[arg-type]
            await _deny(interaction, "Você precisa da permissão **Gerenciar Canais**.")
            return
        target = canal or interaction.channel
        if not isinstance(target, discord.TextChannel):
            await _deny(interaction, "Escolha um canal de texto.")
            return
        if not target.permissions_for(guild.me).manage_channels:
            await _deny(interaction, "Preciso da permissão **Gerenciar Canais** neste canal.")
            return
        everyone = guild.default_role
        previous = self._locked_previous.pop(target.id, None)
        try:
            if previous is False:
                # O canal já era restrito antes do /lock: mantém restrito
                await target.set_permissions(everyone, send_messages=False)
            else:
                await target.set_permissions(everyone, send_messages=previous)
        except discord.HTTPException as exc:
            await _deny(interaction, f"Falha ao desbloquear: `{exc}`")
            return
        await interaction.response.send_message(embed=ok(f"Canal {target.mention} desbloqueado."), ephemeral=True)
        await send_log(
            self.bot, guild, "Moderação • Canal desbloqueado",
            description=f"{interaction.user.mention} desbloqueou {target.mention}.",
        )

    @app_commands.command(name="slowmode", description="Define o modo lento do canal.")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_channels=True)
    @app_commands.describe(segundos="Intervalo entre mensagens em segundos (0 desliga)", canal="Canal alvo (padrão: atual)")
    async def slowmode(
        self,
        interaction: discord.Interaction,
        segundos: app_commands.Range[int, 0, 21600],
        canal: discord.TextChannel | None = None,
    ) -> None:
        guild = interaction.guild
        assert guild is not None
        if not _has_perm(interaction.user, manage_channels=True):  # type: ignore[arg-type]
            await _deny(interaction, "Você precisa da permissão **Gerenciar Canais**.")
            return
        target = canal or interaction.channel
        if not isinstance(target, discord.TextChannel):
            await _deny(interaction, "Escolha um canal de texto.")
            return
        if not target.permissions_for(guild.me).manage_channels:
            await _deny(interaction, "Preciso da permissão **Gerenciar Canais** neste canal.")
            return
        try:
            await target.edit(slowmode_delay=segundos, reason=f"Modo lento por {interaction.user}")
        except discord.HTTPException as exc:
            await _deny(interaction, f"Falha ao alterar o modo lento: `{exc}`")
            return
        text = f"Modo lento de {target.mention} definido para **{segundos}s**." if segundos else f"Modo lento de {target.mention} desligado."
        await interaction.response.send_message(embed=ok(text), ephemeral=True)
        await send_log(self.bot, guild, "Moderação • Modo lento", description=f"{interaction.user.mention}: {text}")

    # ─────────────────────────── Anti-spam ───────────────────────────
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or message.guild is None:
            return
        member = message.author
        if not isinstance(member, discord.Member) or not message.content and not message.attachments:
            return
        db = self.bot.db  # type: ignore[attr-defined]
        if db.get_setting("antispam_enabled") != "1":
            return
        if is_admin(member) or member.guild_permissions.manage_messages:
            return
        guild = message.guild
        if guild.me is None:
            return

        threshold = max(2, db.get_int("antispam_threshold", 5))
        window = max(2, db.get_int("antispam_window", 8))
        timeout_seconds = max(10, db.get_int("antispam_timeout", 600))

        now = time.monotonic()
        cooldown_until = self._spam_cooldown.get(member.id, 0.0)
        if now < cooldown_until:
            return
        hits = self._spam_hits[member.id]
        hits.append(now)
        while hits and now - hits[0] > window:
            hits.popleft()
        if len(hits) < threshold:
            return

        # Limite atingido: aplica punição
        hits.clear()
        self._spam_cooldown[member.id] = now + timeout_seconds
        reason = f"Anti-spam: {threshold} mensagens em {window}s"
        try:
            await message.delete()
        except discord.HTTPException:
            pass
        timeout_applied = False
        try:
            if guild.me.top_role > member.top_role and guild.me.guild_permissions.moderate_members:
                await member.timeout(timedelta(seconds=timeout_seconds), reason=reason)
                timeout_applied = True
        except discord.HTTPException:
            log.debug("Anti-spam não conseguiu aplicar castigo em %s", member)

        db.add_warning(guild.id, member.id, self.bot.user.id, reason)  # type: ignore[union-attr]
        db.add_punishment(guild.id, member.id, self.bot.user.id, "antispam", reason)  # type: ignore[union-attr]
        try:
            await message.channel.send(
                embed=warn(
                    f"{member.mention} atingiu o limite de mensagens e foi punido pelo anti-spam.\n"
                    f"Tempo de castigo: **{timeout_seconds}s**."
                ),
                delete_after=8,
            )
        except discord.HTTPException:
            pass
        await send_log(
            self.bot, guild, "Anti-spam",
            description=f"{member.mention} punido automaticamente.",
            fields=[
                ("Usuário", f"{member}\n`{member.id}`", False),
                ("Regra", reason, False),
                ("Castigo aplicado", "sim" if timeout_applied else "não (sem permissão/hierarquia)", True),
                ("Canal", message.channel.mention, True),
            ],
            color=COLOR_ERROR,
        )


def _ts(iso: str) -> int:
    """Converte ISO 8601 em timestamp Unix para <t:...:d>."""
    try:
        from datetime import datetime

        return int(datetime.fromisoformat(iso).timestamp())
    except (ValueError, TypeError):
        return 0


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Moderation(bot))

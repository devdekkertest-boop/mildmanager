"""Configuração administrativa (/config ...) sem editar código."""
from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from config import ENV_LINKS, SERVER_NAME
from utils.audit import resolve_log_channel, send_log
from utils.checks import is_admin
from utils.embeds import COLOR_PRIMARY, brand_embed, err, ok, warn

log = logging.getLogger("mildmanager.configuration")

CLEAR = "-"


def _valid_url(value: str) -> bool:
    return value.startswith("https://") or value.startswith("http://")


class Configuration(commands.Cog):
    """Comandos /config."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    config = app_commands.Group(
        name="config",
        description="Configura o MildManager sem editar o código.",
        default_permissions=discord.Permissions(administrator=True),
        guild_only=True,
    )

    # ─────────────────────────── Ajuda ───────────────────────────
    async def _require_admin(self, interaction: discord.Interaction) -> discord.Member | None:
        member = interaction.user
        if not isinstance(member, discord.Member) or not is_admin(member):
            await interaction.response.send_message(
                embed=err("Apenas administradores podem usar `/config`."), ephemeral=True
            )
            return None
        return member

    def _channel_mention(self, guild: discord.Guild, key: str) -> str:
        cid = self.bot.db.get_int(key, 0)  # type: ignore[attr-defined]
        channel = guild.get_channel(cid) if cid else None
        return channel.mention if channel else "não definido"

    def _role_mention(self, guild: discord.Guild, key: str) -> str:
        rid = self.bot.db.get_int(key, 0)  # type: ignore[attr-defined]
        role = guild.get_role(rid) if rid else None
        return role.mention if role else "não definido"

    def _link(self, key: str) -> str:
        value = self.bot.db.get_setting(key, "").strip()  # type: ignore[attr-defined]
        if not value:
            value = ENV_LINKS.get(key, "")
        return value if _valid_url(value) else "não configurado"

    # ─────────────────────────── Subcomandos ───────────────────────────
    @config.command(name="boas-vindas", description="Configura canal, mensagem e cargo automático de boas-vindas.")
    @app_commands.describe(
        canal="Canal onde as boas-vindas são enviadas",
        mensagem="Mensagem de boas-vindas. Use {mention}, {name}, {server} e {count}",
        cargo="Cargo dado automaticamente a quem entra",
    )
    async def boas_vindas(
        self,
        interaction: discord.Interaction,
        canal: discord.TextChannel | None = None,
        mensagem: app_commands.Range[str, 1, 1000] | None = None,
        cargo: discord.Role | None = None,
    ) -> None:
        guild = interaction.guild
        assert guild is not None
        if await self._require_admin(interaction) is None:
            return
        if canal is None and mensagem is None and cargo is None:
            await interaction.response.send_message(
                embed=warn("Informe ao menos um item: `canal`, `mensagem` ou `cargo`."), ephemeral=True
            )
            return
        db = self.bot.db  # type: ignore[attr-defined]
        changed = []
        if canal is not None:
            db.set_setting("welcome_channel_id", canal.id)
            changed.append(f"Canal: {canal.mention}")
        if mensagem is not None:
            db.set_setting("welcome_message", mensagem)
            changed.append("Mensagem atualizada")
        if cargo is not None:
            if cargo.is_default() or cargo.managed:
                await interaction.response.send_message(
                    embed=err("Escolha um cargo que não seja @everyone e que não seja gerenciado pelo Discord."),
                    ephemeral=True,
                )
                return
            db.set_setting("member_role_id", cargo.id)
            changed.append(f"Cargo de membro: {cargo.mention}")
        await interaction.response.send_message(
            embed=ok("\n".join(f"• {c}" for c in changed), title="Boas-vindas configuradas"), ephemeral=True
        )
        await self._audit(interaction, "boas-vindas", changed)

    @config.command(name="logs", description="Define o canal que recebe os logs do bot.")
    @app_commands.describe(canal="Canal de logs (recomendado: 📋┆staff-logs)")
    async def logs(self, interaction: discord.Interaction, canal: discord.TextChannel) -> None:
        if await self._require_admin(interaction) is None:
            return
        self.bot.db.set_setting("log_channel_id", canal.id)  # type: ignore[attr-defined]
        perms = canal.permissions_for(interaction.guild.me)  # type: ignore[arg-type]
        extra = "" if perms.send_messages and perms.embed_links else "\n\nAtenção: eu não tenho permissão para enviar embeds nesse canal."
        await interaction.response.send_message(
            embed=ok(f"Canal de logs definido: {canal.mention}.{extra}"), ephemeral=True
        )
        await self._audit(interaction, "logs", [f"Canal: {canal.mention}"])

    @config.command(name="tickets", description="Define a categoria dos tickets e os cargos de atendimento.")
    @app_commands.describe(
        categoria="Categoria onde os canais de ticket serão criados",
        suporte="Cargo da equipe de suporte (vê e atende tickets)",
        moderador="Cargo de moderação (vê e atende tickets)",
    )
    async def tickets(
        self,
        interaction: discord.Interaction,
        categoria: discord.CategoryChannel | None = None,
        suporte: discord.Role | None = None,
        moderador: discord.Role | None = None,
    ) -> None:
        if await self._require_admin(interaction) is None:
            return
        if categoria is None and suporte is None and moderador is None:
            await interaction.response.send_message(
                embed=warn("Informe ao menos um item: `categoria`, `suporte` ou `moderador`."), ephemeral=True
            )
            return
        db = self.bot.db  # type: ignore[attr-defined]
        changed = []
        if categoria is not None:
            db.set_setting("ticket_category_id", categoria.id)
            changed.append(f"Categoria: {categoria.name}")
        if suporte is not None:
            db.set_setting("support_role_id", suporte.id)
            changed.append(f"Suporte: {suporte.mention}")
        if moderador is not None:
            db.set_setting("moderator_role_id", moderador.id)
            changed.append(f"Moderação: {moderador.mention}")
        await interaction.response.send_message(
            embed=ok("\n".join(f"• {c}" for c in changed), title="Tickets configurados"), ephemeral=True
        )
        await self._audit(interaction, "tickets", changed)

    @config.command(name="cargos", description="Define os cargos usados pelo bot e quem pode gerenciar cargos.")
    @app_commands.describe(
        membro="Cargo dado automaticamente a quem entra",
        beta="Cargo de Beta Tester",
        suporte="Cargo da equipe de suporte",
        moderador="Cargo de moderação",
        autorizados="Cargo autorizado a usar /addrole, /removerole e /beta (repetir o comando com o mesmo cargo remove)",
        limpar_autorizados="Remova todos os cargos autorizados (volta a valer a permissão Gerenciar Cargos)",
    )
    async def cargos(
        self,
        interaction: discord.Interaction,
        membro: discord.Role | None = None,
        beta: discord.Role | None = None,
        suporte: discord.Role | None = None,
        moderador: discord.Role | None = None,
        autorizados: discord.Role | None = None,
        limpar_autorizados: bool = False,
    ) -> None:
        if await self._require_admin(interaction) is None:
            return
        db = self.bot.db  # type: ignore[attr-defined]
        changed = []
        for label, key, role in (("Membro", "member_role_id", membro), ("Beta", "beta_role_id", beta), ("Suporte", "support_role_id", suporte), ("Moderação", "moderator_role_id", moderador)):
            if role is not None:
                if role.is_default() or role.managed:
                    await interaction.response.send_message(
                        embed=err(f"O cargo de {label} não pode ser @everyone nem gerenciado pelo Discord."), ephemeral=True
                    )
                    return
                db.set_setting(key, role.id)
                changed.append(f"{label}: {role.mention}")

        if limpar_autorizados:
            db.set_setting("authorized_role_ids", "")
            changed.append("Cargos autorizados: lista limpa")
        elif autorizados is not None:
            ids = [int(p) for p in db.get_setting("authorized_role_ids", "").split(",") if p.strip().isdigit()]
            if autorizados.id in ids:
                ids.remove(autorizados.id)
                changed.append(f"Autorizados: {autorizados.mention} removido")
            else:
                ids.append(autorizados.id)
                changed.append(f"Autorizados: {autorizados.mention} adicionado")
            db.set_setting("authorized_role_ids", ",".join(str(i) for i in ids))

        if not changed:
            await interaction.response.send_message(
                embed=warn("Informe ao menos um cargo para alterar."), ephemeral=True
            )
            return
        await interaction.response.send_message(
            embed=ok("\n".join(f"• {c}" for c in changed), title="Cargos configurados"), ephemeral=True
        )
        await self._audit(interaction, "cargos", changed)

    @config.command(name="links", description="Define os links dos botões do /painel.")
    @app_commands.describe(
        download="URL do botão Download",
        changelog="URL do botão Changelog",
        roadmap="URL do botão Roadmap",
        suporte="URL do botão Suporte",
    )
    async def links(
        self,
        interaction: discord.Interaction,
        download: str | None = None,
        changelog: str | None = None,
        roadmap: str | None = None,
        suporte: str | None = None,
    ) -> None:
        if await self._require_admin(interaction) is None:
            return
        db = self.bot.db  # type: ignore[attr-defined]
        changed = []
        bad = []
        for label, key, value in (
            ("Download", "link_download", download),
            ("Changelog", "link_changelog", changelog),
            ("Roadmap", "link_roadmap", roadmap),
            ("Suporte", "link_support", suporte),
        ):
            if value is None:
                continue
            value = value.strip()
            if value == CLEAR:
                db.set_setting(key, "")
                changed.append(f"{label}: limpo")
            elif _valid_url(value):
                db.set_setting(key, value)
                changed.append(f"{label}: {value}")
            else:
                bad.append(f"{label} (`{value}`)")

        if bad and not changed:
            await interaction.response.send_message(
                embed=err("URL inválida. Use um link começando com `https://` ou `http://`.\n" + "\n".join(bad)),
                ephemeral=True,
            )
            return
        if not changed:
            await interaction.response.send_message(
                embed=warn("Informe ao menos um link. Use `-` para limpar um link."), ephemeral=True
            )
            return
        text = "\n".join(f"• {c}" for c in changed)
        if bad:
            text += "\n\nIgnorados (URL inválida): " + ", ".join(bad)
        await interaction.response.send_message(
            embed=ok(text + "\n\nRode `/painel` novamente para atualizar o painel.", title="Links configurados"),
            ephemeral=True,
        )
        await self._audit(interaction, "links", changed)

    @config.command(name="antispam", description="Configura o sistema anti-spam.")
    @app_commands.describe(
        ativado="Liga ou desliga o anti-spam",
        limite="Máximo de mensagens dentro da janela",
        janela="Janela de tempo em segundos",
        castigo_segundos="Tempo de castigo aplicado em segundos",
    )
    async def antispam(
        self,
        interaction: discord.Interaction,
        ativado: bool | None = None,
        limite: app_commands.Range[int, 2, 20] | None = None,
        janela: app_commands.Range[int, 2, 60] | None = None,
        castigo_segundos: app_commands.Range[int, 10, 86400] | None = None,
    ) -> None:
        if await self._require_admin(interaction) is None:
            return
        if ativado is None and limite is None and janela is None and castigo_segundos is None:
            await interaction.response.send_message(
                embed=warn("Informe ao menos uma opção para alterar."), ephemeral=True
            )
            return
        db = self.bot.db  # type: ignore[attr-defined]
        changed = []
        if ativado is not None:
            db.set_setting("antispam_enabled", "1" if ativado else "0")
            changed.append(f"Ativado: {'sim' if ativado else 'não'}")
        if limite is not None:
            db.set_setting("antispam_threshold", limite)
            changed.append(f"Limite: {limite} mensagens")
        if janela is not None:
            db.set_setting("antispam_window", janela)
            changed.append(f"Janela: {janela}s")
        if castigo_segundos is not None:
            db.set_setting("antispam_timeout", castigo_segundos)
            changed.append(f"Castigo: {castigo_segundos}s")
        await interaction.response.send_message(
            embed=ok("\n".join(f"• {c}" for c in changed), title="Anti-spam configurado"), ephemeral=True
        )
        await self._audit(interaction, "antispam", changed)

    @config.command(name="status", description="Mostra o estado atual das configurações e do bot.")
    async def status(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        assert guild is not None
        if await self._require_admin(interaction) is None:
            return
        db = self.bot.db  # type: ignore[attr-defined]
        log_channel = resolve_log_channel(self.bot, guild)
        stats = db.stats()
        bot = self.bot
        latency = f"{bot.latency * 1000:.0f} ms" if bot.latency else "—"
        auth_ids = [p for p in db.get_setting("authorized_role_ids", "").split(",") if p.strip().isdigit()]
        auth_text = ", ".join(f"<@&{i}>" for i in auth_ids) or "nenhum (vale Gerenciar Cargos)"
        embed = brand_embed(
            title="Status do MildManager",
            description=f"Configuração atual do bot no servidor **{guild.name}**.",
            color=COLOR_PRIMARY,
            fields=[
                ("Identidade", f"Bot: **{bot.user}**\nLatência: **{latency}**" if bot.user else "—", False),
                ("Boas-vindas", f"Canal: {self._channel_mention(guild, 'welcome_channel_id')}\nCargo de membro: {self._role_mention(guild, 'member_role_id')}", True),
                ("Logs", f"Canal: {log_channel.mention if log_channel else 'não encontrado'}", True),
                ("Tickets", f"Categoria: {self._channel_mention(guild, 'ticket_category_id')}\nSuporte: {self._role_mention(guild, 'support_role_id')}\nModeração: {self._role_mention(guild, 'moderator_role_id')}", False),
                ("Cargos", f"Beta: {self._role_mention(guild, 'beta_role_id')}\nAutorizados: {auth_text}", False),
                ("Links", f"Download: {self._link('link_download')}\nChangelog: {self._link('link_changelog')}\nRoadmap: {self._link('link_roadmap')}\nSuporte: {self._link('link_support')}", False),
                (
                    "Anti-spam",
                    f"Ativado: {'sim' if db.get_setting('antispam_enabled') == '1' else 'não'}\n"
                    f"Limite: {db.get_int('antispam_threshold', 5)} mensagens em {db.get_int('antispam_window', 8)}s\n"
                    f"Castigo: {db.get_int('antispam_timeout', 600)}s",
                    True,
                ),
                ("Banco de dados", f"Advertências: {stats['warnings']}\nPunições: {stats['punishments']}\nTickets abertos: {stats['tickets_open']}\nTickets no histórico: {stats['tickets']}", True),
                ("Servidor", f"**{SERVER_NAME}**", True),
            ],
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    async def _audit(self, interaction: discord.Interaction, section: str, changed: list[str]) -> None:
        await send_log(
            self.bot,
            interaction.guild,
            "Configuração alterada",
            title=f"/config {section}",
            description="\n".join(changed)[:2000],
            footer=f"Alterado por {interaction.user} ({interaction.user.id})",
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Configuration(bot))

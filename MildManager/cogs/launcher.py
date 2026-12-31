"""Painel público do Mild Launcher (/painel) com botões de link configuráveis."""
from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from config import ENV_LINKS, SERVER_NAME
from utils.embeds import brand_embed, err, info, ok

log = logging.getLogger("mildmanager.launcher")

# (chave da configuração, rótulo do botão, emoji)
LINK_BUTTONS = (
    ("link_download", "Download", "📥"),
    ("link_changelog", "Changelog", "🔄"),
    ("link_roadmap", "Roadmap", "🗺️"),
    ("link_support", "Suporte", "🎧"),
)


def is_valid_url(value: str) -> bool:
    return value.startswith("https://") or value.startswith("http://")


def get_link(bot: commands.Bot, key: str) -> str:
    """Link efetivo: configuração do /config links, depois .env, senão vazio."""
    value = bot.db.get_setting(key, "").strip()  # type: ignore[attr-defined]
    if not value:
        value = ENV_LINKS.get(key, "").strip()
    return value if is_valid_url(value) else ""


class LauncherPanelView(discord.ui.View):
    """View com botões de link. Botões sem link ficam desativados até configurar."""

    def __init__(self, links: dict[str, str]) -> None:
        super().__init__(timeout=None)
        for key, label, emoji in LINK_BUTTONS:
            url = links.get(key, "")
            if url:
                self.add_item(discord.ui.Button(label=label, emoji=emoji, style=discord.ButtonStyle.link, url=url))
            else:
                self.add_item(
                    discord.ui.Button(
                        label=f"{label} — não configurado",
                        emoji=emoji,
                        style=discord.ButtonStyle.secondary,
                        custom_id=f"mm_panel_missing_{key}",
                        disabled=True,
                    )
                )


def panel_embed() -> discord.Embed:
    return brand_embed(
        title=f"{SERVER_NAME}",
        description=(
            "O **Mild Launcher** é o launcher oficial do Mild Launcher: simples, rápido e "
            "feito para manter seus jogos sempre atualizados.\n\n"
            "Baixe a versão mais recente, acompanhe as novidades e receba suporte da equipe "
            "pelos botões abaixo."
        ),
        fields=[
            ("Download", "Baixe a versão mais recente do launcher.", True),
            ("Changelog", "Veja o que mudou em cada atualização.", True),
            ("Roadmap", "Confira os próximos passos do projeto.", True),
            ("Suporte", "Abra um ticket e fale com a equipe.", True),
        ],
    )


class Launcher(commands.Cog):
    """Comando /painel."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="painel", description="Envia o painel oficial do Mild Launcher.")
    @app_commands.guild_only()
    @app_commands.describe(canal="Canal onde o painel será enviado (padrão: canal atual)")
    async def painel(self, interaction: discord.Interaction, canal: discord.TextChannel | None = None) -> None:
        guild = interaction.guild
        member = interaction.user
        if guild is None or not isinstance(member, discord.Member):
            await interaction.response.send_message(embed=err("Use este comando dentro do servidor."), ephemeral=True)
            return
        if not (member.id == guild.owner_id or member.guild_permissions.manage_messages):
            await interaction.response.send_message(
                embed=err("Você precisa da permissão **Gerenciar Mensagens** para enviar o painel."),
                ephemeral=True,
            )
            return

        target = canal or interaction.channel
        if not isinstance(target, discord.TextChannel):
            await interaction.response.send_message(embed=err("Escolha um canal de texto."), ephemeral=True)
            return
        if not target.permissions_for(guild.me).send_messages:
            await interaction.response.send_message(
                embed=err(f"Não tenho permissão para enviar mensagens em {target.mention}."), ephemeral=True
            )
            return

        links = {key: get_link(self.bot, key) for key, _, _ in LINK_BUTTONS}
        view = LauncherPanelView(links)
        try:
            await target.send(embed=panel_embed(), view=view)
        except discord.HTTPException as exc:
            log.exception("Falha ao enviar /painel")
            await interaction.response.send_message(
                embed=err(f"Não consegui enviar o painel em {target.mention}.\n`{exc}`"), ephemeral=True
            )
            return

        missing = [label for key, label, _ in LINK_BUTTONS if not links[key]]
        extra = ""
        if missing:
            extra = (
                "\n\nAtenção: os botões "
                + ", ".join(f"**{m}**" for m in missing)
                + " estão desativados. Configure os links com `/config links` ou no arquivo `.env`."
            )
        await interaction.response.send_message(
            embed=ok(f"Painel enviado em {target.mention}.{extra}"),
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Launcher(bot))

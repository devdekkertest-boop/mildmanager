"""Sistema de tickets: painel, abertura privada, reivindicação, fechamento e transcript."""
from __future__ import annotations

import asyncio
import html
import logging
import re
from datetime import datetime, timezone
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

from config import TICKET_CATEGORY_NAME, TICKETS_CHANNEL_NAME, TRANSCRIPTS_DIR
from utils.audit import send_log
from utils.checks import find_role, has_support_access
from utils.blueprint import MODERATOR, SUPPORT
from utils.embeds import brand_embed, err, info, ok, warn

log = logging.getLogger("mildmanager.tickets")


def _pw(**kwargs: bool) -> discord.PermissionOverwrite:
    return discord.PermissionOverwrite(**kwargs)


def ticket_embed(ticket_id: int, user: discord.abc.User, subject: str, claimed_by: int | None, description: str = "") -> discord.Embed:
    """Embed principal do ticket (também usado ao reivindicar)."""
    claim_text = f"<@{claimed_by}>" if claimed_by else "Aguardando atendimento"
    desc = f"**Assunto:** {subject}"
    if description:
        desc += f"\n{description}"
    return brand_embed(
        title=f"🎫 Ticket #{ticket_id}",
        description=desc,
        fields=[
            ("Aberto por", f"{user.mention}\n`{user.id}`", True),
            ("Atendimento", claim_text, True),
            ("Como proceder", "Descreva seu problema com detalhes. A equipe responderá em breve.\nUse o botão **Fechar** quando terminar.", False),
        ],
    )


def panel_embed() -> discord.Embed:
    """Embed do painel público de atendimento."""
    return brand_embed(
        title="Central de Atendimento",
        description=(
            "Precisa de ajuda com o **Mild Launcher**?\n"
            "Clique em **Abrir atendimento** para criar um canal privado com a nossa equipe."
        ),
        fields=[
            ("Como funciona", "1. Abra o atendimento.\n2. Informe o assunto.\n3. Converse com a equipe no canal privado.", False),
            ("Privacidade", "Somente você e a equipe autorizada podem ver o seu ticket.", False),
        ],
    )


class TicketModal(discord.ui.Modal, title="Abrir atendimento"):
    assunto = discord.ui.TextInput(
        label="Assunto",
        placeholder="Ex.: Erro ao iniciar o launcher",
        max_length=100,
        required=True,
    )
    descricao = discord.ui.TextInput(
        label="Descrição (opcional)",
        placeholder="Conte com detalhes o que está acontecendo.",
        style=discord.TextStyle.paragraph,
        max_length=1000,
        required=False,
    )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("Tickets")
        if cog is None:
            await interaction.response.send_message(embed=err("Sistema de tickets indisponível."), ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        await cog.create_ticket(interaction, str(self.assunto.value), str(self.descricao.value or ""))


class TicketButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"mm:ticket:(?P<action>close|claim):(?P<id>[0-9]+)",
):
    """Botões persistentes dentro do canal do ticket (funcionam após reiniciar o bot)."""

    def __init__(self, action: str, ticket_id: int) -> None:
        if action == "claim":
            button = discord.ui.Button(
                label="Reivindicar",
                emoji="🙋",
                style=discord.ButtonStyle.primary,
                custom_id=f"mm:ticket:claim:{ticket_id}",
            )
        else:
            button = discord.ui.Button(
                label="Fechar",
                emoji="🔒",
                style=discord.ButtonStyle.secondary,
                custom_id=f"mm:ticket:close:{ticket_id}",
            )
        super().__init__(button)
        self.action = action
        self.ticket_id = ticket_id

    @classmethod
    def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str], /) -> "TicketButton":
        return cls(match["action"], int(match["id"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("Tickets")
        if cog is None:
            await interaction.response.send_message(embed=err("Sistema de tickets indisponível."), ephemeral=True)
            return
        await cog.handle_ticket_action(interaction, self.action, self.ticket_id)


class TicketActionsView(discord.ui.View):
    """View enviada no canal do ticket com os botões de reivindicar e fechar."""

    def __init__(self, ticket_id: int) -> None:
        super().__init__(timeout=None)
        self.add_item(TicketButton("claim", ticket_id))
        self.add_item(TicketButton("close", ticket_id))


class TicketPanelView(discord.ui.View):
    """View persistente do painel público."""

    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(label="Abrir atendimento", emoji="🎫", style=discord.ButtonStyle.primary, custom_id="mm:ticket:open")
    async def open_ticket(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        cog = interaction.client.get_cog("Tickets")
        if cog is None or not isinstance(cog, Tickets):
            await interaction.response.send_message(embed=err("Sistema de tickets indisponível."), ephemeral=True)
            return
        await cog.handle_panel_open(interaction)


class ConfirmCloseView(discord.ui.View):
    def __init__(self, cog: "Tickets", ticket_id: int) -> None:
        super().__init__(timeout=60)
        self.cog = cog
        self.ticket_id = ticket_id

    @discord.ui.button(label="Confirmar fechamento", emoji="🔒", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.stop()
        await interaction.response.edit_message(embed=info("Fechando o atendimento…"), view=None)
        await self.cog.close_ticket(interaction, self.ticket_id)

    @discord.ui.button(label="Cancelar", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.stop()
        await interaction.response.edit_message(embed=info("Fechamento cancelado."), view=None)


class Tickets(commands.Cog):
    """Atendimento por tickets privados."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._closing: set[int] = set()

    async def cog_load(self) -> None:
        self.bot.add_view(TicketPanelView())
        self.bot.add_dynamic_items(TicketButton)

    # ─────────────────────────── Helpers ───────────────────────────
    def _ticket_category(self, guild: discord.Guild) -> discord.CategoryChannel | None:
        db = self.bot.db  # type: ignore[attr-defined]
        cat_id = db.get_int("ticket_category_id", 0)
        if cat_id:
            cat = guild.get_channel(cat_id)
            if isinstance(cat, discord.CategoryChannel):
                return cat
        return discord.utils.get(guild.categories, name=TICKET_CATEGORY_NAME)

    async def _ensure_ticket_category(self, guild: discord.Guild) -> discord.CategoryChannel:
        category = self._ticket_category(guild)
        if category is not None:
            return category
        overwrites: dict[discord.abc.Snowflake, discord.PermissionOverwrite] = {
            guild.default_role: _pw(view_channel=False, send_messages=False),
        }
        if guild.me is not None:
            overwrites[guild.me] = _pw(
                view_channel=True, send_messages=True, manage_channels=True,
                read_message_history=True, embed_links=True, attach_files=True,
            )
        category = await guild.create_category(
            name=TICKET_CATEGORY_NAME, overwrites=overwrites, reason="Categoria de tickets do MildManager"
        )
        self.bot.db.set_setting("ticket_category_id", category.id)  # type: ignore[attr-defined]
        return category

    # ─────────────────────────── Painel ───────────────────────────
    async def handle_panel_open(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(embed=err("Use este botão dentro do servidor."), ephemeral=True)
            return
        db = self.bot.db  # type: ignore[attr-defined]
        existing = db.get_open_ticket_for_user(guild.id, interaction.user.id)
        if existing is not None:
            channel = guild.get_channel(existing["channel_id"])
            if channel is not None:
                await interaction.response.send_message(
                    embed=warn(f"Você já tem um atendimento aberto: {channel.mention}"),
                    ephemeral=True,
                )
                return
            # Ticket antigo cujo canal foi apagado: encerra o registro
            db.close_ticket(existing["id"], interaction.user.id)
        await interaction.response.send_modal(TicketModal())

    # ─────────────────────────── Abertura ───────────────────────────
    async def create_ticket(self, interaction: discord.Interaction, subject: str, description: str) -> None:
        guild = interaction.guild
        user = interaction.user
        if guild is None or not isinstance(user, discord.Member):
            await interaction.followup.send(embed=err("Use este comando dentro do servidor."), ephemeral=True)
            return
        db = self.bot.db  # type: ignore[attr-defined]

        existing = db.get_open_ticket_for_user(guild.id, user.id)
        if existing is not None:
            channel = guild.get_channel(existing["channel_id"])
            if channel is not None:
                await interaction.followup.send(
                    embed=warn(f"Você já tem um atendimento aberto: {channel.mention}"), ephemeral=True
                )
                return
            db.close_ticket(existing["id"], user.id)

        if guild.me is None or not guild.me.guild_permissions.manage_channels:
            await interaction.followup.send(
                embed=err("Não tenho permissão para criar canais. Peça a um administrador para me dar **Gerenciar Canais**."),
                ephemeral=True,
            )
            return

        try:
            category = await self._ensure_ticket_category(guild)
        except discord.HTTPException as exc:
            log.exception("Falha ao criar categoria de tickets")
            await interaction.followup.send(embed=err(f"Não foi possível criar a categoria de tickets.\n`{exc}`"), ephemeral=True)
            return

        support_role = find_role(guild, db.get_int("support_role_id", 0), SUPPORT)
        mod_role = find_role(guild, db.get_int("moderator_role_id", 0), MODERATOR)

        overwrites: dict[discord.abc.Snowflake, discord.PermissionOverwrite] = {
            guild.default_role: _pw(view_channel=False, send_messages=False, create_public_threads=False),
            user: _pw(
                view_channel=True, send_messages=True, attach_files=True,
                embed_links=True, read_message_history=True, add_reactions=True,
            ),
        }
        for role in (support_role, mod_role):
            if role is not None and role not in overwrites:
                overwrites[role] = _pw(
                    view_channel=True, send_messages=True, attach_files=True, embed_links=True,
                    read_message_history=True, manage_messages=True,
                )
        if guild.me is not None:
            overwrites[guild.me] = _pw(
                view_channel=True, send_messages=True, manage_channels=True,
                read_message_history=True, embed_links=True, attach_files=True,
            )

        clean = re.sub(r"[^a-z0-9-]+", "-", user.name.lower()).strip("-") or "usuario"
        try:
            channel = await guild.create_text_channel(
                name=f"ticket-{clean}"[:95],
                category=category,
                overwrites=overwrites,
                reason=f"Ticket aberto por {user} ({user.id})",
            )
        except discord.HTTPException as exc:
            log.exception("Falha ao criar canal do ticket")
            await interaction.followup.send(embed=err(f"Não foi possível criar o canal do ticket.\n`{exc}`"), ephemeral=True)
            return

        ticket_id = db.create_ticket(guild.id, channel.id, user.id, subject[:200])
        try:
            await channel.edit(topic=f"Ticket #{ticket_id} • {user} • {subject[:180]}")
        except discord.HTTPException:
            pass

        embed = ticket_embed(ticket_id, user, subject, None, description[:1000])
        try:
            await channel.send(
                content=f"{user.mention} {support_role.mention if support_role else ''}".strip(),
                embed=embed,
                view=TicketActionsView(ticket_id),
                allowed_mentions=discord.AllowedMentions(users=True, roles=False, everyone=False),
            )
        except discord.HTTPException:
            log.exception("Falha ao enviar mensagem inicial do ticket")

        await interaction.followup.send(
            embed=ok(f"Seu atendimento foi aberto: {channel.mention}\nTicket **#{ticket_id}**."),
            ephemeral=True,
        )
        await send_log(
            self.bot,
            guild,
            "Ticket aberto",
            description=f"Ticket **#{ticket_id}** aberto por {user.mention}.",
            fields=[
                ("Canal", channel.mention, True),
                ("Usuário", f"{user}\n`{user.id}`", True),
                ("Assunto", subject[:1000], False),
            ],
        )

    # ─────────────────────────── Ações ───────────────────────────
    async def handle_ticket_action(self, interaction: discord.Interaction, action: str, ticket_id: int) -> None:
        if action == "claim":
            await self._claim(interaction, ticket_id)
        elif action == "close":
            await self._request_close(interaction, ticket_id)

    async def _claim(self, interaction: discord.Interaction, ticket_id: int) -> None:
        guild = interaction.guild
        member = interaction.user
        db = self.bot.db  # type: ignore[attr-defined]
        ticket = db.get_ticket(ticket_id)
        if guild is None or ticket is None or not isinstance(member, discord.Member):
            await interaction.response.send_message(embed=err("Ticket não encontrado."), ephemeral=True)
            return
        if interaction.channel_id != ticket["channel_id"] or ticket["status"] != "open":
            await interaction.response.send_message(embed=err("Este ticket não está mais aberto."), ephemeral=True)
            return
        if not has_support_access(member, self.bot):
            await interaction.response.send_message(
                embed=err("Apenas a equipe de suporte pode reivindicar atendimentos."), ephemeral=True
            )
            return

        current = ticket["claimed_by"]
        if current == member.id:
            db.claim_ticket(ticket_id, None)
            await interaction.response.send_message(
                embed=info("Você liberou este atendimento. Ele voltou para a fila."), ephemeral=True
            )
            embed = ticket_embed(ticket_id, interaction.client.get_user(ticket["user_id"]) or member, ticket["subject"], None)
            if interaction.message is not None:
                try:
                    await interaction.message.edit(embed=embed, view=TicketActionsView(ticket_id))
                except discord.HTTPException:
                    pass
            return
        if current is not None:
            await interaction.response.send_message(
                embed=warn(f"Este atendimento já foi reivindicado por <@{current}>."), ephemeral=True
            )
            return

        db.claim_ticket(ticket_id, member.id)
        await interaction.response.send_message(
            embed=ok("Atendimento reivindicado por você. Boa resolução!"), ephemeral=True
        )
        author = interaction.client.get_user(ticket["user_id"]) or member
        embed = ticket_embed(ticket_id, author, ticket["subject"], member.id)
        if interaction.message is not None:
            try:
                await interaction.message.edit(embed=embed, view=TicketActionsView(ticket_id))
            except discord.HTTPException:
                pass
        await send_log(
            self.bot,
            guild,
            "Ticket reivindicado",
            description=f"Ticket **#{ticket_id}** reivindicado por {member.mention}.",
            fields=[("Canal", f"<#{ticket['channel_id']}>", True)],
        )

    async def _request_close(self, interaction: discord.Interaction, ticket_id: int) -> None:
        guild = interaction.guild
        member = interaction.user
        db = self.bot.db  # type: ignore[attr-defined]
        ticket = db.get_ticket(ticket_id)
        if guild is None or ticket is None or not isinstance(member, discord.Member):
            await interaction.response.send_message(embed=err("Ticket não encontrado."), ephemeral=True)
            return
        if interaction.channel_id != ticket["channel_id"] or ticket["status"] != "open":
            await interaction.response.send_message(embed=err("Este ticket não está mais aberto."), ephemeral=True)
            return
        if ticket_id in self._closing:
            await interaction.response.send_message(embed=info("Este ticket já está sendo fechado."), ephemeral=True)
            return
        if member.id != ticket["user_id"] and not has_support_access(member, self.bot):
            await interaction.response.send_message(
                embed=err("Apenas o autor do ticket ou a equipe pode fechá-lo."), ephemeral=True
            )
            return
        await interaction.response.send_message(
            embed=warn("Deseja realmente fechar este atendimento? O canal será apagado e o histórico ficará salvo."),
            view=ConfirmCloseView(self, ticket_id),
            ephemeral=True,
        )

    # ─────────────────────────── Fechamento ───────────────────────────
    async def close_ticket(self, interaction: discord.Interaction, ticket_id: int) -> None:
        guild = interaction.guild
        db = self.bot.db  # type: ignore[attr-defined]
        ticket = db.get_ticket(ticket_id)
        if guild is None or ticket is None or ticket["status"] != "open":
            await self._safe_followup(interaction, err("Ticket não encontrado ou já fechado."))
            return
        if ticket_id in self._closing:
            await self._safe_followup(interaction, info("Este ticket já está sendo fechado."))
            return
        channel = guild.get_channel(ticket["channel_id"])
        if not isinstance(channel, discord.TextChannel):
            db.close_ticket(ticket_id, interaction.user.id)
            await self._safe_followup(interaction, info("O canal do ticket já não existe. Registro encerrado."))
            return

        self._closing.add(ticket_id)
        transcript_path = ""
        try:
            try:
                await channel.send(embed=ok("Atendimento encerrado. Salvando o histórico e apagando o canal em instantes…"))
            except discord.HTTPException:
                pass
            transcript_path = await self._build_transcript(channel, ticket_id, ticket)
            db.close_ticket(ticket_id, interaction.user.id, transcript_path)
            file = None
            if transcript_path and Path(transcript_path).is_file():
                try:
                    file = discord.File(transcript_path, filename=Path(transcript_path).name)
                except OSError:
                    file = None
            await send_log(
                self.bot,
                guild,
                "Ticket fechado",
                description=f"Ticket **#{ticket_id}** fechado por {interaction.user.mention}.",
                fields=[
                    ("Canal", f"#{channel.name}", True),
                    ("Aberto por", f"<@{ticket['user_id']}>", True),
                    ("Assunto", ticket["subject"][:1000], False),
                    ("Histórico", "Salvo em anexo e em `data/transcripts`." if file else "Não foi possível anexar o histórico.", False),
                ],
                file=file,
            )
            await self._safe_followup(interaction, ok(f"Ticket **#{ticket_id}** fechado e histórico salvo."))
            await asyncio.sleep(3)
            try:
                await channel.delete(reason=f"Ticket #{ticket_id} fechado por {interaction.user} ({interaction.user.id})")
            except discord.HTTPException:
                log.warning("Não foi possível apagar o canal do ticket #%s", ticket_id)
        finally:
            self._closing.discard(ticket_id)

    async def _safe_followup(self, interaction: discord.Interaction, embed: discord.Embed) -> None:
        try:
            if interaction.response.is_done():
                await interaction.followup.send(embed=embed, ephemeral=True)
            else:
                await interaction.response.send_message(embed=embed, ephemeral=True)
        except discord.HTTPException:
            pass

    async def _build_transcript(self, channel: discord.TextChannel, ticket_id: int, ticket: "object") -> str:
        """Gera um histórico em HTML com as mensagens do ticket."""
        messages: list[dict[str, str]] = []
        try:
            async for msg in channel.history(limit=2000, oldest_first=True):
                attachments = ", ".join(a.url for a in msg.attachments)
                messages.append(
                    {
                        "author": f"{msg.author} ({msg.author.id})",
                        "avatar": str(msg.author.display_avatar.url),
                        "time": msg.created_at.astimezone(timezone.utc).strftime("%d/%m/%Y %H:%M:%S UTC"),
                        "content": msg.content or ("" if not msg.embeds else "[embed]"),
                        "attachments": attachments,
                    }
                )
        except discord.HTTPException:
            log.exception("Falha ao ler o histórico do ticket #%s", ticket_id)

        rows = []
        for m in messages:
            extra = f'<div class="att"><a href="{html.escape(m["attachments"])}">anexo</a></div>' if m["attachments"] else ""
            rows.append(
                f'<div class="msg"><img src="{html.escape(m["avatar"])}" alt="">'
                f'<div><b>{html.escape(m["author"])}</b> <span>{html.escape(m["time"])}</span>'
                f'<p>{html.escape(m["content"]).replace(chr(10), "<br>")}</p>{extra}</div></div>'
            )
        # O autor do embed de abertura entra como registro
        doc = f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<title>Ticket #{ticket_id} — Mild Launcher</title>
<style>
body{{background:#0b0b0b;color:#f2f2f2;font-family:Segoe UI,Arial,sans-serif;margin:0;padding:32px}}
h1{{font-size:22px;margin:0 0 8px}} .meta{{color:#a0a0a0;margin-bottom:24px;font-size:14px}}
.msg{{display:flex;gap:12px;padding:10px 0;border-bottom:1px solid #222}}
.msg img{{width:36px;height:36px;border-radius:50%}} .msg span{{color:#8a8a8a;font-size:12px}}
.msg p{{margin:4px 0 0;white-space:normal}} .att a{{color:#fff}}
</style></head><body>
<h1>Ticket #{ticket_id}</h1>
<div class="meta">Assunto: {html.escape(str(ticket["subject"]))} • Aberto por: {ticket["user_id"]} • Gerado em {datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M UTC")}</div>
{''.join(rows) or '<p>Nenhuma mensagem registrada.</p>'}
</body></html>"""
        try:
            TRANSCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
            path = TRANSCRIPTS_DIR / f"ticket-{ticket_id}.html"
            path.write_text(doc, encoding="utf-8")
            return str(path)
        except OSError:
            log.exception("Falha ao salvar transcript do ticket #%s", ticket_id)
            return ""

    # ─────────────────────────── Comando /ticket painel ───────────────────────────
    ticket = app_commands.Group(name="ticket", description="Sistema de atendimento por tickets.")

    @ticket.command(name="painel", description="Envia o painel de atendimento com o botão de abrir ticket.")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.describe(canal="Canal onde o painel será enviado (padrão: canal atual)")
    async def ticket_painel(self, interaction: discord.Interaction, canal: discord.TextChannel | None = None) -> None:
        await self._send_panel(interaction, canal)

    async def _send_panel(self, interaction: discord.Interaction, canal: discord.TextChannel | None) -> None:
        guild = interaction.guild
        member = interaction.user
        if guild is None or not isinstance(member, discord.Member):
            await interaction.response.send_message(embed=err("Use este comando dentro do servidor."), ephemeral=True)
            return
        if not (has_support_access(member, self.bot)):
            await interaction.response.send_message(
                embed=err("Apenas a equipe autorizada pode enviar o painel de tickets."), ephemeral=True
            )
            return
        target = canal or interaction.channel
        if not isinstance(target, discord.TextChannel):
            await interaction.response.send_message(embed=err("Escolha um canal de texto."), ephemeral=True)
            return
        try:
            await target.send(embed=panel_embed(), view=TicketPanelView())
        except discord.HTTPException as exc:
            await interaction.response.send_message(
                embed=err(f"Não consegui enviar o painel em {target.mention}.\n`{exc}`"), ephemeral=True
            )
            return
        await interaction.response.send_message(
            embed=ok(f"Painel de atendimento enviado em {target.mention}."), ephemeral=True
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Tickets(bot))

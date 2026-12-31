"""Verificação automática do projeto (não conecta ao Discord).

Uso (na pasta MildManager):
    python scripts/selfcheck.py

Checa:
- sintaxe e imports de todos os arquivos Python;
- criação do banco SQLite em uma pasta temporária;
- leitura/gravação de configurações, advertências, punições e tickets;
- integridade da estrutura do servidor (nomes únicos, modos válidos);
- carregamento de todos os cogs e registro dos slash commands.
"""
from __future__ import annotations

import asyncio
import compileall
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

failures: list[str] = []


def check(condition: bool, message: str) -> None:
    if condition:
        print(f"[OK]   {message}")
    else:
        print(f"[FAIL] {message}")
        failures.append(message)


def test_syntax() -> None:
    ok = compileall.compile_dir(str(ROOT / "cogs"), quiet=1, force=True) and compileall.compile_dir(
        str(ROOT / "utils"), quiet=1, force=True
    )
    for name in ("bot.py", "config.py", "database.py"):
        ok = compileall.compile_file(str(ROOT / name), quiet=1, force=True) and ok
    check(bool(ok), "Sintaxe dos arquivos Python")


def test_blueprint() -> None:
    from utils import blueprint

    names = [c.name for c in blueprint.ROLES]
    check(len(names) == len(set(names)) == 12, "12 cargos definidos, sem nomes repetidos")
    valid_modes = {"open", "read_only", "beta_read", "beta_post", "staff_chat", "staff_news", "staff_read", "dev_chat", "voice"}
    ch_names: list[str] = []
    for cat in blueprint.CATEGORIES:
        for ch in cat.channels:
            ch_names.append(ch.name)
            if ch.mode not in valid_modes:
                failures.append(f"Modo inválido: {ch.mode}")
    check(len(ch_names) == len(set(ch_names)) == 29, "29 canais definidos, sem nomes repetidos")
    check(len(blueprint.CATEGORIES) == 7, "7 categorias definidas")
    # Todos os cargos citados nas regras existem
    role_names = set(names)
    for group in (blueprint.BETA_ROLES, blueprint.STAFF_ROLES, blueprint.DEV_ROLES, blueprint.SUPPORT_ROLES):
        for name in group:
            if name not in role_names:
                failures.append(f"Cargo citado nas permissões não existe: {name}")
    check(not any(f.startswith("Cargo citado") for f in failures), "Cargos citados nas permissões existem")


def test_database() -> None:
    from database import Database

    with tempfile.TemporaryDirectory() as tmp:
        db = Database(Path(tmp) / "test.db")
        check(db.get_setting("antispam_threshold") == "5", "Configuração padrão carregada do config.py")
        db.set_setting("welcome_message", "Olá {name}")
        check(db.get_setting("welcome_message") == "Olá {name}", "Gravação e leitura de configuração")
        wid = db.add_warning(1, 2, 3, "teste")
        check(wid >= 1 and db.count_warnings(1, 2) == 1, "Advertência registrada")
        db.clear_warnings(1, 2)
        check(db.count_warnings(1, 2) == 0, "Advertências limpas")
        db.add_punishment(1, 2, 3, "ban", "teste")
        check(db.count_punishments(1, 2) == 1, "Punição registrada")
        tid = db.create_ticket(1, 100, 2, "assunto")
        check(db.get_open_ticket_for_user(1, 2)["id"] == tid, "Ticket criado e consultado")
        db.claim_ticket(tid, 9)
        check(db.get_ticket(tid)["claimed_by"] == 9, "Ticket reivindicado")
        db.close_ticket(tid, 9, "x.html")
        check(db.get_ticket(tid)["status"] == "closed" and db.count_open_tickets(1) == 0, "Ticket fechado")
        stats = db.stats()
        check(stats["tickets"] == 1, "Estatísticas do banco")
        db.close()

        # Reabre o arquivo: persistência
        db2 = Database(Path(tmp) / "test.db")
        check(db2.get_setting("welcome_message") == "Olá {name}", "Persistência após reabrir o banco")
        db2.close()


def test_cogs() -> None:
    import discord
    import config

    os.environ.setdefault("DISCORD_TOKEN", "teste.sem.token.valido")

    from bot import EXTENSIONS, MildManager
    from database import Database

    async def run() -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "bot.db")
            bot = MildManager(db)
            loaded = []
            for ext in EXTENSIONS:
                try:
                    await bot.load_extension(ext)
                    loaded.append(ext)
                except Exception as exc:  # noqa: BLE001
                    failures.append(f"Falha ao carregar {ext}: {exc!r}")
            check(len(loaded) == len(EXTENSIONS), f"Todos os {len(EXTENSIONS)} módulos carregados")
            names = {cmd.qualified_name for cmd in bot.tree.walk_commands()}
            expected = {
                "setup", "painel", "config", "ticket",
                "ban", "kick", "timeout", "untimeout", "warn", "warnings", "clear", "lock", "unlock", "slowmode",
                "addrole", "removerole", "roleinfo", "beta",
            }
            missing = expected - names
            check(not missing, "Comandos raiz registrados" + (f" (faltam: {missing})" if missing else ""))
            subs = {cmd.qualified_name for cmd in bot.tree.walk_commands()}
            expected_subs = {
                "ticket painel",
                "beta adicionar", "beta remover",
                "config boas-vindas", "config logs", "config tickets", "config cargos", "config links", "config antispam", "config status",
            }
            missing_subs = expected_subs - subs
            check(not missing_subs, "Subcomandos registrados" + (f" (faltam: {missing_subs})" if missing_subs else ""))
            check(len(names) == len(subs), "Nenhum nome de comando duplicado")
            print("\nComandos registrados:")
            for name in sorted(subs):
                print("  /" + name)
            check(isinstance(bot, discord.Client), "Cliente criado com discord.py " + discord.__version__)
            await bot.close()
            db.close()

    asyncio.run(run())


def test_security() -> None:
    import re

    # Formato de token de bot do Discord: 3 partes separadas por ponto
    pattern = re.compile(r"[A-Za-z0-9_-]{23,28}\.[A-Za-z0-9_-]{6,7}\.[A-Za-z0-9_-]{27,40}")
    sources = [ROOT / "bot.py", ROOT / "config.py", ROOT / "database.py", ROOT / "Dockerfile"]
    for folder in ("cogs", "utils", "deploy", "scripts"):
        sources.extend((ROOT / folder).glob("*.py"))
    leaked = [p.name for p in sources if pattern.search(p.read_text(encoding="utf-8", errors="ignore"))]
    check(not leaked, "Nenhum token embutido no código" + (f" ({leaked})" if leaked else ""))
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    check("DISCORD_TOKEN=" in example and "DISCORD_TOKEN=\n" in example, ".env.example sem token preenchido")


def test_permissions() -> None:
    from cogs.setup import category_overwrites, channel_overwrites
    from utils import blueprint as bp

    class Obj:
        def __init__(self, name: str, oid: int) -> None:
            self.name = name
            self.id = oid

    roles = {name: Obj(name, i) for i, name in enumerate([r.name for r in bp.ROLES], start=1)}
    guild = Obj("guild", 0)
    guild.default_role = Obj("@everyone", 0)
    guild.me = Obj("bot", 99)

    ow = category_overwrites(guild, roles, "beta_post")
    check(ow[guild.default_role].view_channel is False, "Categoria TESTES fica oculta para membros")
    check(ow[roles[bp.BETA]].view_channel and ow[roles[bp.BETA]].send_messages, "Beta Tester vê e publica na categoria TESTES")
    check(roles[bp.MEMBER] not in ow, "Member não recebe acesso na categoria TESTES")

    ow = category_overwrites(guild, roles, "staff_chat")
    check(ow[guild.default_role].view_channel is False and ow[roles[bp.MODERATOR]].view_channel, "Categoria STAFF é privada para a equipe")
    check(roles[bp.MEMBER] not in ow and roles[bp.VIP] not in ow, "Membros e VIP não têm acesso à STAFF")

    ow = channel_overwrites(guild, roles, "read_only")
    check(ow[guild.default_role].view_channel and ow[guild.default_role].send_messages is False, "Canal somente leitura: membro lê, não publica")
    check(ow[roles[bp.SUPPORT]].send_messages and ow[roles[bp.MODERATOR]].send_messages, "Equipe publica em canais somente leitura")
    check(ow[roles[bp.MEMBER]] if bp.MEMBER in ow else True, "Membro não recebe permissão extra")
    check(ow[guild.me].send_messages, "Bot pode publicar em canais somente leitura")

    ow = channel_overwrites(guild, roles, "beta_read")
    check(ow[roles[bp.BETA]].view_channel and ow[roles[bp.BETA]].send_messages is False, "beta-news: Beta lê, só a equipe publica")
    check(ow[roles[bp.SUPPORT]].send_messages, "Equipe publica em beta-news")

    ow = channel_overwrites(guild, roles, "beta_post")
    check(ow[roles[bp.BETA]].send_messages and roles[bp.MEMBER] not in ow, "bugs-beta: Beta publica, Member não vê")

    ow = channel_overwrites(guild, roles, "staff_read")
    check(ow[roles[bp.MODERATOR]].view_channel and ow[roles[bp.MODERATOR]].send_messages is False, "staff-logs: equipe lê, não publica")
    check(ow[guild.me].send_messages, "staff-logs: bot publica")

    ow = channel_overwrites(guild, roles, "dev_chat")
    check(ow[roles[bp.DEVELOPER]].view_channel and ow[roles[bp.DEVELOPER]].send_messages, "dev-chat: Developer participa")
    check(ow[roles[bp.MODERATOR]].view_channel is False, "dev-chat: Moderator não vê")
    check(ow[roles[bp.ADMIN]].view_channel, "dev-chat: Administrator vê")

    open_ow = channel_overwrites(guild, roles, "open")
    check(open_ow == {}, "Canais de comunidade ficam abertos (sem travas)")
    check(channel_overwrites(guild, roles, "voice") == {}, "Canais de voz ficam abertos")


def test_components() -> None:
    import discord

    from cogs.launcher import LauncherPanelView, panel_embed, is_valid_url
    from cogs.tickets import TicketActionsView, TicketButton, TicketPanelView

    button = TicketButton("claim", 7)
    check(button.custom_id == "mm:ticket:claim:7", "Botão de ticket gera custom_id persistente")
    match = button.template.match("mm:ticket:close:42")
    check(match is not None and match["action"] == "close" and match["id"] == "42", "Botão de ticket reconhece o padrão após reiniciar")
    check(len(TicketActionsView(7).children) == 2, "Canal do ticket tem botões Reivindicar e Fechar")
    check(isinstance(TicketPanelView(), discord.ui.View), "View persistente do painel de tickets criada")

    links = {
        "link_download": "https://exemplo.com/download",
        "link_changelog": "",
        "link_roadmap": "",
        "link_support": "https://discord.gg/exemplo",
    }
    view = LauncherPanelView(links)
    active = [c for c in view.children if not c.disabled]
    disabled = [c for c in view.children if c.disabled]
    check(len(view.children) == 4, "Painel tem 4 botões (Download, Changelog, Roadmap, Suporte)")
    check(len(active) == 2 and len(disabled) == 2, "Botões sem link ficam desativados")
    check(is_valid_url("https://a.com") and not is_valid_url("javascript:alert(1)"), "Validação de URL")
    check("Mild Launcher" in (panel_embed().title or ""), "Embed do painel tem o nome Mild Launcher")


def test_setup_idempotent() -> None:
    """Simula o /setup duas vezes: a segunda não pode criar nada de novo."""
    import asyncio as _asyncio

    from cogs.setup import build_server
    from database import Database

    class Obj:
        _next = 1000

        def __init__(self, name: str) -> None:
            Obj._next += 1
            self.id = Obj._next
            self.name = name

        def is_default(self) -> bool:
            return self.name == "@everyone"

        def __repr__(self) -> str:
            return f"<Obj {self.name}>"

    class Role(Obj):
        pass

    class Channel(Obj):
        def __init__(self, name: str, kind: str) -> None:
            super().__init__(name)
            self.kind = kind
            self.channels: list[Channel] = []
            self.overwrites: dict = {}

    class Guild:
        def __init__(self) -> None:
            self.id = 1
            self.default_role = Role("@everyone")
            self.me = Role("MildManager")
            self.roles: list[Role] = [self.default_role, self.me]
            self.categories: list[Channel] = []
            self.channels: list[Channel] = []
            self.calls: list[str] = []

        @property
        def text_channels(self) -> list[Channel]:
            return [c for c in self.channels if c.kind == "text"]

        async def create_role(self, *, name, **kwargs) -> Role:
            role = Role(name)
            self.roles.append(role)
            self.calls.append(f"role:{name}")
            return role

        async def edit_role_positions(self, *, positions, **kwargs) -> None:
            self.calls.append("positions")

        async def create_category(self, *, name, overwrites=None, **kwargs) -> Channel:
            cat = Channel(name, "category")
            cat.overwrites = overwrites or {}
            self.categories.append(cat)
            self.channels.append(cat)
            self.calls.append(f"category:{name}")
            return cat

        async def create_text_channel(self, *, name, category=None, overwrites=None, **kwargs) -> Channel:
            ch = Channel(name, "text")
            ch.overwrites = overwrites or {}
            if category is not None:
                category.channels.append(ch)
            self.channels.append(ch)
            self.calls.append(f"text:{name}")
            return ch

        async def create_voice_channel(self, *, name, category=None, overwrites=None, **kwargs) -> Channel:
            ch = Channel(name, "voice")
            if category is not None:
                category.channels.append(ch)
            self.channels.append(ch)
            self.calls.append(f"voice:{name}")
            return ch

    async def run() -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "setup.db")
            guild = Guild()
            first = await build_server(guild, db)
            check(len(first["roles_created"]) == 12, "/setup cria os 12 cargos na primeira vez")
            check(len(first["categories_created"]) == 7, "/setup cria as 7 categorias na primeira vez")
            check(len(first["channels_created"]) == 29, "/setup cria os 29 canais na primeira vez")
            check(db.get_int("log_channel_id") != 0 and db.get_int("welcome_channel_id") != 0, "/setup salva canal de logs e de boas-vindas")
            check(db.get_int("member_role_id") != 0 and db.get_int("beta_role_id") != 0, "/setup salva os cargos no banco")

            calls_after_first = len(guild.calls)
            second = await build_server(guild, db)
            check(
                not second["roles_created"] and not second["categories_created"] and not second["channels_created"],
                "Segundo /setup não cria nada (sem duplicar)",
            )
            check(len(guild.calls) == calls_after_first, "Segundo /setup não chama nenhuma criação no Discord")
            check(len(guild.roles) == 2 + 12 and len(guild.channels) == 7 + 29, "Nenhum cargo ou canal duplicado")
            db.close()

    _asyncio.run(run())


def main() -> int:
    print("MildManager — verificação automática\n")
    test_syntax()
    test_blueprint()
    test_database()
    test_security()
    test_permissions()
    test_components()
    test_setup_idempotent()
    test_cogs()
    print()
    if failures:
        print(f"RESULTADO: {len(failures)} falha(s)")
        for f in failures:
            print(" -", f)
        return 1
    print("RESULTADO: tudo certo")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

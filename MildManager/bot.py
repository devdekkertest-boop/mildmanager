"""MildManager — bot oficial do Mild Launcher.

Inicializa o banco, carrega os módulos, sincroniza os slash commands e
conecta ao Discord. Reconexões são feitas automaticamente pelo discord.py.
"""
from __future__ import annotations

import logging
import logging.handlers
import sys
import traceback

import discord
from discord import app_commands
from discord.ext import commands

import config
from database import Database
from utils.audit import send_error_log
from utils.embeds import err

EXTENSIONS = [
    "cogs.setup",
    "cogs.welcome",
    "cogs.tickets",
    "cogs.moderation",
    "cogs.roles",
    "cogs.launcher",
    "cogs.logs",
    "cogs.configuration",
]

log = logging.getLogger("mildmanager")


class SecretFilter(logging.Filter):
    """Garante que o token nunca apareça nos logs."""

    def __init__(self, secret: str) -> None:
        super().__init__()
        self.secret = secret

    def filter(self, record: logging.LogRecord) -> bool:
        if self.secret:
            try:
                message = record.getMessage()
            except Exception:  # pragma: no cover - mensagem malformada
                return True
            if self.secret in message:
                record.msg = message.replace(self.secret, "***")
                record.args = None
            for key, value in list(record.__dict__.items()):
                if isinstance(value, str) and self.secret in value:
                    record.__dict__[key] = value.replace(self.secret, "***")
        return True


def setup_logging() -> None:
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s | %(levelname)-8s | %(name)s | %(message)s", "%Y-%m-%d %H:%M:%S")

    root = logging.getLogger()
    root.setLevel(getattr(logging, config.LOG_LEVEL, logging.INFO))
    for handler in list(root.handlers):
        root.removeHandler(handler)

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(fmt)
    file_handler = logging.handlers.RotatingFileHandler(
        config.LOG_DIR / "bot.log", maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    secret = SecretFilter(config.DISCORD_TOKEN)
    for handler in (console, file_handler):
        handler.addFilter(secret)
        root.addHandler(handler)

    logging.getLogger("discord.http").setLevel(logging.WARNING)


class MildManager(commands.Bot):
    """Cliente do bot."""

    def __init__(self, db: Database) -> None:
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True
        intents.moderation = True
        intents.guilds = True
        intents.messages = True
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
            help_command=None,
            allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True, replied_user=False),
        )
        self.db = db
        self._ready_logged = False

    async def setup_hook(self) -> None:
        for extension in EXTENSIONS:
            await self.load_extension(extension)
            log.info("Módulo carregado: %s", extension)

        self.tree.on_error = self.on_tree_error  # type: ignore[method-assign]

        try:
            if config.GUILD_ID:
                guild = discord.Object(id=config.GUILD_ID)
                self.tree.copy_global_to(guild=guild)
                synced = await self.tree.sync(guild=guild)
                log.info("Comandos sincronizados no servidor %s: %d", config.GUILD_ID, len(synced))
            else:
                synced = await self.tree.sync()
                log.info("Comandos sincronizados globalmente: %d", len(synced))
        except discord.HTTPException:
            log.exception("Falha ao sincronizar os slash commands")

    async def on_ready(self) -> None:
        if not self._ready_logged:
            self._ready_logged = True
            log.info("Conectado como %s (ID %s). Servidores: %d", self.user, self.user.id if self.user else "?", len(self.guilds))
        try:
            await self.change_presence(
                status=discord.Status.online,
                activity=discord.Activity(type=discord.ActivityType.watching, name=config.SERVER_NAME),
            )
        except discord.HTTPException:
            pass

    async def on_resumed(self) -> None:
        log.info("Sessão retomada com o Discord.")

    async def on_disconnect(self) -> None:
        log.warning("Desconectado do Discord. Tentando reconectar automaticamente…")

    async def on_tree_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        original: BaseException = error
        if isinstance(error, app_commands.CommandInvokeError):
            original = error.original

        if isinstance(error, app_commands.MissingPermissions):
            message = "Você não tem permissão para usar este comando."
        elif isinstance(error, app_commands.CheckFailure):
            message = "Você não pode usar este comando aqui."
        elif isinstance(error, app_commands.CommandOnCooldown):
            message = f"Aguarde {error.retry_after:.0f}s para usar este comando novamente."
        elif isinstance(original, discord.Forbidden):
            message = "O Discord negou a ação. Verifique minhas permissões e a hierarquia de cargos."
        else:
            log.error("Erro no comando /%s: %s", getattr(interaction.command, "qualified_name", "?"), "".join(traceback.format_exception(type(original), original, original.__traceback__)))
            message = "Ocorreu um erro inesperado ao executar o comando. A equipe foi avisada."
            await send_error_log(
                self,
                interaction.guild,
                f"/{getattr(interaction.command, 'qualified_name', '?')}",
                f"{type(original).__name__}: {original}",
            )
            message = "Ocorreu um erro inesperado ao executar o comando. A equipe foi avisada."

        try:
            if interaction.response.is_done():
                await interaction.followup.send(embed=err(message), ephemeral=True)
            else:
                await interaction.response.send_message(embed=err(message), ephemeral=True)
        except discord.HTTPException:
            pass


def main() -> None:
    setup_logging()
    token = config.DISCORD_TOKEN
    if not token:
        log.critical(
            "DISCORD_TOKEN não está definido. Copie .env.example para .env e preencha o token do bot."
        )
        sys.exit(1)
    if " " in token or token.startswith("Bot "):
        log.critical("DISCORD_TOKEN inválido: use apenas o token, sem 'Bot ' e sem espaços.")
        sys.exit(1)

    db = Database(config.DB_PATH)
    log.info("Banco de dados pronto em %s", config.DB_PATH)
    bot = MildManager(db)
    try:
        bot.run(token, log_handler=None, reconnect=True)
    except discord.LoginFailure:
        log.critical("Token inválido ou revogado. Gere um novo token no Discord Developer Portal.")
        sys.exit(1)
    except KeyboardInterrupt:
        log.info("Encerrando por pedido do usuário.")
    except Exception:
        log.exception("Falha fatal durante a execução do bot.")
        sys.exit(1)
    finally:
        try:
            db.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()

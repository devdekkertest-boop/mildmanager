"""Configuração central do MildManager.

Carrega variáveis de ambiente do arquivo .env e define constantes de
identidade visual, caminhos e valores padrão das configurações.
Nenhum token é definido aqui: ele vem sempre de DISCORD_TOKEN.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def env(name: str, default: str = "") -> str:
    """Lê uma variável de ambiente e remove espaços nas pontas."""
    return (os.getenv(name) or default).strip()


def env_int(name: str, default: int = 0) -> int:
    """Lê um inteiro do ambiente; usa o padrão quando inválido ou ausente."""
    raw = env(name)
    try:
        return int(raw) if raw else default
    except ValueError:
        return default


# ─────────────────────────── Identidade ───────────────────────────
BOT_NAME = "MildManager"
SERVER_NAME = "Mild Launcher"
FOOTER_TEXT = f"{BOT_NAME} • {SERVER_NAME}"

# Paleta monocromática (preto e branco)
COLOR_PRIMARY = 0xF5F5F5   # branco suave
COLOR_SUCCESS = 0xFFFFFF   # branco
COLOR_WARNING = 0xBFBFBF   # cinza claro
COLOR_ERROR = 0x4A4A4A     # cinza escuro
COLOR_DARK = 0x111111      # preto

# ─────────────────────────── Ambiente ───────────────────────────
DISCORD_TOKEN = env("DISCORD_TOKEN")
# ID do servidor oficial. Se definido, os slash commands são sincronizados
# na hora (instantâneo). Se vazio, os comandos são sincronizados globalmente.
GUILD_ID = env_int("GUILD_ID", 0)
DB_PATH = Path(env("DB_PATH", str(BASE_DIR / "data" / "mildmanager.db")))
LOG_DIR = Path(env("LOG_DIR", str(BASE_DIR / "logs")))
TRANSCRIPTS_DIR = Path(env("TRANSCRIPTS_DIR", str(BASE_DIR / "data" / "transcripts")))
LOG_LEVEL = env("LOG_LEVEL", "INFO").upper()

# Links do painel: podem vir do .env e ser sobrescritos por /config links
ENV_LINKS = {
    "link_download": env("LINK_DOWNLOAD"),
    "link_changelog": env("LINK_CHANGELOG"),
    "link_roadmap": env("LINK_ROADMAP"),
    "link_support": env("LINK_SUPPORT"),
}

# ─────────────────────────── Nomes fixos ───────────────────────────
LOG_CHANNEL_NAME = "📋┆staff-logs"
WELCOME_CHANNEL_NAME = "👋┆boas-vindas"
TICKETS_CHANNEL_NAME = "🎫┆tickets"
TICKET_CATEGORY_NAME = "━━ 🎫・TICKETS"

# ─────────────────────────── Padrões (usados quando não há valor no banco) ───────────────────────────
DEFAULT_SETTINGS: dict[str, str] = {
    # Canais e cargos (IDs em texto; vazio = procurar pelo nome padrão)
    "welcome_channel_id": "",
    "log_channel_id": "",
    "member_role_id": "",
    "beta_role_id": "",
    "support_role_id": "",
    "moderator_role_id": "",
    "ticket_category_id": "",
    # Cargos autorizados a usar /addrole, /removerole e /beta (IDs separados por vírgula)
    "authorized_role_ids": "",
    # Mensagem de boas-vindas. Variáveis: {mention}, {name}, {server}, {count}
    "welcome_message": (
        "Seja bem-vindo(a), {mention}! Você entrou no servidor oficial do "
        "**{server}**. Leia o canal de regras e bom proveito."
    ),
    # Anti-spam
    "antispam_enabled": "1",
    "antispam_threshold": "5",     # máximo de mensagens...
    "antispam_window": "8",        # ...em X segundos
    "antispam_timeout": "600",     # tempo de punição em segundos
    # Links do painel (vazio = não configurado)
    **{k: "" for k in ENV_LINKS},
}

# Quantidade máxima de advertências exibidas em /warnings
WARNINGS_PAGE_SIZE = 10

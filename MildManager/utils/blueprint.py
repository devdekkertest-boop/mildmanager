"""Estrutura do servidor: cargos, categorias, canais e regras de permissão.

Este módulo é só dados. Quem cria a estrutura é o cog `cogs/setup.py`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# ─────────────────────────── Nomes dos cargos ───────────────────────────
OWNER = "👑 Owner"
COOWNER = "💎 Co-Owner"
DEVELOPER = "⚙️ Developer"
ADMIN = "🛡️ Administrator"
MODERATOR = "🔨 Moderator"
SUPPORT = "🎧 Support Team"
BETA = "🧪 Beta Tester"
EARLY = "🚀 Early Supporter"
VIP = "⭐ VIP"
BOTS = "🤖 Bots"
MEMBER = "👤 Member"
NEW = "🌱 New Member"

# Somente o dono do servidor pode atribuir estes cargos
PRIVILEGED_ROLES = frozenset({OWNER, COOWNER, DEVELOPER, ADMIN})
HIGH_STAFF = [OWNER, COOWNER, DEVELOPER, ADMIN]
STAFF_ROLES = HIGH_STAFF + [MODERATOR]
SUPPORT_ROLES = [SUPPORT, MODERATOR] + HIGH_STAFF
BETA_ROLES = [BETA] + SUPPORT_ROLES
DEV_ROLES = [OWNER, COOWNER, DEVELOPER, ADMIN]


@dataclass(frozen=True)
class RoleSpec:
    name: str
    color: int
    permissions: dict[str, bool] = field(default_factory=dict)
    hoist: bool = False


@dataclass(frozen=True)
class ChannelSpec:
    name: str
    kind: str  # "text" ou "voice"
    mode: str


@dataclass(frozen=True)
class CategorySpec:
    name: str
    mode: str
    channels: tuple[ChannelSpec, ...]


def _t(name: str, mode: str) -> ChannelSpec:
    return ChannelSpec(name, "text", mode)


def _v(name: str, mode: str = "voice") -> ChannelSpec:
    return ChannelSpec(name, "voice", mode)


# Ordem: do cargo mais alto para o mais baixo
ROLES: tuple[RoleSpec, ...] = (
    RoleSpec(OWNER, 0x0F0F0F, {"administrator": True}, hoist=True),
    RoleSpec(COOWNER, 0x1C1C1C, {"administrator": True}, hoist=True),
    RoleSpec(DEVELOPER, 0x2E2E2E, {"administrator": True}, hoist=True),
    RoleSpec(ADMIN, 0x3A3A3A, {"administrator": True}, hoist=True),
    RoleSpec(
        MODERATOR,
        0x4A4A4A,
        {
            "kick_members": True,
            "ban_members": True,
            "manage_messages": True,
            "moderate_members": True,
            "manage_nicknames": True,
            "read_message_history": True,
            "view_audit_log": True,
            "add_reactions": True,
        },
        hoist=True,
    ),
    RoleSpec(
        SUPPORT,
        0x5C5C5C,
        {
            "manage_messages": True,
            "read_message_history": True,
            "add_reactions": True,
        },
        hoist=True,
    ),
    RoleSpec(BETA, 0x6E6E6E),
    RoleSpec(EARLY, 0x808080),
    RoleSpec(VIP, 0x9A9A9A),
    RoleSpec(BOTS, 0xB0B0B0),
    RoleSpec(MEMBER, 0xD0D0D0),
    RoleSpec(NEW, 0xE8E8E8),
)

# Modos dos canais:
#   open        -> todos os membros visualizam e conversam
#   read_only   -> todos visualizam; só a equipe publica
#   beta_read   -> Beta Tester + equipe visualizam; só a equipe publica
#   beta_post   -> Beta Tester + equipe visualizam e publicam
#   staff_chat  -> categoria STAFF: só a equipe visualiza e conversa
#   staff_read  -> só a equipe visualiza; só o bot publica (logs/anúncios internos)
#   dev_chat    -> apenas Developer, Co-Owner, Owner e Administrator
#   voice       -> canal de voz liberado para todos
CATEGORIES: tuple[CategorySpec, ...] = (
    CategorySpec(
        "━━ 🏠・INÍCIO",
        "public",
        (
            _t("👋┆boas-vindas", "read_only"),
            _t("📜┆regras", "read_only"),
            _t("📢┆anúncios", "read_only"),
            _t("📌┆informações", "read_only"),
        ),
    ),
    CategorySpec(
        "━━ 💻・MILD LAUNCHER",
        "public",
        (
            _t("📥┆download", "read_only"),
            _t("🔄┆changelog", "read_only"),
            _t("🗺️┆roadmap", "read_only"),
            _t("👀┆prévias", "read_only"),
            _t("🖼️┆galeria", "open"),
        ),
    ),
    CategorySpec(
        "━━ 💬・COMUNIDADE",
        "public",
        (
            _t("💭┆chat-geral", "open"),
            _t("🤔┆dúvidas", "open"),
            _t("💡┆sugestões", "open"),
            _t("🎮┆off-topic", "open"),
            _t("🐛┆bug-report", "open"),
        ),
    ),
    CategorySpec(
        "━━ 🧪・TESTES",
        "beta_post",
        (
            _t("🧪┆beta-news", "beta_read"),
            _t("📦┆beta-builds", "beta_read"),
            _t("🐛┆bugs-beta", "beta_post"),
            _t("📝┆feedback-beta", "beta_post"),
        ),
    ),
    CategorySpec(
        "━━ 🛠️・SUPORTE",
        "public",
        (
            _t("🎫┆tickets", "read_only"),
            _t("📚┆tutoriais", "read_only"),
            _t("❔┆faq", "read_only"),
        ),
    ),
    CategorySpec(
        "━━ 🔊・CALLS",
        "public",
        (
            _v("🔊┆general"),
            _v("🎮┆gaming"),
            _v("💻┆dev-room"),
            _v("🔇┆afk"),
        ),
    ),
    CategorySpec(
        "━━ 🔒・STAFF",
        "staff_chat",
        (
            _t("💬┆staff-chat", "staff_chat"),
            _t("📢┆staff-news", "staff_news"),
            _t("📋┆staff-logs", "staff_read"),
            _t("⚙️┆dev-chat", "dev_chat"),
        ),
    ),
)

# Posição desejada de cada cargo (maior = mais alto)
DESIRED_POSITIONS = {spec.name: len(ROLES) - index for index, spec in enumerate(ROLES)}

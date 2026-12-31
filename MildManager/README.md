# MildManager — Bot oficial do Mild Launcher

Bot de Discord feito em Python para administrar o servidor oficial do **Mild Launcher**:
monta a estrutura do servidor, dá boas-vindas, abre tickets, modera, gerencia cargos,
publica o painel de download e registra tudo em logs.

- Python 3.11 ou superior
- discord.py 2.x (testado com 2.7.1)
- python-dotenv
- SQLite (banco criado sozinho em `data/mildmanager.db`)
- Slash Commands, interface toda em português do Brasil
- Visual preto e branco, minimalista

> O bot está pronto para rodar. Para ficar online 24/7 com o seu computador desligado,
> siga o guia [HOSPEDAGEM.md](HOSPEDAGEM.md) (arquivo `HOSPEDAGEM.md` nesta pasta).

---

## 1. Estrutura do projeto

```
MildManager/
├── bot.py                  # programa principal
├── config.py               # leitura do .env, cores, padrões
├── database.py             # banco SQLite (configurações, avisos, punições, tickets)
├── requirements.txt        # dependências Python
├── .env.example            # modelo do arquivo de segredos
├── README.md               # este guia
├── HOSPEDAGEM.md             # guia de hospedagem 24/7
├── Dockerfile              # imagem para hospedagem com Docker
├── docker-compose.yml      # execução com Docker Compose
├── .dockerignore
├── start.bat               # inicia o bot no Windows com dois cliques
├── cogs/
│   ├── setup.py            # /setup (cargos, canais, permissões)
│   ├── welcome.py          # boas-vindas e saídas
│   ├── tickets.py          # /ticket painel e sistema de tickets
│   ├── moderation.py       # /ban, /kick, /timeout, /warn, /clear, /lock... e anti-spam
│   ├── roles.py            # /addrole, /removerole, /roleinfo, /beta
│   ├── launcher.py         # /painel (download, changelog, roadmap, suporte)
│   ├── logs.py             # mensagens apagadas e editadas
│   └── configuration.py    # /config ...
├── utils/
│   ├── blueprint.py        # definição dos cargos, categorias, canais e permissões
│   ├── checks.py           # validação de permissões e hierarquia
│   ├── embeds.py           # padrão visual dos embeds
│   └── audit.py            # envio de logs para 📋┆staff-logs
├── scripts/
│   └── selfcheck.py        # verificação automática do projeto
├── deploy/
│   ├── mildmanager.service # serviço systemd (reinicia sozinho em VPS/VM Linux)
│   └── fly.toml            # exemplo para Fly.io
├── data/                   # banco SQLite e transcripts (criado automaticamente)
└── logs/                   # bot.log (criado automaticamente)
```

---

## 2. Passo 1 — Criar o bot no Discord Developer Portal

1. Acesse <https://discord.com/developers/applications> e faça login com a sua conta.
2. Clique em **New Application**, digite **MildManager** e confirme.
3. No menu esquerdo, abra **Bot**.
4. Clique em **Reset Token** e depois em **Yes, do it!**. Copie o token que aparece.
   - Guarde-o em um lugar seguro. **Nunca compartilhe o token nem coloque-o em prints, vídeos ou código.**
   - Se o token vazar, clique em **Reset Token** de novo para invalidar o antigo.
5. Ainda em **Bot**, desça até **Privileged Gateway Intents** e ligue:
   - **Server Members Intent**
   - **Message Content Intent**
6. Clique em **Save Changes**.
7. (Opcional) Em **General Information**, troque o ícone e a descrição do bot como quiser.

## 3. Passo 2 — Convidar o bot para o servidor

1. No Developer Portal, abra **OAuth2** → **URL Generator**.
2. Em **Scopes**, marque **bot** e **applications.commands**.
3. Em **Bot Permissions**, marque **Administrator**.
   - O bot precisa de Administrator para criar cargos e canais, ajustar permissões e apagar mensagens.
4. Copie a URL gerada no fim da página, abra no navegador, escolha o servidor **Mild Launcher** e clique em **Authorize**.
5. No Discord, abra **Configurações do servidor** → **Cargos** e arraste o cargo do bot
   (**MildManager**) para **acima** dos outros cargos. Isso garante que ele consiga gerenciar todos.

## 4. Passo 3 — Configurar o token (arquivo .env)

1. Na pasta `MildManager`, copie o arquivo `.env.example` e renomeie a cópia para `.env`.
   - No Windows: clique com o botão direito em `.env.example` → **Copiar** → **Colar** → renomeie para `.env`.
2. Abra o `.env` com o Bloco de Notas e preencha:

```env
DISCORD_TOKEN=cole_aqui_o_token_do_bot
GUILD_ID=1587573915226742909
```

- **GUILD_ID** já vem preenchido com o ID do servidor oficial (1587573915226742909). Você só precisa colar o token.
- Com o GUILD_ID preenchido, os comandos `/` aparecem na hora. Sem ele, podem levar até 1 hora.
- Os links do `/painel` podem ser preenchidos aqui (`LINK_DOWNLOAD`, `LINK_CHANGELOG`,
  `LINK_ROADMAP`, `LINK_SUPPORT`) ou depois pelo Discord com `/config links`.

## 5. Passo 4 — Instalar e testar no seu PC (opcional)

1. Instale o **Python 3.11 ou superior**: <https://www.python.org/downloads/>.
   Na instalação, marque **Add python.exe to PATH**.
2. Dê dois cliques em **`start.bat`**.
   - Na primeira vez ele cria o ambiente `.venv`, instala as dependências e inicia o bot.
   - Nas próximas, só inicia.
3. Quando aparecer `Conectado como MildManager...`, o bot está online.
4. Para parar, feche a janela ou pressione `Ctrl+C`.

Para verificar o projeto sem conectar ao Discord:

```bat
.venv\Scripts\python.exe scripts\selfcheck.py
```

## 6. Passo 5 — Montar e configurar o servidor no Discord

Use os comandos abaixo no canal que preferir (são comandos de barra `/`):

| Ordem | Comando | O que faz |
|---|---|---|
| 1 | `/setup` | Cria cargos, categorias, canais e permissões. Não apaga e não duplica nada. |
| 2 | `/config status` | Mostra tudo o que está configurado. |
| 3 | `/config boas-vindas canal:#👋┆boas-vindas cargo:@👤 Member` | Liga as boas-vindas (opcional: `mensagem:...`). |
| 4 | `/config logs canal:#📋┆staff-logs` | Define o canal de logs (o `/setup` já preenche). |
| 5 | `/config links download:https://... changelog:https://... roadmap:https://... suporte:https://...` | Define os links dos botões do painel. |
| 6 | `/config cargos autorizados:@Cargo` | Escolhe quem pode usar `/addrole`, `/removerole` e `/beta` (opcional). |
| 7 | `/ticket painel canal:#🎫┆tickets` | Envia o painel de abertura de atendimento. |
| 8 | `/painel canal:#📥┆download` | Envia o painel oficial com botões. |

Os links não são inventados: enquanto um link não for configurado, o botão aparece desativado
com o aviso “não configurado”.

---

## 7. Comandos disponíveis

### Estrutura
- `/setup` — monta o servidor (só Administrador). Pode rodar de novo sem duplicar.

### Atendimento
- `/ticket painel [canal]` — envia o painel com o botão **Abrir atendimento**.
- No canal do ticket: **Reivindicar** (equipe) e **Fechar** (autor ou equipe, com confirmação).
- Ao fechar: gera o histórico em HTML, envia uma cópia para `📋┆staff-logs` e apaga o canal.

### Moderação
- `/ban membro motivo` — bane.
- `/kick membro motivo` — expulsa.
- `/timeout membro minutos motivo` — castigo (timeout).
- `/untimeout membro motivo` — remove o castigo.
- `/warn membro motivo` — advertência registrada no histórico.
- `/warnings membro` — histórico de advertências.
- `/clear quantidade [membro]` — apaga mensagens do canal (1 a 100).
- `/lock [canal]` / `/unlock [canal]` — fecha e reabre o canal para mensagens.
- `/slowmode segundos [canal]` — modo lento (0 desliga).
- Anti-spam automático: quem manda muitas mensagens em pouco tempo é castigado e registrado.

### Cargos
- `/addrole membro cargo` — adiciona cargo.
- `/removerole membro cargo` — remove cargo.
- `/roleinfo cargo` — informações do cargo.
- `/beta adicionar membro` / `/beta remover membro` — liga e desliga o Beta Tester.

Regras de segurança dos cargos:
- Só quem é dono, administrador, tem **Gerenciar Cargos** ou está nos cargos autorizados (ver `/config cargos autorizados`) pode usar.
- Ninguém atribui cargo igual ou acima do seu, nem acima do cargo do bot.
- Cargos administrativos (Owner, Co-Owner, Developer, Administrator) só podem ser dados pelo dono do servidor.

### Painel
- `/painel [canal]` — envia o embed do Mild Launcher com os botões Download, Changelog, Roadmap e Suporte.

### Configuração (só Administrador)
- `/config boas-vindas [canal] [mensagem] [cargo]`
  - Na mensagem você pode usar: `{mention}` (menciona o membro), `{name}` (nome), `{server}`, `{count}` (total de membros).
- `/config logs canal`
- `/config tickets [categoria] [suporte] [moderador]`
- `/config cargos [membro] [beta] [suporte] [moderador] [autorizados] [limpar_autorizados]`
- `/config links [download] [changelog] [roadmap] [suporte]` — use `-` para limpar um link.
- `/config antispam [ativado] [limite] [janela] [castigo_segundos]`
- `/config status`

---

## 8. O que o `/setup` cria

**Cargos (do mais alto ao mais baixo):** 👑 Owner, 💎 Co-Owner, ⚙️ Developer, 🛡️ Administrator,
🔨 Moderator, 🎧 Support Team, 🧪 Beta Tester, 🚀 Early Supporter, ⭐ VIP, 🤖 Bots, 👤 Member, 🌱 New Member.

**Categorias e canais (29 canais):**
- `━━ 🏠・INÍCIO`: boas-vindas, regras, anúncios, informações
- `━━ 💻・MILD LAUNCHER`: download, changelog, roadmap, prévias, galeria
- `━━ 💬・COMUNIDADE`: chat-geral, dúvidas, sugestões, off-topic, bug-report
- `━━ 🧪・TESTES`: beta-news, beta-builds, bugs-beta, feedback-beta
- `━━ 🛠️・SUPORTE`: tickets, tutoriais, faq
- `━━ 🔊・CALLS`: general, gaming, dev-room, afk (voz)
- `━━ 🔒・STAFF`: staff-chat, staff-news, staff-logs, dev-chat

**Permissões:**
- Anúncios, download, changelog, prévias, regras, informações, tutoriais, FAQ e tickets: membros leem, só a equipe publica.
- Comunidade e galeria: membros conversam normalmente.
- Categoria STAFF: invisível para membros; `staff-logs` e `staff-news` só a equipe lê (o bot publica); `dev-chat` só Developer, Co-Owner, Owner e Administrator.
- Categoria TESTES: visível para Beta Tester e equipe; `beta-news` e `beta-builds` só a equipe publica; `bugs-beta` e `feedback-beta` liberados para Beta Tester e equipe.
- Categoria `━━ 🎫・TICKETS` (criada no primeiro ticket): só o autor do ticket e a equipe veem o canal.

O `/setup` procura por nome antes de criar. Se já existe canal, cargo ou categoria com o mesmo nome, ele mantém como está.

## 9. O que fica registrado em `📋┆staff-logs`

Entrada e saída de membros, mensagens apagadas e editadas, ações de moderação (ban, kick,
timeout, warn, clear, lock, slowmode), anti-spam, tickets abertos/reivindicados/fechados (com
histórico em anexo), alterações de cargos, mudanças de configuração, setup e erros internos do bot.

## 10. Onde ficam os dados

- `data/mildmanager.db` — banco SQLite com configurações, advertências, punições e tickets.
- `data/transcripts/ticket-<id>.html` — histórico de cada ticket fechado.
- `logs/bot.log` — log do processo (roda sozinho ao chegar a 5 MB; guarda os 5 últimos).
- O token **não** fica nesses arquivos. Ele fica só no `.env` (ou nas variáveis de ambiente da hospedagem).
- O bot filtra o token nos logs: mesmo que apareça em uma mensagem de erro, vira `***`.

## 11. Atualizar o bot

1. Pare o bot.
2. Substitua os arquivos do código mantendo o `.env`, a pasta `data/` e a pasta `logs/`.
3. Inicie de novo. O banco é atualizado sozinho, sem perder configurações.

## 12. Solução de problemas

| Problema | Causa provável | Solução |
|---|---|---|
| `DISCORD_TOKEN não está definido` | `.env` ausente ou vazio | Copie `.env.example` para `.env` e preencha. |
| `Token inválido` | Token errado, com `Bot ` na frente ou revogado | Gere um novo token e cole só o token. |
| Comandos `/` não aparecem | Sem GUILD_ID ou falta de permissão | Preencha `GUILD_ID`, reinicie; confira se o bot foi convidado com `applications.commands`. |
| `/setup` sem permissão | Bot sem Administrator ou cargo abaixo de outro | Dê Administrator ao bot e arraste o cargo dele para o topo. |
| Boas-vindas não saem | Canal errado ou sem permissão de envio | Rode `/config status` e `/config boas-vindas canal:#...`. |
| Bot não dá cargos | Cargo do bot abaixo do cargo alvo | Arraste o cargo do bot para cima de todos. |
| Botão de abrir ticket não responde | Bot desligado ou sem permissão de gerenciar canais | Confira o console e dê Administrator ao bot. |
| `database is locked` | Duas cópias do bot rodando ao mesmo tempo | Feche as outras cópias. Use só uma instância. |
| “Já existe um ticket aberto” | Ticket antigo não fechado | Feche o ticket antigo pelo botão **Fechar**. |

Se nada resolver, veja o final de `logs/bot.log` e o canal `📋┆staff-logs`.

## 13. Hospedagem 24/7

Veja o guia passo a passo em **[HOSPEDAGEM.md](HOSPEDAGEM.md)**. Ele explica como colocar o bot em uma
máquina virtual Linux com inicialização e reinício automáticos, sem depender do seu computador aberto.

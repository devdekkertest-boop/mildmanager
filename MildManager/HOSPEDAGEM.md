# MildManager — Guia de hospedagem 24/7

Este guia coloca o MildManager em um servidor externo (nuvem), ligado todos os dias, sem depender
do seu computador. Depois de configurado, você não precisa deixar nada aberto no PC.

> **Importante:** nenhuma hospedagem gratuita oferece disponibilidade garantida (SLA).
> Planos gratuitos podem ter limites de uso, manutenção ou mudança de regras. O bot foi preparado
> para voltar sozinho após falhas, mas quedas do provedor podem ocorrer.

---

## 1. Qual opção escolher

| Opção | Custo | Fica 24/7? | Banco SQLite persiste? | Indicada? |
|---|---|---|---|---|
| **A. Máquina virtual gratuita para sempre** (Oracle Cloud Always Free ou Google Cloud Free Tier) | R$ 0 (exige cartão para validar a conta) | Sim | Sim, no disco da VM | **Sim — recomendada** |
| **B. VPS barato com Docker** (Qualquer provedor de VPS) | Pago (alguns dólares/mês) | Sim | Sim, em volume Docker | Sim, se quiser mais desempenho/suporte |
| **C. Fly.io com Docker** | Normalmente pago por uso | Sim | Sim, em volume | Sim, se já usa Fly.io |
| **D. Plataformas gratuitas de “apps”** (Render, Railway, Koyeb etc.) | Grátis ou teste | Costuma “dormir”, desligar ou ter créditos limitados | Em geral **não** há disco persistente no plano grátis | **Não recomendada** para este bot |

Por que a D não é recomendada: o bot precisa ficar ligado o tempo todo e guardar o SQLite
(configurações, tickets, advertências). Planos gratuitos de PaaS costumam dormir por inatividade,
não oferecer disco persistente no nível grátis ou dar apenas créditos de teste. Sem disco
persistente, o banco é apagado a cada nova publicação.

Os limites exatos de cada provedor mudam com o tempo. Confira os valores atuais nas páginas oficiais
antes de criar a conta: “Oracle Cloud Always Free” e “Google Cloud Free Tier”.

O que já está pronto no projeto para qualquer uma das opções:
- `Dockerfile` e `docker-compose.yml` (reinício automático: `restart: unless-stopped`; volumes para `data/` e `logs/`).
- `deploy/mildmanager.service` (serviço systemd com `Restart=always`).
- `deploy/fly.toml` (exemplo com volume persistente).
- Reconexão automática do Discord (`reconnect=True` e intents de reconexão do discord.py).
- Retentativa de conexão em caso de erro de rede; erro de token encerra com mensagem clara.
- Banco SQLite em modo WAL e logs rotativos em `logs/bot.log`.
- Recuperação após reiniciar: configurações, tickets e advertências ficam no `data/mildmanager.db`.

---

## 2. Opção A — Máquina virtual gratuita (passo a passo)

O processo é o mesmo na Oracle Cloud e no Google Cloud. A diferença está só na criação da VM.
Use **Ubuntu 22.04 ou 24.04 LTS**.

### 2.1 Criar a máquina virtual

**Oracle Cloud (Always Free):**
1. Crie a conta em <https://www.oracle.com/cloud/free/> (exige cartão apenas para validação; os recursos
   do nível Always Free não são cobrados se você ficar dentro dos limites).
2. No menu, abra **Compute** → **Instances** → **Create instance**.
3. Em **Image**, escolha **Ubuntu** (versão mais recente LTS).
4. Em **Shape**, escolha um formato marcado como **Always Free eligible** (por exemplo, VM.Standard.E2.1.Micro
   ou VM.Standard.A1.Flex dentro do limite gratuito).
5. Em **Add SSH keys**, baixe e guarde a chave privada (`.key`) ou cole uma chave sua.
6. Clique em **Create**. Quando a VM ficar “Running”, anote o **Public IP address**.

**Google Cloud (Free Tier):**
1. Crie a conta em <https://cloud.google.com/free>.
2. Abra **Compute Engine** → **VM instances** → **Create instance**.
3. Escolha a região **us-west1**, **us-central1** ou **us-east1**, série **E2**, máquina **e2-micro**,
   disco padrão de 30 GB, imagem **Ubuntu LTS**.
4. Anote o **External IP**.

> Anote também o seu usuário SSH: na Oracle é `ubuntu` (ou o usuário que você indicou); no Google é o
> seu nome de usuário do Google.

### 2.2 Entrar na máquina (SSH)

No Windows 10/11, abra o **Prompt de Comando** ou o **PowerShell** e rode:

```bash
ssh -i caminho\para\sua-chave.key usuario@IP_PUBLICO
```

Se pedir confirmação, digite `yes`. Você verá o terminal da VM.

### 2.3 Instalar Python e preparar a pasta

Cole os comandos abaixo, um bloco por vez:

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip unzip
sudo useradd --system --create-home --shell /usr/sbin/nologin mildmanager
sudo mkdir -p /opt/mildmanager
```

### 2.4 Enviar o projeto para a VM

No **seu PC** (fora da VM), na pasta onde está o ZIP do MildManager, rode:

```bash
scp -i caminho\para\sua-chave.key MildManager.zip usuario@IP_PUBLICO:/tmp/
```

De volta ao terminal da VM:

```bash
sudo unzip /tmp/MildManager.zip -d /opt/
```

Confira o caminho: o arquivo `bot.py` precisa ficar em `/opt/MildManager/bot.py`.
Se o ZIP tiver uma pasta extra, mova o conteúdo:

```bash
ls /opt
# se aparecer /opt/MildManager/MildManager, rode:
# sudo mv /opt/MildManager/MildManager /opt/mildmanager-tmp && sudo rm -rf /opt/MildManager && sudo mv /opt/mildmanager-tmp /opt/MildManager
```

### 2.5 Criar o `.env` na VM

```bash
cd /opt/MildManager
sudo cp .env.example .env
sudo nano .env
```

Preencha `DISCORD_TOKEN` e `GUILD_ID`. Para salvar no nano: `Ctrl+O`, `Enter`, `Ctrl+X`.
Proteja o arquivo:

```bash
sudo chmod 600 .env
```

### 2.6 Instalar dependências

```bash
cd /opt/MildManager
sudo python3 -m venv .venv
sudo .venv/bin/pip install --upgrade pip
sudo .venv/bin/pip install -r requirements.txt
sudo chown -R mildmanager:mildmanager /opt/MildManager
```

### 2.7 Testar uma vez

```bash
sudo -u mildmanager /opt/MildManager/.venv/bin/python -u /opt/MildManager/bot.py
```

Quando aparecer `Conectado como MildManager...`, está certo. Pare com `Ctrl+C`.

### 2.8 Deixar rodando para sempre (serviço systemd)

O arquivo `deploy/mildmanager.service` já está pronto:

```bash
sudo cp /opt/MildManager/deploy/mildmanager.service /etc/systemd/system/mildmanager.service
sudo nano /etc/systemd/system/mildmanager.service
```

Confira se `WorkingDirectory`, `ExecStart`, `EnvironmentFile` e `User` apontam para `/opt/MildManager`.
Salve e rode:

```bash
sudo systemctl daemon-reload
sudo systemctl enable mildmanager
sudo systemctl start mildmanager
sudo systemctl status mildmanager
```

- `enable` faz o bot iniciar sozinho quando a VM ligar.
- `Restart=always` faz o bot voltar em 5 segundos se cair.

### 2.9 Como acompanhar

```bash
sudo systemctl status mildmanager        # estado do serviço
sudo journalctl -u mildmanager -f       # log ao vivo (Ctrl+C para sair)
sudo tail -f /opt/MildManager/logs/bot.log
```

### 2.10 Atualizar o bot na VM

```bash
sudo systemctl stop mildmanager
# envie o novo ZIP e descompacte em /opt/MildManager (mantendo .env, data/ e logs/)
sudo chown -R mildmanager:mildmanager /opt/MildManager
sudo systemctl start mildmanager
```

### 2.11 Backup do banco

```bash
sudo cp /opt/MildManager/data/mildmanager.db ~/mildmanager-backup-$(date +%F).db
```

Faça isso de vez em quando, ou copie o arquivo para o seu PC com `scp`.

---

## 3. Opção B — VPS com Docker (paga)

Serve para qualquer VPS Linux (Ubuntu) com Docker instalado.

```bash
# 1) Enviar o projeto (ZIP) e descompactar em /opt/MildManager
# 2) Criar o .env com o token e o GUILD_ID
cd /opt/MildManager
docker compose up -d --build
docker compose logs -f
```

- `restart: unless-stopped` reinicia o contêiner se o bot cair e também quando a máquina ligar.
- Os volumes `./data` e `./logs` guardam o banco e os logs fora do contêiner.
- Para atualizar: envie o novo código, rode `docker compose up -d --build`.
- Para parar: `docker compose down` (os dados continuam nas pastas `data/` e `logs/`).

## 4. Opção C — Fly.io (Docker + volume)

Arquivos prontos: `Dockerfile` e `deploy/fly.toml`. Na pasta do projeto, com a CLI `flyctl` instalada e logada:

```bash
fly launch --no-deploy --copy-config --name mildmanager
fly volumes create mildmanager_data --size 1 --region gru
fly secrets set DISCORD_TOKEN=seu_token GUILD_ID=id_do_servidor
fly deploy
fly logs
```

- O volume `mildmanager_data` monta em `/app/data`, onde fica o SQLite. Sem ele, as configurações se perdem a cada deploy.
- `[[restart]] policy = "always"` no `fly.toml` reinicia a máquina se o processo cair.
- Planos e preços: confira no site da Fly.io. Costuma ser pago por uso, com valores baixos para este bot.

---

## 5. Checklist depois de publicar

- [ ] O log mostra `Conectado como MildManager...` e `Comandos sincronizados`.
- [ ] `/config status` responde no Discord.
- [ ] `/setup` rodou e criou cargos e canais.
- [ ] Desligue o seu PC e teste: o bot continua respondendo no Discord.
- [ ] Reinicie a VM/serviço e confirme que `/config status` mantém as configurações (prova de que o banco persistiu).
- [ ] O canal `📋┆staff-logs` recebe os eventos.

## 6. Observações honestas

- **Disponibilidade:** não há garantia de 100%. Se o provedor reiniciar a máquina, o bot volta sozinho
  (systemd/Docker), e o Discord reconecta automaticamente. Quedas longas do provedor dependem dele.
- **Token:** fica só no `.env` da VM (permissão 600) ou nos “secrets” do provedor. Nunca aparece nos logs.
- **Uma instância só:** não rode o bot ao mesmo tempo no PC e na nuvem. Dois processos com o mesmo token
  conflitam e podem travar o SQLite.
- **Disco persistente é obrigatório:** se o provedor não tiver disco persistente, use a Opção A ou B.

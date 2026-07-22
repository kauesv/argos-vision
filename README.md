# Argos Vision

Bot de moderacao para Discord com coleta assíncrona de mensagens, persistência em PostgreSQL e processamento desacoplado via Redis/RQ.

O projeto hoje já cobre a base operacional para monitorar canais, registrar regras/configurações por servidor e enfileirar lotes de mensagens para análise. O worker consome o payload, busca o modelo ativo e analisa as mensagens com as regras vinculadas ao canal monitorado.

## Visão geral

O runtime é dividido em três partes:

1. `app.py`: sobe o bot Discord, inicializa o schema PostgreSQL e registra comandos, eventos e tarefas.
2. `bot_discord/tasks/ai_analysis_collection.py`: roda a cada minuto, coleta novas mensagens dos canais monitorados e cria batches.
3. `worker.py` + `workers/ai_analysis_jobs.py`: consome jobs do Redis/RQ, marca o batch como `processing`/`processed` ou `failed` e atualiza o cursor de coleta do canal.

## Funcionalidades atuais

- Sincronização de metadados das guilds visíveis ao bot no startup, entrada e refresh diário.
- Configuração por servidor de canais monitorados para coleta periódica.
- Configuração de canais de log por tipo de evento.
- Cadastro de providers e modelos de IA por guild.
- Cadastro de regras de análise com tipo de violação, ação e severidade.
- Vinculação de regras reutilizáveis a diferentes canais monitorados.
- Persistência de batches de mensagens em PostgreSQL.
- Enfileiramento assíncrono com Redis + RQ.
- Comandos administrativos para inspeção, reprocessamento e purge de batches na fila.

## Fluxo de processamento

1. Um administrador habilita um canal com `/ai_analysis channel_watch`, informando uma ou mais regras.
2. A task `ai_analysis_collection_loop` verifica periodicamente quais canais já atingiram o intervalo de coleta.
3. As mensagens novas são serializadas com conteúdo, anexos, reações e metadados básicos.
4. O bot cria um registro em `ai_analysis_batch` e envia o payload para a fila `ai-analysis-collection`.
5. O worker busca as regras vinculadas ao canal do batch e chama o provedor/modelo ativo.
6. Ao concluir, o worker marca o batch como processado e avança `last_message_at` do canal.

## Arquitetura

### Camadas principais

- `bot_discord/`: bot, comandos slash/prefix, eventos e tasks.
- `database/`: conexão PostgreSQL e schema.
- `repositories/`: acesso a dados de guilds, canais, regras, providers, modelos, logs e batches.
- `infrastructure/queue/`: registry de filas e adaptadores RQ.
- `workers/`: handlers executados fora do processo principal do bot.
- `domain/`: modelos e enums da aplicação.

### Persistência

- Banco principal: PostgreSQL (`postgresql://postgres:postgres@postgres:5432/argos_vision` por padrão no Compose).
- Fila: Redis.
- Jobs: RQ com serialização JSON.

## Comandos do bot

### Prefix command

- `av!ping`

### Slash commands

- `/ping`

### Grupo `/ai_analysis`

- `/ai_analysis channel_watch`
- `/ai_analysis channel_interval`
- `/ai_analysis channel_unwatch`
- `/ai_analysis channel_rules_list`
- `/ai_analysis channel_rule_add`
- `/ai_analysis channel_rule_remove`
- `/ai_analysis log_channel_add`
- `/ai_analysis log_channels_list`
- `/ai_analysis log_channel_remove`
- `/ai_analysis settings`
- `/ai_analysis rule_add`
- `/ai_analysis rules_list`
- `/ai_analysis rule_remove`

### Grupo `/queue`

- `/queue panel`

## Requisitos

- Python 3.14
- Redis 7+
- Token de bot do Discord com intents compatíveis

## Variáveis de ambiente

O arquivo `.env.example` documenta as variáveis aceitas:

```env
DISCORD_TOKEN=""
GUILD_ID=""
DATABASE_URL="postgresql://postgres:postgres@localhost:5432/argos_vision"
REDIS_URL="redis://redis:6379/0"
RQ_JOB_TIMEOUT="300"
RQ_RESULT_TTL="432000"
RQ_FAILURE_TTL="1209600"
RQ_RETRY_MAX="2"
RQ_JOB_TTL="1800"
API_KEY_ENCRYPTION_KEY=""
```

Notas:

- `GUILD_ID` existe no exemplo, mas não é consumido pelo código atual.
- `DISCORD_TOKEN` é obrigatório.
- `REDIS_URL` precisa apontar para a mesma instância usada pelo bot e pelo worker.
- `API_KEY_ENCRYPTION_KEY` é obrigatório para cadastrar ou ler API keys criptografadas de provedores de IA. Gere com `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.

## Execução local

### 1. Instalar dependências

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configurar ambiente

```bash
copy .env.example .env
```

Preencha ao menos `DISCORD_TOKEN`.

### 3. Subir o Redis

Se tiver Docker:

```bash
docker run --name argos-redis -p 6379:6379 redis:7-alpine
```

Se rodar Redis localmente em outra porta/host, ajuste `REDIS_URL`.

### 4. Iniciar os processos

Terminal 1:

```bash
python app.py
```

Terminal 2:

```bash
python worker.py
```

## Execução com Docker Compose

O `docker-compose.yml` sobe quatro serviços:

- `bot`
- `worker`
- `redis`
- `postgres`

Subida:

```bash
docker compose up --build
```

Portas expostas:

- `8080`: mapeada no serviço `bot` hoje, embora a aplicação não exponha servidor HTTP.

Volumes:

- `postgres-data`: persistência do PostgreSQL
- `redis-data`: persistência do Redis

## Banco de dados

O schema é aplicado automaticamente no startup do bot a partir de `database/schemas/tables.sql`.

Tabelas principais:

- `guild`
- `ai_analysis_channel_config`
- `ai_analysis_channel_rule`
- `ai_analysis_log_channel_config`
- `ai_analysis_provider_config`
- `ai_analysis_model_config`
- `ai_analysis_rule_config`
- `ai_analysis_batch`

O schema e os indices sao aplicados no startup a partir de `database/schemas/tables.sql`, sem framework de migration dedicado.

## Dependências principais

- `discord.py`
- `asyncpg`
- `redis`
- `rq`
- `pydantic`
- `pydantic-settings`

`langchain`, `langgraph` e `httpx` já estão no ambiente, mas ainda não aparecem no pipeline ativo de processamento.

## Estado atual e limitações

- As configurações de providers, modelos e regras já são persistidas e usadas na análise, mas as ações de moderação ainda não são materializadas automaticamente.
- Existe mapeamento de `GUILD_ID` no `.env.example`, porém essa variável não participa do runtime atual.
- A porta `8080` no serviço `bot` parece reservada para uso futuro.

## Estrutura resumida

```text
.
|-- app.py
|-- worker.py
|-- bot_discord/
|-- database/
|-- domain/
|-- infrastructure/
|-- repositories/
|-- workers/
|-- tests/
|-- Dockerfile
`-- docker-compose.yml
```

## Próximos passos naturais

- Enviar eventos para os canais de log configurados.
- Materializar ações de moderação (`notification`, `mute`, `kick`, `ban`, etc.) com trilha de auditoria.

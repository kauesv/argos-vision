# Argos Vision

Argos Vision e um bot de moderacao para Discord que coleta mensagens de canais monitorados, analisa o conteudo com modelos de IA e executa acoes moderativas configuradas por servidor.

O runtime atual combina Discord, PostgreSQL, Redis/RQ, LangChain e LangSmith. O bot cuida de comandos, paineis administrativos, coleta periodica e sincronizacao de guilds. O worker consome batches da fila, chama o modelo ativo, registra logs e executa as acoes no Discord via REST.

## Paginas institucionais

As paginas institucionais ficam em `site/`:

- [Inicio e resumo do projeto](site/index.html)
- [Termos de Uso](site/termos-de-uso.html)
- [Politica de Privacidade](site/politica-de-privacidade.html)

As paginas usam `site/styles.css`, sem JavaScript ou dependencias externas.
Podem ser abertas diretamente no navegador ou publicadas juntas em uma hospedagem
estatica. O bot nao serve esses arquivos por HTTP; apos a publicacao, cadastre as
URLs publicas dos documentos no Discord Developer Portal.

## Quick start

```bash
copy .env.example .env
```

Antes de subir os servicos, preencha no `.env` pelo menos:

- `DISCORD_TOKEN`
- `API_KEY_ENCRYPTION_KEY`
- `POSTGRES_DB`, `POSTGRES_USER` e `POSTGRES_PASSWORD`

```bash
docker compose up --build
```

Depois que o bot estiver online, use `/settings` ou `/ai_analysis settings` no Discord para configurar o servidor.

## Funcionalidades

- Sincronizacao das guilds visiveis ao bot no startup, entrada em servidor e rotina diaria.
- Painel global de configuracoes do servidor com `/settings`.
- Configuracao de analise por IA por guild.
- Monitoramento de canais de texto com intervalo configuravel.
- Cadastro de modelos de IA por provider: OpenAI, Google, Anthropic e Ollama.
- Cadastro de regras reutilizaveis por tipo de violacao e severidade.
- Vinculo de multiplas regras a canais monitorados.
- Cadastro de acoes reutilizaveis e vinculo ordenado de acoes a regras.
- Execucao de acoes moderativas quando a IA detecta violacoes.
- Logs configuraveis para falhas, batches de mensagens e acoes.
- Painel administrativo de fila com detalhes, reprocessamento e purge de batches.
- Relatorios de uso/custo de IA via LangSmith.
- Recuperacao de batches interrompidos quando o worker inicia.
- Testes unitarios e de integracao com pytest.

## Fluxo de processamento

1. Um administrador abre `/ai_analysis settings`.
2. Pelo painel, o administrador configura um modelo ativo.
3. Pelo painel, o administrador cria regras de analise.
4. Pelo painel, o administrador cria acoes moderativas e vincula acoes a regras.
5. Pelo painel, o administrador configura os canais monitorados.
6. A task `ai_analysis_collection_loop` roda a cada minuto e coleta mensagens novas dos canais elegiveis.
7. O bot persiste um registro em `ai_analysis_batch` e enfileira o payload em `ai-analysis-collection`.
8. `worker.py` consome o job RQ, marca o batch como `processing` e busca regras/acoes/modelo ativo.
9. `AIAnalysisService` monta o prompt estruturado e chama o modelo via LangChain.
10. O worker executa as acoes configuradas para cada violacao detectada.
11. O batch e marcado como `processed` ou `failed`, logs sao enviados e o cursor do canal avanca.

## Arquitetura

```text
.
|-- app.py                         # processo principal do bot Discord
|-- worker.py                      # worker RQ para processamento de batches
|-- config.py                      # settings via pydantic-settings
|-- bot_discord/                   # comandos, views, eventos, tasks e integracoes Discord
|-- database/                      # conexao PostgreSQL e schema SQL
|-- domain/                        # modelos, enums e especificacoes de dominio
|-- infrastructure/queue/          # registry, Redis/RQ e servico de filas
|-- repositories/                  # acesso a dados
|-- services/                      # LLMs, logs e relatorios LangSmith
|-- workers/                       # jobs e recuperacao do worker
`-- tests/                         # testes unitarios e de integracao
```

### Processos

- `app.py`: inicializa o schema PostgreSQL, monta dependencias, carrega extensoes do bot e sincroniza slash commands.
- `worker.py`: monta filas RQ, recupera batches interrompidos e processa a fila `ai-analysis-collection`.

### Camadas principais

- `bot_discord/`: comandos prefix/slash, paineis, eventos, permissao Discord, chamadas REST e coleta periodica.
- `database/`: wrapper de conexao asyncpg e aplicacao do schema.
- `repositories/`: consultas e persistencia para guilds, canais, regras, acoes, providers, modelos, logs e batches.
- `infrastructure/queue/`: definicao das filas suportadas e adaptador Redis/RQ com serializacao JSON.
- `services/llms/`: prompts, schemas de resposta estruturada e factory de modelos LangChain.
- `workers/`: job de analise, execucao de acoes e recovery de batches em `processing`.

## Comandos registrados do bot

A interface administrativa principal usa paineis guiados. Os comandos administrativos sao comandos slash de guild e exigem permissao de administrador.

### Basicos

- `av!ping`: comando prefixado simples para validar se o bot esta respondendo.
- `/ping`: comando slash simples para validar se a sincronizacao de comandos e a resposta do bot estao funcionando.
- `/settings`: abre o painel global de configuracoes do servidor.

### `/ai_analysis`

- `/ai_analysis settings`: abre o painel guiado da analise por IA. E por ele que o administrador configura modelos, regras, acoes, canais monitorados e canais de log.

### Dicas de configuracao administrativa do AI Analysis

O fluxo recomendado para configurar o servico de analise por IA em `/ai_analysis settings` e preparar primeiro as pecas reutilizaveis e ativar o servico apenas no final.

1. Crie as acoes moderativas em `Configurar regra` > `Configurar acoes` > `Criar acao`.
   - Selecione o tipo de acao, por exemplo `delete_violation_messages`.
   - Defina um nome claro, por exemplo `Deletar todas as mensagens com violacao`.
2. Crie a regra em `Configurar regra`.
   - Selecione o tipo de violacao, como `Spam`.
   - Selecione as acoes na ordem em que devem ser executadas.
   - Defina a severidade.
   - Descreva a violacao com uma regra objetiva, por exemplo: `Proibido enviar o mesmo texto mais de 2 vezes`.
      - Leve o intervalo de coleta em conta: se o canal coleta mensagens a cada 10 minutos, uma sequencia curta pode ficar fora do mesmo lote dependendo do momento em que as mensagens foram enviadas.
      - Para regras novas, vale testar primeiro com um cargo ou cenario controlado e ajustar a descricao ate a IA interpretar a violacao corretamente.
3. Configure os canais em `Configurar canais`.
   - Clique em `Cadastrar`.
   - Selecione o canal monitorado.
   - Selecione as regras aplicadas a esse canal.
   - Defina o intervalo de coleta.
   - Salve a configuracao.
4. Configure a IA em `Configurar IA`.
   - Cadastre um provider e informe a API key. A chave e armazenada criptografada no banco.
   - Clique em `Cadastrar modelo`.
   - Confira se o nome do modelo esta correto para o provider, por exemplo `gpt-5-nano` ou `gemini-2.5-flash-lite`.
   - Selecione o provider criado para vincular o modelo.
5. Configure logs em `Configurar logs`.
   - Recomenda-se criar um canal de log separado para cada tipo de log.
   - Adicione um log, selecione o canal, selecione o tipo de log e clique em adicionar.
6. Depois de validar regras, acoes, canais, IA e logs, clique em `Ativar servico`.

### `/queue`

- `/queue panel`: abre o painel de administracao da fila. Ajuda a inspecionar batches, visualizar detalhes, reenfileirar processamento e remover batches quando necessario.

### `/ai_usage`

- `/ai_usage panel`: abre o painel de relatorios de uso da IA. Consulta dados do LangSmith para acompanhar consumo de tokens, custos e uso por canal, servidor ou modelo.

## Acoes suportadas

As acoes sao cadastradas separadamente e vinculadas a regras com ordem de execucao.

- `ban`: bane o usuario e pode apagar historico recente de mensagens.
- `kick`: remove o usuario do servidor.
- `mute`: aplica timeout temporario.
- `add_role`: adiciona um cargo ao usuario.
- `remove_role`: remove um cargo do usuario.
- `delete_violation_messages`: apaga as mensagens do payload associadas a violacao.
- `notification`: envia notificacao por DM ou no canal, usando template configuravel.

Permissoes e hierarquia de cargos sao validadas no cadastro e/ou execucao. Falhas esperadas sao registradas nos canais de log configurados.

## Requisitos

- Python 3.14, alinhado ao `Dockerfile`.
- PostgreSQL 16 ou compativel.
- Redis 7 ou compativel.
- Bot Discord com intents de guilds, mensagens, conteudo de mensagens e reacoes. No Developer Portal, habilite Message Content Intent; Server Members Intent e Presence Intent podem ficar desativadas.
- API key do provider de IA usado pela guild.
- `API_KEY_ENCRYPTION_KEY` para armazenar chaves de provider criptografadas.

## Permissoes do bot

As permissoes exatas dependem das acoes configuradas. Para operar o fluxo completo, o bot pode precisar de:

- ler canais e historico de mensagens;
- enviar mensagens em canais de log;
- gerenciar mensagens para `delete_violation_messages`;
- banir membros para `ban`;
- expulsar membros para `kick`;
- moderar membros para `mute`;
- gerenciar cargos para `add_role` e `remove_role`.

Para acoes com cargos, a hierarquia do cargo do bot no Discord tambem precisa estar acima dos cargos que ele vai gerenciar.

## Variaveis de ambiente

Use `.env.example` como fonte completa. As variaveis mais importantes sao:

| Variavel | Obrigatoria | Uso |
| --- | --- | --- |
| `DISCORD_TOKEN` | Sim | Token usado pelo bot, worker, logs e acoes REST do Discord. |
| `DATABASE_URL` | Sim | URL usada pelos processos Python para acessar o PostgreSQL. |
| `REDIS_URL` | Sim | URL da instancia Redis compartilhada por bot e worker. |
| `API_KEY_ENCRYPTION_KEY` | Sim | Chave Fernet usada para criptografar API keys dos providers de IA. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Sim no Compose | Credenciais usadas pelo servico PostgreSQL do Docker Compose. |
| `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | Opcional | Necessarias para relatorios em `/ai_usage`. |
| `TEST_DATABASE_URL`, `TEST_REDIS_URL` | Opcional | Usadas nos testes de integracao. |

`GUILD_ID` esta no exemplo, mas nao e consumido pelo runtime atual.

Para gerar `API_KEY_ENCRYPTION_KEY`:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## Docker Compose

Suba os servicos:

```bash
docker compose up --build
```

Servicos definidos:

- `bot`: executa `python app.py`.
- `worker`: executa `python worker.py`.
- `postgres`: banco principal com volume `postgres-data`.
- `redis`: fila RQ com volume `redis-data`.

O Compose expoe apenas o PostgreSQL em `${POSTGRES_PORT:-5435}`. Entre containers, o banco continua acessivel em `postgres:5432`. O bot nao expoe servidor HTTP.

## Execucao local

1. Crie e ative o ambiente virtual.

```bash
python -m venv .venv
.venv\Scripts\activate
```

2. Instale as dependencias.

```bash
pip install -r requirements.txt
```

3. Crie `.env` e ajuste URLs locais.

```bash
copy .env.example .env
```

Exemplo para dependencias locais:

```env
DATABASE_URL="postgresql://postgres:postgres@localhost:5435/argos_vision"
REDIS_URL="redis://localhost:6379/0"
```

4. Inicie PostgreSQL e Redis.

5. Rode o bot em um terminal.

```bash
python app.py
```

6. Rode o worker em outro terminal.

```bash
python worker.py
```

## Banco de dados

O schema e aplicado automaticamente pelo bot no startup a partir de `database/schemas/tables.sql`. Nao ha framework de migrations dedicado neste momento.

As principais entidades persistidas sao guilds, canais monitorados, canais de log, providers/modelos de IA, regras, acoes, vinculos regra-acao e batches de processamento.

## Filas

A fila registrada hoje e:

```text
ai-analysis-collection
handler: workers.ai_analysis_jobs.process_ai_analysis_batch
```

Os jobs usam Redis/RQ com `JSONSerializer`. O bot enfileira batches e o worker processa. O painel `/queue` opera sobre batches persistidos no PostgreSQL e jobs ainda disponiveis no Redis/RQ.

Quando `worker.py` inicia, ele tambem tenta recuperar batches que ficaram presos em `processing` por interrupcao do processo anterior.

## Observabilidade

- Logs de operacao da analise podem ser enviados a canais Discord configurados por `log_type`: `failure`, `message_batches` e `action`.
- As chamadas de LLM recebem tags e metadata de LangSmith: feature, guild, canal, batch, provider e modelo.
- `/ai_usage` consulta LangSmith para relatorios por canal, servidor ou modelo.

## Testes

Configuracao pytest:

- testes em `tests/`;
- `pythonpath = ["."]`;
- `asyncio_mode = "auto"`;
- marker `integration` para testes que dependem de PostgreSQL ou Redis.

Rodar todos os testes:

```bash
pytest
```

Rodar apenas unitarios:

```bash
pytest tests/unit
```

Rodar integracao:

```bash
pytest -m integration
```

Para testes de integracao, configure `TEST_DATABASE_URL` com um nome de database descartavel contendo `test`, por exemplo `argos_vision_test`. O fixture cria esse database automaticamente quando ele ainda nao existe. `ALLOW_TEST_DB_TRUNCATE` deve ficar vazio no fluxo normal.

## Troubleshooting

- Comandos slash nao aparecem: confirme que o bot esta online, que `app.py` iniciou sem erro e que o bot tem permissao no servidor.
- Bot nao conecta: verifique `DISCORD_TOKEN` e intents habilitadas no portal do Discord.
- Worker nao processa: confirme que `REDIS_URL` aponta para a mesma instancia usada pelo bot.
- Erro de banco: valide `DATABASE_URL` e se o PostgreSQL esta acessivel.
- Erro com API key de IA: verifique se `API_KEY_ENCRYPTION_KEY` e uma chave Fernet valida e se o modelo/provider foram configurados no painel.
- Relatorios de uso falham: configure `LANGSMITH_API_KEY` e `LANGSMITH_PROJECT`, ou desconsidere `/ai_usage` em ambientes sem LangSmith.

## Estado atual

- O bot ja materializa acoes moderativas quando a IA retorna violacoes.
- Providers, modelos, regras, acoes, vinculos e canais monitorados sao persistidos em PostgreSQL.
- O schema e aplicado por SQL idempotente no startup, sem controle de versao de migrations.
- O worker depende do token Discord para executar acoes REST e enviar logs.

## Roadmap

- Criar um agente para analise de arquivos anexados, como `.exe`, `.xlsx` e `.pdf`.
    - Enviar arquivos recebidos para um sistema de verificacao de seguranca, como VirusTotal.
    - Retornar o resultado da analise para o servidor.
    - Tomar as acoes moderativas necessarias com base no resultado da verificacao.

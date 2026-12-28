# API DataHub

Plataforma de gestão e inteligência de dados cadastrais, financeiros e operacionais, em desenvolvimento. O sistema segue a arquitetura de monólito modular.

## Tecnologias

- Python, FastAPI e Pydantic.
- Pandas para processamento e validação de dados em lotes.
- PostgreSQL 17, SQLAlchemy, Psycopg e Alembic.
- Docker e Docker Compose.
- Zenity para seleção gráfica de CSVs no Linux.
- Pytest, Playwright, Ruff e GitHub Actions para testes e integração contínua.

## Organização dos módulos

- `automations`: seleção gráfica e coleta dos arquivos locais.
- `imports`: leitura dos CSVs, identificação do conteúdo, controle da importação,
  transações, retries e consulta dos resumos pela API.
- `clients`: normalização, correção e validação de clientes, contratos de dados,
  modelos de clientes e pendências, gravação ou atualização pelo `cliente_id`.

O serviço de importação coordena a leitura e utiliza `ClientService.process_batch()`
para preparar, validar e salvar cada lote. Cada módulo mantém suas regras e seu
acesso ao banco. A confirmação da transação ocorre ao final do arquivo.

## Instalação

Requer Docker com Docker Compose. Para a seleção gráfica, também são necessários GNU Make e uma sessão Linux X11 ou XWayland com `DISPLAY` e `XAUTHORITY` definidos, acessíveis ao usuário do container (UID 1000).

Na raiz do projeto, copie a configuração:

```bash
cp .env.example .env
```

Preencha `POSTGRES_PASSWORD` e `PGADMIN_DEFAULT_PASSWORD` com senhas diferentes.

Inicie os serviços:

```bash
docker compose up -d --build --wait
```

## Acessos

| Serviço | Endereço |
| --- | --- |
| Documentação da API | http://localhost:8000/docs |
| Saúde da API | http://localhost:8000/health |
| pgAdmin | http://localhost:5050 |
| PostgreSQL no host | `localhost:5434` |

As portas podem ser alteradas no `.env`. O endpoint `/health` verifica apenas a API.

Entre no pgAdmin com `PGADMIN_DEFAULT_EMAIL` e `PGADMIN_DEFAULT_PASSWORD`. Para registrar a conexão com o banco, use:

| Campo | Valor |
| --- | --- |
| Host | `postgres` |
| Porta | `5432` |
| Banco | `POSTGRES_DB` do `.env` |
| Usuário | `POSTGRES_USER` do `.env` |
| Senha | `POSTGRES_PASSWORD` do `.env` |

## Funcionamento

A coleta local seleciona um CSV de clientes com qualquer nome. Movimentações são opcionais e ainda não são processadas.
Prepare a imagem na primeira execução ou após alterar dependências/Dockerfile:

```bash
make collect-build
```

No uso habitual, execute a imagem pronta, sem build ou download automático:

```bash
make collect
```

Alterações em `app/` entram pelo volume e não exigem reconstrução. Se a imagem não
estiver disponível, o comando orienta executar `make collect-build`.

A pasta padrão é `~/Documentos/csvs`. Para escolher outra:

```bash
make collect CSV_INPUT_DIR="/caminho/dos/csvs"
```

Selecione o CSV de clientes. O arquivo deve ser não vazio e estar dentro da pasta configurada. Cancelar encerra a coleta. Os arquivos são acessados como somente leitura.

```bash
make collect COLLECT_ARGS="--include-movements"
make collect COLLECT_ARGS="--reprocess"
```

`--include-movements` abre também a seleção de movimentações; os arquivos devem ser diferentes. `--reprocess` cria uma nova execução mesmo quando o conteúdo já foi recebido.

Após a seleção, o sistema valida clientes com Pandas em lotes de 50 mil registros, incluindo conflitos entre lotes. O terminal apresenta os caminhos, as quantidades de registros válidos e rejeitados e as inconsistências agrupadas por motivo, sem exibir os valores dos registros. Um registro pode ter mais de uma inconsistência. Movimentações ainda não são validadas. Os clientes aceitos, as pendências e o resumo são salvos no PostgreSQL. Clientes existentes são atualizados pelo `cliente_id`; os rejeitados ficam em `client_pending`, separados do cadastro de clientes. A integração com Power BI é uma etapa futura.

## Migrações

Aplique as migrações disponíveis e consulte a versão do banco:

```bash
docker compose --profile tools run --build --rm migrations
docker compose --profile tools run --rm migrations alembic current
```

As migrações não são aplicadas automaticamente ao iniciar a API. O downgrade das
gerações de reprocessamento é recusado quando há mais de uma geração do mesmo
conteúdo, evitando descartar o histórico silenciosamente.

## Testes e qualidade

Execute os testes unitários, de banco e de API:

```bash
docker compose --profile tests run --build --rm playwright
```

Execute o lint:

```bash
docker compose --profile tests run --build --rm --no-deps playwright ruff check --no-cache app tests migrations scripts
```

O GitHub Actions executa em pushes e pull requests para `master`, ou manualmente. A pipeline valida os arquivos Compose, constrói as imagens, verifica dependências, lint, migrações e testes. Usa um banco temporário, não abre o seletor gráfico e não faz deploy.

### Revisão de PRs com IA

A revisão usa [GitHub Agentic Workflows (`gh-aw`)](https://github.github.com/gh-aw/)
com a engine Pi e o endpoint compatível com OpenAI da Groq. A configuração e as
instruções ficam em `.github/workflows/ai-review.md`; o Actions executa o arquivo
compilado `.github/workflows/ai-review.lock.yml`. Não há SDK Python ou serviço de
IA no runtime da API.

Configure `GROQ_API_KEY` em **Settings → Environments → github-ai-review →
Environment secrets** e restrinja esse ambiente à branch `master`, quando o plano
permitir. O modelo configurado é `groq/openai/gpt-oss-120b`; confirme sua
disponibilidade e os limites na conta Groq. O `.env` local não é carregado pelo
Actions. A compilação valida a configuração, mas não confirma acesso ao modelo
nem substitui uma execução real de revisão.

O evento `pull_request_target` analisa PRs abertos ou atualizados do próprio
repositório para `master`; rascunhos e forks são ignorados. O workflow não faz
checkout nem executa código do PR. A pipeline de testes continua independente,
com `pull_request` e credenciais temporárias. Os arquivos da automação precisam
estar na `master` para ativar esse fluxo.

Antes da inferência, uma etapa busca os patches pela API do GitHub e executa
Gitleaks `8.30.0`, com binário e checksum fixados. Arquivos `.env`, CSVs, fixtures,
anexos e nomes sensíveis são excluídos. Depois da verificação, o patch preparado é
acrescentado ao prompt inicial e Bash fica desativado, evitando uma chamada separada
para leitura do patch. O Pi pode fazer uma repetição para falha transitória, com atraso
inicial de 2 segundos e máximo de 15 segundos; retries do provedor ficam desativados.
O limite é de 20 arquivos e 3 mil caracteres de patch; arquivos omitidos inteiros são
indicados como cobertura parcial. A saída está limitada a 512 tokens e o workflow a
dois turnos. Isso reduz contexto e orçamento de saída, mas não garante que cada
requisição caiba nos 8.000 TPM: tokenização, resposta e contexto do agente variam.
Suspeita de segredo, falha do detector ou mudança do PR durante a preparação
interrompem a revisão antes do envio dos patches.
Essa verificação não garante identificar todo segredo ou dado pessoal.

O agente tem permissões de leitura e rede limitada pela configuração do `gh-aw`.
As ferramentas não recebem autorização para executar código do PR ou alterar
arquivos. O framework oferece comandos seguros por padrão; essa restrição de
comandos não equivale a uma barreira de acesso a todos os arquivos do runner.
Uma etapa separada de `safe-outputs` valida e publica no máximo um comentário no
PR, com o commit analisado, a cobertura e até cinco apontamentos. O agente não
aprova nem faz merge. A revisão é auxiliar e não deve ser uma verificação
obrigatória para merge. Consulte também **Actions → Groq agentic PR review** para
diagnosticar falhas, permissões e limites do provedor.

A versão utilizada do compilador é `gh-aw v1.4.8`. Ao alterar o Markdown,
recompile com essa versão e versione o `.lock.yml` junto da alteração:

```bash
gh aw compile ai-review --no-check-update \
  --action-mode action --action-tag 77d9990c6365a3aec005be071518ac236abafce5
```

O CI recompila e confere se o arquivo gerado está atualizado, sem chamar a IA.
O detector adicional de ameaças por IA fica desativado: nessa versão, ele ainda
exige Copilot, mesmo com Pi configurado. Isso não desativa o Gitleaks anterior à
inferência, o sandbox ou a validação dos comentários pelo `safe-outputs`.

Mantenha a `master` protegida e revise mudanças na automação. Antes de tornar o repositório público, confira as
políticas de `pull_request_target` em **Settings → Actions → Policies**, sem
habilitar checkout inseguro de PRs. Referências:
[engine Pi](https://github.github.com/gh-aw/reference/engines/pi/),
[safe outputs](https://github.github.com/gh-aw/reference/safe-outputs/) e
[uso seguro do evento](https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target).

## Operação local

```bash
docker compose ps          # Estado dos serviços
docker compose logs -f    # Acompanhar logs
docker compose down       # Parar os serviços
```

Alterações no código da API têm recarregamento automático. Após alterar dependências, Dockerfiles ou testes, reconstrua as imagens com `--build`.

Os volumes preservam os dados ao parar os serviços. Usar `down --volumes` apaga os dados persistidos. Alterar senhas no `.env` não atualiza automaticamente as credenciais de volumes já inicializados.

Os logs possuem mascaramento de padrões sensíveis e ocultam query strings nos acessos. Essa proteção não substitui o cuidado de evitar registrar dados pessoais e segredos.

## Autenticação

A dependência de proteção usa um token Bearer compartilhado, configurado por
`API_ACCESS_TOKEN` no `.env` (mínimo de 32 caracteres ASCII, sem espaços).
Para gerar um valor aleatório, execute:

```bash
docker compose run --rm --no-deps api python -c 'import secrets; print(secrets.token_urlsafe(32))'
```

Configure o valor no `.env` e recrie a API com `docker compose up -d api`.
Nas futuras rotas protegidas, envie `Authorization: Bearer <token>`.
Token ausente ou inválido retorna 401; configuração ausente ou inválida retorna 503.

A consulta `GET /imports/validations/{result_id}` exige o token.
`/health` e a documentação continuam públicos. Não há login, usuários ou permissões
individuais nesta etapa; o token concede um acesso compartilhado. Fora do ambiente
local, utilize HTTPS.

## Consultar resultados de validação

Aplique as migrations antes de executar a coleta:

```bash
docker compose --profile tools run --build --rm migrations
make collect
```

O comando informa `validation_id` e `result_url`. Em `http://localhost:8000/docs`,
clique em **Authorize**, informe apenas o token configurado e execute
`GET /imports/validations/{result_id}` com o ID retornado pela coleta.

A resposta contém data, contagens e inconsistências agrupadas por código, sem
caminhos locais ou valores dos registros. Token ausente ou inválido retorna 401;
resultado inexistente retorna 404. Resultados de execuções anteriores que apenas
imprimiam no terminal não foram armazenados; execute novamente a coleta.

## Padronização e dados faltantes

O Pandas trabalha por lotes e preserva os CSVs originais. Remove espaços nas pontas,
padroniza tipo de pessoa e status e remove pontuação dos documentos.

A política atual para dados fictícios permite nome ausente como `Não informado`,
e-mail inválido e renda ou data inválida como nulos. O status `SUSPENSO` é permitido.
IDs e documentos inválidos ou conflitantes continuam rejeitados.

O resumo apresenta `corrected_rows`, `corrections_by_field`, `incomplete_rows` e
`missing_by_field`. Um registro pode ser aceito e ainda ter campos faltantes;
as contagens de campos podem se sobrepor. Elas incluem todos os registros analisados,
inclusive os rejeitados por outros motivos.

Cada linha preparada tem `missing_fields` com os campos incompletos. A tabela de
clientes armazena essa lista para apoiar relatórios de qualidade no BI.
A lista permite filtrar clientes com dados faltantes no BI. O dashboard ainda não está implementado.

Use `make collect` novamente para gerar um resultado com a nova política.
Relatórios antigos não são recalculados e recebem contagens de qualidade zeradas por
compatibilidade, sem indicar que seus dados estavam completos.

### Persistência das importações

A primeira passagem pelo CSV identifica duplicidades e conflitos entre lotes. Na
segunda, `imports` lê os chunks e `clients` extrai os campos, normaliza, corrige,
valida e grava aceitos e rejeitados.

A coleta grava os clientes aceitos, as pendências e o resumo em uma única transação por arquivo.
Uma falha antes da confirmação reverte as gravações da tentativa. Erros transitórios
de conexão, serialização ou deadlock permitem até três tentativas da carga inteira.
Os lotes limitam o uso de memória, sem confirmar cargas incompletas.

O conteúdo SHA-256 identifica o arquivo: repetir os mesmos bytes, mesmo com outro nome,
retorna o resultado anterior (`reused: true`). Um arquivo alterado gera nova importação
e atualiza os campos informados dos clientes aceitos com o mesmo `cliente_id`.
Campos ausentes ou inválidos não apagam valores válidos existentes de nome, e-mail,
renda ou data. Sem uma versão de atualização fornecida pela origem, prevalece a
ordem de processamento. `data_cadastro` não é uma data de atualização.
Registros rejeitados não alteram cadastros existentes. Documentos são conferidos
também contra os clientes já salvos, sob bloqueio transacional compartilhado com
a resolução de pendências.

A resposta informa `clients_persisted` e `import_id`. Na tabela `import_records`,
`saved_rows` conta linhas aceitas gravadas, incluindo atualizações, e `rejected_rows`
conta linhas rejeitadas. O resumo mantém contagens por motivo.
Movimentações permanecem sem validação ou persistência.

### Pendências de clientes

`client_pending` preserva os valores recebidos e todos os motivos de rejeição, com
um identificador próprio, vínculo à importação, índice original do DataFrame e
status `PENDING`. Esse índice não representa o número físico da linha no CSV.
Clientes aceitos com ausências permitidas continuam em `clients`, com `missing_fields`.

A consulta de resumo não expõe os valores das pendências. As rotas abaixo usam o
mesmo token Bearer da consulta de importações:

- `GET /clients/pending`: paginação `limit` (1–100), `offset` e filtros `import_id`, `reason`, `status` (`PENDING` ou `RESOLVED`).
- `PATCH /clients/pending/{pending_id}/resolve`: correções e exclusões explícitas; revalida e salva o cliente junto com a resolução.

Exemplo de corpo para corrigir um documento:

```json
{"corrections": {"cpf_cnpj": "00123456789"}, "clear_fields": []}
```

`clear_fields` permite remover explicitamente `email`, `renda_mensal` ou
`data_cadastro`. Uma correção inválida não é confirmada. IDs originalmente duplicados
exigem um ID substituto explícito. A linha original e os motivos permanecem imutáveis;
`corrected_data` registra a proposta normalizada e `resolution_request` guarda a solicitação aplicada; valores válidos preservados são consultados no cadastro atual. Repetir a mesma
resolução é idempotente; uma requisição diferente para uma pendência resolvida retorna
409. O token compartilhado não identifica um operador individual.

Resolver uma pendência não altera o resumo histórico da importação. A situação atual
é consultada pelo status das pendências. Não há resolução automática por nova carga.

Importações e relatórios antigos não recebem pendências retroativamente. Repetir
um arquivo já concluído retorna o resultado anterior, sem recriar suas pendências.

### Reprocessamento e tentativas

A importação comum reutiliza o resultado concluído mais recente do mesmo conteúdo.
`--reprocess` gera nova execução com `generation`, `reprocess_of` e `rules_version`.
As regras atuais são registradas como `clients-v2`; execuções antigas permanecem v1.
O arquivo original precisa continuar disponível para reprocessar toda a carga.

No reprocessamento forçado, desconexões com confirmação incerta não são repetidas
automaticamente, evitando uma geração adicional acidental. Deadlock e serialização
com rollback confirmado continuam sujeitos ao retry.

Cada tentativa é registrada em `import_attempts`, em transação independente dos
clientes, com início, fim, etapa e código de erro sem valores das linhas. Um rollback
preserva esse registro. `GET /imports/attempts` exige Bearer e permite paginação e
filtros por importação e status. Se o banco estiver indisponível, a auditoria é de
melhor esforço; uma interrupção abrupta pode deixar a tentativa em `RUNNING`.

### Consultas para BI

As views instaladas pelas migrações oferecem:

| View | Conteúdo |
|---|---|
| `bi_clients` | Cadastros aceitos e qualidade atual dos campos. |
| `bi_incomplete_clients` | Cadastros com campos faltantes. |
| `bi_pending_clients` | Pendências abertas e resolvidas, sem os valores brutos. |
| `bi_pending_reasons` | Uma linha por motivo; use `COUNT(DISTINCT pending_id)` para contar pendências. |
| `bi_import_history` | Execuções, versões, gerações e contagens históricas. |
| `bi_import_attempts` | Tentativas, duração e falhas, inclusive sem carga confirmada. |

```sql
SELECT status, count(*) FROM bi_pending_clients GROUP BY status;
SELECT reason, count(DISTINCT pending_id) FROM bi_pending_reasons
WHERE status = 'PENDING' GROUP BY reason;
```

As views preparam a consulta pelo BI; nenhum dashboard ou conexão de Power BI é criado automaticamente.

### Medição de desempenho

```bash
make benchmark BENCHMARK_ROWS=1000000 BENCHMARK_CHUNK_SIZE=50000
```

O comando gera dados fictícios, mede uma importação e remove o schema de benchmark
no mesmo PostgreSQL configurado. Não altera cadastros existentes. A saída informa
tempo, linhas por segundo, pico de RSS do processo e amostras de espera por lock.
O tempo exclui geração do CSV e criação do schema; RSS inclui a vida do processo.
A amostragem a cada 100 ms pode não capturar locks curtos. Sem outro importador, o
teste não estima contenção de produção. Interrupção forçada pode exigir remover
manualmente o schema `benchmark_*` criado pela execução.

Medição local em 25/12/2026, com dados fictícios e 1% de documentos inválidos:

| Linhas | Chunk | Tempo | Pico de RSS do Python | Aceitos | Pendências |
|---:|---:|---:|---:|---:|---:|
| 10.000 | 2.000 | 4,193 s | 128,1 MiB | 9.900 | 100 |
| 100.000 | 50.000 | 36,674 s | 321,8 MiB | 99.000 | 1.000 |
| 1.000.000 | 50.000 | 360,054 s | 338,7 MiB | 990.000 | 10.000 |

A medição de 1 milhão serve como referência inicial: começou antes da inclusão do
índice de busca de documentos; a medição complementar de 100 mil linhas já usa o índice. A máquina também executou verificações durante o
ensaio; não é uma garantia de latência de produção. Não foram observadas esperas por
lock nas 3.115 amostras dessa carga. Os schemas de medição foram removidos ao final.

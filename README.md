# API DataHub

Plataforma de Gestão e Inteligência de Dados.

Base local de desenvolvimento com FastAPI, PostgreSQL 17 e pgAdmin 4.

## Arquitetura

O projeto segue um monólito modular: uma aplicação FastAPI, organizada por responsabilidade.

Priorizamos responsabilidade única (SRP) e inversão de dependência (DIP): configuração e mascaramento ficam separados, e o formatador é escolhido na composição da aplicação. Outros princípios serão aplicados conforme a necessidade.

```text
app/
├── main.py                     # Inicialização e composição dos módulos
├── core/
│   ├── logging_config.py       # Configuração dos logs
│   └── log_redaction.py        # Regras de mascaramento
├── database/
│   ├── base.py                 # Metadados dos modelos
│   └── session.py              # Conexão e ciclo de vida das sessões
└── modules/
    └── health/
        ├── __init__.py          # Interface pública do módulo
        └── routes.py            # Rota /health
```

Cada módulo concentra suas rotas e regras. A comunicação entre módulos deve usar interfaces públicas, sem acessar diretamente modelos ou repositórios internos de outros módulos. `core/` reúne apenas infraestrutura compartilhada e não depende dos módulos.

Novos módulos e arquivos de serviços, schemas, modelos ou repositórios serão criados quando houver funcionalidades que precisem deles. `main.py` compõe a aplicação e registra os routers.

## Executar

Pré-requisito: Docker com o plugin Docker Compose.

Se ainda não existir `.env`, copie o modelo:

```bash
cp .env.example .env
```

Preencha `POSTGRES_PASSWORD` e `PGADMIN_DEFAULT_PASSWORD` com senhas diferentes antes de iniciar. O `.env` local não deve ser versionado nem é enviado para o build da imagem.

```bash
docker compose up -d --build --wait
docker compose ps
```

Com as portas padrão:

- API: http://localhost:8000/health
- Documentação interativa: http://localhost:8000/docs
- pgAdmin: http://localhost:5050
- PostgreSQL no host: `localhost:5434`

O login do pgAdmin usa `PGADMIN_DEFAULT_EMAIL` e `PGADMIN_DEFAULT_PASSWORD` do `.env`.

## Conectar o pgAdmin ao banco

Em **Register > Server**, escolha um nome para a conexão. Na aba **Connection**, preencha:

| Campo | Valor |
| --- | --- |
| Host name/address | `postgres` |
| Port | `5432` |
| Maintenance database | Valor de `POSTGRES_DB` |
| Username | Valor de `POSTGRES_USER` |
| Password | Valor de `POSTGRES_PASSWORD` |

Dentro da rede Docker, o host é `postgres`, mesmo se a porta publicada na máquina for alterada.

## Banco de dados

O SQLAlchemy usa Psycopg e as variáveis `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` e `DB_PASSWORD`, fornecidas pelo Compose a partir do `.env`.

O pool pertence à aplicação e é liberado no encerramento. A dependência `get_session`, disponível em `app.database`, fornece uma sessão por requisição e a fecha ao final. Transações não confirmadas são desfeitas; gravações exigem `session.commit()` explícito. Use essa dependência com `Depends(get_session)` em rotas síncronas (`def`).

A inicialização configura o pool sem conectar imediatamente. `/health` continua verificando apenas a API. Os modelos de negócio serão definidos nas próximas etapas.

Para testar a conexão e as transações:

```bash
docker compose --profile tests run --build --rm playwright python -m pytest -q -p no:cacheprovider tests/integration
```

Os testes usam consultas de leitura e uma tabela temporária da própria conexão, removida ao encerrá-la. Na pipeline, executam contra um banco temporário em uma etapa própria.

## Migrações com Alembic

O Alembic usa a mesma conexão da API. Configuração em `alembic.ini` e scripts em `migrations/`, seguindo o [fluxo oficial](https://alembic.sqlalchemy.org/en/latest/tutorial.html).

Para aplicar migrações e consultar a versão atual:

```bash
docker compose --profile tools run --build --rm migrations
docker compose --profile tools run --rm migrations alembic current
```

Quando houver modelos, herde de `app.database.Base` e importe-os em `migrations/env.py`. Gere uma revisão e confira o arquivo antes de aplicá-la:

```bash
docker compose --profile tools run --rm --user "$(id -u):$(id -g)" migrations alembic revision --autogenerate -m "create customers"
```

As revisões são salvas em `migrations/versions/` no host. Ainda não há revisões nem tabelas de negócio. As migrações são executadas por comando, sem aplicação automática ao iniciar a API. A pipeline verifica `upgrade head` e `alembic check` em seu banco temporário.

## Desenvolvimento

O Compose monta `app/` e ativa recarregamento automático. Alterações no código aparecem sem rebuild; alterações em dependências ou no Dockerfile exigem reconstruir a imagem.

A API executa com usuário sem privilégios de administrador. `/health` verifica a resposta HTTP da API; não testa conexão com o banco. A conexão com PostgreSQL e as sessões são gerenciadas por `app/database/session.py`.

As portas ficam restritas à máquina local. Se estiverem ocupadas, ajuste `API_PORT`, `POSTGRES_PORT` ou `PGADMIN_PORT` no `.env`.

Para acompanhar os logs e parar os serviços:

```bash
docker compose logs -f
docker compose down
```

`docker compose down` preserva os volumes. A opção `--volumes` remove os dados persistidos. Alterar senhas no `.env` após a primeira inicialização não altera automaticamente as credenciais já gravadas no PostgreSQL ou no pgAdmin.

## Testes de API com Playwright

As dependências de teste ficam em `requirements-dev.txt`, separadas das dependências da API. Os testes ficam em `tests/e2e/` e executam em um container próprio, disponível pelo perfil `tests`.

Com o `.env` configurado, execute:

```bash
docker compose --profile tests run --build --rm playwright
```

Esse comando constrói a imagem de testes, inicia a API e o PostgreSQL se necessário, aguarda a API ficar saudável e executa os testes. O pgAdmin não é necessário nessa execução. O container de testes é removido ao terminar; a API e o PostgreSQL continuam disponíveis. Para parar o ambiente, use `docker compose down`.

O teste inicial consulta `/health` pela rede Docker e verifica HTTP 200, o tipo de conteúdo JSON e a resposta `{"status": "ok"}`. Ele não altera dados nem comprova a integração da API com o banco.

O Playwright usa seu cliente HTTP, sem iniciar navegador. Esta imagem não instala Chromium, Firefox ou WebKit. Referência: [testes de API com Playwright Python](https://playwright.dev/python/docs/api-testing).

Os testes são copiados para a imagem. Execute novamente o comando com `--build` após alterar testes ou dependências. O serviço de testes utiliza `API_BASE_URL=http://api:8000`; fora do Docker, a fixture usa `http://localhost:8000` por padrão.

## Lint

O Ruff verifica erros comuns e a organização dos imports em `app/`, `tests/` e `migrations/`. Execute localmente:

```bash
docker compose --profile tests run --build --rm --no-deps playwright ruff check --no-cache app tests migrations
```

A pipeline executa essa mesma verificação antes dos testes. Configuração: `ruff.toml`.

## Integração contínua com GitHub Actions

A pipeline executa em pushes e pull requests para `master` ou manualmente pela aba **Actions**.

Ela constrói as imagens Docker, verifica as dependências e executa os testes unitários e de API em etapas separadas. Os testes de API usam Playwright e um banco temporário. O ambiente de testes é removido ao final.

Configuração: `.github/workflows/ci.yml`. Não exige secrets e não faz deploy.

## Mascaramento de logs

Os logs da API e do Uvicorn substituem senhas, tokens e dados pessoais reconhecidos por `***`. As query strings são ocultadas nos logs de acesso.

Use `logging.getLogger(__name__)` e evite registrar dados sensíveis. A proteção cobre os padrões configurados; `print()` e novos handlers não são protegidos automaticamente.

Os testes de mascaramento executam pelo serviço `playwright`, localmente e na pipeline.

## Validação de clientes em chunks

`ClientImportService.validate_csv()` lê o CSV por lotes (50 mil registros por padrão)
e entrega um `ClientValidationReport` por lote:

```python
from contextlib import closing
from app.modules.imports import ClientImportService

with closing(ClientImportService().validate_csv(caminho_csv, chunk_size=50_000)) as reports:
    for report in reports:
        print(report.total_rows, report.invalid_rows, report.total_issues)
```

A primeira passagem identifica IDs repetidos e documentos conflitantes no arquivo
inteiro; a segunda valida os lotes, incluindo todas as ocorrências desses conflitos.
Mantenha o arquivo inalterado durante o processamento. Os índices são posições dos
registros a partir de zero, não números físicos de linhas do CSV.

Não acumule os relatórios em uma lista. Linhas e inconsistências ficam restritas ao
lote atual, mas as chaves globais ainda ocupam memória proporcional aos IDs e
documentos distintos. Esta etapa só valida: não grava nem aprova dados no banco.
Persistência em lotes no PostgreSQL será uma etapa posterior.

### Responsabilidades das classes de importação

- `CsvReader`: leitura e fechamento do parser, cabeçalhos e retorno ao início do arquivo.
- `ClientNormalizer`: prepara colunas de comparação por lote, preservando a origem.
- `ClientRules`: aplica critérios de validação e retorna máscaras booleanas.
- `ClientValidationContext`: acumula conflitos entre lotes e libera índices auxiliares ao finalizar.
- `ClientImportService`: coordena as etapas e monta os relatórios Pydantic.

O serviço aceita um caminho informado pelo chamador ou um stream binário reposicionável,
como o arquivo de um upload. Não há leitura automática de diretórios. Streams recebidos
continuam sob responsabilidade do chamador e permanecem abertos após a validação.

# API DataHub

Plataforma de gestão e inteligência de dados cadastrais, financeiros e operacionais, em desenvolvimento. O sistema segue a arquitetura de monólito modular.

## Tecnologias

- Python, FastAPI e Pydantic.
- Pandas para processamento e validação de dados em lotes.
- PostgreSQL 17, SQLAlchemy, Psycopg e Alembic.
- Docker e Docker Compose.
- Zenity para seleção gráfica de CSVs no Linux.
- Pytest, Playwright, Ruff e GitHub Actions para testes e integração contínua.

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

A coleta local permite selecionar um CSV de clientes e outro de movimentações, com qualquer nome:

```bash
make collect
```

A pasta padrão é `~/Documentos/csvs`. Para escolher outra:

```bash
make collect CSV_INPUT_DIR="/caminho/dos/csvs"
```

Selecione primeiro clientes e depois movimentações. Os arquivos devem ser CSVs diferentes, não vazios e estar dentro da pasta configurada. Cancelar encerra a coleta. Os arquivos são acessados como somente leitura.

Atualmente, a coleta verifica os arquivos e exibe seus caminhos. O processamento de clientes com Pandas está implementado separadamente, com validação por lotes de 50 mil registros e identificação de conflitos entre lotes. A coleta ainda não aciona essa validação, e a persistência dos registros não está implementada. A integração com Power BI é uma etapa futura.

## Migrações

Aplique as migrações disponíveis e consulte a versão do banco:

```bash
docker compose --profile tools run --build --rm migrations
docker compose --profile tools run --rm migrations alembic current
```

As migrações não são aplicadas automaticamente ao iniciar a API.

## Testes e qualidade

Execute os testes unitários, de banco e de API:

```bash
docker compose --profile tests run --build --rm playwright
```

Execute o lint:

```bash
docker compose --profile tests run --build --rm --no-deps playwright ruff check --no-cache app tests migrations
```

O GitHub Actions executa em pushes e pull requests para `master`, ou manualmente. A pipeline valida os arquivos Compose, constrói as imagens, verifica dependências, lint, migrações e testes. Usa um banco temporário, não abre o seletor gráfico e não faz deploy.

## Operação local

```bash
docker compose ps          # Estado dos serviços
docker compose logs -f    # Acompanhar logs
docker compose down       # Parar os serviços
```

Alterações no código da API têm recarregamento automático. Após alterar dependências, Dockerfiles ou testes, reconstrua as imagens com `--build`.

Os volumes preservam os dados ao parar os serviços. Usar `down --volumes` apaga os dados persistidos. Alterar senhas no `.env` não atualiza automaticamente as credenciais de volumes já inicializados.

Os logs possuem mascaramento de padrões sensíveis e ocultam query strings nos acessos. Essa proteção não substitui o cuidado de evitar registrar dados pessoais e segredos.

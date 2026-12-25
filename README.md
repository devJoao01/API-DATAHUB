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

A coleta local permite selecionar um CSV de clientes e outro de movimentações, com qualquer nome.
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

Selecione primeiro clientes e depois movimentações. Os arquivos devem ser CSVs diferentes, não vazios e estar dentro da pasta configurada. Cancelar encerra a coleta. Os arquivos são acessados como somente leitura.

Após a seleção, o sistema valida clientes com Pandas em lotes de 50 mil registros, incluindo conflitos entre lotes. O terminal apresenta os caminhos, as quantidades de registros válidos e rejeitados e as inconsistências agrupadas por motivo, sem exibir os valores dos registros. Um registro pode ter mais de uma inconsistência. Movimentações ainda não são validadas. Os clientes aceitos, as pendências e o resumo são salvos no PostgreSQL. Clientes existentes são atualizados pelo `cliente_id`; os rejeitados ficam em `client_pending`, separados do cadastro de clientes. A integração com Power BI é uma etapa futura.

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
e atualiza todos os campos dos clientes aceitos com o mesmo `cliente_id`, inclusive
campos ausentes sinalizados em `missing_fields`. Registros rejeitados não alteram cadastros existentes.

A resposta informa `clients_persisted` e `import_id`. Na tabela `import_records`,
`saved_rows` conta linhas aceitas gravadas, incluindo atualizações, e `rejected_rows`
conta linhas rejeitadas. O resumo mantém contagens por motivo.
Movimentações permanecem sem validação ou persistência.

### Pendências de clientes

`client_pending` preserva os valores recebidos e todos os motivos de rejeição, com
um identificador próprio, vínculo à importação, índice original do DataFrame e
status `PENDING`. Esse índice não representa o número físico da linha no CSV.
Clientes aceitos com ausências permitidas continuam em `clients`, com `missing_fields`.

A consulta de resumo não expõe os valores das pendências. A correção, revalidação e
resolução das pendências ainda não têm comando, endpoint ou interface; não ocorre
promoção automática para `clients`. A estrutura mantém campos para registrar a resolução.

Importações e relatórios antigos não recebem pendências retroativamente. Repetir
um arquivo já concluído retorna o resultado anterior, sem recriar suas pendências.

# API DataHub

Plataforma de Gestão e Inteligência de Dados.

Base local de desenvolvimento com FastAPI, PostgreSQL 17 e pgAdmin 4.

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

## Desenvolvimento

O Compose monta `app/` e ativa recarregamento automático. Alterações no código aparecem sem rebuild; alterações em dependências ou no Dockerfile exigem reconstruir a imagem.

A API executa com usuário sem privilégios de administrador. `/health` verifica a resposta HTTP da API; não testa conexão com o banco. As variáveis de conexão já estão disponíveis no container, mas o acesso ao PostgreSQL pelo Python será implementado em uma próxima etapa.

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

## Integração contínua com GitHub Actions

A pipeline executa em pushes e pull requests para `master` ou manualmente pela aba **Actions**.

Ela constrói as imagens Docker, verifica as dependências e executa os testes com Playwright usando um banco temporário. O ambiente de testes é removido ao final.

Configuração: `.github/workflows/ci.yml`. Não exige secrets e não faz deploy.

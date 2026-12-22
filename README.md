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

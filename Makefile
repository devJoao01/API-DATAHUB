.DEFAULT_GOAL := collect

CSV_INPUT_DIR ?= $(HOME)/Documentos/csvs
COLLECT_IMAGE ?= api-datahub-collector:local
COLLECT_ARGS ?=
export CSV_INPUT_DIR COLLECT_IMAGE

DEV_COMPOSE = docker compose -f compose.yaml -f compose.dev.yaml
COLLECT_COMPOSE = docker compose -f compose.yaml -f compose.collect.yaml --profile collect

.PHONY: dev dev-admin collect collect-build
dev:
	$(DEV_COMPOSE) up -d --wait api

dev-admin:
	$(DEV_COMPOSE) --profile admin up -d --wait pgadmin

collect:
	@docker image inspect "$(COLLECT_IMAGE)" >/dev/null 2>&1 || { \
		echo "Imagem de coleta indisponível. Execute: make collect-build"; exit 1; \
	}
	$(COLLECT_COMPOSE) run --pull never --rm local-collector python -m app.modules.automations.commands.collect_local --input-dir /input $(COLLECT_ARGS)

collect-build:
	$(COLLECT_COMPOSE) build local-collector

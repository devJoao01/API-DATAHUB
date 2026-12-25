.DEFAULT_GOAL := collect

CSV_INPUT_DIR ?= $(HOME)/Documentos/csvs
COLLECT_IMAGE ?= api-datahub-collector:local
COLLECT_ARGS ?=
export CSV_INPUT_DIR COLLECT_IMAGE

COLLECT_COMPOSE = docker compose -f compose.yaml -f compose.collect.yaml --profile collect

.PHONY: collect collect-build benchmark
collect:
	@docker image inspect "$(COLLECT_IMAGE)" >/dev/null 2>&1 || { \
		echo "Imagem de coleta indisponível. Execute: make collect-build"; exit 1; \
	}
	$(COLLECT_COMPOSE) run --pull never --rm local-collector python -m app.modules.automations.commands.collect_local --input-dir /input $(COLLECT_ARGS)

collect-build:
	$(COLLECT_COMPOSE) build local-collector

BENCHMARK_ROWS ?= 1000000
BENCHMARK_CHUNK_SIZE ?= 50000
benchmark:
	docker compose --profile tools run --rm -v "$(CURDIR)/scripts:/app/scripts:ro" migrations python -m scripts.benchmark_import --rows $(BENCHMARK_ROWS) --chunk-size $(BENCHMARK_CHUNK_SIZE)

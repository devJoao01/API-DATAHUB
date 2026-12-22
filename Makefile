.DEFAULT_GOAL := collect

CSV_INPUT_DIR ?= $(HOME)/Documentos/csvs
export CSV_INPUT_DIR

.PHONY: collect
collect:
	docker compose -f compose.yaml -f compose.collect.yaml --profile collect run --build --rm local-collector

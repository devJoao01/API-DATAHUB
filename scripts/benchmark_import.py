"""Measure generated CSV ingestion in a disposable schema of the configured database.

Run inside the existing application container; no production clients are changed.
"""
import argparse
import csv
import json
import resource
import tempfile
import threading
import time
from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine, text

from app.database import Base, Database, create_database, get_database_url
from app.modules.imports import ImportService
from app.modules.imports.constants import DEFAULT_IMPORT_CHUNK_SIZE


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=1_000_000)
    parser.add_argument("--chunk-size", type=int, default=DEFAULT_IMPORT_CHUNK_SIZE)
    arguments = parser.parse_args()
    if arguments.rows <= 0 or arguments.chunk_size <= 0:
        parser.error("--rows and --chunk-size must be positive integers.")
    observer = create_database()
    identifier = uuid4().hex
    schema = "benchmark_" + identifier
    application = "datahub_benchmark_" + identifier
    engine = create_engine(
        get_database_url(), hide_parameters=True,
        connect_args={"connect_timeout": 5, "application_name": application},
    )
    database = Database(engine.execution_options(schema_translate_map={None: schema}))
    stop = threading.Event()
    samples = {"lock_wait_samples": 0, "total_samples": 0}
    monitor_errors = []

    def monitor() -> None:
        try:
            with observer.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
                while not stop.wait(0.1):
                    waiting = connection.scalar(text(
                        "SELECT count(*) FROM pg_stat_activity "
                        "WHERE application_name = :application AND wait_event_type = 'Lock'"
                    ), {"application": application})
                    samples["lock_wait_samples"] += int(waiting > 0)
                    samples["total_samples"] += 1
        except Exception as error:
            monitor_errors.append(type(error).__name__)

    created = False
    thread = None
    try:
        with observer.engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        created = True
        Base.metadata.create_all(database.engine)
        with tempfile.TemporaryDirectory(prefix="datahub-benchmark-") as folder:
            source = Path(folder) / "clients.csv"
            with source.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.writer(stream, delimiter=";")
                writer.writerow([
                    "cliente_id", "tipo_pessoa", "cpf_cnpj", "nome", "email", "agencia",
                    "data_cadastro", "status", "renda_mensal",
                ])
                for index in range(arguments.rows):
                    writer.writerow([
                        f"{index:09d}", "PF", "invalid" if index % 100 == 0 else f"{index + 1:011d}",
                        "Benchmark", "benchmark@example.com", "0001", "2024-01-01", "ATIVO", "1000,50",
                    ])
            thread = threading.Thread(target=monitor, daemon=True)
            thread.start()
            started = time.perf_counter()
            result = ImportService(database).import_csv(source, chunk_size=arguments.chunk_size)
            elapsed = time.perf_counter() - started
            stop.set()
            thread.join(timeout=5)
            print(json.dumps({
                "rows": arguments.rows, "chunk_size": arguments.chunk_size,
                "elapsed_seconds": round(elapsed, 3),
                "rows_per_second": round(arguments.rows / elapsed, 1),
                "peak_process_rss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
                "accepted": result.validation.clients.valid_rows,
                "pending": result.validation.clients.invalid_rows,
                **samples, "monitor_errors": monitor_errors,
                "measurement_scope": "single import; CSV generation and schema setup excluded from elapsed time",
                "limitations": "RSS covers process lifetime; 100ms sampling can miss short locks; no competing writer",
            }))
    finally:
        stop.set()
        if thread is not None:
            thread.join(timeout=5)
        database.close()
        if created:
            with observer.engine.begin() as connection:
                connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        observer.close()


if __name__ == "__main__":
    main()

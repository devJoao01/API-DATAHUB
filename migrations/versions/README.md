# Migration revisions

`3b64120e3040` preserves the empty baseline recorded in the development database.
`90dc73a77cbf` creates clients and import tracking tables.

Import new module models in `migrations/env.py` before generating migrations.
Review each revision before applying it. Run `alembic upgrade head` through the
Compose migrations service to apply pending revisions.

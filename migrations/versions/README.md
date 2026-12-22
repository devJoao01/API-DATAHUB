# Migration revisions

Alembic writes revision scripts here. No initial revision is needed until the first model exists.
Import each module's models in `migrations/env.py` before using `--autogenerate`,
so their tables are registered in `Base.metadata`. Review generated scripts before applying them.

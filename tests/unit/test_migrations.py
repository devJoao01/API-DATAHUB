import io
import shutil
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parents[2]


def test_offline_migrations_and_revision_template(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    values = {
        "DB_HOST": "unused.invalid",
        "DB_PORT": "5432",
        "DB_NAME": "datahub",
        "DB_USER": "datahub",
        "DB_PASSWORD": "example/@:#?% secret",
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)

    shutil.copytree(ROOT / "migrations", tmp_path / "migrations")
    config = Config(str(ROOT / "alembic.ini"), output_buffer=io.StringIO())
    config.set_main_option("script_location", str(tmp_path / "migrations"))
    revision = command.revision(config, message="test revision")
    source = Path(revision.path).read_text()
    compile(source, revision.path, "exec")
    assert "def upgrade()" in source
    assert "def downgrade()" in source

    # Offline SQL must work without connecting or interpolating credentials in an INI.
    command.upgrade(config, "head", sql=True)
    output = config.output_buffer.getvalue()
    assert "CREATE TABLE alembic_version" in output
    assert revision.revision in output
    assert values["DB_PASSWORD"] not in output
    assert "unused.invalid" not in output

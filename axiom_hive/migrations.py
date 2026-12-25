from pathlib import Path

from alembic import command
from alembic.config import Config
from flask import current_app


def _config() -> Config:
    root = Path(__file__).resolve().parents[1]
    config = Config(root / "alembic.ini")
    config.set_main_option(
        "sqlalchemy.url", current_app.config["SQLALCHEMY_DATABASE_URI"]
    )
    return config


def upgrade() -> None:
    command.upgrade(_config(), "head")


def stamp_head() -> None:
    command.stamp(_config(), "head")

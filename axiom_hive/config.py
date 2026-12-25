import os
from pathlib import Path


class Config:
    SECRET_KEY = os.environ.get("AXIOM_HIVE_SECRET_KEY", "local-development-only-change-me")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "AXIOM_HIVE_DATABASE_URI",
        f"sqlite:///{Path(__file__).resolve().parents[1] / 'instance' / 'axiom-hive.sqlite'}",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    EVALUATIONS_ENABLED = os.environ.get("AXIOM_HIVE_EVALUATIONS_ENABLED", "0") == "1"
    MAX_CONTENT_LENGTH = 4 * 1024 * 1024

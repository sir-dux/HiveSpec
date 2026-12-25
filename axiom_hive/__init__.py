import secrets
from pathlib import Path

from flask import Flask

from .config import Config
from .extensions import db


def create_app(config: dict[str, object] | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)
    if config:
        app.config.from_mapping(config)

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    if not app.config.get("SECRET_KEY"):
        secret_path = Path(app.instance_path) / "secret-key"
        if secret_path.exists():
            secret = secret_path.read_text().strip()
        else:
            secret = secrets.token_hex(32)
            secret_path.write_text(secret)
            secret_path.chmod(0o600)
        app.config["SECRET_KEY"] = secret
    db.init_app(app)

    from .cli import register_commands
    from .web.routes import web

    register_commands(app)
    app.register_blueprint(web)
    return app

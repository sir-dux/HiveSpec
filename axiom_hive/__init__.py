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
    db.init_app(app)

    from .cli import register_commands
    from .web.routes import web

    register_commands(app)
    app.register_blueprint(web)
    return app

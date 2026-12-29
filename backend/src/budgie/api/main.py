"""What `budgie serve` starts: the app on this profile's database and date."""

from fastapi import FastAPI

from budgie import config, db

from . import create_app


def create() -> FastAPI:
    settings = config.load()
    engine = db.engine(settings.database_url.get_secret_value())
    return create_app(engine, lambda: config.today(settings))

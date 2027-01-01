"""What `budgie serve` starts: the app on this profile's database and date."""

import atexit

from fastapi import FastAPI

from budgie import config, db, llm
from budgie.agents import Chat

from . import create_app


def create() -> FastAPI:
    settings = config.load()
    engine = db.engine(settings.database_url.get_secret_value())
    return create_app(engine, lambda: config.today(settings), chat=_chat(settings))


def _chat(settings: config.Settings) -> Chat | None:
    """None without a key for Claude.

    Not traced yet, even with a key for LangSmith. The design keeps it off until
    a first real trace has been looked at.
    """
    if settings.anthropic_key is None:
        return None
    url = settings.database_url.get_secret_value()
    memory = db.checkpoints(url)
    atexit.register(db.close, memory)
    return Chat(db.engine(url), memory, llm.chat(settings.anthropic_key))

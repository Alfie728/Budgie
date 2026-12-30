"""What `budgie serve` starts: the app on this profile's database and date."""

import atexit

from fastapi import FastAPI
from langsmith import Client

from budgie import config, db, llm
from budgie.agents import Chat, Tracing

from . import create_app


def create() -> FastAPI:
    settings = config.load()
    engine = db.engine(settings.database_url.get_secret_value())
    return create_app(engine, lambda: config.today(settings), chat=_chat(settings))


def _chat(settings: config.Settings) -> Chat | None:
    """None without a key for Claude. Traced only when there is a key for LangSmith."""
    if settings.anthropic_key is None:
        return None
    url = settings.database_url.get_secret_value()
    memory = db.checkpoints(url)
    atexit.register(db.close, memory)
    tracing = None
    if settings.langsmith_key is not None:
        client = Client(api_key=settings.langsmith_key.get_secret_value())
        tracing = Tracing(client=client, project=f"budgie-{settings.profile}")
    return Chat(db.engine(url), memory, llm.chat(settings.anthropic_key), tracing)

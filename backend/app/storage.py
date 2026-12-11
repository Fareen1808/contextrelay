import os
from pathlib import Path

from fastapi import Request
from sqlalchemy import JSON, ForeignKey, String, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from .hosted import hosted

DATA = Path(os.getenv("RELAY_DATA_DIR", "data")).resolve()
DATA.mkdir(mode=0o700, parents=True, exist_ok=True)


def database(directory):
    engine = create_engine(f"sqlite:///{directory / 'relay.sqlite3'}", hide_parameters=True)

    @event.listens_for(engine, "connect")
    def enable_constraints(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA secure_delete=ON")

    return engine


engine = database(DATA)

class Base(DeclarativeBase):
    pass


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    data: Mapped[dict] = mapped_column(JSON)


class SharedImport(Base):
    __tablename__ = "shared_imports"
    share_id: Mapped[str] = mapped_column(String, primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String, unique=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))


class Package(Base):
    __tablename__ = "packages"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    data: Mapped[dict] = mapped_column(JSON)


class Evaluation(Base):
    __tablename__ = "evaluations"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    data: Mapped[dict] = mapped_column(JSON)


def session(request: Request):
    directory = getattr(request.state, "directory", None)
    if directory is None and (hosted() or os.getenv("RELAY_MODE") == "demo"):
        # The only handlers allowed without a session serve static measured reports.
        yield None
        return
    tenant_engine = database(directory) if directory is not None else engine
    try:
        with Session(tenant_engine, info={"directory": directory or DATA,
                                         "demo": getattr(request.state, "demo", None)}) as db:
            yield db
    finally:
        if directory is not None:
            tenant_engine.dispose()

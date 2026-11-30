from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


_settings = get_settings()
# prepare_threshold=None: Neon's pooled endpoint (PgBouncer, transaction mode) breaks prepared statements.
engine = create_engine(
    _settings.sqlalchemy_url,
    pool_size=3,
    max_overflow=2,
    pool_pre_ping=True,   # Neon suspends idle compute; reconnect transparently
    pool_recycle=240,
    connect_args={"prepare_threshold": None},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

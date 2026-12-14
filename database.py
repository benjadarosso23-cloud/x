"""Conexión a SQLite con SQLAlchemy.

- `engine`: la conexión a la base de datos.
- `SessionLocal`: fábrica de sesiones (cada request usa la suya).
- `Base`: clase de la que heredan todos los modelos.
- `get_db`: dependencia de FastAPI que abre y cierra la sesión.
"""
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from config import DATABASE_URL

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})


@event.listens_for(engine, "connect")
def _activar_claves_foraneas(dbapi_connection, _record):
    """SQLite ignora las claves foráneas salvo que se active esta opción."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    """Clase base de todos los modelos."""


def get_db():
    """Entrega una sesión de base de datos y la cierra al terminar el request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

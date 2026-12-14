from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import crud
import models  # noqa: F401  (hace que SQLAlchemy conozca todas las tablas)
from config import BASE_DIR
from database import Base, SessionLocal, engine
from routers import challenges, friends, games, streaks
from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Al arrancar: crea las tablas si no existen y carga los datos iniciales."""
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        crud.seed_initial_data(db)
    yield


app = FastAPI(title="Random Challenges", version="1.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")

for module in (games, challenges, streaks, friends):
    app.include_router(module.router)


# ---- Errores: de excepciones de negocio a respuestas HTTP claras
def _error(status_code: int, message: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"detail": message})


@app.exception_handler(crud.NotFoundError)
async def not_found_handler(_request: Request, exc: crud.NotFoundError):
    return _error(404, str(exc))


@app.exception_handler(crud.ConflictError)
async def conflict_handler(_request: Request, exc: crud.ConflictError):
    return _error(409, str(exc))


@app.exception_handler(crud.BadRequestError)
async def bad_request_handler(_request: Request, exc: crud.BadRequestError):
    return _error(400, str(exc))


# ---- Páginas HTML (los datos los carga app.js llamando a la API)
PAGES = {
    "/": ("index.html", "inicio"),
    "/games": ("games.html", "videojuegos"),
    "/challenges": ("challenges.html", "desafios"),
    "/streaks": ("streaks.html", "rachas"),
    "/friends": ("friends.html", "amigos"),
}


def _register_page(path: str, template: str, page: str) -> None:
    @app.get(path, include_in_schema=False)
    def render(request: Request):
        return templates.TemplateResponse(request, template, {"page": page})

    render.__name__ = f"page_{page}"


for _path, (_template, _page) in PAGES.items():
    _register_page(_path, _template, _page)

"""Esquemas Pydantic: validan lo que entra por la API y definen lo que sale."""
import re
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

Difficulty = Literal["facil", "media", "dificil"]
Mode = Literal["auto", "ia", "online", "local"]

USERNAME_PATTERN = r"^[A-Za-z0-9_.-]{3,20}$"
FRIEND_CODE_PATTERN = r"^RC-[A-HJ-NP-Z2-9]{6}$"


class ORMModel(BaseModel):
    """Base para esquemas que se leen directamente desde los modelos de SQLAlchemy."""

    model_config = ConfigDict(from_attributes=True)


def _limpiar(valor: str) -> str:
    return " ".join(valor.split())


# --------------------------------------------------------------- Videojuegos
class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=40)

    _limpiar_nombre = field_validator("name")(_limpiar)


class CategoryOut(ORMModel):
    id: int
    name: str


class GameCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    category_id: Optional[int] = None
    owned: bool = True

    _limpiar_nombre = field_validator("name")(_limpiar)


class GameUpdate(BaseModel):
    """Todos los campos son opcionales: solo se cambia lo que se envía."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    category_id: Optional[int] = None
    owned: Optional[bool] = None

    @field_validator("name")
    @classmethod
    def _limpiar_nombre(cls, valor):
        return _limpiar(valor) if valor else valor


class GameOut(ORMModel):
    id: int
    name: str
    owned: bool
    category_id: Optional[int]
    category_name: Optional[str]


# ----------------------------------------------------------------- Desafíos
class GenerateRequest(BaseModel):
    game_id: Optional[int] = None  # None = elegir al azar entre mis juegos
    personal: bool = False  # True = actividad personal, sin videojuego
    difficulty: Difficulty = "media"
    mode: Mode = "auto"
    set_as_daily: bool = False  # True = reemplaza el desafío del día


class ChallengeOut(ORMModel):
    id: int
    title: str
    description: str
    difficulty: str
    game_id: Optional[int]
    game_name: Optional[str]
    origin: str
    source_name: str
    source_url: Optional[str]
    status: str
    daily_date: Optional[date]
    created_at: datetime
    completed_at: Optional[datetime]


class GenerateResponse(BaseModel):
    challenge: ChallengeOut
    notice: Optional[str] = None  # avisos como "IA no configurada, se usó el sistema local"


class ShareCodeOut(BaseModel):
    code: str


class ChallengeImport(BaseModel):
    code: str = Field(min_length=10, max_length=4000)


# ------------------------------------------------------------------- Rachas
class StreakCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)

    _limpiar_nombre = field_validator("name")(_limpiar)


class StreakOut(ORMModel):
    id: int
    name: str
    current_streak: int
    best_streak: int
    resets: int
    last_completed_date: Optional[date]
    total_days: int
    completed_today: bool
    created_at: datetime


class CalendarOut(BaseModel):
    year: int
    month: int
    days: list[date]


class DayCount(BaseModel):
    date: date
    count: int


class NamedCount(BaseModel):
    name: str
    count: int


class StatsOut(BaseModel):
    total_completed: int
    current_streak: int
    best_streak: int
    games_total: int
    games_owned: int
    completed_today: bool
    pending: int
    by_difficulty: list[NamedCount]
    by_origin: list[NamedCount]
    top_games: list[NamedCount]
    last_7_days: list[DayCount]


# ------------------------------------------------------------------- Amigos
class ProfileCreate(BaseModel):
    username: str = Field(pattern=USERNAME_PATTERN)


class ProfileOut(ORMModel):
    id: int
    username: str
    code: str


class CardOut(BaseModel):
    card: str


class FriendCreate(BaseModel):
    code: str
    username: str = Field(pattern=USERNAME_PATTERN)

    @field_validator("code")
    @classmethod
    def _validar_codigo(cls, valor):
        valor = valor.strip().upper()
        if not re.match(FRIEND_CODE_PATTERN, valor):
            raise ValueError("El código debe tener el formato RC-XXXXXX")
        return valor


class FriendImport(BaseModel):
    card: str = Field(min_length=10, max_length=2000)


class FriendOut(ORMModel):
    id: int
    username: str
    code: str
    completed_total: int
    current_streak: int
    best_streak: int
    card_date: Optional[date]
    synced: bool


class RankingRow(BaseModel):
    name: str
    is_me: bool
    completed_total: int
    current_streak: int
    best_streak: int
    synced: bool
    position: int


class GroupCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=1000)
    game_id: Optional[int] = None
    friend_ids: list[int] = Field(default_factory=list)

    _limpiar_titulo = field_validator("title")(_limpiar)


class ParticipantOut(ORMModel):
    id: int
    is_me: bool
    friend_id: Optional[int]
    friend_username: Optional[str]
    completed: bool
    completed_at: Optional[datetime]


class GroupOut(ORMModel):
    id: int
    title: str
    description: str
    game_id: Optional[int]
    game_name: Optional[str]
    created_at: datetime
    participants: list[ParticipantOut]


class ParticipantUpdate(BaseModel):
    completed: bool

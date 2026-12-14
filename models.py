"""Modelos (tablas) de la base de datos."""
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


class Setting(Base):
    """Pares clave/valor internos (por ejemplo, si ya se cargaron los datos iniciales)."""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    value: Mapped[str] = mapped_column(String(200))


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(40), unique=True)

    games: Mapped[list["Game"]] = relationship(back_populates="category")


class Game(Base):
    __tablename__ = "games"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    owned: Mapped[bool] = mapped_column(Boolean, default=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    category: Mapped[Category | None] = relationship(back_populates="games")

    @property
    def category_name(self) -> str | None:
        return self.category.name if self.category else None


class Challenge(Base):
    __tablename__ = "challenges"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    difficulty: Mapped[str] = mapped_column(String(10), default="media")  # facil | media | dificil
    game_id: Mapped[int | None] = mapped_column(ForeignKey("games.id", ondelete="SET NULL"), nullable=True)
    origin: Mapped[str] = mapped_column(String(15))  # local | online | ia | compartido
    source_name: Mapped[str] = mapped_column(String(200))
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="pendiente")  # pendiente | completado | omitido
    daily_date: Mapped[date | None] = mapped_column(Date, nullable=True)  # día en que fue "desafío del día"
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    game: Mapped[Game | None] = relationship()

    @property
    def game_name(self) -> str | None:
        return self.game.name if self.game else None


class Streak(Base):
    __tablename__ = "streaks"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    current_streak: Mapped[int] = mapped_column(Integer, default=0)
    best_streak: Mapped[int] = mapped_column(Integer, default=0)
    resets: Mapped[int] = mapped_column(Integer, default=0)  # veces que se rompió
    last_completed_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    days: Mapped[list["StreakDay"]] = relationship(back_populates="streak", cascade="all, delete-orphan")

    @property
    def total_days(self) -> int:
        return len(self.days)

    @property
    def completed_today(self) -> bool:
        return self.last_completed_date == date.today()


class StreakDay(Base):
    """Un día en el que se completó al menos un desafío dentro de una racha."""

    __tablename__ = "streak_days"
    __table_args__ = (UniqueConstraint("streak_id", "day"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    streak_id: Mapped[int] = mapped_column(ForeignKey("streaks.id", ondelete="CASCADE"))
    day: Mapped[date] = mapped_column(Date)

    streak: Mapped[Streak] = relationship(back_populates="days")


class Profile(Base):
    """Mi perfil. Solo existe uno por instalación."""

    __tablename__ = "profile"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(20))
    code: Mapped[str] = mapped_column(String(12), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Friend(Base):
    """Un amigo guardado localmente.

    Sus números (completados, rachas) solo cambian cuando importás su tarjeta:
    todavía no hay un servidor compartido que los actualice solo.
    """

    __tablename__ = "friends"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(20))
    code: Mapped[str] = mapped_column(String(12), unique=True)
    completed_total: Mapped[int] = mapped_column(Integer, default=0)
    current_streak: Mapped[int] = mapped_column(Integer, default=0)
    best_streak: Mapped[int] = mapped_column(Integer, default=0)
    card_date: Mapped[date | None] = mapped_column(Date, nullable=True)  # cuándo se generó la tarjeta importada
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    @property
    def synced(self) -> bool:
        return self.card_date is not None


class GroupChallenge(Base):
    __tablename__ = "group_challenges"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    game_id: Mapped[int | None] = mapped_column(ForeignKey("games.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    game: Mapped[Game | None] = relationship()
    participants: Mapped[list["GroupParticipant"]] = relationship(
        back_populates="group", cascade="all, delete-orphan", order_by="GroupParticipant.id"
    )

    @property
    def game_name(self) -> str | None:
        return self.game.name if self.game else None


class GroupParticipant(Base):
    """Participante de un desafío grupal. `friend_id = None` significa "yo"."""

    __tablename__ = "group_participants"

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("group_challenges.id", ondelete="CASCADE"))
    friend_id: Mapped[int | None] = mapped_column(ForeignKey("friends.id", ondelete="CASCADE"), nullable=True)
    completed: Mapped[bool] = mapped_column(Boolean, default=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    group: Mapped[GroupChallenge] = relationship(back_populates="participants")
    friend: Mapped[Friend | None] = relationship()

    @property
    def is_me(self) -> bool:
        return self.friend_id is None

    @property
    def friend_username(self) -> str | None:
        return self.friend.username if self.friend else None


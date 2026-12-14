"""Funciones CRUD: todo lo que lee o escribe en la base de datos.

Los routers llaman a estas funciones; así la lógica de datos queda en un solo
lugar. Cuando algo sale mal se lanzan las excepciones de este archivo y
`main.py` las convierte en respuestas HTTP con un mensaje claro.
"""
import re
import secrets
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models
import schemas
from services import sharing


# ------------------------------------------------------------------ Errores
class NotFoundError(Exception):
    """No existe el registro pedido (HTTP 404)."""


class ConflictError(Exception):
    """La operación choca con datos existentes (HTTP 409)."""


class BadRequestError(Exception):
    """Los datos son válidos de forma pero no de contenido (HTTP 400)."""


# ------------------------------------------------------------- Datos iniciales
INITIAL_CATEGORIES = ["Sandbox", "Supervivencia", "Battle royale", "Estrategia", "Acción y aventura"]
INITIAL_GAMES = [
    ("Minecraft", "Sandbox"),
    ("ARK: Survival Evolved", "Supervivencia"),
    ("Fortnite", "Battle royale"),
    ("Age of Mythology Retold", "Estrategia"),
    ("Age of Empires III Definitive Edition", "Estrategia"),
    ("God of War", "Acción y aventura"),
    ("Skull and Bones", "Acción y aventura"),
]


def seed_initial_data(db: Session) -> None:
    """Carga las categorías y juegos de ejemplo solo la primera vez.

    Se deja una marca en la tabla `settings` para que, si borrás todos los
    juegos, no vuelvan a aparecer al reiniciar el servidor.
    """
    if db.get(models.Setting, "seeded"):
        return
    categories = {name: models.Category(name=name) for name in INITIAL_CATEGORIES}
    db.add_all(categories.values())
    for name, category in INITIAL_GAMES:
        db.add(models.Game(name=name, owned=True, category=categories[category]))
    db.add(models.Setting(key="seeded", value="1"))
    db.commit()


def _commit(db: Session, conflict_message: str) -> None:
    """Guarda los cambios; si viola una restricción única lanza ConflictError."""
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(conflict_message) from exc


# ---------------------------------------------------------------- Categorías
def list_categories(db: Session) -> list[models.Category]:
    return list(db.scalars(select(models.Category).order_by(models.Category.name)))


def create_category(db: Session, data: schemas.CategoryCreate) -> models.Category:
    exists = db.scalar(select(models.Category).where(func.lower(models.Category.name) == data.name.lower()))
    if exists:
        raise ConflictError(f"Ya existe la categoría «{data.name}».")
    category = models.Category(name=data.name)
    db.add(category)
    _commit(db, f"Ya existe la categoría «{data.name}».")
    return category


def delete_category(db: Session, category_id: int) -> None:
    category = db.get(models.Category, category_id)
    if not category:
        raise NotFoundError("La categoría no existe.")
    db.delete(category)  # los juegos quedan "sin categoría" (SET NULL)
    db.commit()


# ---------------------------------------------------------------- Videojuegos
def _check_category(db: Session, category_id: int | None) -> None:
    if category_id is not None and not db.get(models.Category, category_id):
        raise BadRequestError("La categoría elegida no existe.")


def list_games(db: Session) -> list[models.Game]:
    return list(db.scalars(select(models.Game).order_by(models.Game.name)))


def get_game(db: Session, game_id: int) -> models.Game:
    game = db.get(models.Game, game_id)
    if not game:
        raise NotFoundError("El videojuego no existe.")
    return game


def _game_name_taken(db: Session, name: str, ignore_id: int | None = None) -> bool:
    query = select(models.Game).where(func.lower(models.Game.name) == name.lower())
    if ignore_id is not None:
        query = query.where(models.Game.id != ignore_id)
    return db.scalar(query) is not None


def create_game(db: Session, data: schemas.GameCreate) -> models.Game:
    _check_category(db, data.category_id)
    if _game_name_taken(db, data.name):
        raise ConflictError(f"«{data.name}» ya está en tu lista.")
    game = models.Game(name=data.name, owned=data.owned, category_id=data.category_id)
    db.add(game)
    _commit(db, f"«{data.name}» ya está en tu lista.")
    return game


def update_game(db: Session, game_id: int, data: schemas.GameUpdate) -> models.Game:
    game = get_game(db, game_id)
    changes = data.model_dump(exclude_unset=True)
    if "category_id" in changes:
        _check_category(db, changes["category_id"])
        game.category_id = changes["category_id"]
    if changes.get("name"):
        if _game_name_taken(db, changes["name"], ignore_id=game_id):
            raise ConflictError(f"«{changes['name']}» ya está en tu lista.")
        game.name = changes["name"]
    if changes.get("owned") is not None:
        game.owned = changes["owned"]
    _commit(db, "No se pudo guardar el videojuego.")
    return game


def delete_game(db: Session, game_id: int) -> None:
    db.delete(get_game(db, game_id))  # los desafíos que lo usaban quedan sin juego
    db.commit()


# ------------------------------------------------------------------- Desafíos
def normalize_title(title: str) -> str:
    """Minúsculas y sin tildes/espacios extra, para detectar títulos repetidos."""
    import unicodedata

    base = unicodedata.normalize("NFKD", title.lower())
    base = "".join(ch for ch in base if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", base).strip()


def used_titles(db: Session, limit: int | None = None) -> list[str]:
    """Títulos de desafíos ya generados, del más nuevo al más viejo."""
    query = select(models.Challenge.title).order_by(models.Challenge.id.desc())
    if limit:
        query = query.limit(limit)
    return list(db.scalars(query))


def create_challenge(
    db: Session,
    *,
    title: str,
    description: str,
    difficulty: str,
    origin: str,
    source_name: str,
    source_url: str | None = None,
    game_id: int | None = None,
    daily: bool = False,
) -> models.Challenge:
    """Guarda un desafío. Si `daily` es True pasa a ser el desafío de hoy."""
    if daily:
        # El desafío del día anterior, si quedó pendiente, se marca como omitido.
        for old in _daily_candidates(db):
            if old.status == "pendiente":
                old.status = "omitido"
            old.daily_date = None
    challenge = models.Challenge(
        title=title[:200],
        description=description,
        difficulty=difficulty,
        origin=origin,
        source_name=source_name[:200],
        source_url=source_url,
        game_id=game_id,
        daily_date=date.today() if daily else None,
    )
    db.add(challenge)
    db.commit()
    return challenge


def _daily_candidates(db: Session) -> list[models.Challenge]:
    return list(db.scalars(select(models.Challenge).where(models.Challenge.daily_date == date.today())))


def get_daily(db: Session) -> models.Challenge | None:
    """Desafío del día de hoy (o None si todavía no se generó uno)."""
    return db.scalar(
        select(models.Challenge)
        .where(models.Challenge.daily_date == date.today())
        .order_by(models.Challenge.id.desc())
    )


def get_challenge(db: Session, challenge_id: int) -> models.Challenge:
    challenge = db.get(models.Challenge, challenge_id)
    if not challenge:
        raise NotFoundError("El desafío no existe.")
    return challenge


def list_challenges(db: Session, status: str | None = None) -> list[models.Challenge]:
    query = select(models.Challenge).order_by(models.Challenge.id.desc())
    if status:
        query = query.where(models.Challenge.status == status)
    return list(db.scalars(query))


def complete_challenge(db: Session, challenge_id: int) -> models.Challenge:
    """Marca un desafío como completado y suma el día a todas las rachas."""
    challenge = get_challenge(db, challenge_id)
    if challenge.status == "completado":
        raise ConflictError("Ese desafío ya estaba completado.")
    challenge.status = "completado"
    challenge.completed_at = datetime.now()
    db.commit()
    register_activity(db, date.today())
    return challenge


def skip_challenge(db: Session, challenge_id: int) -> models.Challenge:
    challenge = get_challenge(db, challenge_id)
    if challenge.status == "completado":
        raise ConflictError("No se puede omitir un desafío ya completado.")
    challenge.status = "omitido"
    db.commit()
    return challenge


def delete_challenge(db: Session, challenge_id: int) -> None:
    db.delete(get_challenge(db, challenge_id))
    db.commit()


def challenge_share_code(db: Session, challenge_id: int) -> str:
    challenge = get_challenge(db, challenge_id)
    profile = get_profile(db)
    return sharing.encode(
        sharing.CHALLENGE_PREFIX,
        {
            "t": challenge.title,
            "d": challenge.description,
            "df": challenge.difficulty,
            "g": challenge.game_name,
            "by": profile.username if profile else None,
        },
    )


def import_challenge(db: Session, code: str) -> models.Challenge:
    """Crea un desafío pendiente a partir de un código que mandó un amigo."""
    try:
        data = sharing.decode(sharing.CHALLENGE_PREFIX, code)
    except ValueError as exc:
        raise BadRequestError(str(exc)) from exc
    title, description = str(data.get("t", "")).strip(), str(data.get("d", "")).strip()
    difficulty = data.get("df") if data.get("df") in ("facil", "media", "dificil") else "media"
    if not title or not description:
        raise BadRequestError("El código no contiene un desafío válido.")
    if data.get("g"):
        description = f"(Juego: {str(data['g'])[:80]}) {description}"
    sender = str(data.get("by") or "un amigo")[:20]
    return create_challenge(
        db,
        title=title,
        description=description,
        difficulty=difficulty,
        origin="compartido",
        source_name=f"Compartido por {sender}",
    )


# -------------------------------------------------------------------- Rachas
def _refresh_streak(streak: models.Streak, today: date) -> bool:
    """Si ayer no se completó nada, la racha vuelve a 0. Devuelve True si cambió."""
    last = streak.last_completed_date
    if streak.current_streak > 0 and last is not None and last < today - timedelta(days=1):
        streak.current_streak = 0
        streak.resets += 1
        return True
    return False


def list_streaks(db: Session) -> list[models.Streak]:
    streaks = list(db.scalars(select(models.Streak).order_by(models.Streak.id)))
    if any(_refresh_streak(s, date.today()) for s in streaks):
        db.commit()
    return streaks


def get_streak(db: Session, streak_id: int) -> models.Streak:
    streak = db.get(models.Streak, streak_id)
    if not streak:
        raise NotFoundError("La racha no existe.")
    if _refresh_streak(streak, date.today()):
        db.commit()
    return streak


def create_streak(db: Session, data: schemas.StreakCreate) -> models.Streak:
    streak = models.Streak(name=data.name)
    db.add(streak)
    db.commit()
    # Si ya completaste un desafío hoy, cuenta como primer día de la racha nueva.
    if _completions_on(db, date.today()) > 0:
        _apply_day(db, streak, date.today())
        db.commit()
    return streak


def delete_streak(db: Session, streak_id: int) -> None:
    db.delete(get_streak(db, streak_id))
    db.commit()


def _apply_day(db: Session, streak: models.Streak, day: date) -> None:
    """Suma `day` a una racha (si ese día todavía no estaba)."""
    already = db.scalar(
        select(models.StreakDay).where(models.StreakDay.streak_id == streak.id, models.StreakDay.day == day)
    )
    if already:
        return
    _refresh_streak(streak, day)
    if streak.last_completed_date == day - timedelta(days=1) and streak.current_streak > 0:
        streak.current_streak += 1
    else:
        streak.current_streak = 1
    streak.best_streak = max(streak.best_streak, streak.current_streak)
    streak.last_completed_date = day
    db.add(models.StreakDay(streak_id=streak.id, day=day))


def register_activity(db: Session, day: date) -> None:
    """Se llama cada vez que se completa algo: actualiza todas las rachas."""
    for streak in db.scalars(select(models.Streak)).all():
        _apply_day(db, streak, day)
    db.commit()


def streak_calendar(db: Session, streak_id: int, year: int, month: int) -> list[date]:
    """Días completados de una racha dentro de un mes."""
    get_streak(db, streak_id)
    first = date(year, month, 1)
    next_month = date(year + (month == 12), (month % 12) + 1, 1)
    return list(
        db.scalars(
            select(models.StreakDay.day)
            .where(
                models.StreakDay.streak_id == streak_id,
                models.StreakDay.day >= first,
                models.StreakDay.day < next_month,
            )
            .order_by(models.StreakDay.day)
        )
    )


# --------------------------------------------------------------- Estadísticas
def _completion_datetimes(db: Session, since: datetime | None = None) -> list[datetime]:
    """Momentos en que completé algo (desafíos propios + mi parte de desafíos grupales)."""
    mine = select(models.Challenge.completed_at).where(models.Challenge.status == "completado")
    group = select(models.GroupParticipant.completed_at).where(
        models.GroupParticipant.friend_id.is_(None), models.GroupParticipant.completed.is_(True)
    )
    if since:
        mine = mine.where(models.Challenge.completed_at >= since)
        group = group.where(models.GroupParticipant.completed_at >= since)
    return [d for d in list(db.scalars(mine)) + list(db.scalars(group)) if d]


def _completions_on(db: Session, day: date) -> int:
    start = datetime.combine(day, datetime.min.time())
    return len([d for d in _completion_datetimes(db, start) if d.date() == day])


def completed_total(db: Session) -> int:
    """Total de desafíos completados por mí (incluye los grupales)."""
    simple = db.scalar(select(func.count()).select_from(models.Challenge).where(models.Challenge.status == "completado"))
    group = db.scalar(
        select(func.count())
        .select_from(models.GroupParticipant)
        .where(models.GroupParticipant.friend_id.is_(None), models.GroupParticipant.completed.is_(True))
    )
    return (simple or 0) + (group or 0)


def _count_by(db: Session, column, only_completed: bool = True, limit: int | None = None) -> list[schemas.NamedCount]:
    query = select(column, func.count()).select_from(models.Challenge).group_by(column)
    if only_completed:
        query = query.where(models.Challenge.status == "completado")
    query = query.order_by(func.count().desc())
    if limit:
        query = query.limit(limit)
    return [schemas.NamedCount(name=str(name), count=count) for name, count in db.execute(query) if name]


def get_stats(db: Session) -> schemas.StatsOut:
    streaks = list_streaks(db)
    today = date.today()
    since = datetime.combine(today - timedelta(days=6), datetime.min.time())
    per_day = {today - timedelta(days=i): 0 for i in range(6, -1, -1)}
    for moment in _completion_datetimes(db, since):
        if moment.date() in per_day:
            per_day[moment.date()] += 1

    top_games = db.execute(
        select(models.Game.name, func.count())
        .join(models.Challenge, models.Challenge.game_id == models.Game.id)
        .where(models.Challenge.status == "completado")
        .group_by(models.Game.id)
        .order_by(func.count().desc())
        .limit(5)
    )
    return schemas.StatsOut(
        total_completed=completed_total(db),
        current_streak=max((s.current_streak for s in streaks), default=0),
        best_streak=max((s.best_streak for s in streaks), default=0),
        games_total=db.scalar(select(func.count()).select_from(models.Game)) or 0,
        games_owned=db.scalar(select(func.count()).select_from(models.Game).where(models.Game.owned.is_(True))) or 0,
        completed_today=per_day[today] > 0,
        pending=db.scalar(
            select(func.count()).select_from(models.Challenge).where(models.Challenge.status == "pendiente")
        )
        or 0,
        by_difficulty=_count_by(db, models.Challenge.difficulty),
        by_origin=_count_by(db, models.Challenge.origin),
        top_games=[schemas.NamedCount(name=n, count=c) for n, c in top_games],
        last_7_days=[schemas.DayCount(date=d, count=c) for d, c in per_day.items()],
    )


# --------------------------------------------------------------------- Perfil
def get_profile(db: Session) -> models.Profile | None:
    return db.scalar(select(models.Profile))


def _new_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sin I, O, 0 ni 1 para evitar confusiones
    return "RC-" + "".join(secrets.choice(alphabet) for _ in range(6))


def create_profile(db: Session, data: schemas.ProfileCreate) -> models.Profile:
    if get_profile(db):
        raise ConflictError("Ya creaste tu perfil.")
    profile = models.Profile(username=data.username, code=_new_code())
    db.add(profile)
    db.commit()
    return profile


def update_profile(db: Session, data: schemas.ProfileCreate) -> models.Profile:
    profile = get_profile(db)
    if not profile:
        raise NotFoundError("Todavía no creaste tu perfil.")
    profile.username = data.username
    db.commit()
    return profile


def my_card(db: Session) -> str:
    """Texto que le paso a un amigo para que me agregue y vea mis números."""
    profile = get_profile(db)
    if not profile:
        raise BadRequestError("Primero creá tu perfil.")
    streaks = list_streaks(db)
    return sharing.encode(
        sharing.CARD_PREFIX,
        {
            "u": profile.username,
            "c": profile.code,
            "t": completed_total(db),
            "s": max((s.current_streak for s in streaks), default=0),
            "b": max((s.best_streak for s in streaks), default=0),
            "g": date.today().isoformat(),
        },
    )


# --------------------------------------------------------------------- Amigos
def list_friends(db: Session) -> list[models.Friend]:
    return list(db.scalars(select(models.Friend).order_by(models.Friend.username)))


def get_friend(db: Session, friend_id: int) -> models.Friend:
    friend = db.get(models.Friend, friend_id)
    if not friend:
        raise NotFoundError("El amigo no existe.")
    return friend


def _check_not_me(db: Session, code: str) -> None:
    profile = get_profile(db)
    if profile and profile.code == code:
        raise BadRequestError("Ese es tu propio código.")


def create_friend(db: Session, data: schemas.FriendCreate) -> models.Friend:
    """Agrega un amigo con su código y nombre. Sus números quedan en 0 hasta importar su tarjeta."""
    _check_not_me(db, data.code)
    if db.scalar(select(models.Friend).where(models.Friend.code == data.code)):
        raise ConflictError("Ya agregaste a ese amigo.")
    friend = models.Friend(username=data.username, code=data.code)
    db.add(friend)
    _commit(db, "Ya agregaste a ese amigo.")
    return friend


def import_friend_card(db: Session, card: str) -> models.Friend:
    """Agrega o actualiza un amigo a partir de su tarjeta."""
    try:
        data = sharing.decode(sharing.CARD_PREFIX, card)
        payload = schemas.FriendCreate(code=str(data["c"]), username=str(data["u"]))
        numbers = {key: int(data[key]) for key in ("t", "s", "b")}
        card_date = date.fromisoformat(str(data["g"]))
    except (KeyError, ValueError, TypeError) as exc:
        raise BadRequestError("La tarjeta está incompleta o no es válida.") from exc
    if min(numbers.values()) < 0:
        raise BadRequestError("La tarjeta contiene valores inválidos.")
    _check_not_me(db, payload.code)

    friend = db.scalar(select(models.Friend).where(models.Friend.code == payload.code))
    if friend and friend.card_date and card_date < friend.card_date:
        raise ConflictError("Esa tarjeta es más vieja que la que ya importaste.")
    if not friend:
        friend = models.Friend(username=payload.username, code=payload.code)
        db.add(friend)
    friend.username = payload.username
    friend.completed_total, friend.current_streak, friend.best_streak = numbers["t"], numbers["s"], numbers["b"]
    friend.card_date = card_date
    _commit(db, "No se pudo guardar al amigo.")
    return friend


def delete_friend(db: Session, friend_id: int) -> None:
    db.delete(get_friend(db, friend_id))
    db.commit()


def get_ranking(db: Session) -> list[schemas.RankingRow]:
    """Clasificación por desafíos completados (yo + amigos)."""
    streaks = list_streaks(db)
    profile = get_profile(db)
    rows = [
        dict(
            name=profile.username if profile else "Yo",
            is_me=True,
            completed_total=completed_total(db),
            current_streak=max((s.current_streak for s in streaks), default=0),
            best_streak=max((s.best_streak for s in streaks), default=0),
            synced=True,
        )
    ]
    for friend in list_friends(db):
        rows.append(
            dict(
                name=friend.username,
                is_me=False,
                completed_total=friend.completed_total,
                current_streak=friend.current_streak,
                best_streak=friend.best_streak,
                synced=friend.synced,
            )
        )
    rows.sort(key=lambda r: (-r["completed_total"], -r["best_streak"], r["name"].lower()))
    return [schemas.RankingRow(position=i + 1, **row) for i, row in enumerate(rows)]


# ------------------------------------------------------------ Desafíos grupales
def list_groups(db: Session) -> list[models.GroupChallenge]:
    return list(db.scalars(select(models.GroupChallenge).order_by(models.GroupChallenge.id.desc())))


def create_group(db: Session, data: schemas.GroupCreate) -> models.GroupChallenge:
    if data.game_id is not None:
        get_game(db, data.game_id)
    friend_ids = list(dict.fromkeys(data.friend_ids))  # sin repetidos, mismo orden
    for friend_id in friend_ids:
        get_friend(db, friend_id)
    group = models.GroupChallenge(title=data.title, description=data.description, game_id=data.game_id)
    group.participants.append(models.GroupParticipant(friend_id=None))  # yo
    group.participants.extend(models.GroupParticipant(friend_id=fid) for fid in friend_ids)
    db.add(group)
    db.commit()
    return group


def delete_group(db: Session, group_id: int) -> None:
    group = db.get(models.GroupChallenge, group_id)
    if not group:
        raise NotFoundError("El desafío grupal no existe.")
    db.delete(group)
    db.commit()


def update_participant(db: Session, group_id: int, participant_id: int, completed: bool) -> models.GroupChallenge:
    """Marca o desmarca la participación de alguien en un desafío grupal.

    Mi propia participación es definitiva (suma a rachas y estadísticas).
    La de un amigo la anoto yo a mano, porque no hay conexión con su aplicación.
    """
    participant = db.get(models.GroupParticipant, participant_id)
    if not participant or participant.group_id != group_id:
        raise NotFoundError("El participante no existe en ese desafío.")
    if participant.is_me and not completed:
        raise ConflictError("Tu participación completada no se puede deshacer.")
    if participant.completed == completed:
        return participant.group
    participant.completed = completed
    participant.completed_at = datetime.now() if completed else None
    db.commit()
    if participant.is_me and completed:
        register_activity(db, date.today())
    return participant.group


import contextlib
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.user import User, UserInvite, UserRole


class UserRepository:
    """Contas do painel."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_email(self, email: str, *, lock: bool = False) -> User | None:
        query = select(User).where(func.lower(User.email) == email.strip().lower())
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        return self._session.scalar(query)

    def lock_creation(self) -> None:
        """Serializa as criações até o commit que reserva o assento."""
        self._session.execute(select(func.pg_advisory_xact_lock(410001)))

    def create(self, email: str, hashed_password: str, role: UserRole) -> User:
        user = User(email=email, hashed_password=hashed_password, role=role)
        self._session.add(user)
        self._session.flush()
        return user

    def get(self, user_id: UUID, *, lock: bool = False) -> User | None:
        return self._session.get(User, user_id, with_for_update=lock, populate_existing=lock)

    def list_all(self) -> list[User]:
        return list(self._session.scalars(select(User).order_by(User.email)))

    def count_active_owners(self) -> int:
        stmt = (
            select(func.count())
            .select_from(User)
            .where(User.role == UserRole.owner, User.is_active.is_(True))
        )
        return int(self._session.scalar(stmt) or 0)

    def delete(self, user: User) -> None:
        self._session.delete(user)
        self._session.flush()

    def invite_of(self, email: str) -> UserInvite | None:
        query = select(UserInvite).where(func.lower(UserInvite.email) == email.strip().lower())
        return self._session.scalar(query)

    def list_invites(self) -> list[UserInvite]:
        return list(self._session.scalars(select(UserInvite).order_by(UserInvite.created_at)))

    def count_pending_invites(self, now: datetime, *, but: UUID | None = None) -> int:
        """Convites que ainda valem, fora `but`."""
        query = select(func.count()).select_from(UserInvite).where(UserInvite.expires_at > now)
        if but is not None:
            query = query.where(UserInvite.id != but)
        return int(self._session.scalar(query) or 0)

    def count(self) -> int:
        result = self._session.scalar(select(func.count()).select_from(User))
        return int(result) if result is not None else 0


def emails_by_id(session: Session, ids: set[str]) -> dict[str, str]:
    """E-mail de quem é usuário do painel; id que não é usuário fica de fora."""
    # ids de token de integração, agendamento e afins não são UUID e ficam de fora
    user_ids = []
    for value in ids:
        with contextlib.suppress(TypeError, ValueError):
            user_ids.append(UUID(value))
    if not user_ids:
        return {}
    rows = session.execute(select(User.id, User.email).where(User.id.in_(user_ids)))
    return {str(user_id): email for user_id, email in rows}

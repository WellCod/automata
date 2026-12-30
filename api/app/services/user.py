import hashlib
import secrets
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import delete, func, select, update

from app.models.share import ShareLink
from app.models.user import PasswordReset, User, UserInvite, UserRole
from app.repositories.user import UserRepository
from app.schemas.user import may_have_links
from app.settings import get_settings
from app.user_sessions import close_after_cutoff

# hasher argon2 do módulo; o nome curto fica porque o teste de enumeração o troca por monkeypatch
_ph = PasswordHasher()

# link de recuperação por e-mail (ADR-0045)
RESET_TTL = timedelta(minutes=30)
# convite por link (ADR-0058)
INVITE_TTL = timedelta(hours=72)


def _token_hash(token: str) -> str:
    """O banco guarda só o hash dos links de senha e convite: vazar a tabela não dá o link."""
    return hashlib.sha256(token.encode()).hexdigest()


class ConflictError(ValueError):
    """Ação que deixaria a instância inconsistente; o router responde 409."""


class SeatsFullError(ValueError):
    """O plano não tem assento livre (COM-06)."""


# Login com e-mail inexistente verifica contra este hash para gastar o mesmo
# tempo de argon2 e não revelar pela latência quais contas existem
_DUMMY_HASH = _ph.hash("automata-dummy-password")


class UserService:
    """Contas do painel: criação, papel, senha, recuperação, login por senha e por SSO."""

    def __init__(self, repo: UserRepository) -> None:
        self._repo = repo

    def create_user(
        self, email: str, password: str, role: UserRole, *, must_change: bool = False
    ) -> User:
        """`must_change` na conta criada pelo owner: a senha que ele escolheu é provisória."""
        self._repo.lock_creation()
        if self._repo.get_by_email(email) is not None:
            raise ValueError("Email já cadastrado")
        self._drop_invite_of(email)
        self._check_seats()
        user = self._repo.create(email=email, hashed_password=_ph.hash(password), role=role)
        user.must_change_password = must_change
        return user

    def _check_seats(self, *, own_invite: UUID | None = None) -> None:
        """Recusa conta ou convite acima do limite de usuários do plano.

        Convite pendente ocupa assento; `own_invite` é o que está virando conta ou sendo
        reenviado, que não disputa a vaga com ele mesmo.
        """
        limit = get_settings().plan_max_users
        if not limit:
            return
        pending = self._repo.count_pending_invites(datetime.now(UTC), but=own_invite)
        if self._repo.count() + pending >= limit:
            raise SeatsFullError(f"o plano permite {limit} usuários, contando os convites")

    def _drop_invite_of(self, email: str) -> None:
        """A conta nasceu por outro caminho: o convite pendente perde o sentido e o assento."""
        self._repo._session.execute(
            delete(UserInvite).where(func.lower(UserInvite.email) == email.strip().lower())
        )

    @staticmethod
    def _password_account_allowed(role: UserRole) -> bool:
        """Com PASSWORD_LOGIN desligado, só o owner de emergência entra por senha (ADR-0042)."""
        return get_settings().password_login or role == UserRole.owner

    def create_invite(
        self, email: str, role: UserRole, *, created_by: str | None
    ) -> tuple[UserInvite, str]:
        """Convite novo e o segredo do link, que só existe nesta resposta."""
        if not self._password_account_allowed(role):
            raise ConflictError("A instância só aceita login por SSO: a conta nasce no provedor")
        self._repo.lock_creation()
        if self._repo.get_by_email(email) is not None:
            raise ConflictError("Email já cadastrado")
        if self._repo.invite_of(email) is not None:
            raise ConflictError("Já existe convite para este e-mail: reenvie ou cancele")
        self._check_seats()
        invite = UserInvite(email=email, role=role, created_by=created_by)
        token = self._new_invite_link(invite)
        self._repo._session.add(invite)
        self._repo._session.flush()
        return invite, token

    def resend_invite(self, invite_id: UUID, *, resent_by: str | None) -> tuple[UserInvite, str]:
        """Link novo por mais 72 horas; o anterior deixa de valer no mesmo instante.

        O convite passa a ser de quem reenviou, que é quem tem o link: cai com ele, e não
        com quem convidou primeiro.
        """
        self._repo.lock_creation()
        invite = self._repo._session.get(
            UserInvite, invite_id, with_for_update=True, populate_existing=True
        )
        if invite is None:
            raise LookupError("Convite não encontrado")
        if not self._password_account_allowed(invite.role):
            raise ConflictError("A instância só aceita login por SSO: a conta nasce no provedor")
        self._check_seats(own_invite=invite.id)
        invite.created_by = resent_by
        token = self._new_invite_link(invite)
        self._repo._session.flush()
        return invite, token

    @staticmethod
    def _new_invite_link(invite: UserInvite) -> str:
        token = secrets.token_urlsafe(32)
        invite.token_hash = _token_hash(token)
        invite.expires_at = datetime.now(UTC) + INVITE_TTL
        return token

    def cancel_invite(self, invite_id: UUID) -> None:
        removed = self._repo._session.execute(delete(UserInvite).where(UserInvite.id == invite_id))
        if not getattr(removed, "rowcount", 0):
            raise LookupError("Convite não encontrado")

    def accept_invite(self, token: str, password: str) -> tuple[User, UUID]:
        """Cria a conta com a senha da pessoa e o papel do convite; devolve também o id dele.

        Link vencido, cancelado, já usado ou de e-mail que ganhou conta por outro caminho dá
        a mesma recusa: a resposta não diz se a conta existe.
        """
        session = self._repo._session
        query = select(UserInvite).where(
            UserInvite.token_hash == _token_hash(token), UserInvite.expires_at > datetime.now(UTC)
        )
        # a rota é pública: link que não existe sai antes do argon2 e da trava das criações
        if session.scalar(query) is None:
            raise LookupError("Convite inválido")
        hashed_password = _ph.hash(password)
        self._repo.lock_creation()
        # relido com a trava: de dois aceites ao mesmo tempo, o segundo não acha mais a linha
        invite = session.scalar(query.with_for_update().execution_options(populate_existing=True))
        if invite is None or self._repo.get_by_email(invite.email) is not None:
            raise LookupError("Convite inválido")
        if not self._password_account_allowed(invite.role):
            raise PermissionError("Login por senha desligado")
        invite_id = invite.id
        self._check_seats(own_invite=invite_id)
        user = self._repo.create(
            email=invite.email, hashed_password=hashed_password, role=invite.role
        )
        user.last_login_at = datetime.now(UTC)
        session.delete(invite)
        session.flush()
        return user, invite_id

    def _get(self, user_id: UUID) -> User:
        user = self._repo.get(user_id, lock=True)
        if user is None:
            raise LookupError("Usuário não encontrado")
        return user

    def _keeps_an_owner(self, user: User, *, role: UserRole, active: bool) -> None:
        """Recusa a mudança que tiraria o último owner ativo da instância."""
        is_active_owner = user.role == UserRole.owner and user.is_active
        stays_active_owner = role == UserRole.owner and active
        if is_active_owner and not stays_active_owner and self._repo.count_active_owners() <= 1:
            raise ConflictError("A instância precisa de ao menos um owner ativo")

    def _cut_sessions(self, user: User, *, keep: UUID | None = None) -> datetime:
        """Invalida os tokens e os links de senha emitidos até agora.

        O link vai junto: quem leu o e-mail da pessoa voltaria por ele depois da troca.

        `keep` é a sessão que recebe um token novo em seguida, na troca da própria senha.
        """
        now = datetime.now(UTC)
        user.tokens_valid_after = now
        close_after_cutoff(self._repo._session, user.id, now, keep)
        self._repo._session.execute(
            update(PasswordReset)
            .where(PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None))
            .values(used_at=now)
        )
        return now

    def end_all_sessions(self, user_id: UUID) -> tuple[User, datetime]:
        """Encerra tudo da conta, inclusive token de antes de existir a lista de sessões."""
        user = self._get(user_id)
        cutoff = self._cut_sessions(user)
        self._repo._session.flush()
        return user, cutoff

    def update(
        self, user_id: UUID, *, role: UserRole | None, is_active: bool | None
    ) -> tuple[User, datetime | None]:
        """Muda papel e/ou estado. Devolve o corte de sessão quando houve mudança."""
        user = self._get(user_id)
        new_role = role if role is not None else user.role
        new_active = is_active if is_active is not None else user.is_active
        if new_role == user.role and new_active == user.is_active:
            return user, None
        self._keeps_an_owner(user, role=new_role, active=new_active)
        if user.role == UserRole.owner and (new_role != UserRole.owner or not new_active):
            # senão quem deixa de ser owner guarda um link de owner para voltar
            self._repo._session.execute(
                delete(UserInvite).where(UserInvite.created_by == str(user.id))
            )
        if not may_have_links(new_role, new_active):
            # o endereço e a senha do link abrem o agente sem conta nenhuma
            self._repo._session.execute(
                update(ShareLink)
                .where(ShareLink.created_by == str(user.id), ShareLink.revoked_at.is_(None))
                .values(revoked_at=datetime.now(UTC))
            )
        user.role = new_role
        user.is_active = new_active
        session_cutoff = self._cut_sessions(user)
        self._repo._session.flush()
        return user, session_cutoff

    def reset_password(self, user_id: UUID, password: str) -> tuple[User, datetime]:
        """Senha definida pelo owner: provisória, a pessoa troca no próximo login."""
        user = self._get(user_id)
        if user.sso_subject is not None:
            raise ConflictError("Conta do SSO: a senha é a do provedor")
        user.hashed_password = _ph.hash(password)
        user.must_change_password = True
        session_cutoff = self._cut_sessions(user)
        self._repo._session.flush()
        return user, session_cutoff

    def change_own_password(
        self, user_id: UUID, current: str, new: str, *, keep_session: UUID | None = None
    ) -> tuple[User, datetime]:
        """Troca pela própria pessoa, com a senha atual. Corta as outras sessões."""
        user = self._get(user_id)
        if not user.is_active:
            raise PermissionError("Conta desativada")
        if user.sso_subject is not None or not user.hashed_password:
            raise ConflictError("Conta do SSO: a senha é a do provedor")
        try:
            _ph.verify(user.hashed_password, current)
        except VerifyMismatchError as exc:
            raise ValueError("Senha atual incorreta") from exc
        if current == new:
            raise ValueError("A nova senha precisa ser diferente da atual")
        return user, self._set_password(user, new, keep_session=keep_session)

    def _set_password(
        self, user: User, password: str, *, keep_session: UUID | None = None
    ) -> datetime:
        """Senha escolhida pela própria pessoa: deixa de ser provisória e corta as sessões."""
        user.hashed_password = _ph.hash(password)
        user.must_change_password = False
        session_cutoff = self._cut_sessions(user, keep=keep_session)
        self._repo._session.flush()
        return session_cutoff

    def request_reset(
        self, email: str, now: datetime, *, check_account: Callable[[UUID], None] | None = None
    ) -> tuple[User, str] | None:
        """Token de recuperação para conta ativa com senha; None para qualquer outra."""
        user = self._repo.get_by_email(email)
        if (
            user is None
            or not user.is_active
            or user.sso_subject is not None
            or not user.hashed_password
        ):
            return None
        session = self._repo._session
        if check_account is not None:
            check_account(user.id)
        token = secrets.token_urlsafe(32)
        session.add(
            PasswordReset(
                user_id=user.id, token_hash=_token_hash(token), expires_at=now + RESET_TTL
            )
        )
        session.flush()
        return user, token

    def finish_reset_delivery(
        self, user_id: UUID, token: str, now: datetime, *, sent: bool
    ) -> None:
        same_token = PasswordReset.token_hash == _token_hash(token)
        targets = (PasswordReset.expires_at < now + RESET_TTL) & ~same_token if sent else same_token
        self._repo._session.execute(
            update(PasswordReset)
            .where(PasswordReset.user_id == user_id, PasswordReset.used_at.is_(None), targets)
            .values(used_at=now)
        )

    def reset_with_token(self, token: str, password: str, now: datetime) -> tuple[User, datetime]:
        """Troca a senha pelo link de recuperação, que vale uma vez só."""
        session = self._repo._session
        link = select(PasswordReset).where(
            PasswordReset.token_hash == _token_hash(token),
            PasswordReset.used_at.is_(None),
            PasswordReset.expires_at > now,
        )
        found = session.scalar(link)
        if found is None:
            raise ValueError("Link inválido ou vencido. Peça outro.")
        # a conta primeiro, na mesma ordem do corte de sessões, que também mexe nos links
        user = self._get(found.user_id)
        # relido com a trava: dois envios do mesmo link ao mesmo tempo não o usam duas vezes
        reset = session.scalar(link.with_for_update().execution_options(populate_existing=True))
        if reset is None:
            raise ValueError("Link inválido ou vencido. Peça outro.")
        if not user.is_active or user.sso_subject is not None:
            # mesma mensagem do link vencido: não revela que a conta foi desativada
            raise ValueError("Link inválido ou vencido. Peça outro.")
        reset.used_at = now
        return user, self._set_password(user, password)

    def delete(self, user_id: UUID, *, actor_id: str | None) -> None:
        """Remove conta já desativada; ninguém remove a própria."""
        user = self._get(user_id)
        if actor_id is not None and str(user.id) == actor_id:
            raise ConflictError("Você não pode remover a própria conta")
        if user.is_active:
            # desativar antes corta as sessões; remoção direta deixaria o token valendo
            raise ConflictError("Desative o usuário antes de remover")
        self._repo.delete(user)

    def authenticate(self, email: str, password: str) -> User:
        """Login por senha; toda recusa custa o mesmo argon2 e dá a mesma mensagem."""
        user = self._repo.get_by_email(email, lock=True)
        if (
            user is None
            or not user.is_active
            or user.sso_subject is not None
            or not user.hashed_password
        ):
            with suppress(VerifyMismatchError):
                _ph.verify(_DUMMY_HASH, password)
            raise ValueError("Credenciais inválidas")
        try:
            _ph.verify(user.hashed_password, password)
        except VerifyMismatchError as exc:
            raise ValueError("Credenciais inválidas") from exc
        user.last_login_at = datetime.now(UTC)
        # parâmetros do argon2 mudaram desde o hash: regrava com a senha que acabou de chegar
        if _ph.check_needs_rehash(user.hashed_password):
            user.hashed_password = _ph.hash(password)
            self._repo._session.flush()
        return user

    def sso_login(
        self,
        *,
        issuer: str,
        subject: str,
        email: str | None,
        email_verified: bool,
        role: UserRole,
    ) -> tuple[User, datetime | None]:
        """Conta do SSO e o corte de sessão quando muda o papel ou o método de acesso."""
        session = self._repo._session
        identity = (
            select(User)
            .where(User.sso_issuer == issuer, User.sso_subject == subject)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        user = session.scalars(identity).first()
        if user is None:
            self._repo.lock_creation()
            user = session.scalars(identity).first()
        if user is None:
            if not email:
                raise PermissionError("O provedor não informou o e-mail")
            user = self._repo.get_by_email(email, lock=True)
            if user is not None:
                # ligar por e-mail só com e-mail confirmado pelo provedor: senão qualquer
                # conta do provedor com o e-mail do owner tomaria a conta dele
                if not email_verified:
                    raise PermissionError("E-mail não verificado no provedor")
                if user.sso_subject is not None:
                    raise PermissionError("Conta já ligada a outro login do provedor")
                if not user.is_active:
                    raise PermissionError("Conta desativada")
            else:
                # conta nova só com e-mail confirmado: senão o e-mail de outra pessoa fica
                # ocupado por quem se cadastrou no provedor com ele (Fase 49)
                if not email_verified:
                    raise PermissionError("E-mail não verificado no provedor")
                self._drop_invite_of(email)
                try:
                    self._check_seats()
                except ValueError as exc:
                    # o login por SSO responde 403 com o motivo
                    raise PermissionError(str(exc)) from exc
                user = User(email=email, hashed_password=None, role=role)
                session.add(user)
            user.sso_issuer = issuer
            user.sso_subject = subject
            session.flush()
        if not user.is_active:
            raise PermissionError("Conta desativada")
        # o papel segue o grupo do provedor a cada login
        session_cutoff: datetime | None = None
        if user.role != role:
            try:
                user, session_cutoff = self.update(user.id, role=role, is_active=None)
            except ConflictError:
                # último owner ativo: entra com o papel atual
                session_cutoff = None
        if user.hashed_password is not None:
            user.hashed_password = None
            user.must_change_password = False
            if session_cutoff is None:
                session_cutoff = self._cut_sessions(user)
        user.last_login_at = datetime.now(UTC)
        session.flush()
        return user, session_cutoff

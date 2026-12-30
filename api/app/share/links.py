"""Criação do link de teste, entrada do visitante e reserva de cada mensagem (ADR-0059).

O segredo do link e a credencial do visitante são sorteados aqui e guardados só como hash.
Tudo o que decide se alguém pode falar é lido do banco na hora, sem cache: revogar vale para
a mensagem seguinte em qualquer réplica.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.agents.models_map import demo_replay
from app.budget import budget_model_ids
from app.data_subjects import erase_in_progress
from app.db import get_engine
from app.evals.real_tools import cited_versions, exposed_tools, payloads
from app.models.config import AgentConfig, AgentConfigVersion
from app.models.share import ShareLink, ShareVisitor
from app.models.user import User
from app.pricing import missing_prices
from app.public_route import PublicRefused, digest, matches, new_secret
from app.schemas.config import ConfigPayload
from app.schemas.user import may_have_links
from app.schemas.workflow import LoopNode, StepNode, walk
from app.share.budget import SHARE_LIMIT_MESSAGE, spent

CREATOR_REFUSED = "Esta conta não pode mais criar links de teste"
MAX_ACTIVE_LINKS = 20
MAX_VISITORS = 200
# respostas ao mesmo tempo no link inteiro: é o que o custo pode passar do teto
MAX_RUNNING = 3
RUN_TIMEOUT_S = 180
# processo que caiu no meio da resposta solta a vaga sozinho depois disto
RUNNING_LEASE = timedelta(seconds=RUN_TIMEOUT_S + 60)

_hasher = PasswordHasher()


# recusa que o visitante pode ler, no formato das rotas públicas
ShareRefused = PublicRefused


class LinkProblem(Exception):
    """Motivo de o link não poder ser criado, para quem edita."""

    def __init__(self, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.status = status


def unavailable() -> ShareRefused:
    """A mesma resposta para link inexistente, segredo errado, vencido e revogado."""
    return ShareRefused(
        404, "unavailable", "Este link não está disponível. Peça um novo a quem o enviou."
    )


def _is_live(session: Session, link: ShareLink) -> bool:
    if link.revoked_at is not None or link.expires_at <= datetime.now(UTC):
        return False
    config = session.get(AgentConfig, link.config_id)
    return config is not None and config.archived_at is None


@dataclass(frozen=True)
class Preview:
    """O que a tela de criação mostra antes de o link existir."""

    # rodam de verdade e alteram dados: exigem aceite
    writes: list[str]
    # pedem aprovação: ficam fora do link
    removed: list[str]
    # motivo de esta versão não poder ter link
    problem: str | None


def _pinned(session: Session, payload: ConfigPayload) -> dict[str, str]:
    """Versão vigente de cada membro e etapa sem versão fixa, em todos os níveis."""
    pinned: dict[str, str] = {}
    for config_id, version_id, fixed in cited_versions(session, payload):
        version = session.get(AgentConfigVersion, version_id) if version_id else None
        if version is None:
            config = session.get(AgentConfig, config_id)
            name = config.name if config is not None else str(config_id)
            raise LinkProblem(f"'{name}' ainda não tem versão publicada")
        if not fixed:
            pinned[str(config_id)] = str(version.id)
        pinned |= _pinned(session, ConfigPayload.model_validate(version.payload))
    return pinned


def _check_payload(session: Session, payload: ConfigPayload) -> None:
    """Recusa o que o link não consegue rodar ou não consegue limitar."""
    nodes = [node for node, _ in walk(payload.workflow.steps)] if payload.workflow else []
    if any(isinstance(node, StepNode | LoopNode) and node.review is not None for node in nodes):
        # a execução pararia esperando uma decisão que o visitante não tem como dar
        raise LinkProblem("Workflow com revisão humana não pode ter link de teste")
    # no replay da demo nenhum modelo é chamado
    if not demo_replay():
        models = budget_model_ids(*payloads(session, payload))
        without_price = missing_prices(models)
        if without_price:
            raise LinkProblem(
                "O limite de custo do link precisa do preço de cada modelo. Sem preço: "
                + ", ".join(without_price)
            )


def _version(session: Session, config_id: UUID, version_id: UUID) -> AgentConfigVersion:
    version = session.get(AgentConfigVersion, version_id)
    if version is None or version.config_id != config_id:
        raise LinkProblem("Versão não encontrada neste recurso", 404)
    return version


def preview(session: Session, config_id: UUID, version_id: UUID) -> Preview:
    """Ferramentas que o visitante alcança nesta versão e o que impede o link."""
    payload = ConfigPayload.model_validate(_version(session, config_id, version_id).payload)
    writes, removed = exposed_tools(session, version_id)
    try:
        _pinned(session, payload)
        _check_payload(session, payload)
    except LinkProblem as problem:
        return Preview(writes, removed, str(problem))
    return Preview(writes, removed, None)


def _check_creator(session: Session, created_by: str) -> None:
    """Recusa a conta desativada ou sem edição, presa até o link ser gravado.

    O pedido pode ter passado pela autorização um instante antes do corte da conta, e a
    revogação dos links dela não alcançaria o que ainda ia nascer.
    """
    try:
        user_id = UUID(created_by)
    except ValueError:
        return
    creator = session.get(User, user_id, with_for_update={"read": True})
    if creator is not None and not may_have_links(creator.role, creator.is_active):
        raise LinkProblem(CREATOR_REFUSED, 403)


def create(
    session: Session,
    config: AgentConfig,
    *,
    version_id: UUID,
    title: str,
    expires_in_days: int,
    max_messages: int,
    max_cost_usd: float,
    password: str | None,
    accepted_tools: list[str],
    created_by: str,
) -> tuple[ShareLink, str]:
    """Link novo e o segredo, que só existe no retorno desta função.

    `config` chega preso pela transação: arquivar e criar link não passam ao mesmo tempo.
    """
    if config.archived_at is not None:
        raise LinkProblem("Recurso arquivado não pode ter link de teste", 409)
    now = datetime.now(UTC)
    active = session.scalar(
        select(func.count())
        .select_from(ShareLink)
        .where(
            ShareLink.config_id == config.id,
            ShareLink.revoked_at.is_(None),
            ShareLink.expires_at > now,
        )
    )
    if int(active or 0) >= MAX_ACTIVE_LINKS:
        raise LinkProblem(
            f"Já há {MAX_ACTIVE_LINKS} links ativos: revogue um antes de criar outro", 409
        )
    payload = ConfigPayload.model_validate(_version(session, config.id, version_id).payload)
    pinned = _pinned(session, payload)
    _check_payload(session, payload)
    writes, _ = exposed_tools(session, version_id)
    not_accepted = [name for name in writes if name not in accepted_tools]
    if not_accepted:
        # a lista pode ter mudado desde que a tela abriu: o aceite é por ferramenta
        raise LinkProblem(
            "Confirme as ferramentas que alteram dados de verdade: " + ", ".join(not_accepted), 409
        )
    _check_creator(session, created_by)
    secret = new_secret()
    link = ShareLink(
        config_id=config.id,
        version_id=version_id,
        pinned_versions=pinned,
        title=title,
        secret_hash=digest(secret),
        password_hash=_hasher.hash(password) if password else None,
        max_messages=max_messages,
        messages_used=0,
        max_cost_usd=max_cost_usd,
        accepted_tools=writes,
        created_by=created_by,
        expires_at=now + timedelta(days=expires_in_days),
    )
    session.add(link)
    session.flush()
    return link, secret


def revoke(session: Session, link: ShareLink) -> None:
    """Corta o link; quem está com resposta em andamento não a recebe."""
    if link.revoked_at is None:
        link.revoked_at = datetime.now(UTC)
        session.flush()


def check_secret(session: Session, link_id: UUID, secret: str) -> ShareLink:
    """Link do segredo, comparado em tempo constante; senão, `unavailable`."""
    link = session.get(ShareLink, link_id)
    is_secret = matches(link.secret_hash if link else None, secret)
    if link is None or not is_secret or not _is_live(session, link):
        raise unavailable()
    return link


def check_password(link: ShareLink, password: str | None) -> None:
    """Confere a senha do link; quem chama limita as tentativas antes."""
    if link.password_hash is None:
        return
    if not password:
        raise ShareRefused(401, "password_required", "Este link pede uma senha.")
    try:
        _hasher.verify(link.password_hash, password)
    except VerifyMismatchError as exc:
        raise ShareRefused(401, "wrong_password", "Senha incorreta.") from exc


def enter(session: Session, link_id: UUID) -> tuple[ShareVisitor, str]:
    """Visitante novo e a credencial dele, que só existe no retorno."""
    # a trava faz a contagem valer com várias entradas ao mesmo tempo
    link = session.get(ShareLink, link_id, with_for_update=True, populate_existing=True)
    if link is None or not _is_live(session, link):
        raise unavailable()
    visitors = session.scalar(
        select(func.count()).select_from(ShareVisitor).where(ShareVisitor.link_id == link_id)
    )
    if int(visitors or 0) >= MAX_VISITORS:
        raise ShareRefused(429, "limit_reached", SHARE_LIMIT_MESSAGE)
    token = new_secret()
    visitor = ShareVisitor(id=uuid4(), link_id=link_id, token_hash=digest(token))
    session.add(visitor)
    session.flush()
    return visitor, f"{visitor.id}.{token}"


def identify(session: Session, link_id: UUID, credential: str) -> tuple[ShareLink, ShareVisitor]:
    """Link e visitante da credencial. A de outro link não vale neste."""
    raw_id, _, token = credential.partition(".")
    try:
        visitor = session.get(ShareVisitor, UUID(raw_id))
    except ValueError:
        visitor = None
    is_credential = matches(visitor.token_hash if visitor else None, token)
    if visitor is None or not is_credential or visitor.link_id != link_id or visitor.erasing_at:
        # a página volta a apresentar o segredo do link
        raise ShareRefused(401, "open_again", "Abra o link de novo para continuar.")
    link = session.get(ShareLink, link_id)
    if link is None or not _is_live(session, link):
        raise unavailable()
    return link, visitor


@dataclass(frozen=True)
class Turn:
    """Mensagem já descontada do link, com o que o run precisa."""

    link_id: UUID
    config_id: UUID
    version_id: UUID
    pinned_versions: dict[UUID, UUID]
    visitor_id: UUID
    user_id: str
    session_id: str
    remaining_usd: float


def reserve(link_id: UUID, credential: str, check_rate: Callable[[], None]) -> Turn:
    """Desconta uma mensagem do link antes do run, ou recusa.

    `check_rate` é o limite por minuto do link, conferido só depois da credencial.

    A linha do link fica presa durante a conta: de dois pedidos ao mesmo tempo na última
    mensagem, só um passa. O custo é conferido na mesma trava, mas só conta o que já foi
    gravado: por isso há um limite de respostas simultâneas.
    """
    with Session(get_engine()) as session:
        _, visitor = identify(session, link_id, credential)
        check_rate()
        link = session.get(ShareLink, link_id, with_for_update=True, populate_existing=True)
        if link is None or not _is_live(session, link):
            raise unavailable()
        session.refresh(visitor)
        if visitor.erasing_at is not None or erase_in_progress(session, visitor.user_id):
            raise unavailable()
        now = datetime.now(UTC)
        if visitor.running_until is not None and visitor.running_until > now:
            raise ShareRefused(409, "busy", "Espere a resposta anterior antes de enviar outra.")
        running = session.scalar(
            select(func.count())
            .select_from(ShareVisitor)
            .where(ShareVisitor.link_id == link_id, ShareVisitor.running_until > now)
        )
        if int(running or 0) >= MAX_RUNNING:
            raise ShareRefused(
                409, "busy", "Há outras pessoas testando agora. Tente de novo em instantes."
            )
        remaining = float(link.max_cost_usd) - spent(session, link_id)
        if link.messages_used >= link.max_messages or remaining <= 0:
            raise ShareRefused(429, "limit_reached", SHARE_LIMIT_MESSAGE)
        link.messages_used += 1
        visitor.running_until = now + RUNNING_LEASE
        visitor.last_seen_at = now
        turn = Turn(
            link_id=link_id,
            config_id=link.config_id,
            version_id=link.version_id,
            pinned_versions={
                UUID(config_id): UUID(version_id)
                for config_id, version_id in link.pinned_versions.items()
            },
            visitor_id=visitor.id,
            user_id=visitor.user_id,
            session_id=visitor.session_id,
            remaining_usd=remaining,
        )
        session.commit()
        return turn


def renew(visitor_id: UUID) -> None:
    """Estende a vaga de quem ainda está sendo respondido.

    A vaga já devolvida continua devolvida: a renovação atrasada não a prende de novo.
    """
    with Session(get_engine()) as session:
        session.execute(
            update(ShareVisitor)
            .where(ShareVisitor.id == visitor_id, ShareVisitor.running_until.is_not(None))
            .values(running_until=datetime.now(UTC) + RUNNING_LEASE)
        )
        session.commit()


def release(visitor_id: UUID) -> None:
    """Devolve a vaga de resposta; a mensagem continua descontada."""
    with Session(get_engine()) as session:
        session.execute(
            update(ShareVisitor).where(ShareVisitor.id == visitor_id).values(running_until=None)
        )
        session.commit()


def still_allowed(turn: Turn) -> bool:
    """Se a resposta em andamento ainda pode sair: link vivo e titular não excluído."""
    with Session(get_engine()) as session:
        link = session.get(ShareLink, turn.link_id)
        visitor = session.get(ShareVisitor, turn.visitor_id)
        return (
            link is not None
            and visitor is not None
            and visitor.erasing_at is None
            and _is_live(session, link)
        )

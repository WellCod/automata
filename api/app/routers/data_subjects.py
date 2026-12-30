"""Direitos do titular (ADR-0032, ADR-0036 e ADR-0067).

O owner pede por qualquer titular. Um token de integração com `data_subjects:request`
usa as mesmas rotas só pelo próprio titular, `integration:<id>`, e só vê os pedidos que ele
fez. Quem usa o painel pede os próprios dados em `/me/data`.

As rotas com o id no path servem a um id só, e são as que os integradores usam. O pedido com
vários ids vai no corpo, para nenhum id ficar em URL.
"""

import contextlib
import gzip
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Literal, cast
from uuid import UUID

from agno.os.scopes import has_required_scopes
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, and_, exists, or_, select, true
from sqlalchemy.orm import Session

from app import audit, erasure_receipt
from app.authz import Scope, scopes_enforced
from app.channels.identity import with_linked
from app.data_subject_ids import MAX_SUBJECT_IDS, InvalidSubjectIds, clean_subject_ids
from app.data_subjects import (
    Retry,
    RetryNotAllowed,
    SubjectIdNeeded,
    aggregate_export_blocked,
    build_request,
    can_retry,
    erase_in_progress,
    ids_to_retry,
    inventory,
    new_erase_request,
    pseudonym_of_hash,
    purge_expired,
    retried_by_request,
    run_erase,
    run_export,
    sanitized_export_archive,
    subject_hash,
    sum_counts,
)
from app.db import SessionDep
from app.integration_sessions import END_USER_HEADER, end_user_id
from app.models.data_subject import DataSubjectRequest, DataSubjectRequestItem
from app.models.user import User

Source = Literal["panel", "integration", "self", "channel"]


def _scopes(request: Request) -> tuple[list[str], str | None]:
    """Scopes do token e o scope de admin, como o middleware de autorização deixou."""
    return (
        list(getattr(request.state, "scopes", None) or []),
        getattr(request.state, "admin_scope", None),
    )


def _is_admin(request: Request) -> bool:
    """Owner, ou app sem autenticação (testes): vê todos os pedidos."""
    if not scopes_enforced(request):
        return True
    scopes, admin_scope = _scopes(request)
    return has_required_scopes(scopes, [Scope.DATA_SUBJECTS_ADMIN], admin_scope=admin_scope)


def _request_subject(request: Request) -> str:
    """Titular usado para listar e baixar pedidos no contexto da integração."""
    actor = _actor(request)
    headers = request.headers.getlist(END_USER_HEADER)
    if not actor.startswith("integration:") or not headers:
        return actor
    if len(headers) != 1:
        raise HTTPException(status_code=422, detail="Titular inválido")
    try:
        end_user = end_user_id.validate_python(headers[0])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Titular inválido") from exc
    return f"{actor}:{end_user}"


def _own_subject(request: Request, user_id: str) -> None:
    """Token de integração só pede pelo próprio titular (ADR-0036, revisto na Fase 43).

    O token pode solicitar seu próprio titular e seus usuários finais separados por prefixo.
    """
    actor = _actor(request)
    if (
        not _is_admin(request)
        and request.headers.getlist(END_USER_HEADER)
        and _request_subject(request) != user_id
    ):
        raise HTTPException(status_code=403, detail="Titular da solicitação não corresponde")
    prefix = actor + ":"
    own_end_user = (
        actor.startswith("integration:")
        and user_id.startswith(prefix)
        and len(user_id) > len(prefix)
    )
    if not _is_admin(request) and user_id != actor and not own_end_user:
        raise HTTPException(status_code=403, detail="O token só pede pelo próprio titular")


def require_subject_access(request: Request) -> None:
    """Owner passa direto; token de integração precisa de `data_subjects:request`."""
    if _is_admin(request):
        return
    scopes, admin_scope = _scopes(request)
    if not has_required_scopes(scopes, [Scope.DATA_SUBJECTS_REQUEST], admin_scope=admin_scope):
        raise HTTPException(status_code=403, detail="Permissão insuficiente")


router = APIRouter(
    prefix="/api/v1",
    tags=["data-subjects"],
    dependencies=[Depends(require_subject_access)],
)
me_router = APIRouter(prefix="/api/v1/me/data", tags=["data-subjects"])


class SubjectInventory(BaseModel):
    user_id: str
    counts: dict[str, int]
    total: int


class SubjectsInventory(BaseModel):
    subjects: list[SubjectInventory]
    counts: dict[str, int]
    total: int


class RequestSubject(BaseModel):
    """Um dos ids do pedido, com a própria situação."""

    # id em claro só enquanto o arquivo da exportação vale
    subject: str | None
    subject_hash: str
    pseudonym: str
    status: str
    counts: dict[str, Any] | None
    error: str | None
    finished_at: datetime | None


class DataSubjectRequestResponse(BaseModel):
    id: UUID
    kind: str
    # do primeiro id do pedido; a lista completa está em `subjects`
    subject: str | None
    subject_hash: str
    subjects: list[RequestSubject]
    status: str
    requested_by: str
    # panel (owner), integration (token) ou self (o próprio usuário do painel)
    source: str
    # prazo legal (ADR-0036)
    due_at: datetime | None = None
    counts: dict[str, Any] | None
    error: str | None
    expires_at: datetime | None
    created_at: datetime
    finished_at: datetime | None
    # pedido que este refaz, e o que refez este (ADR-0067)
    retry_of_id: UUID | None = None
    retried_by_id: UUID | None = None
    can_retry: bool = False
    # sha256 do comprovante da exclusão, para conferir o arquivo baixado
    receipt_sha256: str | None = None


def _emails(session: Session, user_ids: set[str]) -> dict[str, str]:
    """Quem pediu fica gravado pelo id do usuário; a resposta mostra o e-mail."""
    valid_ids = []
    for user_id in user_ids:
        with contextlib.suppress(TypeError, ValueError):
            valid_ids.append(UUID(user_id))
    if not valid_ids:
        return {}
    rows = session.execute(select(User.id, User.email).where(User.id.in_(valid_ids)))
    return {str(user_id): email for user_id, email in rows}


def _response(
    subject_request: DataSubjectRequest,
    emails: dict[str, str] | None = None,
    retried_by_id: UUID | None = None,
) -> DataSubjectRequestResponse:
    """Pedido com o e-mail de quem pediu no lugar do id, quando é usuário do painel."""
    first = subject_request.items[0]
    return DataSubjectRequestResponse(
        id=subject_request.id,
        kind=subject_request.kind,
        subject=first.subject,
        subject_hash=first.subject_hash,
        subjects=[
            RequestSubject(
                subject=item.subject,
                subject_hash=item.subject_hash,
                pseudonym=pseudonym_of_hash(item.subject_hash),
                status=item.status,
                counts=item.counts,
                error=item.error,
                finished_at=item.finished_at,
            )
            for item in subject_request.items
        ],
        status=subject_request.status,
        requested_by=(emails or {}).get(subject_request.requested_by, subject_request.requested_by),
        source=subject_request.source,
        due_at=subject_request.due_at,
        counts=subject_request.counts,
        error=subject_request.error,
        expires_at=subject_request.expires_at,
        created_at=subject_request.created_at,
        finished_at=subject_request.finished_at,
        retry_of_id=subject_request.retry_of_id,
        retried_by_id=retried_by_id,
        can_retry=retried_by_id is None and can_retry(subject_request),
        receipt_sha256=subject_request.receipt_sha256,
    )


def _responses(
    session: Session, rows: Sequence[DataSubjectRequest], emails: dict[str, str] | None = None
) -> list[DataSubjectRequestResponse]:
    """Lista de pedidos, cada um com o pedido que o refez."""
    retried: dict[UUID | None, UUID] = {
        original_id: retry_id
        for original_id, retry_id in session.execute(
            select(DataSubjectRequest.retry_of_id, DataSubjectRequest.id).where(
                DataSubjectRequest.retry_of_id.in_([row.id for row in rows])
            )
        )
    }
    return [_response(row, emails, retried.get(row.id)) for row in rows]


def _actor(request: Request) -> str:
    """Quem pediu; "panel" quando a requisição não traz usuário."""
    return str(getattr(request.state, "user_id", None) or "panel")


def _source(actor: str) -> Source:
    """Origem do pedido pelo autor: token de integração ou owner no painel."""
    return "integration" if actor.startswith("integration:") else "panel"


def _note(request: Request, kind: str, digests: list[str]) -> None:
    """Detalhe da trilha: o tipo do pedido e os pseudônimos, nunca o id em claro."""
    audit.note(request, kind=kind, subjects=[pseudonym_of_hash(digest) for digest in digests])


# por quem pede: painel, token de integração ou a própria pessoa
REQUESTS_PER_MINUTE = 30
# exportações pedidas por alguém e ainda não prontas; cada uma monta o arquivo na memória
MAX_OPEN_EXPORTS = 10


def _limit(request: Request) -> None:
    """Limite por minuto das rotas que varrem os dados do titular ou abrem um pedido."""
    limiter = getattr(request.app.state, "rate_limiter", None)
    if limiter is not None:
        limiter.check(f"data-subject:{_actor(request)}", limit=REQUESTS_PER_MINUTE)


def _open_export(session: Session, user_ids: list[str], actor: str) -> DataSubjectRequest | None:
    """Exportação igual ainda em andamento, para não montar o mesmo arquivo duas vezes.

    429 quando quem pede já tem exportações demais à espera.
    """
    open_exports = session.scalars(
        select(DataSubjectRequest)
        .where(
            DataSubjectRequest.kind == "export",
            DataSubjectRequest.requested_by == actor,
            DataSubjectRequest.status.in_(("pending", "running")),
        )
        .order_by(DataSubjectRequest.created_at)
    ).all()
    digests = {subject_hash(user_id) for user_id in user_ids}
    for open_export in open_exports:
        if {item.subject_hash for item in open_export.items} == digests:
            return open_export
    if len(open_exports) >= MAX_OPEN_EXPORTS:
        raise HTTPException(
            status_code=429,
            detail="Há exportações demais em andamento. Espere uma terminar.",
        )
    return None


def create_export(
    session: Session,
    user_ids: list[str],
    actor: str,
    source: Source,
    background: BackgroundTasks,
    retry: Retry | None = None,
) -> DataSubjectRequest:
    """Registra o pedido de exportação e monta o arquivo em background."""
    # telefone e id da Meta são a mesma pessoa: pedir por um traz o outro (ADR-0070)
    user_ids = with_linked(session, user_ids)
    # a cópia feita durante a exclusão guardaria por dias o que a pessoa pediu para apagar. Em
    # ordem, como no pedido de exclusão: cada id segura uma trava até o commit
    if any(
        aggregate_export_blocked(session, user_id) or erase_in_progress(session, user_id)
        for user_id in sorted(user_ids)
    ):
        raise HTTPException(
            status_code=409, detail="Aguarde a exclusão em andamento para exportar os dados."
        )
    same_export = _open_export(session, user_ids, actor)
    # o pedido refeito aponta para o original, então é sempre um pedido próprio
    if same_export is not None and retry is None:
        return same_export
    subject_request = build_request("export", user_ids, actor, source, retry)
    session.add(subject_request)
    session.commit()
    session.refresh(subject_request)
    background.add_task(run_export, subject_request.id)
    return subject_request


def create_erase(
    session: Session,
    user_ids: list[str],
    actor: str,
    source: Source,
    background: BackgroundTasks,
    retry: Retry | None = None,
) -> DataSubjectRequest:
    """Registra o pedido de exclusão e apaga os dados do titular em background."""
    user_ids = with_linked(session, user_ids)
    # exportação do mesmo titular também perde o arquivo e o id em claro
    request_id = new_erase_request(session, user_ids, actor, source, retry)
    subject_request = session.get(DataSubjectRequest, request_id)
    assert subject_request is not None
    # o id em claro só existe no argumento do background
    background.add_task(run_erase, subject_request.id, *user_ids)
    return subject_request


def _retry(
    session: Session,
    request: Request,
    original: DataSubjectRequest | None,
    known: list[str],
    background: BackgroundTasks,
) -> DataSubjectRequest:
    """Refaz o pedido uma vez só; o segundo clique recebe o pedido que o primeiro criou.

    `original` chega travado: o clique simultâneo espera e já encontra o pedido novo.
    """
    if original is None:
        raise HTTPException(status_code=404, detail="Pedido não encontrado")
    _note(request, original.kind, [item.subject_hash for item in original.items])
    existing = retried_by_request(session, original.id)
    if existing is not None:
        return existing
    try:
        user_ids = ids_to_retry(session, original, known)
    except RetryNotAllowed as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SubjectIdNeeded as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    create = create_export if original.kind == "export" else create_erase
    source = cast(Source, original.source)
    retry = Retry(original, _actor(request))
    return create(session, user_ids, original.requested_by, source, background, retry)


def _receipt(
    session: Session, request: Request, erase_request: DataSubjectRequest | None
) -> Response:
    """Comprovante da exclusão concluída, sempre com os mesmos bytes."""
    if erase_request is None or erase_request.kind != "erase":
        raise HTTPException(status_code=404, detail="Comprovante não encontrado")
    _note(request, "erase", [item.subject_hash for item in erase_request.items])
    if erase_request.status != "done":
        raise HTTPException(
            status_code=409, detail="O comprovante só sai quando todos os ids foram apagados"
        )
    request_id = erase_request.id
    try:
        document = erasure_receipt.load(session, erase_request)
    except erasure_receipt.ReceiptAltered as exc:
        raise HTTPException(
            status_code=409, detail="O comprovante guardado não confere com o hash do pedido"
        ) from exc
    return Response(
        content=document.encode(),
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="comprovante-{request_id}.html"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
        },
    )


def _download(request: Request, export_request: DataSubjectRequest | None) -> Response:
    """Arquivo da exportação pronta; o nome leva só o hash do titular, nunca o id."""
    if export_request is None or export_request.kind != "export":
        raise HTTPException(status_code=404, detail="Exportação não encontrada")
    _note(request, "export", [item.subject_hash for item in export_request.items])
    if export_request.status != "done" or export_request.result is None:
        raise HTTPException(status_code=409, detail="Exportação ainda não pronta ou vencida")
    date_stamp = (export_request.finished_at or datetime.now(UTC)).strftime("%Y%m%d")
    filename = f"titular-{export_request.items[0].subject_hash[:12]}-{date_stamp}.json.gz"
    try:
        content = sanitized_export_archive(gzip.decompress(export_request.result))
    except (OSError, EOFError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="Exportação indisponível") from exc
    return Response(
        content=content,
        media_type="application/gzip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/data-subjects/{user_id}", response_model=SubjectInventory)
def get_subject(user_id: str, request: Request) -> SubjectInventory:
    """Quanto de cada tipo de dado existe do titular, sem o conteúdo."""
    _limit(request)
    _own_subject(request, user_id)
    counts = inventory(user_id)
    return SubjectInventory(user_id=user_id, counts=counts, total=sum(counts.values()))


@router.post(
    "/data-subjects/{user_id}/export",
    response_model=DataSubjectRequestResponse,
    status_code=202,
)
def export_subject(
    user_id: str, session: SessionDep, request: Request, background: BackgroundTasks
) -> DataSubjectRequestResponse:
    _limit(request)
    _own_subject(request, user_id)
    actor = _actor(request)
    _note(request, "export", [subject_hash(user_id)])
    return _response(create_export(session, [user_id], actor, _source(actor), background))


class EraseInput(BaseModel):
    # o id repetido no corpo: apagar um titular não tem volta
    confirm: str


@router.post(
    "/data-subjects/{user_id}/erase",
    response_model=DataSubjectRequestResponse,
    status_code=202,
)
def erase_subject(
    user_id: str,
    body: EraseInput,
    session: SessionDep,
    request: Request,
    background: BackgroundTasks,
) -> DataSubjectRequestResponse:
    _limit(request)
    _own_subject(request, user_id)
    if body.confirm != user_id:
        raise HTTPException(status_code=422, detail="Repita o id do titular para confirmar")
    actor = _actor(request)
    _note(request, "erase", [subject_hash(user_id)])
    return _response(create_erase(session, [user_id], actor, _source(actor), background))


def _checked_ids(request: Request, user_ids: list[str]) -> list[str]:
    """Ids do corpo conferidos um a um: formato, e se quem pede pode pedir por cada um."""
    try:
        cleaned = clean_subject_ids(user_ids)
    except InvalidSubjectIds as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    for user_id in cleaned:
        _own_subject(request, user_id)
    return cleaned


class SubjectIdsInput(BaseModel):
    user_ids: list[str]


@router.post("/data-subjects/inventory", response_model=SubjectsInventory)
def get_subjects(body: SubjectIdsInput, session: SessionDep, request: Request) -> SubjectsInventory:
    """Consulta de vários ids da mesma pessoa, cada um com as próprias contagens."""
    _limit(request)
    user_ids = with_linked(session, _checked_ids(request, body.user_ids))
    _note(request, "inventory", [subject_hash(user_id) for user_id in user_ids])
    subjects = []
    for user_id in user_ids:
        counts = inventory(user_id)
        subjects.append(
            SubjectInventory(user_id=user_id, counts=counts, total=sum(counts.values()))
        )
    counts = sum_counts(subject.counts for subject in subjects)
    return SubjectsInventory(subjects=subjects, counts=counts, total=sum(counts.values()))


class SubjectRequestInput(BaseModel):
    kind: Literal["export", "erase"]
    user_ids: list[str]
    # exclusão: os mesmos ids repetidos, porque apagar não tem volta
    confirm: list[str] | None = None


@router.post("/data-subject-requests", response_model=DataSubjectRequestResponse, status_code=202)
def create_request(
    body: SubjectRequestInput, session: SessionDep, request: Request, background: BackgroundTasks
) -> DataSubjectRequestResponse:
    """Um pedido para todos os ids da mesma pessoa."""
    _limit(request)
    user_ids = _checked_ids(request, body.user_ids)
    _note(request, body.kind, [subject_hash(user_id) for user_id in user_ids])
    if body.kind == "erase" and {item.strip() for item in body.confirm or []} != set(user_ids):
        raise HTTPException(status_code=422, detail="Repita todos os ids do titular para confirmar")
    actor = _actor(request)
    create = create_export if body.kind == "export" else create_erase
    return _response(create(session, user_ids, actor, _source(actor), background))


def _visible(request: Request) -> ColumnElement[bool]:
    """Pedidos que quem chama pode ver, refazer e baixar.

    O token vê só os que ele fez e em que todos os ids são do titular da chamada. Sem o
    cabeçalho do usuário final, o titular é a integração: entram também os pedidos com vários
    ids, desde que todos sejam dela. Com o cabeçalho, um pedido que misture outra pessoa não
    aparece, porque o arquivo traria os dados dela.
    """
    if _is_admin(request):
        return true()
    actor, subject = _actor(request), _request_subject(request)
    digest = subject_hash(subject)
    of_request = DataSubjectRequestItem.request_id == DataSubjectRequest.id
    other_id = exists().where(of_request, DataSubjectRequestItem.subject_hash != digest)
    allowed = ~other_id
    if subject == actor:
        outside = exists().where(
            of_request,
            DataSubjectRequestItem.subject_hash != digest,
            DataSubjectRequestItem.integration_hash.is_distinct_from(digest),
        )
        has_many = exists().where(of_request, DataSubjectRequestItem.position > 0)
        allowed = or_(allowed, and_(has_many, ~outside))
    return and_(DataSubjectRequest.requested_by == actor, allowed)


def _find(
    session: Session, request_id: UUID, visible: ColumnElement[bool], *, lock: bool = False
) -> DataSubjectRequest | None:
    """Pedido, ou None quando não existe ou é de outro: a resposta é a mesma."""
    query = select(DataSubjectRequest).where(DataSubjectRequest.id == request_id, visible)
    return session.scalar(query.with_for_update() if lock else query)


@router.get("/data-subject-requests", response_model=list[DataSubjectRequestResponse])
def list_requests(session: SessionDep, request: Request) -> list[DataSubjectRequestResponse]:
    """Últimos 100 pedidos, depois de apagar os arquivos de exportação vencidos."""
    purge_expired(session)
    rows = session.scalars(
        select(DataSubjectRequest)
        .where(_visible(request))
        .order_by(DataSubjectRequest.created_at.desc())
        .limit(100)
    ).all()
    emails = _emails(session, {subject_request.requested_by for subject_request in rows})
    return _responses(session, rows, emails)


class RetryInput(BaseModel):
    # só quando a instância não tem mais o id: cada um é conferido com o hash do pedido
    user_ids: list[str] = Field(default=[], max_length=MAX_SUBJECT_IDS)


@router.post(
    "/data-subject-requests/{request_id}/retry",
    response_model=DataSubjectRequestResponse,
    status_code=202,
)
def retry_request(
    request_id: UUID,
    session: SessionDep,
    request: Request,
    background: BackgroundTasks,
    body: RetryInput | None = None,
) -> DataSubjectRequestResponse:
    """Refaz o pedido que falhou ou a exportação vencida, sem digitar o id de novo."""
    _limit(request)
    purge_expired(session)
    original = _find(session, request_id, _visible(request), lock=True)
    known = [user_id.strip() for user_id in (body.user_ids if body else [])]
    known.append(_request_subject(request))
    retried = _retry(session, request, original, known, background)
    return _response(retried, _emails(session, {retried.requested_by}))


@router.get(
    "/data-subject-requests/{request_id}/receipt",
    responses={200: {"content": {"text/html": {}}}},
    response_class=Response,
)
def receipt(request_id: UUID, session: SessionDep, request: Request) -> Response:
    """Comprovante da exclusão; pedido de outro autor responde como inexistente."""
    return _receipt(session, request, _find(session, request_id, _visible(request)))


@router.get(
    "/data-subject-requests/{request_id}/download",
    responses={200: {"content": {"application/gzip": {}}}},
)
def download(request_id: UUID, session: SessionDep, request: Request) -> Response:
    """Baixa a exportação; pedido de outro autor responde como inexistente."""
    purge_expired(session)
    return _download(request, _find(session, request_id, _visible(request)))


# --- o próprio usuário do painel (ADR-0036) ---


def _me(request: Request) -> str:
    """Id do usuário do painel; token de integração não usa as rotas de `/me/data`."""
    user_id = getattr(request.state, "user_id", None)
    if not user_id or str(user_id).startswith("integration:"):
        raise HTTPException(status_code=401, detail="Sem usuário do painel no token")
    return str(user_id)


class MeEraseInput(BaseModel):
    # o e-mail da conta repetido: o id do titular é um UUID que ninguém decora
    confirm: str


@me_router.get("", response_model=SubjectInventory)
def my_inventory(request: Request) -> SubjectInventory:
    user_id = _me(request)
    _limit(request)
    counts = inventory(user_id)
    return SubjectInventory(user_id=user_id, counts=counts, total=sum(counts.values()))


@me_router.post("/export", response_model=DataSubjectRequestResponse, status_code=202)
def my_export(
    session: SessionDep, request: Request, background: BackgroundTasks
) -> DataSubjectRequestResponse:
    user_id = _me(request)
    _limit(request)
    return _response(create_export(session, [user_id], user_id, "self", background))


@me_router.post("/erase", response_model=DataSubjectRequestResponse, status_code=202)
def my_erase(
    body: MeEraseInput, session: SessionDep, request: Request, background: BackgroundTasks
) -> DataSubjectRequestResponse:
    user_id = _me(request)
    _limit(request)
    user = session.get(User, UUID(user_id)) if _is_uuid(user_id) else None
    if user is None or body.confirm.strip().lower() != user.email.lower():
        raise HTTPException(status_code=422, detail="Repita o seu e-mail para confirmar")
    return _response(create_erase(session, [user_id], user_id, "self", background))


def _is_uuid(value: str) -> bool:
    try:
        UUID(value)
    except ValueError:
        return False
    return True


def _own_requests(user_id: str) -> ColumnElement[bool]:
    """Pedidos que a própria pessoa fez em Meus dados."""
    return and_(DataSubjectRequest.requested_by == user_id, DataSubjectRequest.source == "self")


@me_router.get("/requests", response_model=list[DataSubjectRequestResponse])
def my_requests(session: SessionDep, request: Request) -> list[DataSubjectRequestResponse]:
    user_id = _me(request)
    purge_expired(session)
    rows = session.scalars(
        select(DataSubjectRequest)
        .where(_own_requests(user_id))
        .order_by(DataSubjectRequest.created_at.desc())
        .limit(50)
    ).all()
    return _responses(session, rows)


@me_router.post(
    "/requests/{request_id}/retry", response_model=DataSubjectRequestResponse, status_code=202
)
def my_retry(
    request_id: UUID, session: SessionDep, request: Request, background: BackgroundTasks
) -> DataSubjectRequestResponse:
    """Refaz um pedido da própria pessoa; o id é o da sessão dela."""
    user_id = _me(request)
    _limit(request)
    purge_expired(session)
    original = _find(session, request_id, _own_requests(user_id), lock=True)
    return _response(_retry(session, request, original, [user_id], background))


@me_router.get(
    "/requests/{request_id}/receipt",
    responses={200: {"content": {"text/html": {}}}},
    response_class=Response,
)
def my_receipt(request_id: UUID, session: SessionDep, request: Request) -> Response:
    """Comprovante da exclusão que a própria pessoa pediu."""
    visible = _own_requests(_me(request))
    return _receipt(session, request, _find(session, request_id, visible))


@me_router.get(
    "/requests/{request_id}/download",
    responses={200: {"content": {"application/gzip": {}}}},
)
def my_download(request_id: UUID, session: SessionDep, request: Request) -> Response:
    """Baixa a exportação que o próprio usuário pediu; a de outro responde como inexistente."""
    visible = _own_requests(_me(request))
    purge_expired(session)
    return _download(request, _find(session, request_id, visible))

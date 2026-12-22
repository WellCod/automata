"""Reprocessamento da base com o corte atual (ADR-0029).

URL é baixada de novo, arquivo de conector vem da origem pela listagem (o `ref` do
SharePoint é uma URL de download que expira) e arquivo e texto enviados vêm do original
guardado. O que foi enviado antes da Fase 31 não tem original: precisa ser reenviado.
"""

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db import get_engine
from app.knowledge.connector_sync import source_of
from app.knowledge.fetch import FetchFailed, fetch_url
from app.knowledge.ingest import CONTENT_TYPES, ingest, record_failure, remove_chunks
from app.knowledge.sources import SourceError
from app.mcp.egress import EgressDenied
from app.models.knowledge_base import KnowledgeBase
from app.models.knowledge_connector import KnowledgeConnector
from app.models.knowledge_content import KnowledgeContent, KnowledgeContentOriginal
from app.settings import get_settings

logger = logging.getLogger(__name__)


def save_original(session: Session, content_id: UUID, data: bytes) -> None:
    """Guarda (ou troca) os bytes enviados, para o reprocessamento reler depois."""
    session.merge(KnowledgeContentOriginal(content_id=content_id, data=data))


@dataclass
class ReprocessPlan:
    queued: list[UUID] = field(default_factory=list)
    # arquivo ou texto sem original guardado: só reenviando
    needs_upload: list[KnowledgeContent] = field(default_factory=list)
    # já em processing, ou reivindicado por outra chamada ao mesmo tempo
    skipped: int = 0


def plan_reprocess(session: Session, base_id: UUID) -> ReprocessPlan:
    """Marca como processing o que a base consegue reler; o resto volta na resposta.

    A marcação é condicional (`status <> 'processing'`): duas chamadas ao mesmo tempo
    enfileiram cada conteúdo uma vez só.
    """
    contents = session.scalars(
        select(KnowledgeContent)
        .where(KnowledgeContent.base_id == base_id)
        .order_by(KnowledgeContent.created_at)
    ).all()
    with_original = set(
        session.scalars(
            select(KnowledgeContentOriginal.content_id).where(
                KnowledgeContentOriginal.content_id.in_([c.id for c in contents])
            )
        )
    )
    result = ReprocessPlan()
    candidates: list[UUID] = []
    for content in contents:
        if content.status == "processing":
            result.skipped += 1
        elif content.source_type in ("file", "text") and content.id not in with_original:
            result.needs_upload.append(content)
        else:
            candidates.append(content.id)
    if candidates:
        claimed = set(
            session.scalars(
                update(KnowledgeContent)
                .where(
                    KnowledgeContent.id.in_(candidates),
                    KnowledgeContent.status != "processing",
                )
                .values(status="processing", status_message=None)
                .returning(KnowledgeContent.id)
            )
        )
        result.queued = [content_id for content_id in candidates if content_id in claimed]
        result.skipped += len(candidates) - len(result.queued)
    return result


def _remove_indexed(base: KnowledgeBase, content_id: UUID, message: str) -> None:
    """Tira os trechos do que saiu da origem e deixa o motivo no documento."""
    with Session(get_engine()) as session:
        # travado até o fim: uma ingestão simultânea não grava trechos entre a limpeza e o zero
        content = session.get(KnowledgeContent, content_id, with_for_update=True)
        if content is None:
            return
        remove_chunks(base, content_id)
        content.status = "failed"
        content.status_message = message[:500]
        content.chunk_count = 0
        session.commit()


def original_of(content_id: UUID) -> bytes | None:
    """Bytes originais do conteúdo, ou None quando não foram guardados."""
    # um por vez: a base inteira de originais não cabe na memória da API
    with Session(get_engine()) as session:
        return session.scalar(
            select(KnowledgeContentOriginal.data).where(
                KnowledgeContentOriginal.content_id == content_id
            )
        )


def reprocess(content_ids: list[UUID]) -> None:
    """Reprocessa em sequência; uma falha marca só o conteúdo dela."""
    with Session(get_engine()) as session:
        contents = [
            content
            for content in (session.get(KnowledgeContent, content_id) for content_id in content_ids)
            if content
        ]
        bases = {
            content.base_id: session.get(KnowledgeBase, content.base_id) for content in contents
        }
        session.expunge_all()
    max_bytes = get_settings().knowledge_max_upload_mb * 1024 * 1024
    # conector é relido de uma vez no fim: uma listagem da origem por conector
    by_connector: dict[UUID, list[KnowledgeContent]] = defaultdict(list)
    for content in contents:
        base = bases[content.base_id]
        if base is None:
            continue
        try:
            if content.source_type == "url":
                fetched = fetch_url(content.source, max_bytes)
                extension = CONTENT_TYPES.get(fetched.content_type)
                if extension is None:
                    raise FetchFailed(
                        f"tipo de conteúdo não suportado: {fetched.content_type or '?'}"
                    )
                ingest(content.id, fetched.data, extension=extension)
            elif content.source_type == "connector" and content.connector_id is not None:
                by_connector[content.connector_id].append(content)
            elif (original := original_of(content.id)) is not None:
                ingest(content.id, original)
            else:
                record_failure(content.id, "sem o original: envie o arquivo de novo")
        except Exception as exc:
            # qualquer erro que escape deixaria este e os próximos presos em processing
            _source_failed(content.id, exc)
    for connector_id, connector_contents in by_connector.items():
        _reprocess_connector(connector_id, connector_contents, bases)


def _source_failed(content_id: UUID, exc: Exception) -> None:
    """A origem falhou antes da troca: registra o motivo e os trechos anteriores seguem."""
    logger.warning(
        "reprocessamento falhou",
        extra={"content_id": str(content_id), "error_type": type(exc).__name__},
    )
    # só o texto escrito para quem usa o painel; o resto pode trazer detalhe interno
    legible = isinstance(exc, (FetchFailed, SourceError, EgressDenied))
    record_failure(content_id, str(exc) if legible else f"erro inesperado ({type(exc).__name__})")


def _reprocess_connector(
    connector_id: UUID,
    connector_contents: list[KnowledgeContent],
    bases: dict[UUID, KnowledgeBase | None],
) -> None:
    """Lista a origem de novo e reindexa cada conteúdo do conector pelo arquivo atual."""
    with Session(get_engine()) as session:
        connector = session.get(KnowledgeConnector, connector_id)
        if connector is not None:
            session.expunge(connector)
    if connector is None:
        for content in connector_contents:
            record_failure(content.id, "conector removido")
        return
    try:
        source = source_of(connector)
        listed = {remote_file.path: remote_file for remote_file in source.list_files()}
    except Exception as exc:
        for content in connector_contents:
            _source_failed(content.id, exc)
        return
    for content in connector_contents:
        base = bases[content.base_id]
        remote = listed.get(content.external_path or "")
        if base is None:
            continue
        if remote is None:
            if source.truncated:
                # só uma listagem completa permite concluir que o arquivo saiu da origem
                record_failure(content.id, "a origem devolveu a listagem cortada, sem este arquivo")
            else:
                _remove_indexed(base, content.id, "arquivo não está mais na origem")
            continue
        try:
            ingest(content.id, source.download(remote), external_version=remote.version)
        except Exception as exc:
            _source_failed(content.id, exc)
    logger.info("conector reprocessado", extra={"connector_id": str(connector_id)})

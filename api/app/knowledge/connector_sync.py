"""Sincronização de um conector com a base (ADR-0024).

Compara pela versão remota: arquivo novo é ingerido, versão mudada é reindexada
(os trechos antigos só saem quando os novos entram), arquivo que sumiu da origem sai
da base e versão igual não baixa de novo. Roda em background e nunca levanta: o resultado
fica no próprio conector.
"""

import logging
from collections.abc import Set
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db import get_engine, one_of
from app.knowledge.ingest import ingest, remove_content
from app.knowledge.path_filter import allowed
from app.knowledge.schedule import next_at
from app.knowledge.sources import (
    CONNECTOR_FAILURE,
    CONNECTOR_FILE_FAILURE,
    SUPPORTED,
    UNKNOWN_SIZE,
    RemoteFile,
    Source,
    SourceError,
    TooLarge,
    source_for,
)
from app.mcp.egress import EgressDenied
from app.models.knowledge_base import KnowledgeBase
from app.models.knowledge_connector import KnowledgeConnector
from app.models.knowledge_content import KnowledgeContent
from app.secrets import SecretsKeyMissing, decrypt_json
from app.settings import get_settings

logger = logging.getLogger(__name__)

# teto de arquivos por sincronização; o excedente conta como pulado
MAX_FILES = 500


@dataclass
class SyncSummary:
    added: int = 0
    updated: int = 0
    removed: int = 0
    unchanged: int = 0
    failed: int = 0
    # fora da sincronização: extensão que a ingestão não lê, arquivo grande, acima do limite
    skipped: int = 0
    truncated: bool = False
    errors: list[str] = field(default_factory=list)


def secret_of(connector: KnowledgeConnector) -> dict[str, str]:
    return decrypt_json(connector.secret_encrypted) if connector.secret_encrypted else {}


def source_of(connector: KnowledgeConnector) -> Source:
    return source_for(connector.kind, connector.settings, secret_of(connector))


def _matching_files(files: list[RemoteFile], settings: dict[str, Any] | None) -> list[RemoteFile]:
    include = list((settings or {}).get("include") or [])
    exclude = list((settings or {}).get("exclude") or [])
    return [file for file in files if allowed(file.path, include, exclude)]


def selectable(
    files: list[RemoteFile], max_bytes: int, settings: dict[str, Any] | None = None
) -> tuple[list[RemoteFile], int]:
    return _select_downloads(_matching_files(files, settings), max_bytes)


def _select_downloads(files: list[RemoteFile], max_bytes: int) -> tuple[list[RemoteFile], int]:
    """Arquivos que entram e quantos ficaram de fora.

    O que sai do filtro por nome (ADR-0039) some como se não estivesse na origem: não
    conta como pulado e, se já estava na base, sai na sincronização.
    """
    chosen = [
        file
        for file in files
        if file.extension in SUPPORTED and (file.size == UNKNOWN_SIZE or 0 < file.size <= max_bytes)
    ]
    skipped = len(files) - len(chosen)
    if len(chosen) > MAX_FILES:
        skipped += len(chosen) - MAX_FILES
        # ordem por caminho para o corte ser o mesmo a cada sincronização
        chosen = sorted(chosen, key=lambda file: file.path)[:MAX_FILES]
    return chosen, skipped


# conteúdo já na base: (id, versão remota gravada, status)
Known = dict[str, tuple[UUID, str | None, str]]


@dataclass
class SyncPlan:
    # (arquivo, id do conteúdo existente ou None quando é novo)
    fetch: list[tuple[RemoteFile, UUID | None]]
    unchanged: int
    # na base e não mais na origem
    gone: list[UUID]


def plan(known: Known, files: list[RemoteFile], *, observed_paths: Set[str] | None) -> SyncPlan:
    """O que baixar, o que fica e o que sai, só pela versão remota.

    Conteúdo cuja última ingestão falhou é baixado de novo mesmo com a versão igual.
    """
    fetch: list[tuple[RemoteFile, UUID | None]] = []
    unchanged = 0
    for file in files:
        current = known.get(file.path)
        if current is not None and current[1] == file.version and current[2] == "completed":
            unchanged += 1
            continue
        fetch.append((file, current[0] if current else None))
    gone = (
        [content_id for path, (content_id, _, _) in known.items() if path not in observed_paths]
        if observed_paths is not None
        else []
    )
    return SyncPlan(fetch=fetch, unchanged=unchanged, gone=gone)


def _finish(connector_id: UUID, status: str, message: str | None, summary: SyncSummary) -> bool:
    """Grava no conector o resultado; devolve se há outra rodada pedida para agora.

    O evento da origem que chega durante a sincronização antecipa o `next_sync_at`: a
    listagem em curso pode ter sido lida antes da mudança. O conector trava na linha,
    então o pedido é visto aqui ou encontra o conector já parado, nunca se perde.
    """
    now = datetime.now(UTC)
    with Session(get_engine()) as session:
        connector = session.get(KnowledgeConnector, connector_id, with_for_update=True)
        if connector is None:
            return False
        connector.last_status = status
        connector.last_message = message
        connector.last_summary = asdict(summary)
        connector.last_sync_at = now
        connector.sync_failures = connector.sync_failures + 1 if status == "failed" else 0
        run_again = connector.next_sync_at is not None and connector.next_sync_at <= now
        if run_again:
            connector.last_status = "running"
            connector.sync_heartbeat_at = now
            connector.next_sync_at = next_at(connector.sync_every_hours, now)
        session.commit()
        return run_again


def _beat(connector_id: UUID) -> None:
    """Renova o batimento da sincronização, que separa conector ativo de conector preso."""
    with Session(get_engine()) as session:
        session.execute(
            update(KnowledgeConnector)
            .where(KnowledgeConnector.id == connector_id)
            .values(sync_heartbeat_at=datetime.now(UTC))
        )
        session.commit()


def _mark_checked(known: Known, files: list[RemoteFile], fetched: set[UUID | None]) -> None:
    """O arquivo que a origem listou na mesma versão foi conferido: não está desatualizado."""
    listed = {file.path for file in files}
    checked = [
        content_id
        for path, (content_id, _, _) in known.items()
        if path in listed and content_id not in fetched
    ]
    if not checked:
        return
    with Session(get_engine()) as session:
        session.execute(
            update(KnowledgeContent)
            .where(one_of(KnowledgeContent.id, checked))
            # o onupdate diria que o documento mudou
            .values(last_ok_at=datetime.now(UTC), updated_at=KnowledgeContent.updated_at)
        )
        session.commit()


def _upsert(
    connector: KnowledgeConnector,
    base: KnowledgeBase,
    file: RemoteFile,
    existing: UUID | None,
    size: int,
) -> UUID:
    """Registra o arquivo como processing.

    O existente guarda os trechos e a versão remota antigos até a ingestão trocar tudo:
    com a versão nova já gravada, uma falha do embedder não seria tentada de novo.
    """
    with Session(get_engine()) as session:
        if existing is not None:
            session.execute(
                update(KnowledgeContent)
                .where(KnowledgeContent.id == existing)
                .values(status="processing", status_message=None)
            )
            session.commit()
            return existing
        content = KnowledgeContent(
            base_id=base.id,
            name=file.name[:255],
            source_type="connector",
            source=f"{source_of(connector).label}/{file.path}"[:2048],
            extension=file.extension,
            size_bytes=size,
            status="processing",
            created_by=connector.created_by,
            connector_id=connector.id,
            external_path=file.path,
            external_version=file.version,
        )
        session.add(content)
        session.commit()
        return content.id


def sync(connector_id: UUID) -> SyncSummary:
    """Sincroniza o conector com a base e grava o resumo nele; nunca levanta.

    Repete enquanto houver rodada pedida pela origem durante a anterior.
    """
    while True:
        summary, run_again = _sync_once(connector_id)
        if not run_again:
            return summary


def _sync_once(connector_id: UUID) -> tuple[SyncSummary, bool]:
    """Uma rodada da sincronização; devolve o resumo e se outra já foi pedida."""
    summary = SyncSummary()
    try:
        with Session(get_engine()) as session:
            connector = session.get(KnowledgeConnector, connector_id)
            base = session.get(KnowledgeBase, connector.base_id) if connector else None
            if connector is None or base is None:
                return summary, False
            known: Known = {
                content.external_path: (content.id, content.external_version, content.status)
                for content in session.scalars(
                    select(KnowledgeContent).where(KnowledgeContent.connector_id == connector_id)
                )
                if content.external_path is not None
            }
            # conector e base seguem em uso depois que a sessão fecha
            session.expunge_all()
        source = source_of(connector)
        listed = source.list_files()
        summary.truncated = source.truncated
        max_bytes = get_settings().knowledge_max_upload_mb * 1024 * 1024
        observed = _matching_files(listed, connector.settings)
        files, summary.skipped = _select_downloads(observed, max_bytes)
        # Só uma leitura completa permite concluir que um arquivo saiu da origem.
        observed_paths = None if source.truncated else {file.path for file in observed}
        sync_plan = plan(known, files, observed_paths=observed_paths)
        summary.unchanged = sync_plan.unchanged
        _mark_checked(known, files, {existing for _, existing in sync_plan.fetch})
        for file, existing in sync_plan.fetch:
            try:
                file_bytes = source.download(file)
            except TooLarge:
                summary.skipped += 1
                continue
            except SourceError, EgressDenied:
                summary.failed += 1
                summary.errors.append(CONNECTOR_FILE_FAILURE)
                continue
            if not file_bytes or len(file_bytes) > max_bytes:
                # tamanho desconhecido na listagem: conferido agora (ADR-0039)
                summary.skipped += 1
                continue
            _beat(connector_id)
            content_id = _upsert(connector, base, file, existing, len(file_bytes))
            if not ingest(content_id, file_bytes, external_version=file.version):
                summary.failed += 1
            elif existing is None:
                summary.added += 1
            else:
                summary.updated += 1
        # sumiu da origem: sai da base, com os trechos
        gone = sync_plan.gone
        if gone:
            for gone_id in gone:
                remove_content(base, gone_id)
            summary.removed = len(gone)
    except (SourceError, EgressDenied, SecretsKeyMissing) as exc:
        logger.warning(
            "conector falhou",
            extra={"connector_id": str(connector_id), "error_type": type(exc).__name__},
        )
        return summary, _finish(connector_id, "failed", CONNECTOR_FAILURE, summary)
    except Exception as exc:
        logger.warning(
            "sincronização falhou",
            extra={"connector_id": str(connector_id), "error_type": type(exc).__name__},
        )
        return summary, _finish(connector_id, "failed", CONNECTOR_FAILURE, summary)
    # falha só quando nada entrou: um arquivo ruim não marca a sincronização inteira
    status = "failed" if summary.failed and not (summary.added or summary.updated) else "ok"
    run_again = _finish(connector_id, status, None, summary)
    logger.info(
        "conector sincronizado", extra={"connector_id": str(connector_id), **asdict(summary)}
    )
    return summary, run_again

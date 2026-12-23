"""Ingestão em background: lê, quebra em trechos, gera embeddings e grava (ADR-0012).

Roda numa thread do processo da API (BackgroundTasks). O estado fica em
knowledge_content; restart no meio deixa a linha em processing, e o boot
marca como falha o que estiver parado há mais de STALE_AFTER.
"""

import hashlib
import io
import logging
import zipfile
from datetime import UTC, datetime, timedelta
from uuid import UUID

from agno.knowledge.document.base import Document
from agno.knowledge.reader.base import Reader
from agno.knowledge.reader.reader_factory import ReaderFactory
from agno.vectordb.pgvector import PgVector
from bs4 import BeautifulSoup
from sqlalchemy import func, select
from sqlalchemy.orm import Session, scoped_session, sessionmaker

from app.db import get_engine
from app.guardrails.tool_results import suspect_count
from app.knowledge.chunking import strategy_for
from app.knowledge.references import public_reference
from app.knowledge.runtime import metered, vector_db_for
from app.models.knowledge_base import KnowledgeBase
from app.models.knowledge_content import KnowledgeContent
from app.repositories.embedding_usage import record_embedding_usage
from app.schemas.knowledge_base import ChunkingSettings

logger = logging.getLogger(__name__)

STALE_AFTER = timedelta(minutes=30)
# tamanho máximo da mensagem de erro gravada no conteúdo
_MAX_MESSAGE = 500
# trechos por lote de escrita
_INSERT_BATCH = 100

# content-type da resposta HTTP para a extensão do leitor
CONTENT_TYPES = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "text/markdown": "md",
    "text/plain": "txt",
    "text/csv": "csv",
    "application/json": "json",
    "text/html": "html",
}


class IngestError(ValueError):
    pass


def _reader(extension: str, chunk_size: int, chunking: ChunkingSettings) -> Reader:
    """Leitor do Agno para a extensão, já com o corte escolhido na base."""
    reader = ReaderFactory.get_reader_for_extension(f".{extension}")
    reader.chunk = True
    reader.chunking_strategy = strategy_for(chunk_size, chunking)
    return reader


def _html_to_text(data: bytes) -> str:
    """Texto visível da página, sem script, estilo e a moldura de navegação."""
    soup = BeautifulSoup(data, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "noscript"]):
        tag.decompose()
    return "\n".join(line.strip() for line in soup.get_text("\n").splitlines() if line.strip())


# docx, xlsx e pptx são zip: 20 MB comprimidos podem virar gigabytes ao abrir (SEC-06)
ZIP_FORMATS = {"docx", "xlsx", "pptx", "odt", "ods", "odp", "epub"}
MAX_UNZIPPED_BYTES = 200 * 1024 * 1024
MAX_ZIP_ENTRIES = 10_000


def _check_unzipped(data: bytes) -> None:
    """Soma o tamanho declarado de cada arquivo do zip antes do leitor abrir em memória."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
    except zipfile.BadZipFile as exc:
        raise IngestError("arquivo corrompido ou que não é do formato indicado") from exc
    if len(entries) > MAX_ZIP_ENTRIES:
        raise IngestError("arquivo com partes demais")
    if sum(entry.file_size for entry in entries) > MAX_UNZIPPED_BYTES:
        raise IngestError("arquivo grande demais depois de descomprimido (máximo 200 MB)")


def read_documents(
    name: str,
    extension: str,
    data: bytes,
    chunk_size: int,
    chunking: ChunkingSettings | None = None,
) -> list[Document]:
    """Lê os bytes e devolve os trechos com texto; sem texto nenhum, levanta IngestError."""
    # HTML vira texto antes: o leitor de HTML do Agno traria menu e rodapé junto
    if extension == "html":
        extension, data = "txt", _html_to_text(data).encode()
    if extension in ZIP_FORMATS:
        _check_unzipped(data)
    stream = io.BytesIO(data)
    stream.name = f"{name}.{extension}"
    docs = _reader(extension, chunk_size, chunking or ChunkingSettings()).read(stream, name=name)
    docs = [doc for doc in docs if doc.content and doc.content.strip()]
    if not docs:
        raise IngestError("nenhum texto extraído do conteúdo")
    return docs


def record_failure(content_id: UUID, error: str) -> bool:
    """Grava a falha da última tentativa; devolve se os trechos anteriores seguem valendo.

    Documento que já tinha trechos continua `completed`, com o motivo em `status_message`:
    ele ainda responde com o conteúdo antigo. Sem trecho nenhum, vira `failed`.
    """
    with Session(get_engine()) as session:
        content = session.get(KnowledgeContent, content_id, with_for_update=True)
        if content is None:
            return False
        kept_previous = content.chunk_count > 0
        if kept_previous:
            error = f"atualização falhou, seguem os trechos anteriores: {error}"
        content.status = "completed" if kept_previous else "failed"
        content.status_message = error[:_MAX_MESSAGE]
        session.commit()
        return kept_previous


def count_chunks(base: KnowledgeBase, content_id: UUID) -> int:
    """Trechos do conteúdo que estão de fato na tabela de vetores da base."""
    vector_db = vector_db_for(base)
    if not vector_db.table_exists():
        return 0
    with Session(get_engine()) as session:
        count_query = (
            select(func.count())
            .select_from(vector_db.table)
            .where(vector_db.table.c.content_id == str(content_id))
        )
        return int(session.execute(count_query).scalar_one())


def remove_chunks(base: KnowledgeBase, content_id: UUID) -> None:
    vector_db = vector_db_for(base)
    if vector_db.table_exists():
        vector_db.delete_by_content_id(str(content_id))


def remove_content(base: KnowledgeBase, content_id: UUID) -> None:
    """Tira o documento da base, com os trechos.

    O registro fica travado do começo ao fim: outra ingestão do mesmo documento espera, e
    depois não acha mais o registro. Sem a trava ela gravava trechos que ninguém apagaria.
    """
    with Session(get_engine()) as session:
        content = session.get(KnowledgeContent, content_id, with_for_update=True)
        if content is None:
            return
        remove_chunks(base, content_id)
        session.delete(content)
        session.commit()


def _remove_leftovers(base: KnowledgeBase, content_id: UUID) -> None:
    """Tira os trechos de documento que falhou sem ter nada indexado.

    São sobras de uma versão anterior da ingestão, que gravava por lote. A contagem é
    conferida com o registro travado: outra ingestão pode ter terminado nesse meio tempo.
    """
    with Session(get_engine()) as session:
        content = session.get(KnowledgeContent, content_id, with_for_update=True)
        if content is None or content.chunk_count == 0:
            remove_chunks(base, content_id)


def _replace_chunks(
    session: Session, vector_db: PgVector, content_id: UUID, docs: list[Document], digest: str
) -> int:
    """Troca os trechos do conteúdo dentro da transação de `session`; devolve quantos ficaram.

    O `PgVector.insert` do Agno abre a própria sessão e confirma a cada lote. Presa à
    conexão de quem chama, com savepoint, a confirmação dele só vale no commit de fora:
    a busca vê os trechos antigos ou os novos, nunca uma parte.
    """
    vector_db.Session = scoped_session(
        sessionmaker(bind=session.connection(), join_transaction_mode="create_savepoint")
    )
    chunk_table = vector_db.table
    # também tira o que uma tentativa interrompida deixou: repetir o job não duplica
    session.execute(chunk_table.delete().where(chunk_table.c.content_id == str(content_id)))
    for start in range(0, len(docs), _INSERT_BATCH):
        batch = docs[start : start + _INSERT_BATCH]
        vector_db.insert(content_hash=digest, documents=batch)
        # o Agno deixa em cada trecho o vetor em lista, dezenas de vezes maior que o guardado
        for doc in batch:
            doc.embedding = None
    count_query = (
        select(func.count())
        .select_from(chunk_table)
        .where(chunk_table.c.content_id == str(content_id))
    )
    return int(session.execute(count_query).scalar_one())


def ingest(
    content_id: UUID,
    data: bytes,
    *,
    extension: str | None = None,
    external_version: str | None = None,
) -> bool:
    """Indexa o conteúdo já registrado como processing; devolve se indexou.

    Nunca levanta: grava a falha. Os trechos anteriores só são trocados depois de o
    embedder responder por todos os novos, numa transação só. `extension` e
    `external_version` são gravados junto com a troca: numa falha, o cadastro segue
    descrevendo o que está de fato indexado.
    """
    base: KnowledgeBase | None = None
    vector_db: PgVector | None = None
    try:
        with Session(get_engine()) as session:
            content = session.get(KnowledgeContent, content_id)
            base = session.get(KnowledgeBase, content.base_id) if content else None
            if content is None or base is None:
                return False
            session.expunge_all()
        chunking = ChunkingSettings.model_validate(base.chunking or {})
        name = public_reference(content.name) if content.source_type == "url" else content.name
        docs = read_documents(name, extension or content.extension, data, base.chunk_size, chunking)
        vector_db = vector_db_for(base)
        vector_db.create()
        # todos os vetores antes de tocar na tabela: chave inválida ou cota que acaba no
        # meio vira a mensagem de erro, sem apagar nem deixar trecho pela metade
        embedder = metered(vector_db)
        for doc in docs:
            embedder.embed_ahead(doc.content)
        for doc in docs:
            doc.content_id = str(content_id)
            doc.meta_data = {
                **(doc.meta_data or {}),
                "content_id": str(content_id),
                "source": public_reference(content.source)
                if content.source_type == "url"
                else content.source,
                # filtros da busca (ADR-0033); sempre presente para o @> casar só com campo
                "fields": content.fields or {},
            }
        digest = hashlib.sha256(data).hexdigest()
        # o trecho segue indexado: quem decide no run é o exame do resultado de tool
        suspects = suspect_count([doc.content for doc in docs])
        with Session(get_engine()) as session:
            row = session.get(KnowledgeContent, content_id, with_for_update=True)
            # removido enquanto o embedder trabalhava: não deixa trecho órfão
            if row is None:
                return False
            stored = _replace_chunks(session, vector_db, content_id, docs, digest)
            # o insert pula em silêncio o trecho que falha: indexação parcial é falha inteira
            if stored < len(docs):
                raise IngestError(
                    f"{len(docs) - stored} de {len(docs)} trechos não foram indexados"
                )
            row.status = "completed"
            row.status_message = None
            row.chunk_count = stored
            row.suspect_chunks = suspects
            row.content_hash = digest
            row.last_ok_at = datetime.now(UTC)
            row.refresh_failures = 0
            row.size_bytes = len(data)
            if extension is not None:
                row.extension = extension
            if external_version is not None:
                row.external_version = external_version
            session.commit()
        logger.info(
            "conteúdo indexado",
            extra={"content_id": str(content_id), "base_id": str(base.id), "chunks": stored},
        )
        return True
    except Exception as exc:
        logger.warning("ingestão falhou", extra={"content_id": str(content_id), "error": str(exc)})
        if not record_failure(content_id, str(exc)) and base is not None:
            _remove_leftovers(base, content_id)
        return False
    finally:
        # cobra também o que foi gasto antes de uma falha no meio
        if base is not None and vector_db is not None:
            try:
                record_embedding_usage(
                    base_id=base.id,
                    model=base.embedder_model,
                    tokens=metered(vector_db).tokens,
                    kind="ingest",
                    billing_source=metered(vector_db).billing_source,
                )
            except Exception as exc:
                logger.warning("falha ao registrar consumo", extra={"error": str(exc)})


def fail_stale(now: datetime | None = None) -> int:
    """Libera o conteúdo preso em processing (restart no meio da ingestão).

    Com trechos anteriores ele volta a `completed` com o aviso; sem nenhum, vira falha.
    """
    limit = (now or datetime.now(UTC)) - STALE_AFTER
    with Session(get_engine()) as session:
        stale_ids = session.scalars(
            select(KnowledgeContent.id).where(
                KnowledgeContent.status == "processing", KnowledgeContent.updated_at < limit
            )
        ).all()
    for content_id in stale_ids:
        record_failure(content_id, "interrompido por reinício da API; reenvie")
    return len(stale_ids)

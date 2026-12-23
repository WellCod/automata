"""Falhas no meio da ingestão e da sincronização: nada duplica, nada some, nada trava.

O que precisa valer: os trechos de um documento são trocados inteiros ou não são tocados,
a falha da última tentativa aparece na API, e nenhum documento fica em `processing`.
"""

import hashlib
import hmac
import os
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import httpx
import pytest
from agno.exceptions import EmbeddingError
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db import get_engine
from app.knowledge import connector_sync, jobs, reprocess, schedule, worker
from app.knowledge.embedders import HashEmbedder
from app.knowledge.fetch import Fetched, FetchFailed
from app.knowledge.ingest import count_chunks, fail_stale, ingest
from app.knowledge.runtime import vector_db_for
from app.knowledge.sources import RemoteFile, SourceError
from app.models.knowledge_base import KnowledgeBase
from app.models.knowledge_connector import KnowledgeConnector
from app.models.knowledge_content import KnowledgeContent
from tests.test_knowledge_connectors import client, db_url  # noqa: F401

LONG_TEXT = "\n\n".join(
    f"Parágrafo {number} do manual fictício, com o procedimento de atendimento." * 3
    for number in range(150)
)


@pytest.fixture
def base_id(client: TestClient) -> str:  # noqa: F811
    created = client.post(
        "/api/v1/knowledge-bases",
        json={
            "name": f"Falhas {os.urandom(3).hex()}",
            "slug": f"falhas_{os.urandom(3).hex()}",
            "chunk_size": 200,
        },
    )
    assert created.status_code == 201, created.text
    return str(created.json()["id"])


def _base(base_id: str) -> KnowledgeBase:
    with Session(get_engine()) as session:
        base = session.get(KnowledgeBase, UUID(base_id))
        assert base is not None
        session.expunge(base)
        return base


def _content(content_id: str | UUID) -> KnowledgeContent:
    with Session(get_engine()) as session:
        content = session.get(KnowledgeContent, UUID(str(content_id)))
        assert content is not None
        session.expunge(content)
        return content


def _set_content(content_id: str, **values: Any) -> None:
    with Session(get_engine()) as session:
        session.execute(
            update(KnowledgeContent).where(KnowledgeContent.id == UUID(content_id)).values(**values)
        )
        session.commit()


def _texts(base_id: str, content_id: str) -> list[str]:
    table = vector_db_for(_base(base_id)).table
    with Session(get_engine()) as session:
        rows = session.scalars(select(table.c.content).where(table.c.content_id == content_id))
        return sorted(rows)


def _add_text(client: TestClient, base_id: str, text: str) -> str:  # noqa: F811
    response = client.post(
        f"/api/v1/knowledge-bases/{base_id}/contents/text", json={"name": "Manual", "text": text}
    )
    assert response.status_code == 202, response.text
    return str(response.json()["id"])


class FailsAfter(HashEmbedder):
    """Embedder que responde `allowed` vezes e depois cai, como numa cota estourada."""

    def __init__(self, allowed: int) -> None:
        super().__init__(dimensions=1024)
        self.allowed = allowed

    def get_embedding_and_usage(self, text: str) -> tuple[list[float], dict[str, Any] | None]:
        self.allowed -= 1
        if self.allowed < 0:
            raise EmbeddingError("cota do embedder esgotada")
        return super().get_embedding_and_usage(text)


def _embedder(monkeypatch: pytest.MonkeyPatch, allowed: int) -> None:
    monkeypatch.setattr("app.knowledge.runtime.build_embedder", lambda *a: FailsAfter(allowed))


# --- troca dos trechos ---


def test_job_repetido_depois_de_queda_nao_duplica_trechos(
    client: TestClient,  # noqa: F811
    base_id: str,
) -> None:
    content_id = _add_text(client, base_id, LONG_TEXT)
    before = _texts(base_id, content_id)
    assert len(before) > 100
    # o worker morreu depois de gravar os trechos e antes de gravar o estado
    _set_content(content_id, status="processing", chunk_count=0)
    jobs.execute("ingest", UUID(content_id))
    assert _texts(base_id, content_id) == before
    assert _content(content_id).status == "completed"
    assert _content(content_id).chunk_count == len(before)

    # texto novo sobre trechos de uma tentativa interrompida: os antigos saem
    ingest(UUID(content_id), "Só um parágrafo novo.".encode())
    assert _texts(base_id, content_id) == ["Só um parágrafo novo."]


def test_embedder_que_cai_no_meio_nao_deixa_trecho_parcial(
    client: TestClient,  # noqa: F811
    base_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _embedder(monkeypatch, allowed=120)
    content_id = _add_text(client, base_id, LONG_TEXT)
    content = _content(content_id)
    assert content.status == "failed" and "cota" in (content.status_message or "")
    assert count_chunks(_base(base_id), UUID(content_id)) == 0


def test_embedder_que_cai_na_atualizacao_mantem_os_trechos_antigos(
    client: TestClient,  # noqa: F811
    base_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    content_id = _add_text(client, base_id, "Prazo de troca: 30 dias.")
    before = _texts(base_id, content_id)
    _embedder(monkeypatch, allowed=120)
    ingest(UUID(content_id), LONG_TEXT.encode())
    content = _content(content_id)
    assert _texts(base_id, content_id) == before
    assert content.status == "completed" and content.chunk_count == len(before)
    assert "cota" in (content.status_message or "")


def test_falha_do_banco_no_meio_da_troca_desfaz_tudo(
    client: TestClient,  # noqa: F811
    base_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from agno.vectordb.pgvector import PgVector

    content_id = _add_text(client, base_id, "Prazo de troca: 30 dias.")
    before = _texts(base_id, content_id)
    original_insert = PgVector.insert
    calls = 0

    def insert(self: PgVector, *args: Any, **kwargs: Any) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("conexão perdida")
        original_insert(self, *args, **kwargs)

    monkeypatch.setattr(PgVector, "insert", insert)
    ingest(UUID(content_id), LONG_TEXT.encode())
    assert calls == 2
    assert _texts(base_id, content_id) == before


def test_boot_libera_documento_preso_sem_perder_o_que_ja_respondia(
    client: TestClient,  # noqa: F811
    base_id: str,
) -> None:
    content_id = _add_text(client, base_id, "Prazo de troca: 30 dias.")
    _set_content(content_id, status="processing", updated_at=datetime(2026, 1, 1, tzinfo=UTC))
    assert fail_stale() >= 1
    content = _content(content_id)
    # os trechos estão lá e continuam respondendo: não é falha, é atualização perdida
    assert content.status == "completed" and content.chunk_count == 1
    assert "reinício" in (content.status_message or "")


# --- conector ---


class FakeSource:
    """Origem em memória, com listagem cortada e falhas de rede configuráveis."""

    label = "fake"

    def __init__(self, files: dict[str, str]) -> None:
        self.files = files
        self.versions = dict.fromkeys(files, "v1")
        self.truncated = False
        self.list_error: Exception | None = None
        self.download_error: Exception | None = None
        self.listings = 0
        self.on_list: Any = None

    def list_files(self) -> list[RemoteFile]:
        self.listings += 1
        if self.on_list is not None:
            self.on_list()
        if self.list_error is not None:
            raise self.list_error
        return [
            RemoteFile(path=path, version=self.versions[path], size=len(text.encode()))
            for path, text in self.files.items()
        ]

    def download(self, file: RemoteFile) -> bytes:
        if self.download_error is not None:
            raise self.download_error
        return self.files[file.path].encode()


@pytest.fixture
def source(monkeypatch: pytest.MonkeyPatch) -> FakeSource:
    fake = FakeSource({"a.md": "Troca em 30 dias.", "b.md": "Frete grátis."})
    monkeypatch.setattr(connector_sync, "source_of", lambda connector: fake)
    monkeypatch.setattr(reprocess, "source_of", lambda connector: fake)
    return fake


@pytest.fixture
def connector_id(client: TestClient, base_id: str, source: FakeSource) -> str:  # noqa: F811
    created = client.post(
        f"/api/v1/knowledge-bases/{base_id}/connectors",
        json={"kind": "github", "name": "Docs", "settings": {"repo": "acme/docs"}},
    )
    assert created.status_code == 201, created.text
    connector_sync.sync(UUID(created.json()["id"]))
    return str(created.json()["id"])


def _by_path(client: TestClient, base_id: str) -> dict[str, dict[str, Any]]:  # noqa: F811
    listed = client.get(f"/api/v1/knowledge-bases/{base_id}/contents").json()
    return {content["external_path"]: content for content in listed}


@pytest.mark.parametrize("failing", ["list_error", "download_error"])
def test_timeout_no_reprocessamento_nao_prende_documento(
    client: TestClient,  # noqa: F811
    base_id: str,
    source: FakeSource,
    connector_id: str,
    failing: str,
) -> None:
    before = _by_path(client, base_id)
    assert {content["status"] for content in before.values()} == {"completed"}
    setattr(source, failing, httpx.ReadTimeout("sem resposta"))
    assert client.post(f"/api/v1/knowledge-bases/{base_id}/reprocess").status_code == 202
    after = _by_path(client, base_id)
    for path, content in after.items():
        assert content["status"] == "completed" and content["status_message"], content
        assert content["chunk_count"] == before[path]["chunk_count"] == 1


def test_reprocessamento_que_morre_no_worker_libera_os_documentos(
    client: TestClient,  # noqa: F811
    base_id: str,
    connector_id: str,
) -> None:
    with Session(get_engine()) as session:
        planned = reprocess.plan_reprocess(session, UUID(base_id))
        session.commit()
    payload = {"content_ids": [str(content_id) for content_id in planned.queued]}
    worker._fail_target("reprocess", UUID(base_id), "interrompido duas vezes", payload)
    contents = _by_path(client, base_id)
    assert {content["status"] for content in contents.values()} == {"completed"}
    assert all("interrompido" in content["status_message"] for content in contents.values())


def test_reprocessar_com_listagem_cortada_preserva_o_documento(
    client: TestClient,  # noqa: F811
    base_id: str,
    source: FakeSource,
    connector_id: str,
) -> None:
    del source.files["b.md"]
    source.truncated = True
    assert client.post(f"/api/v1/knowledge-bases/{base_id}/reprocess").status_code == 202
    cut = _by_path(client, base_id)["b.md"]
    assert cut["status"] == "completed" and cut["chunk_count"] == 1
    assert "cortada" in cut["status_message"]
    assert _texts(base_id, cut["id"]) == ["Frete grátis."]


def test_sincronizacao_com_embedder_fora_mantem_o_antigo_e_tenta_de_novo(
    client: TestClient,  # noqa: F811
    base_id: str,
    source: FakeSource,
    connector_id: str,
) -> None:
    source.files["a.md"] = "Troca em 15 dias."
    source.versions["a.md"] = "v2"
    with pytest.MonkeyPatch.context() as outage:
        _embedder(outage, allowed=0)
        summary = connector_sync.sync(UUID(connector_id))
    assert (summary.updated, summary.failed) == (0, 1)
    content = _by_path(client, base_id)["a.md"]
    assert _texts(base_id, content["id"]) == ["Troca em 30 dias."]
    assert content["status"] == "completed" and "cota" in content["status_message"]

    # a versão nova não foi dada como indexada: a próxima sincronização tenta outra vez
    assert connector_sync.sync(UUID(connector_id)).updated == 1
    content = _by_path(client, base_id)["a.md"]
    assert _texts(base_id, content["id"]) == ["Troca em 15 dias."]
    assert content["status_message"] is None


@pytest.mark.parametrize(
    "error", [httpx.ConnectTimeout("sem resposta"), httpx.ConnectError("sem rota")]
)
def test_testar_conector_com_origem_fora_responde_falha_legivel(
    client: TestClient,  # noqa: F811
    base_id: str,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise error

    monkeypatch.setattr("app.knowledge.sources.check_url", lambda url: None)
    monkeypatch.setattr(
        "app.knowledge.sources.guarded_client",
        lambda **kwargs: httpx.Client(transport=httpx.MockTransport(down)),
    )
    connectors = f"/api/v1/knowledge-bases/{base_id}/connectors"
    created = client.post(
        connectors, json={"kind": "github", "name": "Fora", "settings": {"repo": "acme/docs"}}
    ).json()
    tested = client.post(f"{connectors}/{created['id']}/test")
    assert tested.status_code == 200, tested.text
    assert tested.json()["ok"] is False and tested.json()["error"]


def test_resposta_inesperada_da_origem_vira_erro_da_origem(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.knowledge.sources import GitHubSource
    from app.schemas.knowledge_connector import GitHubSettings

    monkeypatch.setattr("app.knowledge.sources.check_url", lambda url: None)
    monkeypatch.setattr(
        "app.knowledge.sources.guarded_client",
        lambda **kwargs: httpx.Client(
            transport=httpx.MockTransport(lambda request: httpx.Response(200, text="<html>"))
        ),
    )
    with pytest.raises(SourceError):
        GitHubSource(GitHubSettings(repo="acme/docs"), {}).list_files()


# --- webhook durante a sincronização ---


def _webhook(client: TestClient, base_id: str, connector_id: str) -> Any:  # noqa: F811
    """Devolve uma função que manda um evento assinado da origem."""
    issued = client.post(
        f"/api/v1/knowledge-bases/{base_id}/connectors/{connector_id}/webhook"
    ).json()
    body = b"{}"
    signature = "sha256=" + hmac.new(issued["secret"].encode(), body, hashlib.sha256).hexdigest()
    return lambda: client.post(
        issued["path"], content=body, headers={"X-Hub-Signature-256": signature}
    )


def _connector(connector_id: str) -> KnowledgeConnector:
    with Session(get_engine()) as session:
        connector = session.get(KnowledgeConnector, UUID(connector_id))
        assert connector is not None
        session.expunge(connector)
        return connector


def test_webhook_durante_a_sincronizacao_pede_nova_rodada(
    client: TestClient,  # noqa: F811
    base_id: str,
    source: FakeSource,
    connector_id: str,
) -> None:
    send = _webhook(client, base_id, connector_id)
    source.listings = 0
    responses: list[Any] = []

    def push_after_listing() -> None:
        # o arquivo muda depois de a listagem em curso já ter sido lida
        if source.listings == 1:
            responses.append(send())
            responses.append(send())
        elif source.listings == 2:
            source.files["a.md"] = "Troca em 7 dias."
            source.versions["a.md"] = "v7"

    source.on_list = push_after_listing
    _set_running(connector_id)
    connector_sync.sync(UUID(connector_id))
    # eventos seguidos durante a mesma sincronização pedem uma rodada só
    assert [response.json() for response in responses] == [{"status": "running"}] * 2
    assert source.listings == 2
    connector = _connector(connector_id)
    assert connector.last_status == "ok" and connector.next_sync_at is None
    assert _texts(base_id, _by_path(client, base_id)["a.md"]["id"]) == ["Troca em 7 dias."]


def _set_running(connector_id: str) -> None:
    with Session(get_engine()) as session:
        session.execute(
            update(KnowledgeConnector)
            .where(KnowledgeConnector.id == UUID(connector_id))
            .values(last_status="running", sync_heartbeat_at=datetime.now(UTC))
        )
        session.commit()


def test_webhook_acima_do_limite_fica_agendado(
    client: TestClient,  # noqa: F811
    base_id: str,
    source: FakeSource,
    connector_id: str,
) -> None:
    send = _webhook(client, base_id, connector_id)
    assert send().status_code == 202
    assert send().status_code == 429
    pending = _connector(connector_id).next_sync_at
    # o evento recusado pelo limite vira uma sincronização no minuto seguinte
    assert pending is not None and pending > datetime.now(UTC)


# --- atualização de URL ---


def test_url_que_passa_a_dar_404_mostra_o_erro_e_mantem_o_conteudo(
    client: TestClient,  # noqa: F811
    base_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = Fetched("https://exemplo.com/prazo", "text/plain", b"Prazo: 30 dias.")
    outcome: dict[str, Any] = {"error": None}

    def fetch(url: str, max_bytes: int) -> Fetched:
        if outcome["error"] is not None:
            raise outcome["error"]
        return page

    for module in (jobs, schedule, reprocess):
        monkeypatch.setattr(module, "fetch_url", fetch)
    monkeypatch.setattr("app.routers.knowledge_contents.check_url", lambda url: None)
    contents = f"/api/v1/knowledge-bases/{base_id}/contents"
    content_id = client.post(f"{contents}/url", json={"url": page.url}).json()["id"]
    assert client.get(f"{contents}/{content_id}").json()["status_message"] is None

    outcome["error"] = FetchFailed("a origem respondeu HTTP 404")
    assert client.post(f"{contents}/{content_id}/refresh").status_code == 202
    failed = client.get(f"{contents}/{content_id}").json()
    assert failed["status"] == "completed" and failed["chunk_count"] == 1
    assert "HTTP 404" in failed["status_message"]
    assert _texts(base_id, content_id) == ["Prazo: 30 dias."]

    # a página voltou igual: não reindexa, mas o aviso antigo sai
    outcome["error"] = None
    client.post(f"{contents}/{content_id}/refresh")
    assert client.get(f"{contents}/{content_id}").json()["status_message"] is None


def test_reprocessar_url_que_ja_tinha_falhado_continua_em_falha(
    client: TestClient,  # noqa: F811
    base_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def gone(url: str, max_bytes: int) -> Fetched:
        raise FetchFailed("a origem respondeu HTTP 404")

    for module in (jobs, reprocess):
        monkeypatch.setattr(module, "fetch_url", gone)
    monkeypatch.setattr("app.routers.knowledge_contents.check_url", lambda url: None)
    contents = f"/api/v1/knowledge-bases/{base_id}/contents"
    content_id = client.post(f"{contents}/url", json={"url": "https://exemplo.com/x"}).json()["id"]
    client.post(f"/api/v1/knowledge-bases/{base_id}/reprocess")
    # sem trecho nenhum indexado não há "conteúdo anterior" para manter
    assert client.get(f"{contents}/{content_id}").json()["status"] == "failed"


# --- filtros com mais valores do que cabem na descrição ---


def test_filtro_aceita_valor_fora_dos_vinte_listados(
    client: TestClient,  # noqa: F811
    base_id: str,
) -> None:
    from app.knowledge.filters import clean_filters, describe, field_values, forget_field_values

    base = UUID(base_id)
    with Session(get_engine()) as session:
        session.add_all(
            KnowledgeContent(
                base_id=base,
                name=f"loja {number}",
                source_type="text",
                source="x",
                extension="txt",
                status="completed",
                created_by="teste",
                fields={"loja": f"loja-{number:02d}"},
            )
            for number in range(25)
        )
        session.commit()
    forget_field_values(base)
    known = field_values(base)
    assert clean_filters({"loja": "loja-24"}, known) == ({"loja": "loja-24"}, [])
    assert clean_filters({"loja": "loja-99"}, known) == ({}, ["loja=loja-99"])
    text = describe(known)
    assert '"loja-19"' in text and '"loja-20"' not in text and "mais 5" in text


# --- duas ingestões do mesmo documento ao mesmo tempo ---


def test_ingestao_que_falha_nao_apaga_os_trechos_da_que_terminou(
    client: TestClient,  # noqa: F811
    base_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A outra ingestão termina entre o registro da falha e a limpeza das sobras."""
    import app.knowledge.ingest as ingest_module

    content_id = _add_text(client, base_id, "Prazo de troca: 30 dias.")
    before = _texts(base_id, content_id)
    # a primeira ingestão ainda não gravou nada quando as duas começam
    _set_content(content_id, status="processing", chunk_count=0)
    original_record_failure = ingest_module.record_failure

    def record_failure(failed_id: UUID, error: str) -> bool:
        kept_previous = original_record_failure(failed_id, error)
        with pytest.MonkeyPatch.context() as other_worker:
            _embedder(other_worker, allowed=10)
            assert ingest(failed_id, b"Prazo de troca: 30 dias.")
        return kept_previous

    monkeypatch.setattr(ingest_module, "record_failure", record_failure)
    _embedder(monkeypatch, allowed=0)
    assert ingest(UUID(content_id), b"Prazo de troca: 30 dias.") is False
    content = _content(content_id)
    assert (content.status, content.chunk_count) == ("completed", 1)
    assert _texts(base_id, content_id) == before


def test_arquivo_que_saiu_da_origem_nao_deixa_trecho_de_ingestao_simultanea(
    client: TestClient,  # noqa: F811
    base_id: str,
    source: FakeSource,
    connector_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Outra ingestão do arquivo chega enquanto a sincronização o tira da base."""
    import threading

    import app.knowledge.ingest as ingest_module

    gone_id = _by_path(client, base_id)["b.md"]["id"]
    del source.files["b.md"]
    original_remove_chunks = ingest_module.remove_chunks
    concurrent = threading.Thread(target=ingest, args=(UUID(gone_id), b"Frete pago."))

    def remove_chunks(base: KnowledgeBase, content_id: UUID) -> None:
        original_remove_chunks(base, content_id)
        concurrent.start()
        # com o documento travado, a outra ingestão espera e não acha mais o registro
        concurrent.join(timeout=3)

    for module in (ingest_module, connector_sync):
        monkeypatch.setattr(module, "remove_chunks", remove_chunks, raising=False)
    assert connector_sync.sync(UUID(connector_id)).removed == 1
    concurrent.join(timeout=30)
    assert "b.md" not in _by_path(client, base_id)
    assert _texts(base_id, gone_id) == []

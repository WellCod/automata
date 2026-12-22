"""Listagem e download das origens remotas de uma base (ADR-0024).

Os bytes vão para a ingestão de sempre (`app/knowledge/ingest.py`). Os loaders
remotos do Agno gravam pelo `Knowledge` dele, sem o `content_id` por trecho e
sem a medição do embedder, então o download é nosso:

- GitHub pela API REST: árvore do branch e conteúdo bruto;
- SharePoint pelo Microsoft Graph, com client credentials;
- S3 com `boto3`.

URL configurável (GitHub Enterprise, endpoint de S3) passa pelo filtro de saída
dos servidores MCP a cada chamada, e nenhum cliente segue redirect sozinho.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import wraps
from pathlib import PurePosixPath
from typing import Any, Protocol
from urllib.parse import quote, urlsplit

import httpx

from app.knowledge.fetch import DownloadTooLarge, FetchFailed, bounded_body
from app.mcp.egress import EgressDenied, check_url, guarded_client
from app.schemas.knowledge_connector import GitHubSettings, S3Settings, SharePointSettings

TIMEOUT_S = 30.0
# extensões que a ingestão lê; o resto da origem é ignorado
SUPPORTED = {"pdf", "docx", "md", "txt", "csv", "json", "html"}
GRAPH = "https://graph.microsoft.com/v1.0"
LOGIN = "https://login.microsoftonline.com"
# pastas do SharePoint visitadas a partir da configurada
MAX_DEPTH = 5
# itens lidos da origem antes de parar a listagem; a sincronização usa só 500 (Fase 43)
MAX_LISTED = 5000
CONNECTOR_FAILURE = "Não foi possível acessar a origem. Confira a configuração e a credencial."
CONNECTOR_FILE_FAILURE = "Não foi possível baixar um arquivo da origem."
ENDPOINT_KEYS = ("api_url", "endpoint_url")


def check_connector_endpoint(url: str) -> None:
    try:
        parts = urlsplit(url)
        if (
            parts.username is not None
            or parts.password is not None
            or parts.query
            or parts.fragment
        ):
            raise EgressDenied("Use o campo de credencial separado do endereço.")
        check_url(url)
    except ValueError:
        raise EgressDenied("Endereço inválido ou indisponível para o conector.") from None


class SourceError(ValueError):
    pass


class TooLarge(SourceError):
    """Arquivo acima do limite de upload: conta como pulado, não como falha."""


def legible_errors[**P, R](message: str) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Rede fora, timeout e resposta fora do formato viram SourceError com `message`.

    Os erros do httpx não são OSError: escapavam de quem trata só a falha da origem, e um
    timeout derrubava o teste do conector com 500 ou parava o reprocessamento no meio.
    """

    def decorate(method: Callable[P, R]) -> Callable[P, R]:
        @wraps(method)
        def guarded(*args: P.args, **kwargs: P.kwargs) -> R:
            try:
                return method(*args, **kwargs)
            except SourceError, EgressDenied:
                raise
            except (
                httpx.HTTPError,
                httpx.InvalidURL,
                httpx.StreamError,
                OSError,
                # JSON quebrado ou sem o campo esperado
                ValueError,
                KeyError,
                TypeError,
                AttributeError,
            ) as exc:
                raise SourceError(message) from exc

        return guarded

    return decorate


def max_download() -> int:
    """Teto de bytes por arquivo baixado, o mesmo do upload."""
    # import tardio: o Settings só é montado quando há download, não no import do módulo
    from app.settings import get_settings

    return get_settings().knowledge_max_upload_mb * 1024 * 1024


def capped_get(
    client: httpx.Client,
    url: str,
    what: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> bytes:
    """Baixa contando bytes: o tamanho da listagem pode mudar até o download (Fase 43)."""
    request_headers = {"Accept-Encoding": "gzip, identity", **(headers or {})}
    with client.stream("GET", url, params=params, headers=request_headers) as response:
        _raise_for(response, what)
        try:
            return bounded_body(response, max_download())
        except DownloadTooLarge as exc:
            raise TooLarge(f"{what}: acima do limite de upload") from exc
        except FetchFailed as exc:
            raise SourceError(CONNECTOR_FILE_FAILURE) from exc


# a origem não informa o tamanho (Google Docs no Drive): o limite é conferido no download
UNKNOWN_SIZE = -1


@dataclass(frozen=True)
class RemoteFile:
    # caminho relativo à pasta configurada: é a chave do conteúdo na base
    path: str
    version: str
    size: int
    # dado próprio da origem para baixar (id do item, URL assinada)
    ref: str = ""

    @property
    def extension(self) -> str:
        return PurePosixPath(self.path).suffix.lower().lstrip(".")

    @property
    def name(self) -> str:
        return PurePosixPath(self.path).stem or self.path


class Source(Protocol):
    """O que a sincronização espera de cada origem."""

    label: str
    # a origem cortou a listagem (árvore grande demais do GitHub): pode faltar arquivo
    truncated: bool

    def list_files(self) -> list[RemoteFile]: ...

    def download(self, file: RemoteFile) -> bytes: ...


def _inside(path: str, folder: str) -> str | None:
    """Caminho relativo à pasta, ou None quando está fora dela."""
    folder = folder.strip("/")
    if not folder:
        return path
    if path == folder or not path.startswith(folder + "/"):
        return None
    return path[len(folder) + 1 :]


def _raise_for(response: httpx.Response, what: str) -> None:
    """Traduz a resposta de erro da origem numa SourceError legível no painel."""
    if response.is_redirect:
        raise SourceError(f"{what}: redirect recusado")
    # limite da origem não é credencial errada: o GitHub sem token responde 403 depois de
    # 60 chamadas por hora, com x-ratelimit-remaining zerado (Fase 43)
    limited = response.status_code == 429 or (
        response.status_code == 403
        and (
            response.headers.get("x-ratelimit-remaining") == "0"
            or "retry-after" in response.headers
        )
    )
    if limited:
        raise SourceError(
            f"{what}: limite de chamadas da origem atingido (HTTP {response.status_code}); "
            "tente mais tarde ou use um token"
        )
    if response.status_code in (401, 403):
        raise SourceError(f"{what}: credencial recusada (HTTP {response.status_code})")
    if response.status_code == 404:
        raise SourceError(f"{what}: não encontrado")
    if response.status_code >= 400:
        raise SourceError(f"{what}: HTTP {response.status_code}")


class GitHubSource:
    """Pasta de um repositório do GitHub (ou GitHub Enterprise) num branch."""

    def __init__(self, settings: GitHubSettings, secret: dict[str, str]) -> None:
        self.settings = settings
        self.label = f"github:{settings.repo}@{settings.branch}"
        self.truncated = False
        check_connector_endpoint(settings.api_url)
        self._api = settings.api_url.rstrip("/")
        self._headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "automata-rag/1",
        }
        if secret.get("token"):
            self._headers["Authorization"] = f"Bearer {secret['token']}"

    def _get(self, url: str, **headers: str) -> httpx.Response:
        check_url(url)
        with guarded_client(timeout=TIMEOUT_S) as client:
            response = client.get(url, headers={**self._headers, **headers})
        _raise_for(response, f"GitHub {self.settings.repo}")
        return response

    def _download(self, url: str, **headers: str) -> bytes:
        check_url(url)
        with guarded_client(timeout=TIMEOUT_S) as client:
            return capped_get(
                client, url, f"GitHub {self.settings.repo}", headers={**self._headers, **headers}
            )

    @legible_errors(CONNECTOR_FAILURE)
    def list_files(self) -> list[RemoteFile]:
        github = self.settings
        # a árvore recursiva vem numa chamada só; o GitHub corta e marca `truncated` se for enorme
        tree = self._get(
            f"{self._api}/repos/{github.repo}/git/trees/{quote(github.branch, safe='')}?recursive=1"
        ).json()
        files: list[RemoteFile] = []
        for item in tree.get("tree", []):
            if item.get("type") != "blob":
                continue
            relative = _inside(str(item["path"]), github.path)
            if relative is None:
                continue
            files.append(
                RemoteFile(
                    path=relative,
                    version=str(item["sha"]),
                    size=int(item.get("size") or 0),
                    ref=str(item["path"]),
                )
            )
        self.truncated = bool(tree.get("truncated"))
        return files

    @legible_errors(CONNECTOR_FILE_FAILURE)
    def download(self, file: RemoteFile) -> bytes:
        github = self.settings
        url = (
            f"{self._api}/repos/{github.repo}/contents/{quote(file.ref)}"
            f"?ref={quote(github.branch, safe='')}"
        )
        return self._download(url, Accept="application/vnd.github.raw")


class S3Source:
    """Bucket S3 (ou compatível, com endpoint próprio), opcionalmente com prefixo."""

    def __init__(self, settings: S3Settings, secret: dict[str, str]) -> None:
        self.settings = settings
        self.label = f"s3:{settings.bucket}"
        self.truncated = False
        self._secret = secret

    def _client(self) -> Any:
        """Cliente boto3 com prazo curto; endpoint próprio passa pelo filtro de saída."""
        import boto3

        if self.settings.endpoint_url:
            check_connector_endpoint(self.settings.endpoint_url)
            # sem chave o boto3 usa a credencial da máquina (papel IAM) e mandaria
            # a assinatura dela para um endpoint que não é da AWS
            if not self._secret.get("access_key_id"):
                raise SourceError("S3 com endpoint próprio precisa de access key no conector")
        from botocore.config import Config

        client_options: dict[str, Any] = {
            "region_name": self.settings.region or None,
            "endpoint_url": self.settings.endpoint_url or None,
            # prazo explícito e poucas tentativas: a sincronização segura o executor (OPS-03)
            "config": Config(
                connect_timeout=10,
                read_timeout=60,
                retries={"max_attempts": 2},
                **(
                    {"proxies": {}, "s3": {"addressing_style": "path"}}
                    if self.settings.endpoint_url
                    else {}
                ),
            ),
        }
        if self._secret.get("access_key_id"):
            client_options["aws_access_key_id"] = self._secret["access_key_id"]
            client_options["aws_secret_access_key"] = self._secret.get("secret_access_key", "")
        client = boto3.client("s3", **client_options)
        if self.settings.endpoint_url:
            from app.knowledge.s3_transport import pin_s3_endpoint

            pin_s3_endpoint(client, self.settings.endpoint_url)
        return client

    @legible_errors(CONNECTOR_FAILURE)
    def list_files(self) -> list[RemoteFile]:
        prefix = self.settings.prefix.strip("/")
        files: list[RemoteFile] = []
        seen = 0
        try:
            pages = self._client().get_paginator("list_objects_v2")
            for page in pages.paginate(
                Bucket=self.settings.bucket, Prefix=f"{prefix}/" if prefix else ""
            ):
                for s3_object in page.get("Contents", []):
                    seen += 1
                    if seen > MAX_LISTED:
                        self.truncated = True
                        return files
                    key = str(s3_object["Key"])
                    relative = _inside(key, prefix)
                    # chave terminada em barra é o marcador de pasta, sem conteúdo
                    if relative is None or key.endswith("/"):
                        continue
                    files.append(
                        RemoteFile(
                            path=relative,
                            version=str(s3_object.get("ETag", "")).strip('"'),
                            size=int(s3_object.get("Size") or 0),
                            ref=key,
                        )
                    )
        except SourceError:
            raise
        except Exception as exc:
            raise SourceError(CONNECTOR_FAILURE) from exc
        return files

    @legible_errors(CONNECTOR_FILE_FAILURE)
    def download(self, file: RemoteFile) -> bytes:
        try:
            s3_object = self._client().get_object(Bucket=self.settings.bucket, Key=file.ref)
            limit = max_download()
            # um byte além do teto basta para saber que passou, sem ler o resto
            data: bytes = s3_object["Body"].read(limit + 1)
        except Exception as exc:
            raise SourceError(CONNECTOR_FILE_FAILURE) from exc
        if len(data) > limit:
            raise TooLarge(f"S3 {file.ref}: acima do limite de upload")
        return data


class SharePointSource:
    """Pasta da biblioteca de documentos de um site do SharePoint, pelo Microsoft Graph."""

    def __init__(
        self,
        settings: SharePointSettings,
        secret: dict[str, str],
        client: httpx.Client | None = None,
    ) -> None:
        self.settings = settings
        self.label = f"sharepoint:{settings.hostname}{settings.site_path}"
        self.truncated = False
        self._secret = secret
        # injetável nos testes; em produção, sem seguir redirect
        self._http = client or guarded_client(timeout=TIMEOUT_S)
        self._token: str | None = None

    def _auth(self) -> dict[str, str]:
        """Cabeçalho com o token de client credentials, pedido uma vez por instância."""
        if self._token is None:
            sharepoint = self.settings
            response = self._http.post(
                f"{LOGIN}/{quote(sharepoint.tenant_id, safe='')}/oauth2/v2.0/token",
                data={
                    "grant_type": "client_credentials",
                    "client_id": sharepoint.client_id,
                    "client_secret": self._secret.get("client_secret", ""),
                    "scope": "https://graph.microsoft.com/.default",
                },
            )
            _raise_for(response, "SharePoint (login)")
            self._token = str(response.json()["access_token"])
        return {"Authorization": f"Bearer {self._token}"}

    def _get(self, url: str) -> dict[str, Any]:
        # O cursor é fornecido pela origem. Confira o destino antes de obter o token.
        try:
            target = httpx.URL(url)
        except httpx.InvalidURL as exc:
            raise EgressDenied("Cursor inválido do Microsoft Graph.") from exc
        if (
            target.scheme != "https"
            or target.host != "graph.microsoft.com"
            or target.port not in (None, 443)
            or target.username
            or target.password
        ):
            raise EgressDenied("A paginação do SharePoint deve permanecer no Microsoft Graph.")
        response = self._http.get(target, headers=self._auth())
        _raise_for(response, "SharePoint")
        result: dict[str, Any] = response.json()
        return result

    def _site_id(self) -> str:
        sharepoint = self.settings
        site = self._get(f"{GRAPH}/sites/{sharepoint.hostname}:/{sharepoint.site_path.strip('/')}")
        return str(site["id"])

    def _children(self, site: str, folder: str) -> Iterator[dict[str, Any]]:
        """Itens diretos da pasta (a raiz do drive quando vazia), seguindo a paginação."""
        url: str | None = (
            f"{GRAPH}/sites/{site}/drive/root:/{quote(folder)}:/children"
            if folder
            else f"{GRAPH}/sites/{site}/drive/root/children"
        )
        while url:
            page = self._get(url)
            yield from page.get("value", [])
            url = page.get("@odata.nextLink")

    @legible_errors(CONNECTOR_FAILURE)
    def list_files(self) -> list[RemoteFile]:
        site = self._site_id()
        root = self.settings.folder_path.strip("/")
        files: list[RemoteFile] = []

        seen = 0

        def walk(folder: str, relative: str, depth: int) -> None:
            """Lista a pasta e desce nas subpastas até `MAX_DEPTH`."""
            nonlocal seen
            for item in self._children(site, folder):
                seen += 1
                if seen > MAX_LISTED:
                    self.truncated = True
                    return
                name = str(item["name"])
                path = f"{relative}/{name}" if relative else name
                if "folder" in item:
                    if depth < MAX_DEPTH:
                        walk(f"{folder}/{name}" if folder else name, path, depth + 1)
                    else:
                        self.truncated = True
                elif "file" in item:
                    files.append(
                        RemoteFile(
                            path=path,
                            version=str(item.get("eTag", "")),
                            size=int(item.get("size") or 0),
                            ref=str(item.get("@microsoft.graph.downloadUrl", "")),
                        )
                    )

        walk(root, "", 0)
        return files

    @legible_errors(CONNECTOR_FILE_FAILURE)
    def download(self, file: RemoteFile) -> bytes:
        # URL assinada e curta do próprio Graph; sem cabeçalho de autorização
        check_url(file.ref)
        return capped_get(self._http, file.ref, f"SharePoint {file.path}")


def source_for(kind: str, settings: dict[str, Any], secret: dict[str, str]) -> Source:
    """Origem do conector pelo tipo, com as configurações validadas pelo schema dele."""
    if kind == "github":
        return GitHubSource(GitHubSettings.model_validate(settings), secret)
    if kind == "s3":
        return S3Source(S3Settings.model_validate(settings), secret)
    if kind == "sharepoint":
        return SharePointSource(SharePointSettings.model_validate(settings), secret)
    if kind in ("gdrive", "gcs"):
        from app.knowledge.google_sources import GCSSource, GDriveSource
        from app.schemas.knowledge_connector import GCSSettings, GDriveSettings

        if kind == "gdrive":
            return GDriveSource(GDriveSettings.model_validate(settings), secret)
        return GCSSource(GCSSettings.model_validate(settings), secret)
    raise SourceError(f"tipo de conector desconhecido: {kind}")

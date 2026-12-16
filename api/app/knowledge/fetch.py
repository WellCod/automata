"""Download de URL para ingestão, com a checagem de SSRF dos servidores MCP (ADR-0010).

Os redirects são seguidos à mão para checar cada salto: seguidos pelo cliente HTTP,
um 302 levaria a requisição para a rede interna sem passar pela checagem.
"""

import zlib
from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from app.mcp.egress import check_url, guarded_client

MAX_REDIRECTS = 3
TIMEOUT_SECONDS = 20.0


class FetchFailed(ValueError):
    pass


class DownloadTooLarge(FetchFailed):
    """A representação recebida ou descomprimida passou do teto."""


def bounded_body(response: httpx.Response, max_bytes: int) -> bytes:
    """Lê a resposta sem permitir que a descompressão aloque mais que o teto."""
    encoding = response.headers.get("content-encoding", "identity").strip().lower()
    if encoding not in ("identity", "gzip"):
        raise FetchFailed("Codificação de conteúdo não suportada")
    declared = response.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > max_bytes:
        raise DownloadTooLarge("Conteúdo acima do limite de download")
    if response.is_stream_consumed:
        # Um transporte em memória pode entregar o corpo já lido.
        if len(response.content) > max_bytes:
            raise DownloadTooLarge("Conteúdo acima do limite de download")
        return response.content
    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS) if encoding == "gzip" else None
    output = bytearray()
    wire_size = 0
    for raw in response.iter_raw(chunk_size=64 * 1024):
        wire_size += len(raw)
        remaining = max_bytes - len(output)
        if wire_size > max_bytes:
            raise DownloadTooLarge("Conteúdo acima do limite de download")
        try:
            decoded = raw if decoder is None else decoder.decompress(raw, remaining + 1)
        except zlib.error as exc:
            raise FetchFailed("Resposta gzip inválida") from exc
        if len(decoded) > remaining:
            raise DownloadTooLarge("Conteúdo acima do limite de download")
        output.extend(decoded)
        if decoder is not None and decoder.unused_data:
            raise FetchFailed("Resposta gzip contém dados após o fim")
    if decoder is not None and not decoder.eof:
        raise FetchFailed("Resposta gzip incompleta")
    return bytes(output)


@dataclass
class Fetched:
    url: str
    content_type: str
    data: bytes


def fetch_url(url: str, max_bytes: int) -> Fetched:
    """Mantém endereço e credenciais de download fora dos diagnósticos."""
    try:
        return _fetch_url(url, max_bytes)
    except httpx.HTTPError, httpx.InvalidURL:
        raise FetchFailed("não foi possível baixar o conteúdo da origem") from None


def _fetch_url(url: str, max_bytes: int) -> Fetched:
    """Baixa a URL conferindo cada redirect e cortando o download acima de `max_bytes`."""
    current_url = url
    with guarded_client(timeout=TIMEOUT_SECONDS) as client:
        for _ in range(MAX_REDIRECTS + 1):
            check_url(current_url)
            with client.stream(
                "GET",
                current_url,
                headers={"User-Agent": "automata-rag/1", "Accept-Encoding": "gzip, identity"},
            ) as response:
                if response.is_redirect:
                    location = response.headers.get("location")
                    if not location:
                        raise FetchFailed("redirect sem destino")
                    current_url = urljoin(current_url, location)
                    continue
                if response.status_code >= 400:
                    raise FetchFailed(f"a origem respondeu HTTP {response.status_code}")
                data = bounded_body(response, max_bytes)
                content_type = (
                    response.headers.get("content-type", "").split(";")[0].strip().lower()
                )
                return Fetched(url=current_url, content_type=content_type, data=data)
    raise FetchFailed(f"mais de {MAX_REDIRECTS} redirects")

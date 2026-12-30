"""Proteção de SSRF nas saídas da API: MCP, ingestão de URL, conectores e webhooks (ADR-0010).

A URL é configurável pelo painel e a API conecta nela: sem filtro, um
servidor apontado para a rede interna ou para o endpoint de metadados da
cloud viraria proxy para dentro da instância.

`check_url` confere na hora de salvar. Na hora de conectar, `guarded_client`
resolve o nome, confere os IPs e abre o TCP no IP conferido, com o TLS ainda
pelo nome: sem isso, um DNS de TTL zero responderia um IP público ao check e um
interno à conexão (DNS rebinding).
"""

import asyncio
import ipaddress
import socket
import ssl
import time
from collections.abc import Iterable
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpcore
import httpcore2
import httpx
import httpx2

from app.settings import get_settings


class EgressDenied(ValueError):
    pass


def _allowed_hosts() -> set[str]:
    """Hosts de `MCP_ALLOWED_HOSTS`, liberados da checagem de rede interna."""
    raw = get_settings().mcp_allowed_hosts
    return {host.strip().lower() for host in raw.split(",") if host.strip()}


def _is_internal(ip: str) -> bool:
    """Endereço fora da internet pública; IPv6 que embute IPv4 é julgado pelo IPv4."""
    address = ipaddress.ip_address(ip)
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            address = address.ipv4_mapped
        elif address in ipaddress.IPv6Network("64:ff9b::/96"):
            address = ipaddress.IPv4Address(address.packed[-4:])
        elif address in ipaddress.IPv6Network("64:ff9b:1::/48"):
            # O prefixo do tradutor local pode variar dentro do bloco reservado.
            return True
    # só endereço roteável na internet: fora ficam privada, loopback, link-local,
    # CGNAT (100.64.0.0/10, onde mora o metadata da Alibaba), reservada e afins
    return not address.is_global or address.is_multicast


def resolve_public(host: str, port: int) -> str:
    """IP público para conectar em `host`; hosts liberados voltam sem conferência."""
    host = host.lower().strip("[]")
    if host in _allowed_hosts():
        return host
    try:
        address_infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise EgressDenied(f"host {host} não resolve") from exc
    # sockaddr é o quinto item de cada resposta, e o IP é o primeiro do sockaddr
    ips = [str(address_info[4][0]) for address_info in address_infos]
    # todos os IPs precisam ser públicos: o cliente poderia conectar em qualquer um
    for ip in ips:
        if _is_internal(ip):
            raise EgressDenied(f"host {host} resolve para endereço interno ({ip})")
    return ips[0]


class _DeadlineStream(httpcore.NetworkStream):
    """Conexão com prazo para a requisição inteira.

    O prazo do httpx é por operação: um destino que aceite ou devolva um byte de cada vez
    seguraria a conexão sem limite.
    """

    # escrita em pedaços: o prazo só é conferido entre um e outro
    _WRITE_CHUNK = 4096

    def __init__(self, stream: httpcore.NetworkStream, expires_at: float) -> None:
        self._stream = stream
        self._expires_at = expires_at

    def _left(self, timeout: float | None, error: type[Exception]) -> float:
        left = self._expires_at - time.monotonic()
        if left <= 0:
            raise error("prazo da requisição esgotado")
        return left if timeout is None else min(timeout, left)

    def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        return self._stream.read(max_bytes, self._left(timeout, httpcore.ReadTimeout))

    def write(self, buffer: bytes, timeout: float | None = None) -> None:
        for start in range(0, len(buffer), self._WRITE_CHUNK):
            self._stream.write(
                buffer[start : start + self._WRITE_CHUNK],
                self._left(timeout, httpcore.WriteTimeout),
            )

    def close(self) -> None:
        self._stream.close()

    def start_tls(
        self,
        ssl_context: ssl.SSLContext,
        server_hostname: str | None = None,
        timeout: float | None = None,
    ) -> httpcore.NetworkStream:
        left = self._left(timeout, httpcore.ConnectTimeout)
        secure = self._stream.start_tls(ssl_context, server_hostname, left)
        return _DeadlineStream(secure, self._expires_at)

    def get_extra_info(self, info: str) -> Any:
        return self._stream.get_extra_info(info)


class _PinnedBackend(httpcore.SyncBackend):
    """Resolve e confere o host na hora de abrir o TCP e conecta no IP conferido."""

    def __init__(self, deadline_s: float | None = None, trusted_host: str | None = None) -> None:
        self._deadline_s = deadline_s
        self._trusted_host = trusted_host

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore.NetworkStream:
        started = time.monotonic()
        ip = host if host == self._trusted_host else resolve_public(host, port)
        stream = super().connect_tcp(ip, port, timeout, local_address, socket_options)
        if self._deadline_s is None:
            return stream
        return _DeadlineStream(stream, started + self._deadline_s)


class _PinnedAsyncBackend(httpcore2.AnyIOBackend):
    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore2.AsyncNetworkStream:
        ip = await asyncio.to_thread(resolve_public, host, port)
        return await super().connect_tcp(ip, port, timeout, local_address, socket_options)


def guarded_mcp_client(**kwargs: Any) -> httpx2.AsyncClient:
    """Cliente do SDK MCP que conecta ao IP conferido e valida o TLS pelo hostname."""
    transport = httpx2.AsyncHTTPTransport(trust_env=False)
    transport._pool._network_backend = _PinnedAsyncBackend()
    return httpx2.AsyncClient(transport=transport, trust_env=False, **kwargs)


def guarded_client(
    *, deadline_s: float | None = None, trusted_host: str | None = None, **kwargs: Any
) -> httpx.Client:
    """httpx.Client que confere o IP a cada conexão e não segue redirect.

    `deadline_s` limita cada conexão inteira, do DNS à última leitura; sem ele só vale o
    `timeout` do httpx, que é por operação. `trusted_host` sai sem a conferência de rede
    interna: só para endereço que vem do ambiente, nunca do que alguém cadastra.
    Ignora proxy das variáveis de ambiente: a conferência seria feita no proxy.
    """
    kwargs.setdefault("follow_redirects", False)
    client = httpx.Client(trust_env=False, **kwargs)
    transport = client._transport
    # o HTTPTransport do httpx 0.28 não recebe backend; o pool do httpcore 1.0 guarda
    # em _network_backend. test_egress confere que a troca vale
    transport._pool._network_backend = _PinnedBackend(deadline_s, trusted_host)  # type: ignore[attr-defined]
    return client


def mcp_origin(url: str) -> tuple[str, str | None, int | None]:
    parts = urlsplit(url)
    port = parts.port
    if port is None:
        port = {"http": 80, "https": 443}.get(parts.scheme)
    return parts.scheme, parts.hostname, port


def public_mcp_url(url: str) -> str:
    """URL para a API, inclusive para registros antigos com credenciais no endereço."""
    try:
        parts = urlsplit(url)
        return urlunsplit((parts.scheme, parts.netloc.rsplit("@", 1)[-1], parts.path, "", ""))
    except ValueError:
        return ""


def check_mcp_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.username is not None or parts.password is not None or parts.query or parts.fragment:
        raise EgressDenied("URL MCP não aceita credenciais, parâmetros ou fragmentos. Use headers.")
    check_url(url)


def check_url(url: str) -> None:
    """Conferência ao salvar: http ou https, http só em host liberado, e host com IP público."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise EgressDenied("URL precisa ser http ou https")
    host = (parts.hostname or "").lower()
    if not host:
        raise EgressDenied("URL sem host")
    if host in _allowed_hosts():
        return
    if parts.scheme != "https":
        raise EgressDenied("http só é aceito para hosts em MCP_ALLOWED_HOSTS")
    resolve_public(host, parts.port or 443)

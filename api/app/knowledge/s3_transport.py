"""Garante o destino do S3 personalizado sem alterar o transporte do S3 padrão."""

import socket
from typing import Any

from botocore.awsrequest import (
    AWSHTTPConnection,
    AWSHTTPConnectionPool,
    AWSHTTPSConnection,
    AWSHTTPSConnectionPool,
)
from urllib3.connection import HTTPConnection
from urllib3.exceptions import ConnectTimeoutError, NewConnectionError
from urllib3.util.connection import create_connection

from app.mcp.egress import EgressDenied, mcp_origin, resolve_public


def _connect(connection: HTTPConnection) -> socket.socket:
    host = connection.host
    port = connection.port
    # O socket recebe o IP conferido. O urllib3 mantém o hostname para TLS e HTTP.
    address = resolve_public(host, port)
    try:
        return create_connection(
            (address, port),
            connection.timeout,
            source_address=connection.source_address,
            socket_options=connection.socket_options,
        )
    except TimeoutError as exc:
        raise ConnectTimeoutError(connection, "Conexão S3 excedeu o prazo") from exc
    except OSError as exc:
        raise NewConnectionError(connection, "Não foi possível conectar ao S3") from exc


class _PinnedHTTPConnection(AWSHTTPConnection):  # type: ignore[misc]
    def _new_conn(self) -> socket.socket:
        return _connect(self)


class _PinnedHTTPSConnection(AWSHTTPSConnection):  # type: ignore[misc]
    def _new_conn(self) -> socket.socket:
        return _connect(self)


class _PinnedHTTPPool(AWSHTTPConnectionPool):  # type: ignore[misc]
    ConnectionCls = _PinnedHTTPConnection


class _PinnedHTTPSPool(AWSHTTPSConnectionPool):  # type: ignore[misc]
    ConnectionCls = _PinnedHTTPSConnection


def pin_s3_endpoint(client: Any, endpoint: str) -> None:
    origin = mcp_origin(endpoint)

    def check_destination(request: Any, **_: Any) -> None:
        if mcp_origin(request.url) != origin:
            raise EgressDenied("O conector S3 só pode acessar a origem configurada.")

    client.meta.events.register_first("before-send.s3", check_destination)
    # O botocore não oferece um parâmetro público para o backend do pool.
    transport = client._endpoint.http_session
    pools = {"http": _PinnedHTTPPool, "https": _PinnedHTTPSPool}
    transport._pool_classes_by_scheme = pools
    transport._manager.pool_classes_by_scheme = pools

"""Leitura de headers de proxy (X-Forwarded-*) só quando o peer é confiável."""

from ipaddress import IPv4Address, IPv4Network, IPv6Network, ip_address, ip_network

from starlette.requests import Request

from app.settings import get_settings

Networks = list[IPv4Network | IPv6Network]


def trusted_networks() -> Networks:
    """Redes de `TRUSTED_PROXIES`; IP sem máscara vira rede de um endereço só."""
    return [
        ip_network(entry.strip(), strict=False)
        for entry in get_settings().trusted_proxies.split(",")
        if entry.strip()
    ]


def is_trusted(ip: str, networks: Networks) -> bool:
    """Se o IP está numa das redes de proxy confiável; texto que não é IP nunca está."""
    try:
        address = ip_address(ip)
    except ValueError:
        return False
    return any(address in network for network in networks)


def _peer(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def get_client_ip(request: Request) -> str:
    """IP do cliente, honrando X-Forwarded-For só quando vem de proxy confiável.

    Percorre o header da direita para a esquerda e devolve o primeiro hop que
    não é proxy confiável: os valores à esquerda dele são do cliente e podem
    ser forjados.
    """
    peer = _peer(request)
    networks = trusted_networks()
    if not is_trusted(peer, networks):
        return peer
    forwarded_for = request.headers.get("X-Forwarded-For", "")
    hops = [hop.strip() for hop in forwarded_for.split(",") if hop.strip()]
    for hop in reversed(hops):
        if not is_trusted(hop, networks):
            return hop
    return peer


def known_client_ip(request: Request) -> str | None:
    """IP do cliente, ou None quando só se sabe o do proxy.

    Atrás de proxy confiável que não repassa o IP (painel sem CLIENT_IP_HEADER), todo
    mundo chega com o IP do container do painel: limitar por ele trava todos juntos
    (Fase 51, SEC-05). Quem chama pula o limite por IP e fica com os outros.
    """
    ip = get_client_ip(request)
    return None if is_trusted(ip, trusted_networks()) else ip


def client_network(ip: str) -> str:
    """O que identifica um cliente num limite: o IPv4, ou a rede /64 do IPv6.

    Uma casa ou um servidor recebe um /64 inteiro: contar por endereço IPv6 daria um limite
    novo a cada troca.
    """
    try:
        address = ip_address(ip)
    except ValueError:
        return ip
    if isinstance(address, IPv4Address):
        return ip
    if address.ipv4_mapped is not None:
        return str(address.ipv4_mapped)
    return str(ip_network((address.packed[:8] + bytes(8), 64)))


def is_https(request: Request) -> bool:
    """Se o cliente chegou por HTTPS, inclusive com TLS terminado num proxy confiável."""
    if request.url.scheme == "https":
        return True
    if not is_trusted(_peer(request), trusted_networks()):
        return False
    # com vários proxies no caminho, o primeiro valor é o do proxy que falou com o cliente
    forwarded_proto = request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower()
    return forwarded_proto == "https"

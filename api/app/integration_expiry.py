"""Aviso de credencial de integração perto de vencer (ADR-0052).

Sai 14, 7 e 1 dia antes, uma vez por marco, e só para a credencial mais nova da
integração: quem já renovou não precisa de aviso sobre a anterior.
"""

from datetime import UTC, datetime, timedelta
from math import ceil
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.integrations import active_credentials
from app.models.integration import Integration, IntegrationToken

INTEGRATION_EXPIRING = "integration.expiring"
NOTICE_DAYS = (1, 7, 14)


def notice_already_due(valid_days: int) -> int | None:
    """Marco que a validade escolhida já alcança na emissão, para não avisar sobre ela.

    Credencial de 10 dias nasce dentro do marco de 14: o primeiro aviso útil é o de 7.
    """
    return next((days for days in NOTICE_DAYS if valid_days <= days), None)


def _claim(session: Session, credential_id: UUID, notice_days: int) -> bool:
    """Marca o aviso na credencial; False quando ele já saiu, aqui ou em outra réplica."""
    updated = session.execute(
        update(IntegrationToken)
        .where(
            IntegrationToken.id == credential_id,
            or_(
                IntegrationToken.expiry_notice_days.is_(None),
                IntegrationToken.expiry_notice_days > notice_days,
            ),
        )
        .values(expiry_notice_days=notice_days)
    )
    session.commit()
    return bool(getattr(updated, "rowcount", 0))


def check_expiring_credentials(session: Session, now: datetime) -> list[tuple[UUID, int]]:
    """Rodada do poller de avisos: integração e marco de cada aviso mandado."""
    from app.alerts import broadcast, destinations_for

    if not destinations_for(session, INTEGRATION_EXPIRING):
        return []
    # a credencial renovada deixa de valer no fim da sobreposição, não no vencimento do JWT
    ends_at = func.least(
        IntegrationToken.expires_at,
        func.coalesce(IntegrationToken.overlap_ends_at, IntegrationToken.expires_at),
    )
    newest = (
        select(
            IntegrationToken.id,
            IntegrationToken.integration_id,
            Integration.name,
            ends_at.label("ends_at"),
        )
        .join(Integration, Integration.id == IntegrationToken.integration_id)
        .where(Integration.revoked_at.is_(None), active_credentials(now))
        .distinct(IntegrationToken.integration_id)
        .order_by(IntegrationToken.integration_id, IntegrationToken.created_at.desc())
        .subquery()
    )
    # lista fechada antes do laço: o _claim faz commit no meio
    expiring = session.execute(
        select(newest).where(newest.c.ends_at <= now + timedelta(days=max(NOTICE_DAYS)))
    ).all()
    sent: list[tuple[UUID, int]] = []
    for credential in expiring:
        remaining = credential.ends_at - now
        notice_days = next(days for days in NOTICE_DAYS if remaining <= timedelta(days=days))
        if not _claim(session, credential.id, notice_days):
            continue
        days_left = ceil(remaining / timedelta(days=1))
        unit = "dia" if days_left == 1 else "dias"
        broadcast(
            session,
            INTEGRATION_EXPIRING,
            {
                "integration_id": str(credential.integration_id),
                "integration_name": credential.name,
                "credential_id": str(credential.id),
                "expires_at": credential.ends_at.isoformat(),
                "days_left": days_left,
            },
            f"A credencial da integração {credential.name} vence em {days_left} {unit} "
            f"({credential.ends_at.astimezone(UTC):%d/%m/%Y}). Renove na página Integrações: "
            "a anterior continua valendo durante a sobreposição.",
        )
        sent.append((credential.integration_id, notice_days))
    return sent

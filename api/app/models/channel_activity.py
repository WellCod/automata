import uuid
from datetime import date

from sqlalchemy import Boolean, Date, ForeignKey, Index, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.config import Base


class ChannelActivity(Base):
    """Dia em que uma conversa de canal teve mensagem, e se houve atendente (ADR-0054).

    Sem número, nome nem texto: fica quando a conversa sai na retenção ou na exclusão do
    titular, para a página de resultados contar o período. `session_id` é o id da conversa,
    sem chave estrangeira por isso.
    """

    __tablename__ = "channel_activity"
    __table_args__ = (Index("ix_channel_activity_day", "day"),)

    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    # dia em UTC
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    # o agente ligado ao canal naquele dia
    config_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agent_config.id", ondelete="CASCADE"), primary_key=True
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    handed_off: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))

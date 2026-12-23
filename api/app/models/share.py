import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Numeric, String, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.config import Base


class ShareLink(Base):
    """Link de teste de uma versão (ADR-0059): quem tem o endereço conversa sem conta."""

    __tablename__ = "share_link"
    __table_args__ = (Index("ix_share_link_config", "config_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    config_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agent_config.id", ondelete="CASCADE"), nullable=False
    )
    # a linha da versão nunca muda: salvar o rascunho de novo cria outra
    version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    # id do config → id da versão, dos membros e etapas que seguiam a vigente na criação
    pinned_versions: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False, default=dict)
    # nome que o visitante lê no topo da página
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    # só o hash: o segredo e a senha existem na resposta da criação e no endereço de quem recebeu
    secret_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    max_messages: Mapped[int] = mapped_column(Integer, nullable=False)
    # reservadas antes do run: a retenção e a exclusão do titular não devolvem mensagem
    messages_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_cost_usd: Mapped[float] = mapped_column(Numeric(12, 4), nullable=False)
    # ferramentas que alteram dados e que quem criou aceitou deixar rodar
    accepted_tools: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False, default=list)
    created_by: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ShareVisitor(Base):
    """Visitante de um link: uma conversa, com id sorteado pelo servidor."""

    __tablename__ = "share_visitor"
    __table_args__ = (Index("ix_share_visitor_link", "link_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    link_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("share_link.id", ondelete="CASCADE"), nullable=False
    )
    # credencial do navegador que abriu o link; o painel a guarda em cookie httpOnly
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # resposta em andamento até esta hora: conta no limite de respostas simultâneas do link
    running_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # exclusão do titular pedida: o visitante não entra mais e a resposta em curso para
    erasing_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    @property
    def user_id(self) -> str:
        """Dono das conversas do visitante, no formato em que runs e consumo o guardam."""
        return f"share:{self.link_id}:{self.id}"

    @property
    def session_id(self) -> str:
        """Sessão no Agno. O id do visitante não é adivinhável e nenhuma rota o aceita."""
        return f"share-{self.id}"

from uuid import UUID

from sqlalchemy import literal, select, tuple_
from sqlalchemy.orm import Session

from app.models.mcp_server import McpServer, McpToolReviewApproval


class McpServerRepository:
    """Cadastro dos servidores MCP externos."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def list_all(self) -> list[McpServer]:
        return list(self._session.scalars(select(McpServer).order_by(McpServer.name)))

    def get(self, server_id: UUID) -> McpServer | None:
        return self._session.get(McpServer, server_id)

    def get_many(self, server_ids: list[UUID], *, lock: bool = False) -> list[McpServer]:
        if not server_ids:
            return []
        stmt = select(McpServer).where(McpServer.id.in_(server_ids)).order_by(McpServer.id)
        if lock:
            stmt = stmt.with_for_update(read=True)
        return list(self._session.scalars(stmt))

    def find_conflict(self, name: str, slug: str, exclude: UUID | None = None) -> McpServer | None:
        """Outro servidor com o mesmo nome ou slug; `exclude` tira o próprio na edição."""
        stmt = select(McpServer).where((McpServer.name == name) | (McpServer.slug == slug))
        if exclude is not None:
            stmt = stmt.where(McpServer.id != exclude)
        return self._session.scalars(stmt).first()

    def add(self, server: McpServer) -> McpServer:
        self._session.add(server)
        self._session.flush()
        return server

    def delete(self, server: McpServer) -> None:
        self._session.delete(server)
        self._session.flush()

    def review_approvers(self, server_id: UUID) -> set[str]:
        row = McpToolReviewApproval
        query = select(row.approved_by).where(row.server_id == server_id).distinct()
        return set(self._session.scalars(query))

    def review_history(
        self, server_id: UUID, *, before: UUID | None, limit: int, approver: str | None
    ) -> list[McpToolReviewApproval]:
        row = McpToolReviewApproval
        query = select(row).where(row.server_id == server_id)
        if approver is not None:
            query = query.where(row.approved_by == approver)
        if before is not None:
            cursor = self._session.get(row, before)
            if (
                cursor is None
                or cursor.server_id != server_id
                or (approver is not None and cursor.approved_by != approver)
            ):
                return []
            query = query.where(
                tuple_(row.approved_at, row.id)
                < tuple_(literal(cursor.approved_at), literal(cursor.id))
            )
        return list(
            self._session.scalars(
                query.order_by(row.approved_at.desc(), row.id.desc()).limit(limit)
            )
        )

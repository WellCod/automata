"""Comprovante de exclusão do titular (ADR-0067).

Um HTML sem script nem recurso externo, que abre e imprime em qualquer navegador. Sai do que
o pedido gravou, é guardado como foi emitido e nunca leva o id em claro: o arquivo vai para
fora da instância, inclusive para o próprio titular.
"""

import hashlib
import os
from datetime import UTC, datetime
from html import escape

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.data_subjects import pseudonym_of_hash, subject_hash
from app.models.data_subject import DataSubjectRequest, DataSubjectRequestItem
from app.settings import get_settings

# o que cada contagem de `erase` quer dizer para quem lê; categoria nova entra aqui
ERASED_LABELS: dict[str, str] = {
    "sessions": "Conversas",
    "runs": "Execuções da conversa",
    "transcripts": "Transcrições",
    "compactions": "Resumos de conversa",
    "memories": "Memórias",
    "approvals": "Aprovações",
    "tool_results": "Resultados de ferramenta",
    "traces": "Rastros de execução",
    "spans": "Trechos dos rastros",
    "otlp_batches": "Rastros na fila de envio",
    "jobs": "Tarefas da fila",
    "eval_runs": "Execuções de teste",
    "learnings": "Aprendizados",
    "goals": "Metas",
    "metrics": "Métricas por pessoa",
    "aggregate_metrics": "Métricas diárias por pessoa",
    "component_metrics": "Métricas por componente",
    "integration_deliveries": "Avisos a sistemas integrados",
    "knowledge_gaps": "Perguntas sem resposta",
    "channel_conversations": "Conversas dos canais (WhatsApp, Slack e site)",
    "share_visitors": "Visitas a links de teste",
    "widget_visitors": "Sessões do chat do site",
    "user_sessions": "Sessões no painel (as abertas ficam, sem navegador nem rede)",
}
ANONYMIZED_LABELS: dict[str, str] = {
    "agent_runs": "Registros de execução (o conteúdo saiu, o id virou pseudônimo)",
    "usage_events": "Registros de consumo (o id virou pseudônimo)",
    "run_feedback": "Avaliações de resposta (sem comentário e sem o autor)",
    "audit_events": "Registros da trilha de auditoria (o id virou pseudônimo)",
    "caller_budget": "Orçamento individual (o id virou pseudônimo)",
    "eval_cases_unlinked": "Casos de teste desligados da conversa de origem",
}

_STYLE = """
body{font:14px/1.5 system-ui,sans-serif;color:#111;background:#fff;max-width:46rem;
margin:2rem auto;padding:0 1rem}
h1{font-size:1.4rem}h2{font-size:1.1rem;margin-top:1.6rem}h3{font-size:1rem}
table{border-collapse:collapse;width:100%}
th,td{border-bottom:1px solid #ccc;padding:.3rem .5rem;text-align:left;vertical-align:top}
td.n{text-align:right;width:6rem}code{word-break:break-all}
@media print{body{margin:0;max-width:none}section{break-inside:avoid}}
"""


def _moment(value: datetime | None) -> str:
    return value.astimezone(UTC).strftime("%d/%m/%Y %H:%M:%S UTC") if value else "não registrada"


def _account_code(actor: str) -> str:
    """Código da conta, o mesmo antes e depois de ela virar pseudônimo.

    O nome de quem executou fica na instância (lista de pedidos e trilha), e não aqui: o
    comprovante pode ir para o titular, e a exclusão da conta não pode mudar o documento.
    """
    pseudonym = actor if actor.startswith("apagado:") else pseudonym_of_hash(subject_hash(actor))
    return pseudonym.removeprefix("apagado:")


def _executor(request: DataSubjectRequest) -> str:
    """Quem executou, sem id em claro: nos pedidos próprios, quem pede é o titular."""
    code = _account_code(request.requested_by)
    who = {
        "panel": f"Proprietário da instância, pelo painel (conta {code})",
        "integration": f"Sistema integrado, com token de integração (código {code})",
        "self": "O próprio titular, na página Meus dados",
        "channel": "O próprio titular, pela palavra de saída no canal",
    }.get(request.source, f"Conta {code}")
    if request.retried_by:
        who += f". Refeito pela conta {_account_code(request.retried_by)}"
    return who


def _retention_text() -> str:
    days = get_settings().audit_retention_days
    return f"por {days} dias" if days > 0 else "sem prazo definido nesta instância"


def _kept() -> list[tuple[str, str]]:
    """O que a exclusão não apaga, e por quê. Segue o módulo 12 do manual."""
    return [
        (
            "Consumo, custo e contagem de execuções",
            "Ficam com o pseudônimo, para os totais e a cobrança do período continuarem certos. "
            "O consumo de um usuário final de integração fica no nome da integração.",
        ),
        (
            "Limite de gasto por pessoa",
            "O código usado para somar o mês corrente fica até o mês fechar, para a exclusão "
            "não zerar o limite.",
        ),
        ("Notas das avaliações", "Contam na satisfação, sem autor e sem comentário."),
        (
            "Trilha de auditoria",
            f"Registro de operação e segurança, guardado {_retention_text()}. Quem tem conta no "
            "painel continua como autor enquanto a conta existir.",
        ),
        (
            "Conta do painel",
            "O pedido apaga os dados de uso, não a conta. A conta sai quando o proprietário a "
            "remove.",
        ),
        (
            "Este pedido e o comprovante",
            "Guardam só o hash do id, para mostrar que o pedido foi atendido.",
        ),
        (
            "Backups do banco",
            "A exclusão não altera cópias já feitas. Elas saem no prazo de retenção dos backups.",
        ),
        (
            "Fora da instância",
            "Provedores de modelo, sistemas integrados, coletores de rastros e mensagens e "
            "e-mails já entregues seguem as próprias regras de retenção.",
        ),
        (
            "Logs do servidor e documentos das bases de conhecimento",
            "Não são organizados por titular e não entram neste pedido.",
        ),
    ]


def _rows(pairs: list[tuple[str, str]]) -> str:
    return "".join(
        f"<tr><th scope='row'>{escape(name)}</th><td>{escape(value)}</td></tr>"
        for name, value in pairs
    )


def _counts_table(title: str, labels: dict[str, str], counts: dict[str, int]) -> str:
    """Tabela das categorias com pelo menos um registro."""
    lines = "".join(
        f"<tr><td>{escape(labels[key])}</td><td class='n'>{counts[key]}</td></tr>"
        for key in labels
        if counts.get(key)
    )
    body = f"<table>{lines}</table>" if lines else "<p>Nenhum registro encontrado.</p>"
    return f"<h3>{escape(title)}</h3>{body}"


def _item_section(position: int, item: DataSubjectRequestItem) -> str:
    counts = {key: int(value or 0) for key, value in (item.counts or {}).items()}
    # contagem de versão antiga ou nova sem rótulo aparece pelo nome: omitir seria esconder
    unnamed = {key: key for key in sorted(counts) if key not in ERASED_LABELS | ANONYMIZED_LABELS}
    return (
        f"<section><h2>Identificador {position}: "
        f"<code>{escape(pseudonym_of_hash(item.subject_hash))}</code></h2>"
        f"<p>Concluído em {_moment(item.finished_at)}.</p>"
        + _counts_table("Apagado", ERASED_LABELS, counts)
        + _counts_table("Anonimizado", ANONYMIZED_LABELS, counts)
        + (_counts_table("Outros", unnamed, counts) if any(counts[key] for key in unnamed) else "")
        + "</section>"
    )


def _first_request(session: Session, request: DataSubjectRequest) -> DataSubjectRequest:
    """O pedido que deu origem a este, voltando pelos que foram refeitos."""
    first = request
    while first.retry_of_id is not None:
        previous = session.get(DataSubjectRequest, first.retry_of_id)
        if previous is None:
            break
        first = previous
    return first


def render(session: Session, request: DataSubjectRequest, issued_at: datetime) -> str:
    """HTML do comprovante a partir do que o pedido e os ids dele gravaram."""
    settings = get_settings()
    first = _first_request(session, request)
    facts = [("Número do pedido", str(request.id))]
    if first.id != request.id:
        facts.append(("Pedido original", str(first.id)))
    facts += [
        ("Pedido em", _moment(first.created_at)),
        ("Prazo de resposta", _moment(request.due_at)),
        ("Concluído em", _moment(request.finished_at)),
        ("Executado por", _executor(request)),
        ("Instância", settings.app_name),
        ("Comprovante emitido em", _moment(issued_at)),
        (
            "Versão da instância na emissão",
            os.environ.get("AUTOMATA_VERSION", "dev"),
        ),
    ]
    sections = "".join(
        _item_section(position, item) for position, item in enumerate(request.items, start=1)
    )
    return (
        "<!DOCTYPE html>\n<html lang='pt-BR'><head><meta charset='utf-8'>"
        f"<title>Comprovante de exclusão {request.id}</title><style>{_STYLE}</style></head><body>"
        "<h1>Comprovante de exclusão de dados</h1>"
        f"<table>{_rows(facts)}</table>"
        "<p>O titular aparece pelo pseudônimo, calculado a partir do id dele. Quem já conhece o "
        "id consegue refazer a conta e confirmar que é a mesma pessoa.</p>"
        f"{sections}"
        f"<section><h2>O que foi mantido, e por quê</h2><table>{_rows(_kept())}</table></section>"
        "<section><h2>Como conferir este arquivo</h2>"
        "<p>O pedido guarda o SHA-256 deste arquivo, que aparece na lista de pedidos do painel e "
        "na API. O mesmo valor mostra que o arquivo é igual ao que a instância emitiu. Ele não é "
        "assinatura digital e não prova nada contra quem administra o banco de dados da "
        "instância.</p>"
        "<p>Este documento relata o que a instância registrou ao executar o pedido. Não é parecer "
        "jurídico nem declaração de conformidade com a lei.</p></section>"
        "</body></html>\n"
    )


def fingerprint(document: str) -> str:
    """SHA-256 dos bytes do arquivo, o mesmo que `sha256sum` dá no download."""
    return hashlib.sha256(document.encode()).hexdigest()


def issue(session: Session, request: DataSubjectRequest) -> None:
    """Emite e guarda o comprovante uma vez; o que já foi emitido não muda.

    Dois downloads ao mesmo tempo de um pedido antigo: só o primeiro grava.
    """
    document = render(session, request, datetime.now(UTC))
    session.execute(
        update(DataSubjectRequest)
        .where(
            DataSubjectRequest.id == request.id,
            DataSubjectRequest.kind == "erase",
            DataSubjectRequest.status == "done",
            DataSubjectRequest.receipt.is_(None),
        )
        .values(receipt=document, receipt_sha256=fingerprint(document))
        .execution_options(synchronize_session=False)
    )
    session.commit()


class ReceiptAltered(RuntimeError):
    """O comprovante guardado não bate com o hash do pedido."""


def load(session: Session, request: DataSubjectRequest) -> str:
    """Comprovante guardado; emite agora o do pedido concluído antes de ele existir."""
    stored = select(DataSubjectRequest.receipt, DataSubjectRequest.receipt_sha256).where(
        DataSubjectRequest.id == request.id
    )
    document, digest = session.execute(stored).one()
    if document is None:
        issue(session, request)
        document, digest = session.execute(stored).one()
    if document is None or fingerprint(document) != digest:
        raise ReceiptAltered
    return str(document)

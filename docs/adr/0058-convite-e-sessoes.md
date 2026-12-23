# ADR-0058 — Convite por e-mail e sessões do usuário

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

O owner cria a conta e passa uma senha provisória por fora. A sessão dura uma hora fixa, e ninguém vê onde a própria conta está aberta.

## Decisão

**Convite.** Link de uso único por e-mail, válido por 72 horas, com só o hash guardado, para a pessoa definir a própria senha. Sem SMTP, o owner copia o link. A conta nasce no aceite, e o convite pendente conta como assento.

**Renovação deslizante.** O BFF troca o token quando falta menos de um terço da validade e houve uso, até o máximo de 12 horas desde o login. Cada troca confere conta ativa, papel e corte de sessão, e revoga o `jti` anterior depois de uma folga de 60 segundos para as requisições em andamento.

**Sessões ativas.** Tabela com início, último uso, navegador e IP aproximado. A pessoa encerra uma sessão ou todas as outras; o owner encerra as de qualquer conta. A troca de senha encerra as outras.

## Alternativas descartadas

- **Token longo:** o corte por papel e desativação perde força.
- **Sessão opaca no lugar do JWT:** a API e o `/mcp` já validam JWT, e o ganho não paga a troca.

## Consequências

- Mais uma leitura por renovação, não por requisição.
- Navegador e IP da sessão entram na exportação e na exclusão do titular.

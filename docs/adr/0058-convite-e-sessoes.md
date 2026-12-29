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
- Quem é removido no provedor de SSO pode seguir na sessão aberta por até 12 horas, e não mais 1 hora (ADR-0042). O owner corta antes desativando a conta ou encerrando as sessões.

## Detalhes da implementação

- **Hora do login no banco.** O token leva só o id da sessão (`sid`). O prazo de 12 horas sai de `user_session.started_at`, que o cliente não altera.
- **Uso é gesto da pessoa.** O painel avisa a API em clique, tecla ou rolagem, no máximo a cada 5 minutos. Consulta periódica não conta.
- **Abas ao mesmo tempo recebem o mesmo token.** A renovação é feita com a sessão travada, e quem chega com o `jti` anterior dentro da folga recebe o token vigente, refeito igual.
- **Folga pelo `revoked_token`.** O `jti` trocado é gravado com `revoked_at` 60 segundos à frente. O cache de revogação relê a cada 30 segundos, então toda réplica conhece o prazo antes de ele acabar.
- **Segredo do convite no fragmento do link** (`#token=`), que o navegador não manda a servidor nenhum.
- **Convite aceito ou cancelado sai da tabela.** Uso único sem guardar estado nem o e-mail de quem não entrou.
- **IP aproximado:** /24 no IPv4 e /48 no IPv6, gravado só no login, com o rótulo do navegador.
- **Convite é de quem tem o link (Fase 67).** Reenviar troca o autor, então o convite cai com o owner que reenviou.
- **Escrita em contas confere o owner no banco (Fase 67)**, com a linha dele travada até o commit. O cache de revogação das outras réplicas demora até 30 segundos.
- **Corte de sessão anula os links de senha pendentes (Fase 67).**

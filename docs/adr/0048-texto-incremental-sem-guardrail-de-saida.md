# ADR-0048 — Texto incremental no stream para agente sem guardrail de saída

**Status:** Proposto
**Data:** 2026-12-09

## Contexto

Desde o #403, o `RuntimePrivacyMiddleware` (`api/app/runtime_privacy.py`) descarta os pedaços de texto do stream (`RunContent`, `IntermediateRunContent`, `StepOutput`) e só publica o conteúdo final, depois do guardrail de saída. Assim nenhum texto que seria barrado chega ao usuário antes da checagem (ADR-0013, ADR-0034).

O custo é de percepção: o usuário não vê nenhuma palavra até a resposta ficar pronta, mesmo num agente sem nenhuma regra de saída, em que não há o que esperar. O SSE continua útil para eventos (ferramenta chamada, delegação, etapa, pausa, cancelamento), mas o "digitando" sumiu.

Dois pontos tornam a exceção menos simples do que "sem guardrail, libera":

- **Remoção de credencial em todo agente:** o post hook `protect_run_output` (`api/app/privacy.py`) remove chave de API, token e senha da resposta mesmo sem guardrail ligado. Texto já enviado não volta, e uma credencial pode chegar partida em dois pedaços.
- **Quem sabe a resposta é a factory, não o filtro:** o filtro é um middleware e não sabe qual versão rodou (pode ser a do canário) nem o guardrail efetivo (agente mais piso da instância).

## Decisão

**Texto incremental só para agente, e só sem guardrail de saída efetivo.** A factory, ao montar a versão que vai rodar, calcula o guardrail efetivo (o mesmo `for_payload` do `load_version`). Libera o texto incremental quando a seção `output` não tem nenhuma regra ligada: nem dado pessoal, nem termos, nem classificador. A decisão vai para o filtro por uma marca no `scope` da requisição, como o `request.state.session_id` que o Agno já lê. Sem marca, o filtro segura, como hoje (falha fechada).

**Time e workflow seguem segurando.** O texto do líder e o dos membros vêm em eventos diferentes, e cada etapa de workflow tem o próprio agente. Fica para uma revisão futura, se a demanda aparecer.

**Retenção no fim do texto para a remoção de credencial.** O filtro acumula o texto do run e só publica o que estiver a mais de 256 caracteres do fim, já passado por `redact_text` sobre o acumulado. Se aparecer o começo de um padrão longo de credencial (chave PEM, `-----BEGIN`), o filtro para de liberar até o fim do run e manda o restante no conteúdo final, como hoje. O evento final (`RunCompleted` com `RunContent`) continua levando a resposta inteira, já filtrada pelo post hook, e o painel troca o texto montado pelos pedaços por ela.

**O painel avisa.** A seção de guardrails explica que ligar qualquer regra de saída faz a resposta chegar de uma vez.

## Alternativas descartadas

- **Liberar sempre e corrigir no fim:** o texto barrado já teria sido visto.
- **Examinar por blocos:** o guardrail checaria frase por frase. Dado pessoal e vazamento de prompt atravessam blocos, e o classificador da saída custaria uma chamada por bloco.
- **Liberar sem retenção:** perderia a remoção de credencial no que sai ao vivo.

## Consequências

- Agente sem regra de saída volta a mostrar o texto chegando, no painel e para integradores com `stream=true`.
- Ligar uma regra de saída muda a experiência do chat; o aviso no painel e o manual 05 deixam isso claro.
- O filtro do stream passa a ter estado por run (texto acumulado), com teto de tamanho igual ao do quadro SSE.
- Canais (WhatsApp e Slack) não mudam: mandam a resposta inteira de qualquer forma.

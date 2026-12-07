# ADR-0047 — Alinhamento ao guia de segurança MCP da NSA

**Status:** Proposto
**Data:** 2026-12-07

## Contexto

A NSA publicou em maio de 2026 o guia "Model Context Protocol (MCP): Security Design Considerations for AI-Driven Automation" (v1.0). A tese do guia é que o protocolo deixa quase toda garantia de segurança para quem implementa. O Automata usa MCP nos dois sentidos: como cliente, quando os agentes chamam servidores externos (ADR-0010), e como servidor, no `/mcp` que expõe os agentes (ADR-0009).

A comparação com o código de 2026-12-07 mostrou que a maior parte do guia já é atendida:

- **Rug pull:** o contrato aprovado de cada ferramenta é conferido na conexão e a cada chamada, e a mudança exige revisão do owner (#422–#427).
- **Seleção de ferramentas:** é explícita, com confirmação humana por padrão (#417).
- **Colisão de nomes:** evitada pelo prefixo do servidor; não há registry público nem stdio.
- **Saída de ferramenta:** tratada como não confiável, com exame por termos e classificador e piso forçado (ADR-0030, ADR-0034).
- **Saída para a rede:** restrita a IP público fixado.
- **`/mcp`:** autenticado, com escopo por agente, revogação e OAuth de vida curta.
- **DoS:** limites de ferramenta, de custo, de orçamento e de taxa.

Ficaram seis lacunas, decididas aqui.

## Decisão

### 1. Argumentos validados contra o schema aprovado

Hoje o Agno repassa ao servidor os argumentos que o modelo gerou, sem validar contra o `input_schema`; o SDK do MCP só valida o resultado. Antes de cada chamada, o `_guard_entrypoint` valida os argumentos contra o `input_schema` do contrato aprovado (o mesmo que já confere), com `jsonschema` e o mesmo limite de custo de validação da saída estruturada (#228). Argumento inválido volta ao modelo como erro de ferramenta, sem chegar ao servidor, e fica registrado em `screened_tools` com a regra `tool_args_schema`.

### 2. Descrição e schema examinados na primeira descoberta

Uma descrição já envenenada na instalação passa hoje, porque a ferramenta nova entra aprovada no retrato (`setdefault`). Na descoberta, descrição e schema passam pelos termos de conteúdo de terceiros (`THIRD_PARTY_TERMS`) e, se a instância tiver classificador no piso, pelo classificador. Ferramenta suspeita entra como **aguardando revisão**, no mesmo fluxo de contrato alterado: o owner vê o motivo e aprova ou não. Ferramenta limpa entra como hoje.

### 3. Chamada de ferramenta rastreável sem conteúdo

O span de cada chamada de ferramenta ganha:

- o nome da ferramenta e o servidor;
- a revisão do contrato;
- um **hash do resultado** (sha256 do texto, como o `batch_id` da fila do OTLP), que prova o que voltou sem guardar o conteúdo.

Com `OTEL_EXPORT_CONTENT` desligado, esses atributos continuam indo ao SIEM. O `error_type` do run (ADR-0046) cobre a falha.

### 4. Zona de confiança por servidor

Cada servidor MCP ganha `trust_zone`, com dois valores: `interno` (sistemas da própria empresa, que podem ver dado sensível) e `externo` (o padrão). Um agente ou time que junte servidores das duas zonas é recusado na publicação, com a mensagem de que o resultado de um servidor externo pode levar o modelo a mandar dado do interno para fora. No rascunho a mistura só gera aviso, para não travar a edição.

### 5. Servidor interno com IP fixado

`MCP_ALLOWED_HOSTS` já libera servidor na rede interna, mas a conexão é feita pelo nome, sem o pino de IP do caminho público, então um DNS rebinding ainda funcionaria. Os hosts liberados passam a ser resolvidos e fixados como os públicos, aceitando IP privado só para eles. O guia de uso explica quando usar: servidor interno para dado sensível, como o guia da NSA recomenda.

### 6. Credencial de menor privilégio e inventário

O guia de uso e o manual 06 passam a pedir credencial de menor privilégio por servidor (o caso do GitHub MCP com acesso amplo) e revisão periódica do inventário. O cadastro do servidor ganha campos opcionais de versão e de responsável, mostrados no painel.

### Riscos aceitos

- **Assinatura das mensagens MCP com anti-replay** (recomendação 5 do guia): depende de o servidor do outro lado suportar, e a spec não prevê. Fica o TLS.
- **Replay de token dentro da validade:** os tokens de integração seguem bearer, sem DPoP. Validade curta no OAuth e revogação imediata mitigam.
- **Varredura de rede atrás de servidores MCP sem autenticação:** é tarefa de infraestrutura, fora do produto.

## Consequências

- Agente que junta servidor interno e externo deixa de publicar até separar os servidores ou mudar a zona; o owner precisa classificar os servidores existentes, que nascem `externo`.
- Ferramenta com descrição suspeita pede revisão antes de ser liberada.
- O span de ferramenta fica um pouco maior; o hash não expõe conteúdo.

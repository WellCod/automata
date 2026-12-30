# ADR-0076 — Agente de voz por SIP num serviço separado

**Status:** Proposto
**Data:** 2026-12-28

## Contexto

Em texto, 5 segundos de espera são aceitáveis. Numa ligação, um segundo já incomoda, e a pessoa interrompe. Isso pede áudio em tempo real, que não combina com o processo da API nem com o guardrail que examina a resposta inteira antes de mostrar (ADR-0048).

O que a documentação mostra em 2026-12-28:

- **LiveKit:** servidor, serviço SIP e biblioteca de agentes rodam em servidor próprio, com Redis. As bibliotecas são Apache-2.0. O modelo que detecta o fim da fala cobre português, roda em CPU e tem licença própria.
- **WhatsApp:** a API oficial de ligações aceita SIP com TLS. Ligação feita pela pessoa é grátis. Exige limite de 2.000 pessoas por dia, menos em número de teste.
- **OpenAI:** aceita SIP direto e pode delegar trabalho ao nosso lado, mas quem fala é o modelo dela.

## Decisão

**Serviço `voice` separado,** com a biblioteca de agentes do LiveKit e perfil próprio no compose. Ele ouve, transcreve, pergunta ao Automata pela API de integração, em stream, e fala a resposta. Agente, versão, guardrails, orçamento e trilha continuam num lugar só.

**Quatro degraus, do grátis ao pago:** console no computador, chamada SIP local, ligação recebida pelo WhatsApp e linha de operadora. Cada um só começa com o anterior medido.

**Latência medida desde o primeiro dia,** do fim da fala ao começo da resposta. A meta inicial é 1,5 s na mediana e 3 s em 95% das falas, e será revista com a primeira medição.

**Guardrail de saída continua valendo.** Agente sem regra de saída fala frase a frase. Agente com regra espera a resposta inteira, e o serviço diz uma frase fixa de espera. A tela avisa da demora.

**Interrupção vale.** Quando a pessoa fala por cima, a voz para, e a conversa grava só o que foi dito.

**Aviso no começo:** é uma IA e a conversa é transcrita. O áudio não é gravado nem guardado. Gravação pediria outro ADR.

**Quem liga não está identificado.** O número de origem pode ser falsificado: sem memória nem histórico até haver conferência.

**Transferir é o fim do agente.** Pedido de pessoa, ferramenta que exige aprovação ou erro seguido transfere para o número da fila. Fora do horário, vira pedido de retorno.

**Freios:** ligações ao mesmo tempo, duração máxima, silêncio e teto de gasto por ligação e por mês. O custo soma transcrição, modelo, fala e minuto.

**Só ligação recebida.** Ligar em massa é telemarketing, com regra própria da Anatel, e fica fora.

## Alternativas descartadas

- **Áudio dentro da API:** uma ligação travaria respostas de texto, e a API precisaria abrir portas UDP.
- **Modelo de fala direto (OpenAI):** menos espera, mas a resposta sai sem passar pelos guardrails e fora das versões testadas.
- **Asterisk com ponte própria:** flexível, porém interrupção e fim de fala seriam escritos do zero.
- **Conector de WhatsApp do LiveKit:** só existe na nuvem deles. O caminho aqui é o SIP da API oficial.

## Consequências

- O servidor precisa abrir a sinalização SIP e uma faixa de portas UDP. O resto da instância continua sem porta nova.
- A ligação entre o SIP da Meta e o do LiveKit não foi testada: a fase começa por essa prova, antes de escrever o resto.
- Áudio passa por mais dois provedores, que entram na lista de suboperadores.

## O que me faria reverter

Mediana acima de 2,5 s depois de ajustar. Aí o modelo de fala direto volta à mesa, só para agente sem regra de saída.

# ADR-0077 — Jornadas com espera e eventos, em motor próprio

**Status:** Proposto
**Data:** 2026-12-28

## Contexto

O workflow (ADR-0014) encadeia etapas de IA numa resposta só. Um fluxo como "mandar a mensagem, esperar dois dias, se não respondeu lembrar por SMS, se respondeu passar ao agente" dura dias e reage a eventos. Segurar um run do Agno aberto por dias não funciona: atualização, versão e orçamento mudam no meio.

## Decisão

**Jornada é outro tipo de configuração,** versionada, publicada e arquivada como as demais. O workflow continua como está, e a jornada pode chamar agente, time ou workflow numa etapa.

**Conjunto pequeno de passos:** enviar mensagem, esperar um prazo, esperar um evento com prazo, decidir por regra, etiquetar, consultar um agente, passar para a fila e terminar.

**Estado no Postgres.** Cada pessoa na jornada é uma linha com o passo atual e a hora de acordar, reservada com `SKIP LOCKED`. Cada passo grava antes de agir e não repete envio, pela mesma regra das campanhas.

**Quem entrou numa versão termina nela.** Publicar outra vale para quem entra depois. Parar a jornada tira todos.

**Todo envio passa pelas conferências da campanha,** com teto de mensagens por pessoa e semana somando jornadas e campanhas.

**Editor em lista com ramos,** o mesmo formato do editor de workflow. O desenho em tela livre vem depois, sobre os mesmos dados.

**Simulação antes de publicar:** a pessoa escolhe os eventos, o relógio corre e a tela mostra o caminho, sem enviar nada.

## Alternativas descartadas

- **Esticar o workflow do Agno:** foi feito para um run, não para dias de espera.
- **Temporal ou motor externo:** serviço pesado para uma instância por cliente.
- **Tela livre primeiro:** é o que mais aparece e o que menos ensina sobre o problema.

## Consequências

- Dois conceitos parecidos na tela. A regra para explicar: workflow responde agora; jornada acompanha a pessoa por dias.
- Laço só com espera de pelo menos uma hora e teto de voltas.

## O que me faria reverter

Se as jornadas criadas usarem só envio e espera, o lembrete vira opção da campanha e o motor sai.

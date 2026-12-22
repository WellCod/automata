# ADR-0053 — Saúde, teto de custo e implantação da instância

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

Quem opera a instância descobre problema de backup, trabalhador parado ou disco cheio quando alguém reclama. O orçamento existe por agente e por chamador, não para a instância. A primeira instalação depende de um guia lido na ordem certa.

## Decisão

**Saúde no painel, só para o owner.** Uma página com a situação de cada parte e a última vez em que ela funcionou: banco e tamanho, poller, trabalhador de ingestão, retenção, último backup, fila, canais com falha de envio, versão e migration. Cada parte grava o próprio batimento em `instance_heartbeat`; a página não executa nada nem fala com o Docker. O container de backup avisa por um arquivo num volume comum, lido pela API: ele não ganha credencial da API.

**Teto da instância.** Valor mensal opcional, com aviso em 80% e 100% e, se ligado, bloqueio dos runs novos com a mesma regra do orçamento por agente. A previsão do mês projeta a média dos últimos 7 dias. Suíte de testes conta no teto, como já conta no orçamento do agente.

**Checklist e doctor.** O painel mostra ao owner o que falta (chave de modelo, primeiro agente publicado, backup, e-mail, destino de aviso, senha trocada), calculado do estado real, sem marcação manual. `instance.sh doctor` confere no servidor o que o painel não vê: DNS, portas, TLS, `.env`, espaço e imagem.

## Alternativas descartadas

- **Prometheus e Grafana na instância:** peso demais para uma máquina pequena; quem tem observabilidade própria já recebe os traces (ADR-0043).
- **API com acesso ao socket do Docker:** daria à aplicação o controle do servidor.

## Consequências

- Tabela nova de batimentos e uma linha de configuração da instância.
- O bloqueio pelo teto da instância para todos os agentes: a mensagem diz isso ao owner.

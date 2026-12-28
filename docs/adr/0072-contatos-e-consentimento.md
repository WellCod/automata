# ADR-0072 — Contatos, consentimento por canal e finalidade, e lista de supressão

**Status:** Proposto
**Data:** 2026-12-28

## Contexto

Hoje a pessoa existe só dentro de um canal. A mesma pessoa no WhatsApp e no e-mail são duas, e não há onde guardar que ela aceitou receber mensagens. Sem isso, campanha é spam: a Meta exige aceite que cite a empresa e respeito ao pedido de saída, e a LGPD exige base legal que se possa provar.

## Decisão

**Contato** é a pessoa, com nome, etiquetas, campos próprios e as identidades dela em cada canal (ADR-0070). Conversa sem contato cria um.

**Juntar só com prova.** A junção automática pede identidade conferida: telefone confirmado pela Meta, ou id assinado do chat do site. Remetente de e-mail e número de quem liga podem ser falsificados e só geram sugestão, que uma pessoa aceita. A junção pode ser desfeita. O histórico não atravessa para o agente antes dela.

**Consentimento é um registro que só cresce.** Cada linha diz canal, finalidade (utilidade ou marketing), se aceitou ou saiu, texto mostrado, origem, data e quem registrou. O estado atual é a última linha. Escrever para a empresa não é aceite de marketing.

**Saída de marketing e exclusão são coisas diferentes.** "PARAR" tira das campanhas e mantém o atendimento. "SAIR" encerra e apaga os dados (ADR-0045). A preferência de marketing que a pessoa muda no próprio WhatsApp chega pelo webhook `user_preferences` e vale igual.

**Lista de supressão sobrevive à exclusão.** Guarda só um HMAC do endereço com chave da instância. Sem ela, a pessoa que pediu para sumir voltaria na próxima planilha importada. O titular é informado disso no comprovante.

**Importação por CSV** exige dizer de onde veio o aceite. Linha sem aceite entra sem permissão de campanha. A prévia mostra quantas ficam de fora e por quê.

## Alternativas descartadas

- **Um campo "aceita receber":** não prova quando, onde nem para quê.
- **CRM completo, com funil e empresas:** outro produto. Integração com CRM fica pelo webhook de saída.
- **Hash simples na supressão:** telefone tem poucos valores possíveis e dá para descobrir testando todos.

## Consequências

- Contato, consentimento e supressão entram na exportação, na exclusão, na retenção e na trilha.
- A chave da supressão não acompanha a rotação comum: trocá-la inutiliza a lista. Fica documentado em `docs/rotacao-de-chaves.md`.

## O que me faria reverter

Orientação jurídica de que a supressão por HMAC não é aceitável depois da exclusão.

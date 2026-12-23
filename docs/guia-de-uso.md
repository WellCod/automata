# Guia de uso

Para quem vai criar e operar agentes no painel, sem precisar ler o código.

## Papéis

- **Owner:** tudo, inclusive usuários, servidores MCP, canais, integrações, chaves, alertas, titulares e auditoria.
- **Editor:** cria, edita, testa e publica agentes, times e workflows; alimenta as bases de conhecimento; atende conversas dos canais.
- **Viewer:** consulta agentes, execuções e métricas, sem o conteúdo das conversas.

O owner convida por link em **Usuários → Convidar**, e a pessoa escolhe a própria senha. Conta criada por ele com senha começa com uma provisória: no primeiro login a pessoa escolhe outra. Cada um troca a própria senha em "Trocar senha" e recupera pelo "Esqueci minha senha" do login. "Minhas sessões" mostra onde a conta está aberta e encerra as outras.

## Primeiro agente

1. Em **Agentes**, crie do zero ou a partir de um exemplo.
2. Escolha o modelo (os que não têm chave configurada aparecem desabilitados) e escreva as instruções em seções: persona, situação, tom, objetivo e limites. Salve o rascunho.
3. Converse com ele no **modo teste**, à direita. Sem versão publicada, o teste usa o rascunho; depois, marque "Testar rascunho". As tools chamadas aparecem abaixo da conversa, e "Parar" interrompe a resposta.
4. Na aba **Versões**, publique. A versão publicada é a que integrações e canais usam. Rollback volta para uma versão anterior sem apagar nada; o canário manda parte das conversas para a versão nova antes.

Todo agente novo já nasce com limite de 20 mil caracteres por mensagem, exame do resultado das tools e no máximo 15 chamadas de tool por execução.

## O que mais configurar

- **Guardrails:** dados pessoais mascarados ou bloqueados, injeção de prompt, tópicos proibidos, classificador por modelo e regras da resposta.
- **Ferramentas MCP:** o owner cadastra o servidor. Em Recursos, selecione as ferramentas que o agente ou time pode usar. Novas permissões pedem aprovação por padrão. Para reativar um vínculo antigo configurado como **Todas**, revise a seleção, salve o rascunho e publique. Descobrir novas ferramentas no servidor apenas atualiza o catálogo.
- **Bases de conhecimento:** em Conhecimento, envie arquivos, URLs ou ligue conectores (GitHub, S3, SharePoint, Google Drive, Cloud Storage); depois vincule a base ao agente.
- **Testes:** na aba Testes, casos com o que o agente deve responder. A publicação pode exigir a suíte verde.
- **Controle do run:** limite de tools, teto de custo por execução, modelo reserva e compressão.

## Canais

Em **Canais** (owner), ligue um agente publicado a um número de WhatsApp, a um app de Slack ou ao [chat do seu site](chat-no-site.md). Cada conversa começa com o aviso de primeiro contato, e quem manda "sair" encerra e tem os dados apagados. Quem pede atendente cai na fila de **Conversas**. No WhatsApp, o canal também pode transcrever áudio e guardar o ID da conta, que libera os modelos aprovados quando a janela de 24 horas fecha.

## Acompanhar

- **Execuções** (no agente): cada run com status, duração, custo e a árvore do que aconteceu; filtre por status e período.
- **Analytics** mostra volume, latência, custo e bloqueios. Escolha o período e, se quiser, um recurso. Em **Detalhamento de custos**, selecione **Origem do custo** e clique em **Filtrar custos**. Use **Exportar recorte (CSV)** para baixar todas as linhas que correspondem aos filtros aplicados, com a origem e o custo conhecido de cada linha. **Parcial** significa que o valor soma apenas os custos conhecidos. Se nenhum preço for conhecido, a tabela mostra **Desconhecido** e o valor fica em branco no CSV. [Mais sobre custos](manual/10-custo-e-orcamento/README.md).
- **Alertas:** destinos (webhook, e-mail) para orçamento, pico de erro, suíte e pedidos do titular.
- **Auditoria:** quem mudou o quê, logins e leituras de dado pessoal; exporta em CSV e envia continuamente ao SIEM.

## Ajuda

A versão da instância aparece passando o mouse no rodapé do menu. Ao pedir suporte, informe a versão, o horário e o id da execução (na aba Execuções).

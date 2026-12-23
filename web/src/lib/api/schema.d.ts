export interface paths {
  "/api/v1/alert-destinations/channels": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Channels
     * @description Canais disponíveis na instância: e-mail só aparece com SMTP configurado.
     */
    get: operations["channels_api_v1_alert_destinations_channels_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/alert-destinations": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** List Destinations */
    get: operations["list_destinations_api_v1_alert_destinations_get"];
    put?: never;
    /**
     * Create Destination
     * @description Cadastra o destino; o segredo do webhook é devolvido uma vez só.
     */
    post: operations["create_destination_api_v1_alert_destinations_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/alert-destinations/{destination_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    /** Update Destination */
    put: operations["update_destination_api_v1_alert_destinations__destination_id__put"];
    post?: never;
    /** Delete Destination */
    delete: operations["delete_destination_api_v1_alert_destinations__destination_id__delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/alert-destinations/{destination_id}/test": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Test Destination
     * @description Manda um alert.test, uma tentativa só, para conferir a integração.
     */
    post: operations["test_destination_api_v1_alert_destinations__destination_id__test_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/alert-thresholds": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Read Limits
     * @description Limites em uso na instância e os agentes, times e workflows com limites próprios.
     */
    get: operations["read_limits_api_v1_alert_thresholds_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/alert-thresholds/instance": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    /**
     * Update Instance Limits
     * @description Troca os limites que valem para todos os que não têm os próprios.
     */
    put: operations["update_instance_limits_api_v1_alert_thresholds_instance_put"];
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/alert-thresholds/configs/{config_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    /**
     * Update Config Limits
     * @description Dá limites próprios a um config; eles substituem todos os da instância.
     */
    put: operations["update_config_limits_api_v1_alert_thresholds_configs__config_id__put"];
    post?: never;
    /**
     * Delete Config Limits
     * @description Tira os limites próprios: o config volta a seguir os da instância.
     */
    delete: operations["delete_config_limits_api_v1_alert_thresholds_configs__config_id__delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/approvals": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Pending
     * @description Runs pausados à espera de decisão humana, com as tools e etapas pendentes.
     */
    get: operations["list_pending_api_v1_approvals_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/audit": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Events
     * @description Página da trilha, mais recente primeiro, com quem fez e configs e versões por nome.
     */
    get: operations["list_events_api_v1_audit_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/audit/export": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Export Events
     * @description A trilha filtrada em CSV, até 50 mil linhas, para a auditoria do cliente (COM-07).
     */
    get: operations["export_events_api_v1_audit_export_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/audit/destination": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Read Destination
     * @description Destino, atraso e última falha; nulo quando não há destino.
     */
    get: operations["read_destination_api_v1_audit_destination_get"];
    /**
     * Save Destination
     * @description Liga o envio ou troca a URL; o segredo de assinatura é devolvido uma vez.
     */
    put: operations["save_destination_api_v1_audit_destination_put"];
    post?: never;
    /**
     * Delete Destination
     * @description Tira o destino; a trilha fica, e a retenção volta ao prazo normal.
     */
    delete: operations["delete_destination_api_v1_audit_destination_delete"];
    options?: never;
    head?: never;
    /**
     * Set Destination Status
     * @description Pausa ou retoma o envio, sem perder o ponto em que parou.
     */
    patch: operations["set_destination_status_api_v1_audit_destination_patch"];
    trace?: never;
  };
  "/api/v1/audit/destination/test": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Test Destination
     * @description Manda uma linha de teste e mostra a resposta; aceita, adianta a próxima tentativa.
     */
    post: operations["test_destination_api_v1_audit_destination_test_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/budget": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** Read Budget */
    get: operations["read_budget_api_v1_configs__config_id__budget_get"];
    /**
     * Update Budget
     * @description Troca o orçamento do config, com o antes e o depois na trilha de auditoria.
     */
    put: operations["update_budget_api_v1_configs__config_id__budget_put"];
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/canary": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** Get Canary */
    get: operations["get_canary_api_v1_configs__config_id__canary_get"];
    put?: never;
    /**
     * Start Canary
     * @description Liga o canário com uma versão publicada ou com o rascunho publicado na hora.
     */
    post: operations["start_canary_api_v1_configs__config_id__canary_post"];
    /**
     * Stop
     * @description Desliga o canário; a vigente volta a receber todas as conversas.
     */
    delete: operations["stop_api_v1_configs__config_id__canary_delete"];
    options?: never;
    head?: never;
    /** Change Percent */
    patch: operations["change_percent_api_v1_configs__config_id__canary_patch"];
    trace?: never;
  };
  "/api/v1/configs/{config_id}/canary/promote": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Promote
     * @description Revalida as ferramentas do canário antes de torná-lo vigente.
     */
    post: operations["promote_api_v1_configs__config_id__canary_promote_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/channels": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** List Channels */
    get: operations["list_channels_api_v1_channels_get"];
    put?: never;
    /** Create Channel */
    post: operations["create_channel_api_v1_channels_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/channels/transcription-models": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Transcription Models
     * @description Modelos de transcrição com chave configurada; lista vazia quando não há nenhum.
     */
    get: operations["list_transcription_models_api_v1_channels_transcription_models_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/channels/{channel_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    /** Update Channel */
    put: operations["update_channel_api_v1_channels__channel_id__put"];
    post?: never;
    /** Delete Channel */
    delete: operations["delete_channel_api_v1_channels__channel_id__delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/channels/{channel_id}/identity-key": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Create Identity Key
     * @description Cria ou troca a chave com que o servidor do site assina o id da pessoa (ADR-0060).
     *
     *     A anterior para de valer na hora, e quem entrou com ela precisa entrar de novo.
     */
    post: operations["create_identity_key_api_v1_channels__channel_id__identity_key_post"];
    /**
     * Delete Identity Key
     * @description Desliga a identificação: o chat do site volta a ter só visitantes anônimos.
     */
    delete: operations["delete_identity_key_api_v1_channels__channel_id__identity_key_delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/channels/{channel_id}/test": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Test Channel
     * @description Confere a credencial no provedor sem mandar mensagem a ninguém.
     */
    post: operations["test_channel_api_v1_channels__channel_id__test_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/caller-budgets": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** List Budgets */
    get: operations["list_budgets_api_v1_caller_budgets_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/caller-budgets/{subject}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    /**
     * Put Budget
     * @description Cria ou troca o orçamento do usuário ou token, com o antes e o depois na trilha.
     */
    put: operations["put_budget_api_v1_caller_budgets__subject__put"];
    post?: never;
    /**
     * Delete Budget
     * @description Remove o orçamento; a trilha guarda o valor removido, como guarda o antes na troca.
     */
    delete: operations["delete_budget_api_v1_caller_budgets__subject__delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/duplicate": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Duplicate Config
     * @description Cria um config novo com o rascunho deste, ou a versão vigente, como rascunho.
     */
    post: operations["duplicate_config_api_v1_configs__config_id__duplicate_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/archive": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Archive Config
     * @description Tira de circulação. Recusado enquanto um time, workflow, canal ou token depender dele.
     */
    post: operations["archive_config_api_v1_configs__config_id__archive_post"];
    /**
     * Unarchive Config
     * @description Volta a circular, se o plano tem lugar e o que a versão vigente cita ainda serve.
     */
    delete: operations["unarchive_config_api_v1_configs__config_id__archive_delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/export": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Export
     * @description Arquivo com a versão vigente e o que ela cita, sem segredo, URL nem conteúdo de base.
     */
    get: operations["export_api_v1_configs__config_id__export_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/import/preview": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Preview Import
     * @description Faz a importação inteira e desfaz: mostra o que cria, o que aproveita e o que falta.
     */
    post: operations["preview_import_api_v1_configs_import_preview_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/import": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Import Config
     * @description Grava os rascunhos numa transação só: ou entra tudo, ou nada.
     */
    post: operations["import_config_api_v1_configs_import_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Configs
     * @description Lista paginada de configs com busca por nome ou id, status e tipo.
     */
    get: operations["list_configs_api_v1_configs_get"];
    put?: never;
    /**
     * Create Config
     * @description Cria o config e, se enviado, o primeiro rascunho do agente na mesma transação.
     */
    post: operations["create_config_api_v1_configs_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Get Config
     * @description Config com a versão vigente, o rascunho e o payload que o editor mostra.
     */
    get: operations["get_config_api_v1_configs__config_id__get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/guardrails/effective": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Get Effective Guardrails
     * @description Guardrails próprios da versão, o piso da instância e a combinação que vale no run.
     */
    get: operations["get_effective_guardrails_api_v1_configs__config_id__guardrails_effective_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/teams": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Teams Using
     * @description Times que usam o agente: publicar o agente muda o comportamento deles (ADR-0011).
     */
    get: operations["list_teams_using_api_v1_configs__config_id__teams_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/dependencies": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Get Agent Dependencies
     * @description Times e workflows que usam o agente nas versões que podem ser operadas.
     */
    get: operations["get_agent_dependencies_api_v1_configs__config_id__dependencies_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/publication-impact": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Get Publication Impact
     * @description Times e workflows em produção cujo vínculo passará a usar a versão publicada.
     */
    get: operations["get_publication_impact_api_v1_configs__config_id__publication_impact_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/versions": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Versions
     * @description Todas as versões do config com o payload de cada uma, para o diff.
     */
    get: operations["list_versions_api_v1_configs__config_id__versions_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/publish": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Publish Draft
     * @description Publica o rascunho como vigente; com o gate ligado, só com a suíte verde.
     */
    post: operations["publish_draft_api_v1_configs__config_id__publish_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/versions/{version_id}/mcp-check": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** Check Version Mcp */
    get: operations["check_version_mcp_api_v1_configs__config_id__versions__version_id__mcp_check_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/rollback": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Rollback
     * @description Revalida o catálogo antes de voltar a vigente para uma versão já publicada.
     */
    post: operations["rollback_api_v1_configs__config_id__rollback_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/draft": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    /**
     * Save Draft
     * @description Grava o rascunho; o payload é validado contra modelo, tools e bases na escrita.
     *
     *     Com `base_version_id`, responde 409 se outra pessoa salvou depois da versão carregada.
     */
    put: operations["save_draft_api_v1_configs__config_id__draft_put"];
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/conversations": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Conversations
     * @description Conversas por status e canal: as com atendente, da que espera há mais tempo à mais nova.
     *
     *     As outras vêm da mais recente à mais antiga.
     */
    get: operations["list_conversations_api_v1_conversations_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/conversations/{conversation_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** Get Conversation */
    get: operations["get_conversation_api_v1_conversations__conversation_id__get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/conversations/{conversation_id}/take": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Take
     * @description O atendente assume: o agente para de responder até a conversa ser devolvida.
     */
    post: operations["take_api_v1_conversations__conversation_id__take_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/conversations/{conversation_id}/release": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Release
     * @description Devolve ao agente: a próxima mensagem do cliente é respondida por ele.
     */
    post: operations["release_api_v1_conversations__conversation_id__release_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/conversations/{conversation_id}/close": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Close
     * @description Encerra a conversa, registrando o status anterior na trilha.
     */
    post: operations["close_api_v1_conversations__conversation_id__close_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/conversations/{conversation_id}/reply": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Reply
     * @description Resposta do atendente ao cliente pelo canal; só com a conversa assumida.
     */
    post: operations["reply_api_v1_conversations__conversation_id__reply_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/conversations/{conversation_id}/templates": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Templates
     * @description Modelos de mensagem aprovados na Meta, lidos agora da conta do canal.
     */
    get: operations["list_templates_api_v1_conversations__conversation_id__templates_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/conversations/{conversation_id}/template": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Send Template
     * @description Manda um modelo aprovado com as variáveis preenchidas; só com a conversa assumida.
     *
     *     Vale dentro e fora da janela de 24 horas. Repetir o mesmo `request_id` não manda de novo.
     */
    post: operations["send_template_api_v1_conversations__conversation_id__template_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/data-subjects/{user_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Get Subject
     * @description Quanto de cada tipo de dado existe do titular, sem o conteúdo.
     */
    get: operations["get_subject_api_v1_data_subjects__user_id__get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/data-subjects/{user_id}/export": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /** Export Subject */
    post: operations["export_subject_api_v1_data_subjects__user_id__export_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/data-subjects/{user_id}/erase": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /** Erase Subject */
    post: operations["erase_subject_api_v1_data_subjects__user_id__erase_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/data-subjects/inventory": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Get Subjects
     * @description Consulta de vários ids da mesma pessoa, cada um com as próprias contagens.
     */
    post: operations["get_subjects_api_v1_data_subjects_inventory_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/data-subject-requests": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Requests
     * @description Últimos 100 pedidos, depois de apagar os arquivos de exportação vencidos.
     */
    get: operations["list_requests_api_v1_data_subject_requests_get"];
    put?: never;
    /**
     * Create Request
     * @description Um pedido para todos os ids da mesma pessoa.
     */
    post: operations["create_request_api_v1_data_subject_requests_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/data-subject-requests/{request_id}/retry": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Retry Request
     * @description Refaz o pedido que falhou ou a exportação vencida, sem digitar o id de novo.
     */
    post: operations["retry_request_api_v1_data_subject_requests__request_id__retry_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/data-subject-requests/{request_id}/receipt": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Receipt
     * @description Comprovante da exclusão; pedido de outro autor responde como inexistente.
     */
    get: operations["receipt_api_v1_data_subject_requests__request_id__receipt_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/data-subject-requests/{request_id}/download": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Download
     * @description Baixa a exportação; pedido de outro autor responde como inexistente.
     */
    get: operations["download_api_v1_data_subject_requests__request_id__download_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/me/data": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** My Inventory */
    get: operations["my_inventory_api_v1_me_data_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/me/data/export": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /** My Export */
    post: operations["my_export_api_v1_me_data_export_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/me/data/erase": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /** My Erase */
    post: operations["my_erase_api_v1_me_data_erase_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/me/data/requests": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** My Requests */
    get: operations["my_requests_api_v1_me_data_requests_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/me/data/requests/{request_id}/retry": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * My Retry
     * @description Refaz um pedido da própria pessoa; o id é o da sessão dela.
     */
    post: operations["my_retry_api_v1_me_data_requests__request_id__retry_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/me/data/requests/{request_id}/receipt": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * My Receipt
     * @description Comprovante da exclusão que a própria pessoa pediu.
     */
    get: operations["my_receipt_api_v1_me_data_requests__request_id__receipt_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/me/data/requests/{request_id}/download": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * My Download
     * @description Baixa a exportação que o próprio usuário pediu; a de outro responde como inexistente.
     */
    get: operations["my_download_api_v1_me_data_requests__request_id__download_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/runs/{run_id}/feedback": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Rate Run
     * @description Avalia a resposta como boa ou ruim; mandar de novo troca a avaliação anterior.
     */
    post: operations["rate_run_api_v1_runs__run_id__feedback_post"];
    /**
     * Undo Rating
     * @description Desfaz a própria avaliação.
     */
    delete: operations["undo_rating_api_v1_runs__run_id__feedback_delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/guardrails/simulate": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Simulate Guardrails
     * @description O que cada regra faria com o texto, sem chamar o agente nem gravar o texto.
     *
     *     A trilha de auditoria leva só o ponto de entrada e se houve chamada de modelo.
     */
    post: operations["simulate_guardrails_api_v1_configs__config_id__guardrails_simulate_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/runs/{run_id}/block-review": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    /**
     * Review Block
     * @description Marca o bloqueio como certo ou indevido; o indevido pode virar caso de teste.
     *
     *     Quem revisa precisa poder ler a conversa: sem ela o veredito seria um palpite. Quem
     *     decidiu e quando ficam na trilha de auditoria.
     */
    put: operations["review_block_api_v1_configs__config_id__runs__run_id__block_review_put"];
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/instance-guardrails": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Get Floor
     * @description Piso atual; a tabela tem no máximo uma linha, sempre com id 1.
     */
    get: operations["get_floor_api_v1_instance_guardrails_get"];
    /**
     * Put Floor
     * @description Grava ou tira o piso, com o antes e o depois na trilha de auditoria.
     */
    put: operations["put_floor_api_v1_instance_guardrails_put"];
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/instance/health": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Instance Health
     * @description Situação de cada parte e a última vez em que ela funcionou.
     */
    get: operations["instance_health_api_v1_instance_health_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/instance/setup": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Instance Setup
     * @description O que já foi feito e o que falta na implantação.
     */
    get: operations["instance_setup_api_v1_instance_setup_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/instance/budget": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** Read Instance Budget */
    get: operations["read_instance_budget_api_v1_instance_budget_get"];
    /**
     * Update Instance Budget
     * @description Troca ou tira o teto da instância, com o antes e o depois na trilha de auditoria.
     */
    put: operations["update_instance_budget_api_v1_instance_budget_put"];
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/queue": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Get Queue
     * @description Contagem por status e os jobs recentes da fila durável do Agno.
     */
    get: operations["get_queue_api_v1_queue_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/queue/jobs/{job_id}/requeue": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Requeue Job
     * @description Põe de volta na fila um job que falhou ou foi cancelado.
     */
    post: operations["requeue_job_api_v1_queue_jobs__job_id__requeue_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/eval-cases": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** List Cases */
    get: operations["list_cases_api_v1_configs__config_id__eval_cases_get"];
    put?: never;
    /**
     * Create Case
     * @description Cria o caso no fim da suíte, respeitando o teto de casos e o nome único.
     */
    post: operations["create_case_api_v1_configs__config_id__eval_cases_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/eval-cases/suggestion": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Suggest Case
     * @description Caso a partir de uma conversa real ou de um link de teste.
     *
     *     O formulário abre preenchido e nada é gravado.
     */
    get: operations["suggest_case_api_v1_configs__config_id__eval_cases_suggestion_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/eval-cases/suggestions": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Suggest Cases
     * @description Sugestões em lote das conversas recentes (ADR-0038); nada é gravado.
     */
    get: operations["suggest_cases_api_v1_configs__config_id__eval_cases_suggestions_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/eval-cases/export": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Export Cases
     * @description Suíte em CSV (ADR-0043), no formato que a importação lê.
     */
    get: operations["export_cases_api_v1_configs__config_id__eval_cases_export_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/eval-cases/import": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Import Cases
     * @description Tudo ou nada: com qualquer linha errada nada é gravado (ADR-0043).
     *
     *     Síncrona: o banco é síncrono e rodava no event loop, travando a API num arquivo
     *     grande (Fase 49). O FastAPI leva a rota para o threadpool.
     */
    post: operations["import_cases_api_v1_configs__config_id__eval_cases_import_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/eval-cases/{case_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    /** Update Case */
    put: operations["update_case_api_v1_configs__config_id__eval_cases__case_id__put"];
    post?: never;
    /** Delete Case */
    delete: operations["delete_case_api_v1_configs__config_id__eval_cases__case_id__delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/eval-runs": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** List Runs */
    get: operations["list_runs_api_v1_configs__config_id__eval_runs_get"];
    put?: never;
    /**
     * Start Run
     * @description Enfileira a execução da suíte e responde 202; os casos rodam em background.
     */
    post: operations["start_run_api_v1_configs__config_id__eval_runs_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/eval-runs/{run_id}/cases/{case_id}/retry": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Start Case Retry
     * @description Enfileira um caso reprovado no rascunho sem substituir o resultado da suíte.
     */
    post: operations["start_case_retry_api_v1_configs__config_id__eval_runs__run_id__cases__case_id__retry_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/eval-runs/compare": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Compare Runs
     * @description Caso a caso entre duas execuções; tipicamente a vigente (base) e o rascunho (target).
     */
    get: operations["compare_runs_api_v1_configs__config_id__eval_runs_compare_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/eval-runs/{run_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** Get Run */
    get: operations["get_run_api_v1_configs__config_id__eval_runs__run_id__get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/eval-schedule": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Read Schedule
     * @description `null` quando a suíte não tem agendamento: é o estado normal, não um erro.
     */
    get: operations["read_schedule_api_v1_configs__config_id__eval_schedule_get"];
    /**
     * Save Schedule
     * @description Cria ou troca o agendamento da suíte e calcula o próximo horário.
     */
    put: operations["save_schedule_api_v1_configs__config_id__eval_schedule_put"];
    post?: never;
    /** Delete Schedule */
    delete: operations["delete_schedule_api_v1_configs__config_id__eval_schedule_delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/eval-schedule/webhook": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    /**
     * Save Webhook
     * @description Cadastra ou troca o webhook; o segredo novo é devolvido uma vez só.
     */
    put: operations["save_webhook_api_v1_configs__config_id__eval_schedule_webhook_put"];
    post?: never;
    /**
     * Delete Webhook
     * @description Tira o webhook do agendamento; o agendamento continua.
     */
    delete: operations["delete_webhook_api_v1_configs__config_id__eval_schedule_webhook_delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/eval-schedule/webhook/test": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Test Webhook
     * @description Manda um suite.test, uma tentativa só, para conferir a integração.
     */
    post: operations["test_webhook_api_v1_configs__config_id__eval_schedule_webhook_test_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/eval-settings": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** Read Eval Settings */
    get: operations["read_eval_settings_api_v1_configs__config_id__eval_settings_get"];
    /** Update Settings */
    put: operations["update_settings_api_v1_configs__config_id__eval_settings_put"];
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/eval-status": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Suite Status
     * @description Estado da suíte de cada config que já rodou: para a lista de agentes e times.
     */
    get: operations["list_suite_status_api_v1_eval_status_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/eval-tools": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Suite Tools
     * @description Ferramentas que a suíte executa de verdade; sem alvo, no rascunho ou na vigente.
     */
    get: operations["suite_tools_api_v1_configs__config_id__eval_tools_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/eval-model-comparisons": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** List Comparisons */
    get: operations["list_comparisons_api_v1_configs__config_id__eval_model_comparisons_get"];
    put?: never;
    /**
     * Start Comparison
     * @description Roda a suíte uma vez por modelo, em background, sem mexer no rascunho (ADR-0064).
     */
    post: operations["start_comparison_api_v1_configs__config_id__eval_model_comparisons_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/eval-model-comparisons/{comparison_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** Get Comparison */
    get: operations["get_comparison_api_v1_configs__config_id__eval_model_comparisons__comparison_id__get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/integrations": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** List Integrations */
    get: operations["list_integrations_api_v1_integrations_get"];
    put?: never;
    /**
     * Issue
     * @description Cria a integração com o acesso escolhido e a primeira credencial, mostrada uma vez.
     */
    post: operations["issue_api_v1_integrations_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/integrations/{integration_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    /**
     * Update Access
     * @description Muda nome e acesso da integração; vale para as credenciais já emitidas.
     */
    put: operations["update_access_api_v1_integrations__integration_id__put"];
    post?: never;
    /**
     * Revoke
     * @description Revoga a integração e todas as credenciais; revogar de novo não muda nada.
     */
    delete: operations["revoke_api_v1_integrations__integration_id__delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/integrations/{integration_id}/credentials": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Renew
     * @description Emite outra credencial da mesma integração; a anterior vale até o fim da sobreposição.
     */
    post: operations["renew_api_v1_integrations__integration_id__credentials_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/integrations/{integration_id}/credentials/{credential_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    post?: never;
    /**
     * Revoke Credential
     * @description Revoga uma credencial só; a integração continua e pode ser renovada.
     */
    delete: operations["revoke_credential_api_v1_integrations__integration_id__credentials__credential_id__delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/integrations/kit/address": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Api Address
     * @description Endereço que o integrador chama e se a API responde nele.
     *
     *     A conferência sai do próprio servidor: rede que não deixa a máquina chamar o próprio
     *     endereço público aparece como `unreachable` mesmo funcionando de fora.
     */
    get: operations["api_address_api_v1_integrations_kit_address_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/integrations/{integration_id}/test": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Test Call
     * @description Chama o recurso escolhido como o integrador chamaria, com uma credencial de 5 minutos.
     *
     *     A credencial nasce, é usada e é revogada aqui dentro: nem a resposta nem o navegador a
     *     veem. O run é de verdade: conta no consumo e no orçamento da integração.
     */
    post: operations["test_call_api_v1_integrations__integration_id__test_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/integrations/{integration_id}/webhook": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    /**
     * Save Webhook
     * @description Grava a URL e os eventos do webhook; o segredo de assinatura é devolvido uma vez.
     */
    put: operations["save_webhook_api_v1_integrations__integration_id__webhook_put"];
    post?: never;
    /**
     * Delete Webhook
     * @description Tira o webhook e descarta as entregas que ainda não saíram.
     */
    delete: operations["delete_webhook_api_v1_integrations__integration_id__webhook_delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/integrations/{integration_id}/webhook/test": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Test Webhook
     * @description Manda um webhook.test, uma tentativa só, e mostra a resposta do destino.
     */
    post: operations["test_webhook_api_v1_integrations__integration_id__webhook_test_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/key-rotation": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Rotation Status
     * @description Quantos tokens e segredos ainda dependem das chaves anteriores.
     */
    get: operations["rotation_status_api_v1_key_rotation_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/dependencies": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Get Base Dependencies
     * @description Agentes com a base vinculada na versão ativa, no rascunho ou no canário.
     */
    get: operations["get_base_dependencies_api_v1_knowledge_bases__base_id__dependencies_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/embedders": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Embedders
     * @description Embedders conhecidos, se têm chave na instância e qual é o padrão.
     */
    get: operations["list_embedders_api_v1_knowledge_bases_embedders_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/fields": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Get Field Values
     * @description Campos e todos os valores dos documentos prontos da base, os que o filtro aceita.
     */
    get: operations["get_field_values_api_v1_knowledge_bases__base_id__fields_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/cross-encoders": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Cross Encoders
     * @description Cross-encoders por provedor, com os modelos e o preço de cada busca.
     */
    get: operations["list_cross_encoders_api_v1_knowledge_bases_cross_encoders_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** List Bases */
    get: operations["list_bases_api_v1_knowledge_bases_get"];
    put?: never;
    /**
     * Create Base
     * @description Cria a base com o embedder escolhido, que fica fixo: trocar exigiria reindexar.
     */
    post: operations["create_base_api_v1_knowledge_bases_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** Get Base */
    get: operations["get_base_api_v1_knowledge_bases__base_id__get"];
    /**
     * Update Base
     * @description Altera nome, descrição, corte e estratégia; o corte novo vale para o que entrar depois.
     */
    put: operations["update_base_api_v1_knowledge_bases__base_id__put"];
    post?: never;
    /**
     * Delete Base
     * @description Remove a base; recusa com 409 enquanto algum agente ou time usa ela.
     */
    delete: operations["delete_base_api_v1_knowledge_bases__base_id__delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/gaps": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Gaps
     * @description Perguntas sem resposta do período, das mais repetidas às menos; só para quem cura a base.
     */
    get: operations["list_gaps_api_v1_knowledge_bases__base_id__gaps_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/gaps/{group_key}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    post?: never;
    /**
     * Dismiss Gap
     * @description Tira o grupo da lista; se a pergunta voltar a ficar sem resposta, ele reaparece.
     */
    delete: operations["dismiss_gap_api_v1_knowledge_bases__base_id__gaps__group_key__delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/search": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Search
     * @description Trechos que o agente receberia para a pergunta, sem rodar o agente.
     */
    post: operations["search_api_v1_knowledge_bases__base_id__search_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/search/compare": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Compare Search
     * @description A mesma pergunta com a estratégia da base e com a busca simples, lado a lado.
     */
    post: operations["compare_search_api_v1_knowledge_bases__base_id__search_compare_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/chunk-preview": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Chunk Preview
     * @description Trechos que um texto ou conteúdo daria com o corte escolhido, sem embedding (ADR-0029).
     */
    post: operations["chunk_preview_api_v1_knowledge_bases__base_id__chunk_preview_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/reprocess": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Reprocess Base
     * @description Reindexa o conteúdo da base com o corte atual; o embedding é cobrado de novo.
     */
    post: operations["reprocess_base_api_v1_knowledge_bases__base_id__reprocess_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/connectors": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** List Connectors */
    get: operations["list_connectors_api_v1_knowledge_bases__base_id__connectors_get"];
    put?: never;
    /**
     * Create Connector
     * @description Cadastra o conector com a credencial cifrada e o próximo horário de sincronização.
     */
    post: operations["create_connector_api_v1_knowledge_bases__base_id__connectors_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/connectors/{connector_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    /** Update Connector */
    put: operations["update_connector_api_v1_knowledge_bases__base_id__connectors__connector_id__put"];
    post?: never;
    /**
     * Delete Connector
     * @description Os conteúdos do conector saem com ele, e os trechos antes.
     */
    delete: operations["delete_connector_api_v1_knowledge_bases__base_id__connectors__connector_id__delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/connectors/{connector_id}/test": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Test Connector
     * @description Lista a origem sem baixar nada: confere credencial, caminho e o que entraria.
     */
    post: operations["test_connector_api_v1_knowledge_bases__base_id__connectors__connector_id__test_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/connectors/{connector_id}/webhook": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Create Webhook
     * @description Gera o segredo do webhook da origem; trocar invalida o anterior (ADR-0039).
     */
    post: operations["create_webhook_api_v1_knowledge_bases__base_id__connectors__connector_id__webhook_post"];
    /**
     * Delete Webhook
     * @description Desliga o webhook da origem: a rota pública passa a responder 404.
     */
    delete: operations["delete_webhook_api_v1_knowledge_bases__base_id__connectors__connector_id__webhook_delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/connectors/{connector_id}/sync": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Sync Connector
     * @description Marca o conector como em sincronização e dispara a sincronização em background.
     */
    post: operations["sync_connector_api_v1_knowledge_bases__base_id__connectors__connector_id__sync_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/contents": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** List Contents */
    get: operations["list_contents_api_v1_knowledge_bases__base_id__contents_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/contents/{content_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** Get Content */
    get: operations["get_content_api_v1_knowledge_bases__base_id__contents__content_id__get"];
    put?: never;
    post?: never;
    /**
     * Delete Content
     * @description Apaga os trechos do vetor e depois o registro do conteúdo.
     */
    delete: operations["delete_content_api_v1_knowledge_bases__base_id__contents__content_id__delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/contents/file": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Upload File
     * @description Recebe o arquivo, guarda o original para reprocessar e manda para a ingestão.
     */
    post: operations["upload_file_api_v1_knowledge_bases__base_id__contents_file_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/contents/url": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Add Url
     * @description Cadastra uma URL para baixar e indexar, com reindexação opcional no intervalo.
     */
    post: operations["add_url_api_v1_knowledge_bases__base_id__contents_url_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/contents/text": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Add Text
     * @description Indexa um texto colado, guardando o original para reprocessar.
     */
    post: operations["add_text_api_v1_knowledge_bases__base_id__contents_text_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/contents/{content_id}/fields": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    /**
     * Update Fields
     * @description Campos do documento (ADR-0033): grava e atualiza os trechos já indexados, sem embedar.
     */
    put: operations["update_fields_api_v1_knowledge_bases__base_id__contents__content_id__fields_put"];
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/contents/{content_id}/schedule": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    /**
     * Update Schedule
     * @description Intervalo de reindexação de uma URL; vazio desliga.
     */
    put: operations["update_schedule_api_v1_knowledge_bases__base_id__contents__content_id__schedule_put"];
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/knowledge-bases/{base_id}/contents/{content_id}/refresh": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Refresh Content
     * @description Baixa a URL agora; só reindexa se o conteúdo mudou.
     */
    post: operations["refresh_content_api_v1_knowledge_bases__base_id__contents__content_id__refresh_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/models/prices": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Prices
     * @description Dólar por milhão de tokens, com os ajustes de MODEL_PRICES (ADR-0021).
     */
    get: operations["list_prices_api_v1_models_prices_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/models/shutdowns": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Shutdowns
     * @description Modelos com data de desligamento no provedor, e o substituto que ele indica (ADR-0068).
     */
    get: operations["list_shutdowns_api_v1_models_shutdowns_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/models/price-table": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Price Table
     * @description Preço que o custo estimado usa em cada modelo, com os que estão em uso sem preço.
     */
    get: operations["list_price_table_api_v1_models_price_table_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/models/capabilities": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Capabilities
     * @description O que cada modelo aceita; muda só com deploy, por isso o cache longo e público.
     */
    get: operations["list_capabilities_api_v1_models_capabilities_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/models/availability": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Availability
     * @description Modelo com a chave do provedor no ambiente (UX-03): sem ela o run falha na hora.
     */
    get: operations["list_availability_api_v1_models_availability_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/linter": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Run Linter
     * @description Avisos sobre as instruções e, no time, sobre os membros que o líder escolhe.
     */
    post: operations["run_linter_api_v1_linter_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/mcp-servers": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** List Servers */
    get: operations["list_servers_api_v1_mcp_servers_get"];
    put?: never;
    /** Create Server */
    post: operations["create_server_api_v1_mcp_servers_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/mcp-servers/{server_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** Get Server */
    get: operations["get_server_api_v1_mcp_servers__server_id__get"];
    /** Update Server */
    put: operations["update_server_api_v1_mcp_servers__server_id__put"];
    post?: never;
    /** Delete Server */
    delete: operations["delete_server_api_v1_mcp_servers__server_id__delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/mcp-servers/{server_id}/discover": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Discover
     * @description Testa a conexão e salva o retrato das tools do servidor.
     *
     *     Liberado para quem edita agentes (não só owner): não muda URL nem
     *     credencial, só atualiza a lista de tools que o painel oferece.
     */
    post: operations["discover_api_v1_mcp_servers__server_id__discover_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/mcp-servers/{server_id}/tool-impact": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** Tool Impact */
    get: operations["tool_impact_api_v1_mcp_servers__server_id__tool_impact_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/mcp-servers/{server_id}/tool-review-approvers": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** Tool Review Approvers */
    get: operations["tool_review_approvers_api_v1_mcp_servers__server_id__tool_review_approvers_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/mcp-servers/{server_id}/tool-review-history": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** Tool Review History */
    get: operations["tool_review_history_api_v1_mcp_servers__server_id__tool_review_history_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/mcp-servers/{server_id}/approve-tool-change": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /** Approve Tool Change */
    post: operations["approve_tool_change_api_v1_mcp_servers__server_id__approve_tool_change_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/memories": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Agent Memories
     * @description Memórias que o agente ou time guardou, de todos os usuários ou de um só.
     */
    get: operations["list_agent_memories_api_v1_configs__config_id__memories_get"];
    put?: never;
    post?: never;
    /**
     * Forget User
     * @description Pedido de exclusão: tudo o que este agente guardou sobre o usuário.
     */
    delete: operations["forget_user_api_v1_configs__config_id__memories_delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/memories/{memory_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    post?: never;
    /**
     * Delete Agent Memory
     * @description Apaga uma memória, só se ela pertence a este agente ou time.
     */
    delete: operations["delete_agent_memory_api_v1_configs__config_id__memories__memory_id__delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/me/memories": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List My Memories
     * @description Memórias do próprio usuário em todos os agentes e times, com o nome de cada um.
     */
    get: operations["list_my_memories_api_v1_me_memories_get"];
    put?: never;
    post?: never;
    /**
     * Forget Me
     * @description Apaga todas as memórias do próprio usuário.
     */
    delete: operations["forget_me_api_v1_me_memories_delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/me/memories/{memory_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    post?: never;
    /**
     * Delete My Memory
     * @description Apaga uma memória do próprio usuário; a de outro responde como inexistente.
     */
    delete: operations["delete_my_memory_api_v1_me_memories__memory_id__delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/metrics/summary": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** Get Summary */
    get: operations["get_summary_api_v1_metrics_summary_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/metrics/by-agent": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Get By Agent
     * @description Execuções principais, etapas e custo de modelos por recurso.
     */
    get: operations["get_by_agent_api_v1_metrics_by_agent_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/metrics/timeseries": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** Get Timeseries */
    get: operations["get_timeseries_api_v1_metrics_timeseries_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/metrics/reconciliation": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** Get Reconciliation */
    get: operations["get_reconciliation_api_v1_metrics_reconciliation_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/metrics/comparison": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Compare Periods
     * @description Compara janelas adjacentes de mesma duração, com o mesmo corte intradiário.
     */
    get: operations["compare_periods_api_v1_metrics_comparison_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/metrics/day-runs": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Day Runs
     * @description Falhas de execução da data. Fora do owner, só aparecem as próprias.
     */
    get: operations["day_runs_api_v1_metrics_day_runs_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/metrics/costs": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Analytics Costs
     * @description Consumo e cobertura de preço por origem, recurso, modelo e versão.
     */
    get: operations["analytics_costs_api_v1_metrics_costs_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/metrics/costs/export": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Export Costs
     * @description Exporta os filtros de custo da tela, sem identidade de usuários.
     */
    get: operations["export_costs_api_v1_metrics_costs_export_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/operations/failed-runs": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Failed Runs
     * @description Erros recentes de execuções reais. Quem não é owner vê somente as próprias.
     *
     *     A etapa que derrubou o workflow fica de fora: a falha do workflow já está na lista.
     */
    get: operations["failed_runs_api_v1_operations_failed_runs_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/operations/failed-syncs": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Failed Syncs
     * @description Conectores cuja sincronização mais recente falhou.
     */
    get: operations["failed_syncs_api_v1_operations_failed_syncs_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/operations/failed-channels": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Failed Channels
     * @description Canais com envios recusados nas últimas 24 horas e nenhum aceito depois.
     */
    get: operations["failed_channels_api_v1_operations_failed_channels_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/operations/stopped-suites": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Stopped Suites
     * @description Suítes agendadas paradas à espera do aceite de ferramentas reais (ADR-0064).
     */
    get: operations["stopped_suites_api_v1_operations_stopped_suites_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/operations/otlp-queue": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Otlp Queue Health
     * @description Indicadores do destino configurado e total de pendências de outros destinos.
     */
    get: operations["otlp_queue_health_api_v1_operations_otlp_queue_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/results": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Get Results
     * @description Volume, custo, satisfação, atendimento e temas do período, por recurso e no total.
     */
    get: operations["get_results_api_v1_results_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/results/export": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Export Results
     * @description Os mesmos números em CSV, uma linha por recurso e a do total no fim.
     */
    get: operations["export_results_api_v1_results_export_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/metrics": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Get Metrics
     * @description Latência, taxa de erro e bloqueios por regra do agente no período.
     */
    get: operations["get_metrics_api_v1_configs__config_id__metrics_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/runs": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Runs
     * @description Execuções paginadas do config; quem não é owner vê o usuário mascarado.
     */
    get: operations["list_runs_api_v1_configs__config_id__runs_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/runs/{run_id}/metrics": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Get Run Comparison Metrics
     * @description Tempo e custo de uma execução específica, para quem a iniciou ou o owner.
     */
    get: operations["get_run_comparison_metrics_api_v1_configs__config_id__runs__run_id__metrics_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/sessions/{session_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Get Session Detail
     * @description Turnos da conversa, do mais novo ao mais antigo; quem não é owner vê só os próprios.
     */
    get: operations["get_session_detail_api_v1_sessions__session_id__get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/share-links": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Links
     * @description Links do recurso, do mais novo ao mais antigo, sem o endereço.
     */
    get: operations["list_links_api_v1_configs__config_id__share_links_get"];
    put?: never;
    /**
     * Create Link
     * @description Cria o link de uma versão fixa. O endereço com o segredo só existe nesta resposta.
     */
    post: operations["create_link_api_v1_configs__config_id__share_links_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/share-links/preview": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Preview Link
     * @description Ferramentas que o visitante alcançaria nesta versão, para o aceite antes de criar.
     */
    get: operations["preview_link_api_v1_configs__config_id__share_links_preview_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/share-links/{link_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    post?: never;
    /**
     * Revoke Link
     * @description Revoga na hora. As conversas e os comentários continuam para a equipe.
     */
    delete: operations["revoke_link_api_v1_configs__config_id__share_links__link_id__delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/configs/{config_id}/share-links/{link_id}/turns": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Turns
     * @description Mensagens dos visitantes com o comentário de cada uma, da mais nova à mais antiga.
     *
     *     O visitante foi avisado de que a equipe lê; dado pessoal sai mascarado.
     */
    get: operations["list_turns_api_v1_configs__config_id__share_links__link_id__turns_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/templates": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** List Templates */
    get: operations["list_templates_api_v1_templates_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/templates/{key}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Create From Template
     * @description Cria o agente com o exemplo como rascunho; publicar fica com quem testa.
     */
    post: operations["create_from_template_api_v1_templates__key__post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/runs/{run_id}/trace": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Get Run Trace
     * @description Árvore de execução do run para o painel; 404 com o tracing desligado.
     */
    get: operations["get_run_trace_api_v1_runs__run_id__trace_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/runs/{run_id}/reviews": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Get Run Reviews
     * @description Decisões humanas do run do workflow (ADR-0028), na ordem em que aconteceram.
     *
     *     O antes e depois da edição é conteúdo da conversa: mesma regra do trace, só o
     *     dono do run ou o owner.
     */
    get: operations["get_run_reviews_api_v1_runs__run_id__reviews_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/usage/rollup": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Get Rollup
     * @description Consumo do mês por agente, com o embedding das buscas em base à parte.
     */
    get: operations["get_rollup_api_v1_usage_rollup_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/usage/export": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Export Usage
     * @description Consumo do mês por dia, agente e modelo, sem o id de quem usou (COM-06).
     */
    get: operations["export_usage_api_v1_usage_export_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/users/invites": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Invites
     * @description Convites que ainda não viraram conta, inclusive os vencidos, sem o link.
     */
    get: operations["list_invites_api_v1_users_invites_get"];
    put?: never;
    /**
     * Create Invite
     * @description Convida por link de uso único, válido por 72 horas; a pessoa define a própria senha.
     */
    post: operations["create_invite_api_v1_users_invites_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/users/invites/{invite_id}/resend": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Resend Invite
     * @description Link novo por mais 72 horas; o anterior deixa de valer.
     */
    post: operations["resend_invite_api_v1_users_invites__invite_id__resend_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/users/invites/{invite_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    post?: never;
    /**
     * Cancel Invite
     * @description Cancela o convite: o link deixa de valer e o assento volta.
     */
    delete: operations["cancel_invite_api_v1_users_invites__invite_id__delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/users/{user_id}/sessions": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List User Sessions
     * @description Onde a conta de alguém está aberta.
     */
    get: operations["list_user_sessions_api_v1_users__user_id__sessions_get"];
    put?: never;
    post?: never;
    /**
     * End User Sessions
     * @description Encerra tudo da conta, inclusive tokens de antes de existir a lista de sessões.
     */
    delete: operations["end_user_sessions_api_v1_users__user_id__sessions_delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/users/{user_id}/sessions/{session_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    post?: never;
    /**
     * End User Session
     * @description Encerra uma sessão da conta de alguém.
     */
    delete: operations["end_user_session_api_v1_users__user_id__sessions__session_id__delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/users": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /** List Users */
    get: operations["list_users_api_v1_users_get"];
    put?: never;
    /**
     * Create User
     * @description Cria usuário com senha provisória, que precisa ser trocada no primeiro acesso.
     */
    post: operations["create_user_api_v1_users_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/users/{user_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    post?: never;
    /**
     * Delete User
     * @description Remove uma conta desativada; de quem já pediu a exclusão, o id sai da trilha.
     */
    delete: operations["delete_user_api_v1_users__user_id__delete"];
    options?: never;
    head?: never;
    /**
     * Update User
     * @description Troca papel ou ativa e desativa; a mudança corta as sessões abertas do usuário.
     */
    patch: operations["update_user_api_v1_users__user_id__patch"];
    trace?: never;
  };
  "/api/v1/users/{user_id}/password": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Reset Password
     * @description Owner define senha nova para o usuário e corta as sessões abertas dele.
     */
    post: operations["reset_password_api_v1_users__user_id__password_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/me": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Me
     * @description Quem está logado. Token de integração não tem usuário: volta só o sub.
     */
    get: operations["me_api_v1_me_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/me/password": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Change Own Password
     * @description Troca pela própria pessoa. Corta as outras sessões e devolve o token novo.
     */
    post: operations["change_own_password_api_v1_me_password_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/me/sessions": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * List Own Sessions
     * @description Onde a própria conta está aberta (ADR-0058).
     */
    get: operations["list_own_sessions_api_v1_me_sessions_get"];
    put?: never;
    post?: never;
    /**
     * End Other Sessions
     * @description Encerra todas as outras sessões da pessoa e mantém a desta requisição.
     */
    delete: operations["end_other_sessions_api_v1_me_sessions_delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/me/sessions/{session_id}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    post?: never;
    /**
     * End Own Session
     * @description Encerra uma sessão da própria pessoa.
     */
    delete: operations["end_own_session_api_v1_me_sessions__session_id__delete"];
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/auth/login": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Login
     * @description Login por e-mail e senha, com limite por IP e por e-mail e registro na trilha.
     */
    post: operations["login_api_v1_auth_login_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/auth/password/forgot": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Forgot Password
     * @description Manda o link de redefinição. Responde igual, e no mesmo tempo, exista ou não a conta.
     */
    post: operations["forgot_password_api_v1_auth_password_forgot_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/auth/password/reset": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Reset Password With Token
     * @description Troca a senha pelo link do e-mail e corta as sessões abertas antes da troca.
     */
    post: operations["reset_password_with_token_api_v1_auth_password_reset_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/auth/invite/accept": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Accept Invite
     * @description Cria a conta do convite com a senha escolhida pela pessoa, que já sai com a sessão.
     */
    post: operations["accept_invite_api_v1_auth_invite_accept_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/auth/session/renew": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Renew Session
     * @description Troca o token perto do vencimento; antes disso só marca o último uso (ADR-0058).
     *
     *     Fica em `/auth`, que o proxy genérico do painel recusa: o token novo nunca chega ao
     *     JavaScript da página.
     */
    post: operations["renew_session_api_v1_auth_session_renew_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/auth/logout": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Logout
     * @description Encerra a sessão: o RevocationMiddleware passa a recusar os tokens dela até expirarem.
     */
    post: operations["logout_api_v1_auth_logout_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/auth/users": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Create User
     * @description Cria usuário com senha provisória, que precisa ser trocada no primeiro acesso.
     */
    post: operations["create_user_api_v1_auth_users_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/auth/oidc": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Oidc Info
     * @description O que a tela de login mostra; público, sem nada do provedor além do rótulo.
     */
    get: operations["oidc_info_api_v1_auth_oidc_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/auth/oidc/start": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Oidc Start
     * @description Devolve a URL do provedor, com o state preso ao segredo do navegador.
     */
    post: operations["oidc_start_api_v1_auth_oidc_start_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/auth/oidc/callback": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Oidc Callback
     * @description Fecha o login por SSO: troca o código, confere papel e domínio e emite o token.
     */
    post: operations["oidc_callback_api_v1_auth_oidc_callback_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/v1/auth/instance": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Instance Info
     * @description Nome, logo e cotação da instância; logo fora de data URI cai no padrão.
     */
    get: operations["instance_info_api_v1_auth_instance_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/share/{link_id}/open": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Open Link
     * @description Troca o segredo do link, e a senha quando há, por um visitante novo.
     */
    post: operations["open_link_share__link_id__open_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/share/{link_id}/conversation": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Read Conversation
     * @description A conversa do próprio visitante, para a página recarregada.
     */
    get: operations["read_conversation_share__link_id__conversation_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/share/{link_id}/messages": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Send Message
     * @description Responde uma mensagem. A reserva sai antes do run e não volta se ele falhar.
     */
    post: operations["send_message_share__link_id__messages_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/share/{link_id}/messages/{run_id}/feedback": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    /**
     * Comment Answer
     * @description Nota e comentário de uma resposta da própria conversa; o novo troca o anterior.
     */
    put: operations["comment_answer_share__link_id__messages__run_id__feedback_put"];
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/widget/{channel_id}/frame": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Open Frame
     * @description Aparência e sites que podem enquadrar, só para uma origem da lista do canal.
     */
    post: operations["open_frame_widget__channel_id__frame_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/widget/{channel_id}/session": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Open Session
     * @description Abre a sessão, anônima ou da pessoa que o site assinou, e fecha a que veio no cabeçalho.
     *
     *     A conversa anônima não passa para a pessoa identificada: num aparelho dividido, ela
     *     levaria a conversa de outra.
     */
    post: operations["open_session_widget__channel_id__session_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/widget/{channel_id}/conversation": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Read Conversation
     * @description A conversa do próprio visitante; a página repete a leitura para ver a resposta.
     */
    get: operations["read_conversation_widget__channel_id__conversation_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/widget/{channel_id}/messages": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Send Message
     * @description Grava a mensagem na fila do canal e responde em segundo plano, como um webhook.
     */
    post: operations["send_message_widget__channel_id__messages_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/widget/{channel_id}/messages/{message_id}/feedback": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    /**
     * Rate Answer
     * @description Nota de uma resposta da própria conversa; a nova troca a anterior.
     */
    put: operations["rate_answer_widget__channel_id__messages__message_id__feedback_put"];
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
}
export type webhooks = Record<string, never>;
export interface components {
  schemas: {
    /** AcceptInviteInput */
    AcceptInviteInput: {
      /** Token */
      token: string;
      /** New Password */
      new_password: string;
    };
    /** AgentAlertLimits */
    AgentAlertLimits: {
      /** Error Rate Percent */
      error_rate_percent: number | null;
      /** P95 Ms */
      p95_ms: number | null;
      /** Min Runs */
      min_runs: number;
      /** Window Minutes */
      window_minutes: number;
      /**
       * Config Id
       * Format: uuid
       */
      config_id: string;
      /** Config Name */
      config_name: string;
      /** Config Kind */
      config_kind: string;
      /** Updated By */
      updated_by: string;
      /**
       * Updated At
       * Format: date-time
       */
      updated_at: string;
    };
    /** AgentBreakdownItem */
    AgentBreakdownItem: {
      /**
       * Cost Events
       * @default 0
       */
      cost_events: number;
      /**
       * Unpriced Events
       * @default 0
       */
      unpriced_events: number;
      /**
       * Agent Config Id
       * Format: uuid
       */
      agent_config_id: string;
      /** Agent Name */
      agent_name: string;
      /**
       * Kind
       * @default agent
       */
      kind: string;
      /**
       * Step Count
       * @default 0
       */
      step_count: number;
      /** Total Runs */
      total_runs: number;
      /** Error Rate */
      error_rate: number;
      /**
       * Blocked Runs
       * @default 0
       */
      blocked_runs: number;
      /** Total Tokens */
      total_tokens: number;
      /** Total Cost */
      total_cost: number | null;
    };
    /** AgentConfigDetail */
    AgentConfigDetail: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      kind: components["schemas"]["ConfigKind"];
      /** Name */
      name: string;
      /** Description */
      description: string;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /**
       * Updated At
       * Format: date-time
       */
      updated_at: string;
      current_version: components["schemas"]["AgentConfigVersionSummary"] | null;
      draft_version: components["schemas"]["AgentConfigVersionSummary"] | null;
      /** Archived At */
      archived_at?: string | null;
      payload: components["schemas"]["ConfigPayload"] | null;
    };
    /** AgentConfigPage */
    AgentConfigPage: {
      /** Items */
      items: components["schemas"]["AgentConfigResponse"][];
      /** Total */
      total: number;
      /** Page */
      page: number;
      /** Page Size */
      page_size: number;
    };
    /** AgentConfigResponse */
    AgentConfigResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      kind: components["schemas"]["ConfigKind"];
      /** Name */
      name: string;
      /** Description */
      description: string;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /**
       * Updated At
       * Format: date-time
       */
      updated_at: string;
      current_version: components["schemas"]["AgentConfigVersionSummary"] | null;
      draft_version: components["schemas"]["AgentConfigVersionSummary"] | null;
      /** Archived At */
      archived_at?: string | null;
    };
    /** AgentConfigVersionDetail */
    AgentConfigVersionDetail: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Version Number */
      version_number: number;
      /** Label */
      label: string | null;
      status: components["schemas"]["ConfigPayloadStatus"];
      /** Author */
      author: string;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /** Name */
      name: string;
      /** Description */
      description: string;
      payload: components["schemas"]["ConfigPayload"];
    };
    /** AgentConfigVersionSummary */
    AgentConfigVersionSummary: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Version Number */
      version_number: number;
      /** Label */
      label: string | null;
      status: components["schemas"]["ConfigPayloadStatus"];
      /** Author */
      author: string;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
    };
    /** AgentDependencies */
    AgentDependencies: {
      /** Teams */
      teams: components["schemas"]["DependencyLink"][];
      /** Workflows */
      workflows: components["schemas"]["DependencyLink"][];
    };
    /** AgentMetricsResponse */
    AgentMetricsResponse: {
      /** Total Runs */
      total_runs: number;
      /** Error Rate */
      error_rate: number;
      /** P50 Ms */
      p50_ms: number | null;
      /** P95 Ms */
      p95_ms: number | null;
      /** Period Days */
      period_days: number;
      /**
       * Blocked Runs
       * @default 0
       */
      blocked_runs: number;
      /**
       * Blocked By
       * @default {}
       */
      blocked_by: {
        [key: string]: number;
      };
      /**
       * Observed Runs
       * @default 0
       */
      observed_runs: number;
      /**
       * Observed By
       * @default {}
       */
      observed_by: {
        [key: string]: number;
      };
    };
    /** AgentRunResponse */
    AgentRunResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /**
       * Agent Config Id
       * Format: uuid
       */
      agent_config_id: string;
      /** User Id */
      user_id: string;
      /** Run Id */
      run_id: string | null;
      /** Status */
      status: string;
      /** Duration Ms */
      duration_ms: number | null;
      /** Error */
      error: string | null;
      /** Error Type */
      error_type?: string | null;
      /** Error Request Id */
      error_request_id?: string | null;
      /** Blocked By */
      blocked_by?: string | null;
      /** Block Review */
      block_review?: ("correct" | "undue") | null;
      /**
       * Reviewable
       * @default false
       */
      reviewable: boolean;
      /** Block Reason */
      block_reason?: string | null;
      /**
       * Observed
       * @default []
       */
      observed: components["schemas"]["ObservedRule"][];
      /**
       * Screened Tools
       * @default []
       */
      screened_tools: components["schemas"]["ScreenedTool"][];
      /** Stop Reason */
      stop_reason?: string | null;
      /** Steps */
      steps?: number | null;
      /** Total Tokens */
      total_tokens?: number | null;
      /** Cost */
      cost?: number | null;
      /**
       * Member Usage
       * @default []
       */
      member_usage: components["schemas"]["MemberUsage"][];
      /**
       * Feedback
       * @default []
       */
      feedback: components["schemas"]["RunFeedbackEntry"][];
      /**
       * Can Rate
       * @default false
       */
      can_rate: boolean;
      /**
       * Sources
       * @default []
       */
      sources: components["schemas"]["RunSourceEntry"][];
      /** Session Id */
      session_id?: string | null;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
    };
    /** AgentTemplate */
    AgentTemplate: {
      /** Key */
      key: string;
      /** Name */
      name: string;
      /** Description */
      description: string;
      /** Model Id */
      model_id: string;
    };
    /** AlertChannels */
    AlertChannels: {
      /**
       * Webhook
       * @default true
       */
      webhook: boolean;
      /** Email */
      email: boolean;
    };
    /** AlertDestinationCreate */
    AlertDestinationCreate: {
      /** Name */
      name: string;
      /**
       * Kind
       * @default webhook
       * @enum {string}
       */
      kind: "webhook" | "email";
      /** Url */
      url?: string | null;
      /** Emails */
      emails?: string[];
      /** Events */
      events: (
        | "budget.warning"
        | "budget.exceeded"
        | "caller_budget.warning"
        | "caller_budget.exceeded"
        | "errors.spike"
        | "latency.high"
        | "channel.failing"
        | "suite.regressed"
        | "suite.failing"
        | "suite.recovered"
        | "data_subject.failed"
        | "data_subject.due"
        | "job.failed"
        | "cost.divergence"
        | "otlp.rejected"
        | "approval.waiting"
        | "conversation.waiting"
        | "integration.expiring"
        | "knowledge.stale"
        | "knowledge.sync_failing"
        | "mcp.changed"
        | "audit_export.failing"
        | "audit_export.recovered"
      )[];
    };
    /** AlertDestinationIssued */
    AlertDestinationIssued: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Name */
      name: string;
      /**
       * Kind
       * @default webhook
       */
      kind: string;
      /** Host */
      host: string;
      /**
       * Emails
       * @default []
       */
      emails: string[];
      /** Events */
      events: (
        | "budget.warning"
        | "budget.exceeded"
        | "caller_budget.warning"
        | "caller_budget.exceeded"
        | "errors.spike"
        | "latency.high"
        | "channel.failing"
        | "suite.regressed"
        | "suite.failing"
        | "suite.recovered"
        | "data_subject.failed"
        | "data_subject.due"
        | "job.failed"
        | "cost.divergence"
        | "otlp.rejected"
        | "approval.waiting"
        | "conversation.waiting"
        | "integration.expiring"
        | "knowledge.stale"
        | "knowledge.sync_failing"
        | "mcp.changed"
        | "audit_export.failing"
        | "audit_export.recovered"
      )[];
      /** Created By */
      created_by: string;
      /** Last Status */
      last_status: string | null;
      /** Last At */
      last_at: string | null;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /** Secret */
      secret: string;
    };
    /** AlertDestinationResponse */
    AlertDestinationResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Name */
      name: string;
      /**
       * Kind
       * @default webhook
       */
      kind: string;
      /** Host */
      host: string;
      /**
       * Emails
       * @default []
       */
      emails: string[];
      /** Events */
      events: (
        | "budget.warning"
        | "budget.exceeded"
        | "caller_budget.warning"
        | "caller_budget.exceeded"
        | "errors.spike"
        | "latency.high"
        | "channel.failing"
        | "suite.regressed"
        | "suite.failing"
        | "suite.recovered"
        | "data_subject.failed"
        | "data_subject.due"
        | "job.failed"
        | "cost.divergence"
        | "otlp.rejected"
        | "approval.waiting"
        | "conversation.waiting"
        | "integration.expiring"
        | "knowledge.stale"
        | "knowledge.sync_failing"
        | "mcp.changed"
        | "audit_export.failing"
        | "audit_export.recovered"
      )[];
      /** Created By */
      created_by: string;
      /** Last Status */
      last_status: string | null;
      /** Last At */
      last_at: string | null;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
    };
    /** AlertDestinationUpdate */
    AlertDestinationUpdate: {
      /** Name */
      name: string;
      /** Events */
      events: (
        | "budget.warning"
        | "budget.exceeded"
        | "caller_budget.warning"
        | "caller_budget.exceeded"
        | "errors.spike"
        | "latency.high"
        | "channel.failing"
        | "suite.regressed"
        | "suite.failing"
        | "suite.recovered"
        | "data_subject.failed"
        | "data_subject.due"
        | "job.failed"
        | "cost.divergence"
        | "otlp.rejected"
        | "approval.waiting"
        | "conversation.waiting"
        | "integration.expiring"
        | "knowledge.stale"
        | "knowledge.sync_failing"
        | "mcp.changed"
        | "audit_export.failing"
        | "audit_export.recovered"
      )[];
    };
    /** AlertLimits */
    AlertLimits: {
      /** Error Rate Percent */
      error_rate_percent: number | null;
      /** P95 Ms */
      p95_ms: number | null;
      /** Min Runs */
      min_runs: number;
      /** Window Minutes */
      window_minutes: number;
    };
    /** AlertLimitsResponse */
    AlertLimitsResponse: {
      instance: components["schemas"]["InstanceAlertLimits"];
      /** Agents */
      agents: components["schemas"]["AgentAlertLimits"][];
    };
    /** AlertTestResult */
    AlertTestResult: {
      /** Status */
      status: string;
      /** Delivered */
      delivered: boolean;
    };
    /** AnalyticsCostRow */
    AnalyticsCostRow: {
      /**
       * Cost Events
       * @default 0
       */
      cost_events: number;
      /**
       * Unpriced Events
       * @default 0
       */
      unpriced_events: number;
      /**
       * Source
       * @enum {string}
       */
      source: "runs" | "evals" | "embeddings";
      /** Config Id */
      config_id: string | null;
      /** Name */
      name: string | null;
      /** Kind */
      kind: ("agent" | "team" | "workflow") | null;
      /** Model */
      model: string;
      /** Version */
      version: number | null;
      /**
       * Billing Origin
       * @enum {string}
       */
      billing_origin:
        | "openai"
        | "azure_openai"
        | "external"
        | "anthropic"
        | "voyage"
        | "rerank_cohere"
        | "rerank_bedrock"
        | "replay"
        | "unknown";
      /** Tokens */
      tokens: number | null;
      /** Total Cost */
      total_cost: number | null;
    };
    /** ApiAddress */
    ApiAddress: {
      /** Base Url */
      base_url: string | null;
      /**
       * Status
       * @enum {string}
       */
      status: "ok" | "unreachable" | "not_configured";
    };
    /** ApprovalItem */
    ApprovalItem: {
      /** Run Id */
      run_id: string;
      /**
       * Agent Id
       * Format: uuid
       */
      agent_id: string;
      /** Agent Name */
      agent_name: string;
      /** Kind */
      kind: string;
      /** Session Id */
      session_id: string | null;
      /** User Id */
      user_id: string;
      /**
       * Requested By
       * @default
       */
      requested_by: string;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /**
       * Can Decide
       * @default true
       */
      can_decide: boolean;
      /** Tools */
      tools: components["schemas"]["PendingTool"][];
      /** Steps */
      steps: components["schemas"]["PendingStep"][];
    };
    /**
     * ApproverPolicy
     * @description Quem decide a aprovação de ferramenta (ADR-0050). O owner decide sempre.
     */
    ApproverPolicy: {
      /** Roles */
      roles?: ("owner" | "editor")[];
      /** User Ids */
      user_ids?: string[];
      /**
       * Block Requester
       * @default false
       */
      block_requester: boolean;
    };
    /** AuditConfig */
    AuditConfig: {
      /** Name */
      name: string;
      /** Kind */
      kind: string;
    };
    /** AuditDestination */
    AuditDestination: {
      /** Host */
      host: string;
      /** Enabled */
      enabled: boolean;
      /**
       * Start
       * @enum {string}
       */
      start: "now" | "beginning";
      /** Start From */
      start_from: string | null;
      /** Last Sent At */
      last_sent_at: string | null;
      /** Last Sent Seq */
      last_sent_seq: number;
      /** Pending Events */
      pending_events: number;
      /** Oldest Pending At */
      oldest_pending_at: string | null;
      /** Failures */
      failures: number;
      /** Last Error */
      last_error: string | null;
      /** Last Error At */
      last_error_at: string | null;
      /** Next Attempt At */
      next_attempt_at: string | null;
      /** Lost Events */
      lost_events: number;
      /** Lost At */
      lost_at: string | null;
    };
    /** AuditDestinationInput */
    AuditDestinationInput: {
      /** Url */
      url: string;
      /** Start */
      start?: ("now" | "beginning") | null;
    };
    /** AuditDestinationSaved */
    AuditDestinationSaved: {
      /** Host */
      host: string;
      /** Enabled */
      enabled: boolean;
      /**
       * Start
       * @enum {string}
       */
      start: "now" | "beginning";
      /** Start From */
      start_from: string | null;
      /** Last Sent At */
      last_sent_at: string | null;
      /** Last Sent Seq */
      last_sent_seq: number;
      /** Pending Events */
      pending_events: number;
      /** Oldest Pending At */
      oldest_pending_at: string | null;
      /** Failures */
      failures: number;
      /** Last Error */
      last_error: string | null;
      /** Last Error At */
      last_error_at: string | null;
      /** Next Attempt At */
      next_attempt_at: string | null;
      /** Lost Events */
      lost_events: number;
      /** Lost At */
      lost_at: string | null;
      /** Secret */
      secret: string;
    };
    /** AuditDestinationStatus */
    AuditDestinationStatus: {
      /** Enabled */
      enabled: boolean;
    };
    /** AuditEventResponse */
    AuditEventResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /** Actor */
      actor: string | null;
      /** Actor Label */
      actor_label: string | null;
      /** Action */
      action: string;
      /** Config Id */
      config_id: string | null;
      /** Params */
      params: {
        [key: string]: unknown;
      } | null;
      /** Status Code */
      status_code: number;
      /** Ip */
      ip: string | null;
      /** Request Id */
      request_id: string | null;
      /** Detail */
      detail: {
        [key: string]: unknown;
      } | null;
    };
    /** AuditPage */
    AuditPage: {
      /** Items */
      items: components["schemas"]["AuditEventResponse"][];
      /** Next Cursor */
      next_cursor: string | null;
      /** Configs */
      configs: {
        [key: string]: components["schemas"]["AuditConfig"];
      };
      /** Versions */
      versions: {
        [key: string]: number;
      };
    };
    /** BlockReviewInput */
    BlockReviewInput: {
      /** Verdict */
      verdict: ("correct" | "undue") | null;
    };
    /** BlockReviewResponse */
    BlockReviewResponse: {
      /** Run Id */
      run_id: string;
      /** Verdict */
      verdict: ("correct" | "undue") | null;
    };
    /**
     * BlockedCheck
     * @description O run precisa ser barrado por guardrail; com `rule`, por essa regra (ADR-0022).
     */
    BlockedCheck: {
      /**
       * @description discriminator enum property added by openapi-typescript
       * @enum {string}
       */
      type: "blocked";
      /** Rule */
      rule?:
        | (
            | "pii_detected"
            | "prompt_injection"
            | "off_topic"
            | "input_too_long"
            | "moderation"
            | "classifier"
            | "output_not_allowed"
            | "output_classifier"
          )
        | null;
    };
    /** Body_import_cases_api_v1_configs__config_id__eval_cases_import_post */
    Body_import_cases_api_v1_configs__config_id__eval_cases_import_post: {
      /** File */
      file: string;
    };
    /** Body_upload_file_api_v1_knowledge_bases__base_id__contents_file_post */
    Body_upload_file_api_v1_knowledge_bases__base_id__contents_file_post: {
      /** File */
      file: string;
      /** Name */
      name?: string | null;
    };
    /** BudgetInput */
    BudgetInput: {
      /** Monthly Usd */
      monthly_usd?: number | null;
      /**
       * Alert Percent
       * @default 80
       */
      alert_percent: number;
      /**
       * Hard Stop
       * @default false
       */
      hard_stop: boolean;
    };
    /** BudgetResponse */
    BudgetResponse: {
      /** Models Without Price */
      models_without_price: string[];
      /** Monthly Usd */
      monthly_usd: number | null;
      /** Alert Percent */
      alert_percent: number;
      /** Hard Stop */
      hard_stop: boolean;
      /** Period */
      period: string;
      /** Spent Usd */
      spent_usd: number;
      /** Percent */
      percent: number | null;
      /** Level */
      level: ("ok" | "warning" | "exceeded") | null;
    };
    /** CallerBudgetInput */
    CallerBudgetInput: {
      /** Monthly Usd */
      monthly_usd: number;
      /**
       * Warn Percent
       * @default 80
       */
      warn_percent: number;
      /**
       * Hard Stop
       * @default false
       */
      hard_stop: boolean;
    };
    /** CallerBudgetResponse */
    CallerBudgetResponse: {
      /** Subject */
      subject: string;
      /** Label */
      label: string;
      /** Kind */
      kind: string;
      /** Monthly Usd */
      monthly_usd: number;
      /** Warn Percent */
      warn_percent: number;
      /** Hard Stop */
      hard_stop: boolean;
      /** Spent Usd */
      spent_usd: number;
      /** Percent */
      percent: number;
      /** Level */
      level: string;
      /**
       * Updated At
       * Format: date-time
       */
      updated_at: string;
    };
    /** CanaryPercent */
    CanaryPercent: {
      /** Percent */
      percent: number;
    };
    /** CanaryStart */
    CanaryStart: {
      /** Version Id */
      version_id?: string | null;
      /** Percent */
      percent: number;
    };
    /** CanaryState */
    CanaryState: {
      /** Active */
      active: boolean;
      /** Percent */
      percent: number | null;
      /** Started At */
      started_at: string | null;
      current: components["schemas"]["VersionStats"] | null;
      canary: components["schemas"]["VersionStats"] | null;
    };
    /** CapabilityFlags */
    CapabilityFlags: {
      /**
       * Extended Thinking
       * @default false
       */
      extended_thinking: boolean;
      /**
       * Structured Output
       * @default false
       */
      structured_output: boolean;
      /**
       * Vision
       * @default false
       */
      vision: boolean;
    };
    /** CaseComparison */
    CaseComparison: {
      /** Case Id */
      case_id: string | null;
      /** Case Name */
      case_name: string;
      /** Base Status */
      base_status: ("passed" | "failed" | "error" | "not_evaluated") | null;
      /** Target Status */
      target_status: ("passed" | "failed" | "error" | "not_evaluated") | null;
      /**
       * Change
       * @enum {string}
       */
      change: "regression" | "fix" | "same" | "new" | "removed";
    };
    /** CaseImportReport */
    CaseImportReport: {
      /** Created */
      created: number;
      /** Dry Run */
      dry_run: boolean;
      /** Rows */
      rows: components["schemas"]["CaseImportRow"][];
    };
    /** CaseImportRow */
    CaseImportRow: {
      /** Line */
      line: number;
      /** Name */
      name: string;
      /** Errors */
      errors: string[];
    };
    /** ChangePasswordInput */
    ChangePasswordInput: {
      /** Current Password */
      current_password: string;
      /** New Password */
      new_password: string;
    };
    /** ChannelInput */
    ChannelInput: {
      /**
       * Kind
       * @enum {string}
       */
      kind: "whatsapp" | "slack" | "web";
      /** Name */
      name: string;
      /**
       * Config Id
       * Format: uuid
       */
      config_id: string;
      /** Credentials */
      credentials?: {
        [key: string]: string;
      };
      /**
       * Enabled
       * @default true
       */
      enabled: boolean;
      /**
       * Handoff Enabled
       * @default true
       */
      handoff_enabled: boolean;
      /** Handoff Keywords */
      handoff_keywords?: string[];
      /**
       * Handoff Message
       * @default Vou te passar para uma pessoa da equipe. Um momento.
       */
      handoff_message: string;
      /**
       * Welcome Message
       * @default Olá! Você está falando com um assistente automático, com inteligência artificial. As mensagens desta conversa são guardadas para o atendimento. Para falar com uma pessoa, peça um atendente. Para encerrar e apagar seus dados, envie SAIR.
       */
      welcome_message: string;
      /** Exit Keywords */
      exit_keywords?: string[];
      /** Person Monthly Usd */
      person_monthly_usd?: number | null;
      /** Transcription Model */
      transcription_model?: string | null;
      /** Business Account Id */
      business_account_id?: string | null;
      web_settings?: components["schemas"]["WebSettings"] | null;
    };
    /** ChannelResponse */
    ChannelResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Kind */
      kind: string;
      /** Name */
      name: string;
      /**
       * Config Id
       * Format: uuid
       */
      config_id: string;
      /** Config Name */
      config_name: string | null;
      /** Enabled */
      enabled: boolean;
      /** Handoff Enabled */
      handoff_enabled: boolean;
      /** Handoff Keywords */
      handoff_keywords: string[];
      /** Handoff Message */
      handoff_message: string;
      /** Welcome Message */
      welcome_message: string;
      /** Exit Keywords */
      exit_keywords: string[];
      /** Person Monthly Usd */
      person_monthly_usd?: number | null;
      /** Transcription Model */
      transcription_model?: string | null;
      /** Business Account Id */
      business_account_id?: string | null;
      /**
       * Warnings
       * @default []
       */
      warnings: string[];
      web_settings?: components["schemas"]["WebSettings"] | null;
      /** Webhook Path */
      webhook_path: string;
      /** Credential Fields */
      credential_fields: string[];
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
    };
    /** ChannelTest */
    ChannelTest: {
      /** Ok */
      ok: boolean;
      /** Detail */
      detail: string;
    };
    /** ChannelUpdate */
    ChannelUpdate: {
      /** Name */
      name: string;
      /**
       * Config Id
       * Format: uuid
       */
      config_id: string;
      /** Enabled */
      enabled: boolean;
      /** Handoff Enabled */
      handoff_enabled: boolean;
      /** Handoff Keywords */
      handoff_keywords: string[];
      /** Handoff Message */
      handoff_message: string;
      /**
       * Welcome Message
       * @default Olá! Você está falando com um assistente automático, com inteligência artificial. As mensagens desta conversa são guardadas para o atendimento. Para falar com uma pessoa, peça um atendente. Para encerrar e apagar seus dados, envie SAIR.
       */
      welcome_message: string;
      /** Exit Keywords */
      exit_keywords?: string[];
      /** Person Monthly Usd */
      person_monthly_usd?: number | null;
      /** Transcription Model */
      transcription_model?: string | null;
      /** Business Account Id */
      business_account_id?: string | null;
      web_settings?: components["schemas"]["WebSettings"] | null;
      /** Credentials */
      credentials?: {
        [key: string]: string;
      } | null;
    };
    /** ChunkPreview */
    ChunkPreview: {
      /** Chunks */
      chunks: string[];
      /** Total */
      total: number;
      /** Chunk Size */
      chunk_size: number;
      chunking: components["schemas"]["ChunkingSettings"];
    };
    /**
     * ChunkPreviewInput
     * @description Texto colado ou um conteúdo da base; a estratégia vazia é a gravada na base.
     */
    ChunkPreviewInput: {
      /** Text */
      text?: string | null;
      /** Content Id */
      content_id?: string | null;
      /** Chunk Size */
      chunk_size?: number | null;
      chunking?: components["schemas"]["ChunkingSettings"] | null;
    };
    /**
     * ChunkingSettings
     * @description Como o conteúdo da base é cortado em trechos (ADR-0029); vale para novas ingestões.
     */
    ChunkingSettings: {
      /**
       * Strategy
       * @default recursive
       * @enum {string}
       */
      strategy: "recursive" | "headings" | "paragraphs" | "fixed";
      /** Overlap */
      overlap?: number | null;
      /**
       * Heading Level
       * @default 2
       */
      heading_level: number;
    };
    /**
     * ClassifierRule
     * @description Classificador por modelo na entrada (ADR-0030): uma chamada por mensagem.
     */
    ClassifierRule: {
      /** Model Id */
      model_id: string;
      /** Checks */
      checks: ("injection" | "toxicity" | "off_topic")[];
      /**
       * Scope
       * @default
       */
      scope: string;
      /**
       * On Failure
       * @default allow
       * @enum {string}
       */
      on_failure: "allow" | "block";
    };
    /** ComparedModel */
    ComparedModel: {
      /** Model Id */
      model_id: string;
      run: components["schemas"]["EvalRunSummary"];
      /** Avg Duration Ms */
      avg_duration_ms: number | null;
    };
    /** ConditionNode */
    ConditionNode: {
      /**
       * @description discriminator enum property added by openapi-typescript
       * @enum {string}
       */
      type: "condition";
      /** Name */
      name: string;
      rule: components["schemas"]["WorkflowRule"];
      /** Steps */
      steps: (
        | components["schemas"]["StepNode"]
        | components["schemas"]["ParallelNode"]
        | components["schemas"]["ConditionNode"]
        | components["schemas"]["LoopNode"]
        | components["schemas"]["RouterNode"]
      )[];
      /** Else Steps */
      else_steps?: (
        | components["schemas"]["StepNode"]
        | components["schemas"]["ParallelNode"]
        | components["schemas"]["ConditionNode"]
        | components["schemas"]["LoopNode"]
        | components["schemas"]["RouterNode"]
      )[];
    };
    /**
     * ConfigKind
     * @enum {string}
     */
    ConfigKind: "agent" | "team" | "workflow";
    /** ConfigPackage */
    ConfigPackage: {
      kind: components["schemas"]["ConfigKind"];
      /** Name */
      name: string;
      /** Description */
      description: string;
      /** Payload */
      payload: {
        [key: string]: unknown;
      };
      /**
       * Format Version
       * @default 1
       * @constant
       */
      format_version: 1;
      /** Mcp Servers */
      mcp_servers?: {
        [key: string]: components["schemas"]["ResourceReference"];
      };
      /** Knowledge Bases */
      knowledge_bases?: {
        [key: string]: components["schemas"]["ResourceReference"];
      };
      /** Configs */
      configs?: {
        [key: string]: components["schemas"]["ExportedConfig"];
      };
    };
    /**
     * ConfigPayload
     * @description Payload JSONB de uma versão de configuração.
     *
     *     schema_version é guardado dentro do payload para permitir migrações
     *     de formato sem alterar a coluna — a lógica de upgrade fica no código,
     *     não no schema do banco.
     *
     *     v1 → v2: `tools: list[str]`, que nunca chegou ao agente, dá lugar a
     *     `mcp_servers`. Versões v1 gravadas são convertidas na leitura.
     */
    ConfigPayload: {
      /**
       * Schema Version
       * @default 2
       * @constant
       */
      schema_version: 2;
      /** Model Id */
      model_id?: string | null;
      instructions?: components["schemas"]["InstructionSections"];
      /** Mcp Servers */
      mcp_servers?: components["schemas"]["McpServerBinding"][];
      /** Knowledge */
      knowledge?: components["schemas"]["KnowledgeBinding"][];
      guardrails?: components["schemas"]["GuardrailSettings"];
      capabilities?: components["schemas"]["CapabilityFlags"];
      conversation?: components["schemas"]["ConversationSettings"];
      memory?: components["schemas"]["MemorySettings"];
      run?: components["schemas"]["RunControls"];
      /** Output Schema */
      output_schema?: {
        [key: string]: unknown;
      } | null;
      /** Metadata */
      metadata?: {
        [key: string]: unknown;
      };
      team?: components["schemas"]["TeamSettings"] | null;
      workflow?: components["schemas"]["WorkflowSettings"] | null;
    };
    /**
     * ConfigPayloadStatus
     * @enum {string}
     */
    ConfigPayloadStatus: "draft" | "published";
    /** ConnectorInput */
    ConnectorInput: {
      /**
       * Kind
       * @enum {string}
       */
      kind: "github" | "s3" | "sharepoint" | "gdrive" | "gcs";
      /** Name */
      name: string;
      /** Settings */
      settings: {
        [key: string]: unknown;
      };
      /** Secret */
      secret?: {
        [key: string]: string;
      } | null;
      /** Sync Every Hours */
      sync_every_hours?: number | null;
    };
    /** ConnectorResponse */
    ConnectorResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /**
       * Base Id
       * Format: uuid
       */
      base_id: string;
      /**
       * Kind
       * @enum {string}
       */
      kind: "github" | "s3" | "sharepoint" | "gdrive" | "gcs";
      /** Name */
      name: string;
      /** Settings */
      settings: {
        [key: string]: unknown;
      };
      /** Has Secret */
      has_secret: boolean;
      /**
       * Has Webhook
       * @default false
       */
      has_webhook: boolean;
      /** Last Status */
      last_status: string;
      /** Last Message */
      last_message: string | null;
      /** Last Summary */
      last_summary: {
        [key: string]: unknown;
      } | null;
      /** Last Sync At */
      last_sync_at: string | null;
      /** Sync Every Hours */
      sync_every_hours: number | null;
      /** Next Sync At */
      next_sync_at: string | null;
      /** Content Count */
      content_count: number;
      /** Created By */
      created_by: string;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
    };
    /** ConnectorTestResult */
    ConnectorTestResult: {
      /** Ok */
      ok: boolean;
      /** Files */
      files: number;
      /** Sample */
      sample: string[];
      /** Error */
      error: string | null;
    };
    /** ConnectorWebhook */
    ConnectorWebhook: {
      /** Secret */
      secret: string;
      /** Url */
      url: string;
      /** Path */
      path: string;
    };
    /** ContentFieldsInput */
    ContentFieldsInput: {
      /** Fields */
      fields?: {
        [key: string]: string;
      } | null;
    };
    /** ContentScheduleInput */
    ContentScheduleInput: {
      /** Refresh Every Hours */
      refresh_every_hours?: number | null;
    };
    /** ConversationDetail */
    ConversationDetail: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /**
       * Channel Id
       * Format: uuid
       */
      channel_id: string;
      /** Channel Name */
      channel_name: string;
      /** Channel Kind */
      channel_kind: string;
      /** User Id */
      user_id: string;
      /** Status */
      status: string;
      /** Assigned To */
      assigned_to: string | null;
      /** Assigned Label */
      assigned_label: string | null;
      /** Handoff Reason */
      handoff_reason: string | null;
      /** Last Message */
      last_message: string | null;
      /**
       * Last Message At
       * Format: date-time
       */
      last_message_at: string;
      /** Messages */
      messages: components["schemas"]["MessageResponse"][];
      /** Free Text Allowed */
      free_text_allowed: boolean;
      /** Window Closes At */
      window_closes_at: string | null;
      /** Templates Available */
      templates_available: boolean;
      /** Visitor Reachable */
      visitor_reachable: boolean;
    };
    /**
     * ConversationSettings
     * @description Conversa longa (ADR-0019): turnos antigos viram resumo acima de um limite de tokens.
     */
    ConversationSettings: {
      /**
       * Compaction
       * @default false
       */
      compaction: boolean;
      /**
       * Compact At Tokens
       * @default 16000
       */
      compact_at_tokens: number;
      /**
       * Keep Recent Runs
       * @default 3
       */
      keep_recent_runs: number;
      /** Summary Instructions */
      summary_instructions?: string | null;
      /**
       * Search History
       * @default true
       */
      search_history: boolean;
      /** Summary Model */
      summary_model?: string | null;
    };
    /** ConversationSummary */
    ConversationSummary: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /**
       * Channel Id
       * Format: uuid
       */
      channel_id: string;
      /** Channel Name */
      channel_name: string;
      /** Channel Kind */
      channel_kind: string;
      /** User Id */
      user_id: string;
      /** Status */
      status: string;
      /** Assigned To */
      assigned_to: string | null;
      /** Assigned Label */
      assigned_label: string | null;
      /** Handoff Reason */
      handoff_reason: string | null;
      /** Last Message */
      last_message: string | null;
      /**
       * Last Message At
       * Format: date-time
       */
      last_message_at: string;
    };
    /** CostCoverage */
    CostCoverage: {
      /**
       * Cost Events
       * @default 0
       */
      cost_events: number;
      /**
       * Unpriced Events
       * @default 0
       */
      unpriced_events: number;
    };
    /** CreateConfigInput */
    CreateConfigInput: {
      /** Name */
      name: string;
      /** Description */
      description: string;
      /** @default agent */
      kind: components["schemas"]["ConfigKind"];
      initial_draft?: components["schemas"]["InitialAgentDraft"] | null;
    };
    /** CreateUserInput */
    CreateUserInput: {
      /**
       * Email
       * Format: email
       */
      email: string;
      /** Password */
      password: string;
      /** @default viewer */
      role: components["schemas"]["UserRole"];
    };
    /** CreatedFromTemplate */
    CreatedFromTemplate: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
    };
    /** CredentialRenewal */
    CredentialRenewal: {
      /**
       * Expires In Days
       * @default 30
       */
      expires_in_days: number;
      /**
       * Overlap Days
       * @default 7
       */
      overlap_days: number;
    };
    /** CredentialResponse */
    CredentialResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /**
       * Status
       * @enum {string}
       */
      status: "active" | "overlap" | "expired" | "revoked";
      /** Created By */
      created_by: string;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /**
       * Expires At
       * Format: date-time
       */
      expires_at: string;
      /** Revoked At */
      revoked_at: string | null;
      /** On Current Key */
      on_current_key: boolean;
    };
    /** CrossEncoderInfo */
    CrossEncoderInfo: {
      /**
       * Provider
       * @enum {string}
       */
      provider: "cohere" | "bedrock";
      /** Models */
      models: string[];
      /** Configured */
      configured: boolean;
      /** Price Per Search */
      price_per_search: {
        [key: string]: number;
      };
    };
    /**
     * CrossEncoderSettings
     * @description Reranker que lê a pergunta e o trecho juntos (ADR-0033); o texto sai para o provedor.
     */
    CrossEncoderSettings: {
      /**
       * Provider
       * @enum {string}
       */
      provider: "cohere" | "bedrock";
      /**
       * Model
       * @default
       */
      model: string;
    };
    /**
     * CustomPiiPattern
     * @description Dado pessoal da empresa (matrícula, contrato, protocolo) pelo formato (ADR-0032).
     *
     *     Sem regex livre: prefixo literal e a faixa de dígitos, montados em regex pelo código.
     */
    CustomPiiPattern: {
      /** Label */
      label: string;
      /**
       * Prefix
       * @default
       */
      prefix: string;
      /** Min Digits */
      min_digits: number;
      /** Max Digits */
      max_digits: number;
    };
    /** DailyMetricsPoint */
    DailyMetricsPoint: {
      /**
       * Cost Events
       * @default 0
       */
      cost_events: number;
      /**
       * Unpriced Events
       * @default 0
       */
      unpriced_events: number;
      /**
       * Date
       * Format: date
       */
      date: string;
      /** Total Runs */
      total_runs: number;
      /** Error Count */
      error_count: number;
      /**
       * Success Count
       * @default 0
       */
      success_count: number;
      /**
       * Blocked Count
       * @default 0
       */
      blocked_count: number;
      /** P50 Ms */
      p50_ms: number | null;
      /** P95 Ms */
      p95_ms: number | null;
      /** Total Tokens */
      total_tokens: number;
      /** Total Cost */
      total_cost: number | null;
    };
    /** DataSubjectRequestResponse */
    DataSubjectRequestResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Kind */
      kind: string;
      /** Subject */
      subject: string | null;
      /** Subject Hash */
      subject_hash: string;
      /** Subjects */
      subjects: components["schemas"]["RequestSubject"][];
      /** Status */
      status: string;
      /** Requested By */
      requested_by: string;
      /** Source */
      source: string;
      /** Due At */
      due_at?: string | null;
      /** Counts */
      counts: {
        [key: string]: unknown;
      } | null;
      /** Error */
      error: string | null;
      /** Expires At */
      expires_at: string | null;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /** Finished At */
      finished_at: string | null;
      /** Retry Of Id */
      retry_of_id?: string | null;
      /** Retried By Id */
      retried_by_id?: string | null;
      /**
       * Can Retry
       * @default false
       */
      can_retry: boolean;
      /** Receipt Sha256 */
      receipt_sha256?: string | null;
    };
    /** DayRun */
    DayRun: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /**
       * Config Id
       * Format: uuid
       */
      config_id: string;
      /** Name */
      name: string;
      /** Kind */
      kind: string;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
    };
    /** DayRuns */
    DayRuns: {
      /** Items */
      items: components["schemas"]["DayRun"][];
      /** Total */
      total: number;
    };
    /** DependencyLink */
    DependencyLink: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Name */
      name: string;
      /** Versions */
      versions?: ("current" | "draft" | "canary")[];
      /**
       * Direct
       * @default true
       */
      direct: boolean;
      /** Via Teams */
      via_teams?: string[];
    };
    /** DraftInput */
    DraftInput: {
      /** Name */
      name: string;
      /** Description */
      description: string;
      payload: components["schemas"]["ConfigPayload"];
      /**
       * Base Version Id
       * @description Versão que o editor carregou: `draft_version.id` ou, sem rascunho, `current_version.id`; `null` se não havia nenhuma. Se outra pessoa salvou depois dela, a API responde 409. Fora do corpo, salva sem conferir.
       */
      base_version_id?: string | null;
    };
    /**
     * EffectiveGuardrails
     * @description Guardrails da versão, o piso da instância e o que vale no run (ADR-0034).
     */
    EffectiveGuardrails: {
      own: components["schemas"]["GuardrailSettings"];
      floor: components["schemas"]["GuardrailSettings"] | null;
      effective: components["schemas"]["GuardrailSettings"];
    };
    /** EmbedderInfo */
    EmbedderInfo: {
      /**
       * Name
       * @enum {string}
       */
      name: "voyage" | "openai";
      /** Model */
      model: string;
      /** Dimensions */
      dimensions: number;
      /** Configured */
      configured: boolean;
      /** Default */
      default: boolean;
    };
    /** EndedSessions */
    EndedSessions: {
      /** Ended */
      ended: number;
    };
    /** EraseInput */
    EraseInput: {
      /** Confirm */
      confirm: string;
    };
    /** EvalCaseInput */
    EvalCaseInput: {
      /** Name */
      name: string;
      /** Input */
      input: string;
      /** Context */
      context?: string[];
      /** Checks */
      checks: (
        | components["schemas"]["TextCheck"]
        | components["schemas"]["ToolsCheck"]
        | components["schemas"]["JudgeCheck"]
        | components["schemas"]["BlockedCheck"]
        | components["schemas"]["StepsCheck"]
        | components["schemas"]["SchemaCheck"]
      )[];
      /** Tool Responses */
      tool_responses?: {
        [key: string]: string;
      };
      /** Source Run Id */
      source_run_id?: string | null;
    };
    /** EvalCaseResponse */
    EvalCaseResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /**
       * Agent Config Id
       * Format: uuid
       */
      agent_config_id: string;
      /** Name */
      name: string;
      /** Input */
      input: string;
      /** Context */
      context: string[];
      /** Checks */
      checks: (
        | components["schemas"]["TextCheck"]
        | components["schemas"]["ToolsCheck"]
        | components["schemas"]["JudgeCheck"]
        | components["schemas"]["BlockedCheck"]
        | components["schemas"]["StepsCheck"]
        | components["schemas"]["SchemaCheck"]
      )[];
      /** Tool Responses */
      tool_responses: {
        [key: string]: string;
      };
      /** Source Run Id */
      source_run_id: string | null;
      /** Position */
      position: number;
      /** Updated By */
      updated_by: string;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /**
       * Updated At
       * Format: date-time
       */
      updated_at: string;
    };
    /**
     * EvalCaseSuggestion
     * @description Caso montado de um run real; nada é gravado até o editor salvar pelo POST de casos.
     */
    EvalCaseSuggestion: {
      /** Name */
      name: string;
      /** Input */
      input: string;
      /** Context */
      context: string[];
      /** Checks */
      checks: (
        | components["schemas"]["TextCheck"]
        | components["schemas"]["ToolsCheck"]
        | components["schemas"]["JudgeCheck"]
        | components["schemas"]["BlockedCheck"]
        | components["schemas"]["StepsCheck"]
        | components["schemas"]["SchemaCheck"]
      )[];
      /** Judge Criteria */
      judge_criteria: string | null;
      /** Source Run Id */
      source_run_id: string;
      /** Notes */
      notes: string[];
    };
    /** EvalComparison */
    EvalComparison: {
      base: components["schemas"]["EvalRunSummary"];
      target: components["schemas"]["EvalRunSummary"];
      /** Cases */
      cases: components["schemas"]["CaseComparison"][];
      /** Regressions */
      regressions: number;
      /** Fixes */
      fixes: number;
    };
    /** EvalResultResponse */
    EvalResultResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Case Id */
      case_id: string | null;
      /** Case Name */
      case_name: string;
      /** Position */
      position: number;
      /**
       * Status
       * @enum {string}
       */
      status: "passed" | "failed" | "error" | "not_evaluated";
      /** Checks */
      checks: {
        [key: string]: unknown;
      }[];
      /** Output */
      output: string | null;
      /** Tools Called */
      tools_called: string[];
      /** Duration Ms */
      duration_ms: number | null;
      /** Error */
      error: string | null;
      /** Session Id */
      session_id: string | null;
    };
    /** EvalRunCreate */
    EvalRunCreate: {
      /** Version Id */
      version_id?: string | null;
      /** Target */
      target?: ("draft" | "current") | null;
      /** Judge Model */
      judge_model?: string | null;
    };
    /** EvalRunDetail */
    EvalRunDetail: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /**
       * Agent Config Id
       * Format: uuid
       */
      agent_config_id: string;
      /**
       * Version Id
       * Format: uuid
       */
      version_id: string;
      /** Version Number */
      version_number: number;
      /** Version Status */
      version_status: string;
      /**
       * Status
       * @enum {string}
       */
      status: "queued" | "running" | "completed" | "failed";
      /** Total */
      total: number;
      /** Passed */
      passed: number;
      /** Failed */
      failed: number;
      /** Not Evaluated */
      not_evaluated: number;
      /** Error */
      error: string | null;
      /** Judge Model */
      judge_model: string | null;
      /** Total Tokens */
      total_tokens: number;
      /** Cost */
      cost: number | null;
      /** Started By */
      started_by: string;
      /**
       * Trigger
       * @enum {string}
       */
      trigger: "manual" | "integration" | "schedule";
      /** Target */
      target: ("draft" | "current") | null;
      /**
       * Verdict
       * @enum {string}
       */
      verdict: "pending" | "passed" | "failed";
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /** Started At */
      started_at: string | null;
      /** Finished At */
      finished_at: string | null;
      /** Content Expired At */
      content_expired_at?: string | null;
      /** Model Id */
      model_id?: string | null;
      /** Results */
      results: components["schemas"]["EvalResultResponse"][];
    };
    /** EvalRunSummary */
    EvalRunSummary: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /**
       * Agent Config Id
       * Format: uuid
       */
      agent_config_id: string;
      /**
       * Version Id
       * Format: uuid
       */
      version_id: string;
      /** Version Number */
      version_number: number;
      /** Version Status */
      version_status: string;
      /**
       * Status
       * @enum {string}
       */
      status: "queued" | "running" | "completed" | "failed";
      /** Total */
      total: number;
      /** Passed */
      passed: number;
      /** Failed */
      failed: number;
      /** Not Evaluated */
      not_evaluated: number;
      /** Error */
      error: string | null;
      /** Judge Model */
      judge_model: string | null;
      /** Total Tokens */
      total_tokens: number;
      /** Cost */
      cost: number | null;
      /** Started By */
      started_by: string;
      /**
       * Trigger
       * @enum {string}
       */
      trigger: "manual" | "integration" | "schedule";
      /** Target */
      target: ("draft" | "current") | null;
      /**
       * Verdict
       * @enum {string}
       */
      verdict: "pending" | "passed" | "failed";
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /** Started At */
      started_at: string | null;
      /** Finished At */
      finished_at: string | null;
      /** Content Expired At */
      content_expired_at?: string | null;
      /** Model Id */
      model_id?: string | null;
    };
    /** EvalScheduleInput */
    EvalScheduleInput: {
      /** Cron Expr */
      cron_expr: string;
      /**
       * Timezone
       * @default America/Sao_Paulo
       */
      timezone: string;
      /**
       * Target
       * @default current
       * @enum {string}
       */
      target: "draft" | "current";
      /** Judge Model */
      judge_model?: string | null;
      /**
       * Enabled
       * @default true
       */
      enabled: boolean;
      /** Accept Tools */
      accept_tools?: string[] | null;
    };
    /** EvalScheduleResponse */
    EvalScheduleResponse: {
      /**
       * Agent Config Id
       * Format: uuid
       */
      agent_config_id: string;
      /** Cron Expr */
      cron_expr: string;
      /** Timezone */
      timezone: string;
      /**
       * Target
       * @enum {string}
       */
      target: "draft" | "current";
      /** Judge Model */
      judge_model: string | null;
      /** Enabled */
      enabled: boolean;
      /** Next Run At */
      next_run_at: string | null;
      /** Last Attempt At */
      last_attempt_at: string | null;
      /** Last Run Id */
      last_run_id: string | null;
      /** Last Error */
      last_error: string | null;
      /** Accepted Tools */
      accepted_tools: string[] | null;
      /** Accepted By */
      accepted_by: string | null;
      /** Accepted At */
      accepted_at: string | null;
      /** Pending Tools */
      pending_tools: string[];
      /** Blocked At */
      blocked_at: string | null;
      /** Webhook Host */
      webhook_host: string | null;
      /** Webhook Last Status */
      webhook_last_status: string | null;
      /** Webhook Last At */
      webhook_last_at: string | null;
      /** Updated By */
      updated_by: string;
      /**
       * Updated At
       * Format: date-time
       */
      updated_at: string;
    };
    /** EvalSettings */
    EvalSettings: {
      /** Require Passing Evals */
      require_passing_evals: boolean;
      /** Draft Version Id */
      draft_version_id: string | null;
      draft_run: components["schemas"]["EvalRunSummary"] | null;
      /** Can Publish */
      can_publish: boolean;
      /** Reason */
      reason: string | null;
    };
    /** EvalSettingsInput */
    EvalSettingsInput: {
      /** Require Passing Evals */
      require_passing_evals: boolean;
    };
    /** EvalSuiteStatus */
    EvalSuiteStatus: {
      /**
       * Config Id
       * Format: uuid
       */
      config_id: string;
      /**
       * State
       * @enum {string}
       */
      state: "running" | "passing" | "failing" | "regressed";
      last_run: components["schemas"]["EvalRunSummary"];
      /** Previous Run Id */
      previous_run_id: string | null;
      /** Regressions */
      regressions: number;
    };
    /** ExportedConfig */
    ExportedConfig: {
      kind: components["schemas"]["ConfigKind"];
      /** Name */
      name: string;
      /** Description */
      description: string;
      /** Payload */
      payload: {
        [key: string]: unknown;
      };
    };
    /** FailedChannel */
    FailedChannel: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Name */
      name: string;
      /** Failures */
      failures: number;
      /** Last Error */
      last_error: string | null;
      /**
       * Last Failure At
       * Format: date-time
       */
      last_failure_at: string;
    };
    /** FailedRun */
    FailedRun: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /**
       * Config Id
       * Format: uuid
       */
      config_id: string;
      /** Name */
      name: string;
      /** Kind */
      kind: string;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
    };
    /** FailedSync */
    FailedSync: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /**
       * Base Id
       * Format: uuid
       */
      base_id: string;
      /** Base Name */
      base_name: string;
      /** Name */
      name: string;
      /** Last Sync At */
      last_sync_at: string | null;
    };
    /** FeedbackInput */
    FeedbackInput: {
      /**
       * Rating
       * @enum {string}
       */
      rating: "good" | "bad";
      /**
       * Reason
       * @description Só com nota ruim
       */
      reason?: ("incorrect" | "incomplete" | "off_topic" | "tone" | "slow" | "other") | null;
      /** Comment */
      comment?: string | null;
    };
    /** FeedbackResult */
    FeedbackResult: {
      /** Run Id */
      run_id: string;
      /**
       * Rating
       * @enum {string}
       */
      rating: "good" | "bad";
    };
    /** ForgotPasswordInput */
    ForgotPasswordInput: {
      /**
       * Email
       * Format: email
       */
      email: string;
    };
    /** GlobalMetricsSummary */
    GlobalMetricsSummary: {
      /**
       * Cost Events
       * @default 0
       */
      cost_events: number;
      /**
       * Unpriced Events
       * @default 0
       */
      unpriced_events: number;
      /** Total Runs */
      total_runs: number;
      /** Error Rate */
      error_rate: number;
      /**
       * Blocked Runs
       * @default 0
       */
      blocked_runs: number;
      /**
       * Blocked By
       * @default {}
       */
      blocked_by: {
        [key: string]: number;
      };
      /**
       * Observed Runs
       * @default 0
       */
      observed_runs: number;
      /**
       * Observed By
       * @default {}
       */
      observed_by: {
        [key: string]: number;
      };
      /** P50 Ms */
      p50_ms: number | null;
      /** P95 Ms */
      p95_ms: number | null;
      /** Total Tokens */
      total_tokens: number;
      /** Total Cost */
      total_cost: number | null;
      /**
       * Embedding Tokens
       * @default 0
       */
      embedding_tokens: number;
      /** Embedding Cost */
      embedding_cost?: number | null;
      /**
       * Eval Tokens
       * @default 0
       */
      eval_tokens: number;
      /** Eval Cost */
      eval_cost?: number | null;
      /** Period Days */
      period_days: number;
      /**
       * Start
       * Format: date
       */
      start: string;
      /**
       * End
       * Format: date
       */
      end: string;
      /**
       * Latency Samples
       * @default 0
       */
      latency_samples: number;
      /**
       * @default {
       *       "cost_events": 0,
       *       "unpriced_events": 0
       *     }
       */
      embedding_coverage: components["schemas"]["CostCoverage"];
      /**
       * @default {
       *       "cost_events": 0,
       *       "unpriced_events": 0
       *     }
       */
      eval_coverage: components["schemas"]["CostCoverage"];
    };
    /**
     * GuardrailSettings
     * @description Regras de entrada do agente (ADR-0013). Tudo desligado por padrão.
     */
    GuardrailSettings: {
      pii?: components["schemas"]["PiiRule"];
      /**
       * Prompt Injection
       * @default false
       */
      prompt_injection: boolean;
      /** Injection Extra Terms */
      injection_extra_terms?: string[];
      /** Blocked Topics */
      blocked_topics?: string[];
      /** Max Input Chars */
      max_input_chars?: number | null;
      /**
       * Moderation
       * @default false
       */
      moderation: boolean;
      /**
       * Moderation On Failure
       * @default allow
       * @enum {string}
       */
      moderation_on_failure: "allow" | "block";
      classifier?: components["schemas"]["ClassifierRule"] | null;
      tool_results?: components["schemas"]["ToolResultScreening"] | null;
      output?: components["schemas"]["OutputRule"];
      /**
       * Blocked Message
       * @default Não posso ajudar com essa mensagem por aqui.
       */
      blocked_message: string;
      /** Observe */
      observe?: (
        | "input_too_long"
        | "prompt_injection"
        | "off_topic"
        | "classifier"
        | "moderation"
        | "output_not_allowed"
        | "output_classifier"
      )[];
    };
    /** HTTPValidationError */
    HTTPValidationError: {
      /** Detail */
      detail?: components["schemas"]["ValidationError"][];
    };
    /** IdentityKey */
    IdentityKey: {
      /** Identity Key */
      identity_key: string;
    };
    /**
     * ImportResult
     * @description O que a importação cria, aproveita e deixa de fora.
     */
    ImportResult: {
      /** Configs */
      configs: components["schemas"]["ImportedConfig"][];
      /** Warnings */
      warnings: string[];
      /** Errors */
      errors?: string[];
    };
    /** ImportedConfig */
    ImportedConfig: {
      kind: components["schemas"]["ConfigKind"];
      /** Name */
      name: string;
      /** Created */
      created: boolean;
      /** Id */
      id?: string | null;
    };
    /** InitialAgentDraft */
    InitialAgentDraft: {
      /** Model Id */
      model_id: string;
      /**
       * Persona
       * @default
       */
      persona: string;
      /**
       * Objective
       * @default
       */
      objective: string;
    };
    /** InstanceAlertLimits */
    InstanceAlertLimits: {
      /** Error Rate Percent */
      error_rate_percent: number | null;
      /** P95 Ms */
      p95_ms: number | null;
      /** Min Runs */
      min_runs: number;
      /** Window Minutes */
      window_minutes: number;
      /** Is Default */
      is_default: boolean;
      /** Updated By */
      updated_by?: string | null;
      /** Updated At */
      updated_at?: string | null;
    };
    /** InstanceBudgetInput */
    InstanceBudgetInput: {
      /** Monthly Usd */
      monthly_usd?: number | null;
      /**
       * Hard Stop
       * @default false
       */
      hard_stop: boolean;
    };
    /** InstanceBudgetResponse */
    InstanceBudgetResponse: {
      /** Monthly Usd */
      monthly_usd: number | null;
      /** Hard Stop */
      hard_stop: boolean;
      /** Period */
      period: string;
      /** Spent Usd */
      spent_usd: number;
      /** Daily Average Usd */
      daily_average_usd: number;
      /** Forecast Usd */
      forecast_usd: number;
      /** Percent */
      percent: number | null;
      /** Level */
      level: ("ok" | "warning" | "exceeded") | null;
      /** Models Without Price */
      models_without_price: string[];
    };
    /** InstanceGuardrailsInput */
    InstanceGuardrailsInput: {
      settings: components["schemas"]["GuardrailSettings"] | null;
    };
    /** InstanceGuardrailsResponse */
    InstanceGuardrailsResponse: {
      settings: components["schemas"]["GuardrailSettings"] | null;
      /** Updated By */
      updated_by?: string | null;
      /** Updated At */
      updated_at?: string | null;
    };
    /** InstanceHealth */
    InstanceHealth: {
      /** Version */
      version: string;
      /** Migration */
      migration: string | null;
      /**
       * Checked At
       * Format: date-time
       */
      checked_at: string;
      /** Parts */
      parts: components["schemas"]["InstancePart"][];
    };
    /**
     * InstanceInfo
     * @description Marca e moeda da instância, públicas para a tela de login (COM-12, UX-08).
     */
    InstanceInfo: {
      /** App Name */
      app_name: string;
      /** App Logo */
      app_logo: string | null;
      /** Brl Per Usd */
      brl_per_usd: number | null;
    };
    /** InstancePart */
    InstancePart: {
      /**
       * Key
       * @enum {string}
       */
      key:
        | "database"
        | "poller"
        | "ingest_worker"
        | "retention"
        | "backup"
        | "queue"
        | "channels"
        | "audit_export"
        | "models";
      /**
       * Status
       * @enum {string}
       */
      status: "ok" | "attention" | "failing" | "off";
      /** Message */
      message: string;
      /** Last Ok At */
      last_ok_at: string | null;
    };
    /** InstructionSections */
    InstructionSections: {
      /**
       * Persona
       * @default
       */
      persona: string;
      /**
       * Situation
       * @default
       */
      situation: string;
      /**
       * Tone
       * @default
       */
      tone: string;
      /**
       * Objective
       * @default
       */
      objective: string;
      /**
       * Guardrails
       * @default
       */
      guardrails: string;
    };
    /** IntegrationInput */
    IntegrationInput: {
      /** Name */
      name: string;
      /** Agent Ids */
      agent_ids?: string[];
      /** Team Ids */
      team_ids?: string[];
      /** Workflow Ids */
      workflow_ids?: string[];
      /** Eval Ids */
      eval_ids?: string[];
      /**
       * Data Subjects
       * @default false
       */
      data_subjects: boolean;
      /** Person Monthly Usd */
      person_monthly_usd?: number | null;
      /**
       * Expires In Days
       * @default 30
       */
      expires_in_days: number;
    };
    /** IntegrationResponse */
    IntegrationResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Name */
      name: string;
      /** Agent Ids */
      agent_ids: string[];
      /** Team Ids */
      team_ids: string[];
      /** Workflow Ids */
      workflow_ids: string[];
      /** Eval Ids */
      eval_ids: string[];
      /**
       * Data Subjects
       * @default false
       */
      data_subjects: boolean;
      /** Person Monthly Usd */
      person_monthly_usd?: number | null;
      /** Created By */
      created_by: string;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /**
       * Expires At
       * Format: date-time
       */
      expires_at: string;
      /** Revoked At */
      revoked_at: string | null;
      /** On Current Key */
      on_current_key: boolean;
      /** Credentials */
      credentials: components["schemas"]["CredentialResponse"][];
      webhook?: components["schemas"]["OutboundWebhook"] | null;
    };
    /** IntegrationUpdate */
    IntegrationUpdate: {
      /** Name */
      name: string;
      /** Agent Ids */
      agent_ids?: string[];
      /** Team Ids */
      team_ids?: string[];
      /** Workflow Ids */
      workflow_ids?: string[];
      /** Eval Ids */
      eval_ids?: string[];
      /**
       * Data Subjects
       * @default false
       */
      data_subjects: boolean;
      /** Person Monthly Usd */
      person_monthly_usd?: number | null;
    };
    /** InviteInput */
    InviteInput: {
      /**
       * Email
       * Format: email
       */
      email: string;
      /** @default viewer */
      role: components["schemas"]["UserRole"];
    };
    /** InviteLinkResponse */
    InviteLinkResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Email */
      email: string;
      role: components["schemas"]["UserRole"];
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /**
       * Expires At
       * Format: date-time
       */
      expires_at: string;
      /** Expired */
      expired: boolean;
      /** Email Sent */
      email_sent: boolean;
      /** Link */
      link: string | null;
    };
    /** InviteResponse */
    InviteResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Email */
      email: string;
      role: components["schemas"]["UserRole"];
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /**
       * Expires At
       * Format: date-time
       */
      expires_at: string;
      /** Expired */
      expired: boolean;
    };
    /**
     * IssuedIntegration
     * @description Integração com o token da credencial recém-emitida.
     */
    IssuedIntegration: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Name */
      name: string;
      /** Agent Ids */
      agent_ids: string[];
      /** Team Ids */
      team_ids: string[];
      /** Workflow Ids */
      workflow_ids: string[];
      /** Eval Ids */
      eval_ids: string[];
      /**
       * Data Subjects
       * @default false
       */
      data_subjects: boolean;
      /** Person Monthly Usd */
      person_monthly_usd?: number | null;
      /** Created By */
      created_by: string;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /**
       * Expires At
       * Format: date-time
       */
      expires_at: string;
      /** Revoked At */
      revoked_at: string | null;
      /** On Current Key */
      on_current_key: boolean;
      /** Credentials */
      credentials: components["schemas"]["CredentialResponse"][];
      webhook?: components["schemas"]["OutboundWebhook"] | null;
      /** Token */
      token: string;
      /** Mcp Url */
      mcp_url: string | null;
      /** Resources */
      resources: components["schemas"]["IssuedResource"][];
    };
    /** IssuedResource */
    IssuedResource: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Name */
      name: string;
      /** Description */
      description: string;
    };
    /**
     * JudgeCheck
     * @description Critério avaliado por um modelo juiz (AgentAsJudgeEval do Agno).
     */
    JudgeCheck: {
      /**
       * @description discriminator enum property added by openapi-typescript
       * @enum {string}
       */
      type: "judge";
      /** Criteria */
      criteria: string;
      /**
       * Mode
       * @default binary
       * @enum {string}
       */
      mode: "binary" | "numeric";
      /**
       * Threshold
       * @default 7
       */
      threshold: number;
      /**
       * Repeat
       * @default 1
       */
      repeat: number;
    };
    /** JwtRotation */
    JwtRotation: {
      /** Current Kid */
      current_kid: string | null;
      /** Previous Kid */
      previous_kid: string | null;
      /** Tokens On Previous */
      tokens_on_previous: number;
      /** Tokens Without Kid */
      tokens_without_kid: number;
    };
    /** KeyRotationStatus */
    KeyRotationStatus: {
      jwt: components["schemas"]["JwtRotation"];
      secrets: components["schemas"]["SecretsRotation"];
      /** Done */
      done: boolean;
    };
    /** KnowledgeBaseCreate */
    KnowledgeBaseCreate: {
      /** Name */
      name: string;
      /**
       * Description
       * @description Usada pelo agente para decidir quando buscar
       * @default
       */
      description: string;
      /**
       * Chunk Size
       * @description Vale para novas ingestões
       * @default 2000
       */
      chunk_size: number;
      retrieval?: components["schemas"]["RetrievalSettings"] | null;
      chunking?: components["schemas"]["ChunkingSettings"] | null;
      /** Stale After Days */
      stale_after_days?: number | null;
      /**
       * Slug
       * @description Nome da tool de busca; não muda depois
       */
      slug: string;
      /**
       * Embedder
       * @description Vazio usa KNOWLEDGE_DEFAULT_EMBEDDER; não muda depois
       */
      embedder?: ("voyage" | "openai") | null;
    };
    /** KnowledgeBaseResponse */
    KnowledgeBaseResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Name */
      name: string;
      /** Slug */
      slug: string;
      /** Description */
      description: string;
      /** Embedder */
      embedder: string;
      /** Embedder Model */
      embedder_model: string;
      /** Dimensions */
      dimensions: number;
      /** Chunk Size */
      chunk_size: number;
      retrieval: components["schemas"]["RetrievalSettings"];
      chunking: components["schemas"]["ChunkingSettings"];
      /** Stale After Days */
      stale_after_days?: number | null;
      /**
       * Embedding Tokens
       * @default 0
       */
      embedding_tokens: number;
      /** Embedding Cost */
      embedding_cost?: number | null;
      /** Updated By */
      updated_by: string;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /**
       * Updated At
       * Format: date-time
       */
      updated_at: string;
    };
    /** KnowledgeBaseUpdate */
    KnowledgeBaseUpdate: {
      /** Name */
      name: string;
      /**
       * Description
       * @description Usada pelo agente para decidir quando buscar
       * @default
       */
      description: string;
      /**
       * Chunk Size
       * @description Vale para novas ingestões
       * @default 2000
       */
      chunk_size: number;
      retrieval?: components["schemas"]["RetrievalSettings"] | null;
      chunking?: components["schemas"]["ChunkingSettings"] | null;
      /** Stale After Days */
      stale_after_days?: number | null;
    };
    /**
     * KnowledgeBinding
     * @description Base de conhecimento que o agente consulta (ADR-0012). A base em si não é versionada.
     */
    KnowledgeBinding: {
      /**
       * Base Id
       * Format: uuid
       */
      base_id: string;
      /**
       * Max Results
       * @default 5
       */
      max_results: number;
    };
    /** KnowledgeContentResponse */
    KnowledgeContentResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /**
       * Base Id
       * Format: uuid
       */
      base_id: string;
      /** Name */
      name: string;
      /**
       * Source Type
       * @enum {string}
       */
      source_type: "file" | "url" | "text" | "connector";
      /** Source */
      source: string;
      /** Extension */
      extension: string;
      /** Size Bytes */
      size_bytes: number;
      /**
       * Status
       * @enum {string}
       */
      status: "processing" | "completed" | "failed";
      /** Status Message */
      status_message: string | null;
      /** Chunk Count */
      chunk_count: number;
      /**
       * Suspect Chunks
       * @default 0
       */
      suspect_chunks: number;
      /** Created By */
      created_by: string;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /**
       * Updated At
       * Format: date-time
       */
      updated_at: string;
      /** Connector Id */
      connector_id?: string | null;
      /** External Path */
      external_path?: string | null;
      /** Refresh Every Hours */
      refresh_every_hours?: number | null;
      /** Next Refresh At */
      next_refresh_at?: string | null;
      /** Fields */
      fields?: {
        [key: string]: string;
      } | null;
      /**
       * Queued
       * @default false
       */
      queued: boolean;
    };
    /**
     * KnowledgeGapGroup
     * @description Perguntas parecidas que a base não respondeu, sem dado pessoal (ADR-0054).
     */
    KnowledgeGapGroup: {
      /** Group Key */
      group_key: string;
      /** Question */
      question: string;
      /** Times */
      times: number;
      /** Conversations */
      conversations: number;
      /**
       * First Seen At
       * Format: date-time
       */
      first_seen_at: string;
      /**
       * Last Seen At
       * Format: date-time
       */
      last_seen_at: string;
    };
    /** LintWarning */
    LintWarning: {
      /** Section */
      section: string;
      /** Code */
      code: string;
      /** Message */
      message: string;
    };
    /** LoginInput */
    LoginInput: {
      /**
       * Email
       * Format: email
       */
      email: string;
      /** Password */
      password: string;
    };
    /** LoopNode */
    LoopNode: {
      /**
       * @description discriminator enum property added by openapi-typescript
       * @enum {string}
       */
      type: "loop";
      /** Name */
      name: string;
      /** Steps */
      steps: (
        | components["schemas"]["StepNode"]
        | components["schemas"]["ParallelNode"]
        | components["schemas"]["ConditionNode"]
        | components["schemas"]["LoopNode"]
        | components["schemas"]["RouterNode"]
      )[];
      /**
       * Max Iterations
       * @default 3
       */
      max_iterations: number;
      until?: components["schemas"]["WorkflowRule"] | null;
      review?: components["schemas"]["LoopReview"] | null;
    };
    /**
     * LoopReview
     * @description Pausa ao fim de cada volta, menos a última (ADR-0028).
     *
     *     Aprovar encerra o laço e segue o workflow; recusar pede outra volta com o comentário.
     */
    LoopReview: {
      /**
       * Message
       * @default
       */
      message: string;
      /** Timeout Hours */
      timeout_hours?: number | null;
    };
    /**
     * McpServerBinding
     * @description Servidor MCP que o agente usa e quais tools dele (ADR-0010).
     */
    McpServerBinding: {
      /**
       * Server Id
       * Format: uuid
       */
      server_id: string;
      /** Tools */
      tools?: string[] | null;
      /** Require Confirmation */
      require_confirmation?: string[];
    };
    /** McpServerInput */
    McpServerInput: {
      /** Name */
      name: string;
      /**
       * Slug
       * @description Prefixo das tools deste servidor
       */
      slug: string;
      /**
       * Url
       * Format: uri
       */
      url: string;
      /**
       * Timeout Seconds
       * @default 30
       */
      timeout_seconds: number;
      /** Headers */
      headers?: {
        [key: string]: string;
      } | null;
    };
    /** McpServerResponse */
    McpServerResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Name */
      name: string;
      /** Slug */
      slug: string;
      /** Url */
      url: string;
      /** Timeout Seconds */
      timeout_seconds: number;
      /** Header Names */
      header_names: string[];
      /** Tools */
      tools: components["schemas"]["McpToolInfo"][] | null;
      /** Tool Changes */
      tool_changes?: components["schemas"]["McpToolChange"][];
      /** Tools Discovered At */
      tools_discovered_at: string | null;
      /** Updated By */
      updated_by: string;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /**
       * Updated At
       * Format: date-time
       */
      updated_at: string;
    };
    /** McpToolApproval */
    McpToolApproval: {
      /** Name */
      name: string;
      /** Revision */
      revision: string;
    };
    /** McpToolChange */
    McpToolChange: {
      /** Name */
      name: string;
      approved: components["schemas"]["McpToolInfo"] | null;
      observed: components["schemas"]["McpToolInfo"];
      /** Revision */
      revision: string;
    };
    /** McpToolImpact */
    McpToolImpact: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Name */
      name: string;
      /** Kind */
      kind: string;
      /** Versions */
      versions: number[];
    };
    /** McpToolInfo */
    McpToolInfo: {
      /** Name */
      name: string;
      /** Description */
      description?: string | null;
      /** Input Schema */
      input_schema?: {
        [key: string]: unknown;
      };
      /** Read Only */
      read_only?: boolean | null;
    };
    /** McpToolReviewApprover */
    McpToolReviewApprover: {
      /** Id */
      id: string;
      /** Email */
      email: string | null;
    };
    /** McpToolReviewPage */
    McpToolReviewPage: {
      /** Items */
      items: components["schemas"]["McpToolReviewRecord"][];
      /** Next Cursor */
      next_cursor: string | null;
    };
    /** McpToolReviewRecord */
    McpToolReviewRecord: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /**
       * Approved At
       * Format: date-time
       */
      approved_at: string;
      /** Approved By */
      approved_by: string;
      /** Approver Email */
      approver_email: string | null;
      before: components["schemas"]["McpToolInfo"] | null;
      after: components["schemas"]["McpToolInfo"];
    };
    /** MeEraseInput */
    MeEraseInput: {
      /** Confirm */
      confirm: string;
    };
    /** MeResponse */
    MeResponse: {
      /** Id */
      id: string;
      /** Email */
      email: string | null;
      role: components["schemas"]["UserRole"] | null;
      /**
       * Scopes
       * @default []
       */
      scopes: string[];
    };
    /** MemberUsage */
    MemberUsage: {
      /** Agent Id */
      agent_id: string | null;
      /** Name */
      name: string;
      /** Runs */
      runs: number;
      /** Input Tokens */
      input_tokens: number;
      /** Output Tokens */
      output_tokens: number;
      /** Total Tokens */
      total_tokens: number;
      /** Cost */
      cost: number | null;
    };
    /** MemoryItem */
    MemoryItem: {
      /** Memory Id */
      memory_id: string;
      /** User Id */
      user_id: string | null;
      /** Agent Id */
      agent_id: string | null;
      /** Agent Name */
      agent_name?: string | null;
      /** Memory */
      memory: string;
      /** Topics */
      topics: string[];
      /** Updated At */
      updated_at: string | null;
    };
    /**
     * MemorySettings
     * @description Memória do usuário entre sessões (ADR-0025): só deste agente, mascarada e com prazo.
     */
    MemorySettings: {
      /**
       * Enabled
       * @default false
       */
      enabled: boolean;
      /** Instructions */
      instructions?: string | null;
      /**
       * Retention Days
       * @default 90
       */
      retention_days: number;
    };
    /** MessageResponse */
    MessageResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Direction */
      direction: string;
      /** Author */
      author: string;
      /** Author Label */
      author_label: string | null;
      /** Text */
      text: string;
      /** Status */
      status: string;
      /** Error */
      error: string | null;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /**
       * From Audio
       * @default false
       */
      from_audio: boolean;
      /** Template */
      template?: string | null;
    };
    /** MessageTemplate */
    MessageTemplate: {
      /** Name */
      name: string;
      /** Language */
      language: string;
      /** Category */
      category: string;
      /** Header */
      header: string | null;
      /** Body */
      body: string;
      /** Footer */
      footer: string | null;
      /** Buttons */
      buttons: string[];
      /** Variables */
      variables: components["schemas"]["TemplateVariable"][];
      /** Unsupported */
      unsupported: string | null;
    };
    /** ModelComparison */
    ModelComparison: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /**
       * Status
       * @enum {string}
       */
      status: "running" | "completed";
      /** Version Number */
      version_number: number;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /** Models */
      models: components["schemas"]["ComparedModel"][];
    };
    /** ModelComparisonCreate */
    ModelComparisonCreate: {
      /** Version Id */
      version_id?: string | null;
      /** Models */
      models: string[];
      /** Judge Model */
      judge_model?: string | null;
    };
    /** ModelPriceRow */
    ModelPriceRow: {
      /** Model Id */
      model_id: string;
      /** Input */
      input: number | null;
      /** Output */
      output: number | null;
      /** Source */
      source: ("table" | "extra_models" | "model_prices") | null;
      /** Priced */
      priced: boolean;
      /** In Use */
      in_use: boolean;
    };
    /** ModelShutdown */
    ModelShutdown: {
      /**
       * Shutdown On
       * Format: date
       */
      shutdown_on: string;
      /** Successor */
      successor: string;
      /** Retired */
      retired: boolean;
    };
    /**
     * ObservedRule
     * @description Regra em observação que teria barrado o run; o motivo só para quem vê a conversa.
     */
    ObservedRule: {
      /** Rule */
      rule: string;
      /** Reason */
      reason?: string | null;
    };
    /** OidcCallback */
    OidcCallback: {
      /** Code */
      code: string;
      /** State */
      state: string;
      /** Browser Key */
      browser_key: string;
    };
    /** OidcInfo */
    OidcInfo: {
      /** Enabled */
      enabled: boolean;
      /** Label */
      label: string;
      /** Password Login */
      password_login: boolean;
    };
    /** OidcStart */
    OidcStart: {
      /** Url */
      url: string;
    };
    /** OidcStartInput */
    OidcStartInput: {
      /** Browser Key */
      browser_key: string;
    };
    /** OtlpQueueHealth */
    OtlpQueueHealth: {
      /**
       * Status
       * @enum {string}
       */
      status: "disabled" | "misconfigured" | "idle" | "pending";
      /**
       * Pending Batches
       * @default 0
       */
      pending_batches: number;
      /**
       * Isolated Batches
       * @default 0
       */
      isolated_batches: number;
      /** Oldest Pending At */
      oldest_pending_at?: string | null;
      /** Oldest Isolated At */
      oldest_isolated_at?: string | null;
      /**
       * Accepted Spans
       * @default 0
       */
      accepted_spans: number;
      /**
       * Rejected Spans
       * @default 0
       */
      rejected_spans: number;
      /**
       * Partial Batches
       * @default 0
       */
      partial_batches: number;
      /**
       * Discarded Batches
       * @default 0
       */
      discarded_batches: number;
      /** Last Delivery At */
      last_delivery_at?: string | null;
    };
    /** OutboundWebhook */
    OutboundWebhook: {
      /** Host */
      host: string;
      /** Events */
      events: string[];
      /** Last Status */
      last_status: string | null;
      /** Last At */
      last_at: string | null;
    };
    /** OutboundWebhookInput */
    OutboundWebhookInput: {
      /** Url */
      url?: string | null;
      /** Events */
      events: ("run.finished" | "run.paused" | "conversation.handed_off")[];
    };
    /**
     * OutputClassifierRule
     * @description Classificador por modelo na resposta (ADR-0034): uma chamada por resposta.
     */
    OutputClassifierRule: {
      /** Model Id */
      model_id: string;
      /** Checks */
      checks: ("toxicity" | "off_topic" | "prompt_leak")[];
      /**
       * Scope
       * @default
       */
      scope: string;
      /**
       * On Failure
       * @default allow
       * @enum {string}
       */
      on_failure: "allow" | "block";
    };
    /**
     * OutputRule
     * @description Validação da resposta antes de o HTTP publicar o texto final.
     */
    OutputRule: {
      /**
       * Pii
       * @default false
       */
      pii: boolean;
      /** Pii Types */
      pii_types?: ("cpf" | "cnpj" | "cartao" | "email" | "telefone")[];
      /** Blocked Terms */
      blocked_terms?: string[];
      classifier?: components["schemas"]["OutputClassifierRule"] | null;
    };
    /** ParallelNode */
    ParallelNode: {
      /**
       * @description discriminator enum property added by openapi-typescript
       * @enum {string}
       */
      type: "parallel";
      /** Name */
      name: string;
      /** Branches */
      branches: components["schemas"]["StepNode"][];
    };
    /** PendingStep */
    PendingStep: {
      /** Step Id */
      step_id: string | null;
      /** Step Name */
      step_name: string | null;
      /**
       * When
       * @enum {string}
       */
      when: "before" | "after" | "loop";
      /** Message */
      message: string | null;
      /** Output */
      output: string | null;
      /**
       * Output Truncated
       * @default false
       */
      output_truncated: boolean;
      /** Timeout At */
      timeout_at: string | null;
      /**
       * Retry Count
       * @default 0
       */
      retry_count: number;
    };
    /** PendingTool */
    PendingTool: {
      /** Tool Call Id */
      tool_call_id: string | null;
      /** Tool Name */
      tool_name: string | null;
      /** Tool Args */
      tool_args: {
        [key: string]: unknown;
      } | null;
      /** Member Name */
      member_name?: string | null;
      /** Tool Execution */
      tool_execution: {
        [key: string]: unknown;
      };
      /**
       * Requirement
       * @default {}
       */
      requirement: {
        [key: string]: unknown;
      };
      /** Timeout At */
      timeout_at?: string | null;
    };
    /** PeriodComparison */
    PeriodComparison: {
      current: components["schemas"]["GlobalMetricsSummary"];
      previous: components["schemas"]["GlobalMetricsSummary"];
      /** Partial Day */
      partial_day: boolean;
    };
    /** PiiRule */
    PiiRule: {
      /**
       * Mode
       * @default off
       * @enum {string}
       */
      mode: "off" | "mask" | "block";
      /** Types */
      types?: ("cpf" | "cnpj" | "cartao" | "email" | "telefone")[];
      /** Custom */
      custom?: components["schemas"]["CustomPiiPattern"][];
    };
    /** PublishInput */
    PublishInput: {
      /**
       * Draft Version Id
       * Format: uuid
       */
      draft_version_id: string;
      /** Current Version Id */
      current_version_id: string | null;
      /** Label */
      label?: string | null;
    };
    /** QueueJob */
    QueueJob: {
      /** Id */
      id: string;
      /** Component Type */
      component_type: string | null;
      /** Component Id */
      component_id: string | null;
      /** Component Name */
      component_name: string | null;
      /** Status */
      status: string | null;
      /** Attempt */
      attempt: number;
      /** Max Attempts */
      max_attempts: number;
      /** Error */
      error: string | null;
      /** User Id */
      user_id: string | null;
      /** Created At */
      created_at: string | null;
      /** Completed At */
      completed_at: string | null;
    };
    /** QueueSummary */
    QueueSummary: {
      /** Durable */
      durable: boolean;
      /** Counts */
      counts: {
        [key: string]: number;
      };
      /** Oldest Queued At */
      oldest_queued_at: string | null;
      /** Jobs */
      jobs: components["schemas"]["QueueJob"][];
    };
    /** Reconciliation */
    Reconciliation: {
      /** Providers */
      providers: string[];
      /** Alert Percent */
      alert_percent: number;
      /** Rows */
      rows: components["schemas"]["ReconciliationRow"][];
    };
    /** ReconciliationRow */
    ReconciliationRow: {
      /**
       * Cost Events
       * @default 0
       */
      cost_events: number;
      /**
       * Unpriced Events
       * @default 0
       */
      unpriced_events: number;
      /** Provider */
      provider: string;
      /**
       * Day
       * Format: date
       */
      day: string;
      /** Reported Usd */
      reported_usd: number;
      /** Estimated Usd */
      estimated_usd: number | null;
      /** Diff Usd */
      diff_usd: number | null;
      /** Diff Percent */
      diff_percent: number | null;
      /** Closed */
      closed: boolean;
      /**
       * Fetched At
       * Format: date-time
       */
      fetched_at: string;
    };
    /** RenewResponse */
    RenewResponse: {
      /** Access Token */
      access_token: string | null;
    };
    /** ReplyInput */
    ReplyInput: {
      /** Text */
      text: string;
    };
    /** ReprocessResult */
    ReprocessResult: {
      /** Queued */
      queued: number;
      /** Needs Upload */
      needs_upload: components["schemas"]["KnowledgeContentResponse"][];
      /** Skipped */
      skipped: number;
    };
    /**
     * RequestSubject
     * @description Um dos ids do pedido, com a própria situação.
     */
    RequestSubject: {
      /** Subject */
      subject: string | null;
      /** Subject Hash */
      subject_hash: string;
      /** Pseudonym */
      pseudonym: string;
      /** Status */
      status: string;
      /** Counts */
      counts: {
        [key: string]: unknown;
      } | null;
      /** Error */
      error: string | null;
      /** Finished At */
      finished_at: string | null;
    };
    /** ResetPasswordInput */
    ResetPasswordInput: {
      /** Password */
      password: string;
    };
    /** ResetWithTokenInput */
    ResetWithTokenInput: {
      /** Token */
      token: string;
      /** New Password */
      new_password: string;
    };
    /**
     * ResourceReference
     * @description Servidor MCP ou base citados no payload: o destino procura pelo slug.
     */
    ResourceReference: {
      /** Slug */
      slug: string;
      /** Name */
      name: string;
    };
    /** ResultItem */
    ResultItem: {
      /** Config Id */
      config_id: string | null;
      /** Name */
      name: string;
      /** Kind */
      kind: string;
      /** Conversations */
      conversations: number;
      /** Runs */
      runs: number;
      /** Cost */
      cost: number | null;
      /** Cost Per Conversation */
      cost_per_conversation: number | null;
      /** Cost Events */
      cost_events: number;
      /** Unpriced Events */
      unpriced_events: number;
      /** Good */
      good: number;
      /** Bad */
      bad: number;
      /** Satisfaction */
      satisfaction: number | null;
      /** Reasons */
      reasons: {
        [key: string]: number;
      };
      /** Team Good */
      team_good: number;
      /** Team Bad */
      team_bad: number;
      /** Channel Conversations */
      channel_conversations: number;
      /** Without Attendant */
      without_attendant: number;
      /** Resolution */
      resolution: number | null;
    };
    /** ResultTopic */
    ResultTopic: {
      /**
       * Base Id
       * Format: uuid
       */
      base_id: string;
      /** Name */
      name: string;
      /** Answers */
      answers: number;
      /** Unanswered */
      unanswered: number;
    };
    /** Results */
    Results: {
      /**
       * Start
       * Format: date
       */
      start: string;
      /**
       * End
       * Format: date
       */
      end: string;
      /** Min For Rate */
      min_for_rate: number;
      total: components["schemas"]["ResultItem"];
      /** Items */
      items: components["schemas"]["ResultItem"][];
      /** Topics */
      topics: components["schemas"]["ResultTopic"][];
    };
    /**
     * RetrievalSettings
     * @description Estratégia de busca da base (ADR-0017): vale para todos os agentes que a usam.
     */
    RetrievalSettings: {
      /**
       * Reranker
       * @default none
       * @enum {string}
       */
      reranker: "none" | "mmr" | "recency";
      /**
       * Mmr Lambda
       * @default 0.5
       */
      mmr_lambda: number;
      /**
       * Recency Half Life Days
       * @default 30
       */
      recency_half_life_days: number;
      /**
       * Recency Weight
       * @default 0.3
       */
      recency_weight: number;
      /**
       * Hyde
       * @default false
       */
      hyde: boolean;
      /** Hyde Model */
      hyde_model?: string | null;
      cross_encoder?: components["schemas"]["CrossEncoderSettings"] | null;
      /**
       * Agentic Filters
       * @default false
       */
      agentic_filters: boolean;
    };
    /** RetryInput */
    RetryInput: {
      /**
       * User Ids
       * @default []
       */
      user_ids: string[];
    };
    /** ReviewEntry */
    ReviewEntry: {
      /** Step Id */
      step_id: string;
      /** Step Name */
      step_name?: string | null;
      /** Decision */
      decision: string;
      /** By */
      by: string;
      /**
       * At
       * Format: date-time
       */
      at: string;
      /** Feedback */
      feedback?: string | null;
      /** Before */
      before?: string | null;
      /** After */
      after?: string | null;
    };
    /** RollbackInput */
    RollbackInput: {
      /**
       * Version Id
       * Format: uuid
       */
      version_id: string;
    };
    /** RollupItem */
    RollupItem: {
      /**
       * Agent Config Id
       * Format: uuid
       */
      agent_config_id: string;
      /** Period */
      period: string;
      /** Run Count */
      run_count: number;
      /** Input Tokens */
      input_tokens: number;
      /** Output Tokens */
      output_tokens: number;
      /** Total Tokens */
      total_tokens: number;
      /** Cost */
      cost: number | null;
      /**
       * Embedding Tokens
       * @default 0
       */
      embedding_tokens: number;
      /** Embedding Cost */
      embedding_cost?: number | null;
    };
    /**
     * RouterNode
     * @description Vários caminhos por regra (ADR-0038): roda o primeiro que casa, ou o padrão.
     */
    RouterNode: {
      /**
       * @description discriminator enum property added by openapi-typescript
       * @enum {string}
       */
      type: "router";
      /** Name */
      name: string;
      /** Routes */
      routes: components["schemas"]["RouterRoute"][];
      default?: components["schemas"]["StepNode"] | null;
    };
    /** RouterRoute */
    RouterRoute: {
      rule: components["schemas"]["WorkflowRule"];
      step: components["schemas"]["StepNode"];
    };
    /** RunComparisonMetrics */
    RunComparisonMetrics: {
      /** Duration Ms */
      duration_ms: number | null;
      /** Cost */
      cost: number | null;
      /** Status */
      status: string;
    };
    /**
     * RunControls
     * @description Controle do run (ADR-0027). Só o prazo da aprovação vem ligado por padrão.
     */
    RunControls: {
      /** Tool Call Limit */
      tool_call_limit?: number | null;
      /**
       * Provider Retries
       * @default 0
       */
      provider_retries: number;
      /** Fallback Models */
      fallback_models?: string[];
      compress_tool_results?: components["schemas"]["ToolCompression"] | null;
      /** Max Cost Usd */
      max_cost_usd?: number | null;
      /**
       * Background Retries
       * @default 0
       */
      background_retries: number;
      /**
       * Approval Timeout Hours
       * @default 72
       */
      approval_timeout_hours: number | null;
      approvers?: components["schemas"]["ApproverPolicy"] | null;
    };
    /**
     * RunFeedbackEntry
     * @description Avaliação de uma resposta (ADR-0054), sem dizer quem é a pessoa.
     */
    RunFeedbackEntry: {
      /**
       * Rating
       * @enum {string}
       */
      rating: "good" | "bad";
      /** Reason */
      reason?: ("incorrect" | "incomplete" | "off_topic" | "tone" | "slow" | "other") | null;
      /** Comment */
      comment?: string | null;
      /** Own */
      own: boolean;
      /** Mine */
      mine: boolean;
    };
    /**
     * RunSourceEntry
     * @description Documento que embasou a resposta e como ele está hoje (ADR-0054).
     */
    RunSourceEntry: {
      /** Base Name */
      base_name: string;
      /** Content Name */
      content_name: string;
      /** Content Hash */
      content_hash: string;
      /**
       * State
       * @enum {string}
       */
      state: "current" | "changed" | "removed";
    };
    /** RunTrace */
    RunTrace: {
      /** Trace Id */
      trace_id: string;
      /** Run Id */
      run_id: string | null;
      /** Status */
      status: string;
      /** Duration */
      duration: string;
      /** Total Spans */
      total_spans: number;
      /** Error Count */
      error_count: number;
      /** Error Type */
      error_type?: string | null;
      /** Error Request Id */
      error_request_id?: string | null;
      /** Tree */
      tree: components["schemas"]["TraceSpan"][];
    };
    /** RunsPage */
    RunsPage: {
      /** Items */
      items: components["schemas"]["AgentRunResponse"][];
      /** Total */
      total: number;
      /** Page */
      page: number;
      /** Page Size */
      page_size: number;
    };
    /** SavedOutboundWebhook */
    SavedOutboundWebhook: {
      /** Host */
      host: string;
      /** Events */
      events: string[];
      /** Last Status */
      last_status: string | null;
      /** Last At */
      last_at: string | null;
      /** Secret */
      secret: string | null;
    };
    /**
     * SchemaCheck
     * @description A resposta valida contra o JSON Schema da versão testada (ADR-0027).
     */
    SchemaCheck: {
      /**
       * @description discriminator enum property added by openapi-typescript
       * @enum {string}
       */
      type: "schema";
    };
    /**
     * ScreenedTool
     * @description Diagnóstico público da filtragem, sem termos ou trechos históricos.
     */
    ScreenedTool: {
      /** Tool */
      tool: string;
      /** Rule */
      rule: string;
      /** Term */
      term?: string | null;
    };
    /** SearchComparison */
    SearchComparison: {
      with_strategy: components["schemas"]["SearchResult"];
      without_strategy: components["schemas"]["SearchResult"];
      retrieval: components["schemas"]["RetrievalSettings"];
    };
    /** SearchHit */
    SearchHit: {
      /** Content Id */
      content_id: string | null;
      /** Content Name */
      content_name: string | null;
      /** Source */
      source: string | null;
      /** Text */
      text: string;
      /**
       * Score
       * @description Combina similaridade e full-text, de 0 a 1
       */
      score: number | null;
    };
    /** SearchInput */
    SearchInput: {
      /** Query */
      query: string;
      /**
       * Max Results
       * @default 5
       */
      max_results: number;
      /** Filters */
      filters?: {
        [key: string]: string;
      } | null;
    };
    /** SearchResult */
    SearchResult: {
      /** Hits */
      hits: components["schemas"]["SearchHit"][];
      /** Searched */
      searched: string;
      /** Hyde Tokens */
      hyde_tokens: number;
      /** Rerank Cost */
      rerank_cost?: number | null;
      /**
       * Filters Dropped
       * @default false
       */
      filters_dropped: boolean;
    };
    /** SecretsRotation */
    SecretsRotation: {
      /** Configured */
      configured: boolean;
      /** Previous Configured */
      previous_configured: boolean;
      /** Pending */
      pending: {
        [key: string]: number;
      };
    };
    /** SessionDetail */
    SessionDetail: {
      /** Session Id */
      session_id: string;
      /** Channel Kind */
      channel_kind: string | null;
      /** Total Turns */
      total_turns: number;
      /**
       * Started At
       * Format: date-time
       */
      started_at: string;
      /**
       * Last At
       * Format: date-time
       */
      last_at: string;
      /** Total Tokens */
      total_tokens: number;
      /** Cost */
      cost: number | null;
      /** Cost Partial */
      cost_partial: boolean;
      /** Turns */
      turns: components["schemas"]["SessionTurn"][];
      /** Next Before */
      next_before: string | null;
    };
    /** SessionResponse */
    SessionResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /**
       * Started At
       * Format: date-time
       */
      started_at: string;
      /**
       * Last Used At
       * Format: date-time
       */
      last_used_at: string;
      /** Browser */
      browser: string | null;
      /** Ip */
      ip: string | null;
      /** Current */
      current: boolean;
    };
    /** SessionTurn */
    SessionTurn: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Run Id */
      run_id: string | null;
      /**
       * Agent Config Id
       * Format: uuid
       */
      agent_config_id: string;
      /** Config Name */
      config_name: string;
      /** Kind */
      kind: string;
      /** Version Number */
      version_number: number | null;
      /** User Id */
      user_id: string;
      /** Status */
      status: string;
      /** Message */
      message: string | null;
      /** Answer */
      answer: string | null;
      /** Truncated */
      truncated: boolean;
      /** Duration Ms */
      duration_ms: number | null;
      /** Total Tokens */
      total_tokens: number;
      /** Cost */
      cost: number | null;
      /** Cost Partial */
      cost_partial: boolean;
      /** Feedback */
      feedback: components["schemas"]["RunFeedbackEntry"][];
      /** Can Rate */
      can_rate: boolean;
      /** Sources */
      sources: components["schemas"]["RunSourceEntry"][];
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
    };
    /** SetupStep */
    SetupStep: {
      /**
       * Key
       * @enum {string}
       */
      key:
        | "model_key"
        | "published_agent"
        | "backup"
        | "email"
        | "alert_destination"
        | "password_changed";
      /** Done */
      done: boolean;
    };
    /** ShareComment */
    ShareComment: {
      /**
       * Rating
       * @enum {string}
       */
      rating: "good" | "bad";
      /** Reason */
      reason: ("incorrect" | "incomplete" | "off_topic" | "tone" | "slow" | "other") | null;
      /** Comment */
      comment: string | null;
    };
    /** ShareLinkCreated */
    ShareLinkCreated: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Title */
      title: string;
      /**
       * Version Id
       * Format: uuid
       */
      version_id: string;
      /** Version Number */
      version_number: number;
      /**
       * Status
       * @enum {string}
       */
      status: "active" | "expired" | "revoked" | "exhausted";
      /** Has Password */
      has_password: boolean;
      /** Max Messages */
      max_messages: number;
      /** Messages Used */
      messages_used: number;
      /** Max Cost Usd */
      max_cost_usd: number;
      /** Spent Usd */
      spent_usd: number;
      /** Visitors */
      visitors: number;
      /** Comments */
      comments: number;
      /** Accepted Tools */
      accepted_tools: string[];
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /**
       * Expires At
       * Format: date-time
       */
      expires_at: string;
      /** Revoked At */
      revoked_at: string | null;
      /** Link */
      link: string;
    };
    /** ShareLinkInput */
    ShareLinkInput: {
      /**
       * Version Id
       * Format: uuid
       */
      version_id: string;
      /** Title */
      title: string;
      /**
       * Expires In Days
       * @default 7
       */
      expires_in_days: number;
      /**
       * Max Messages
       * @default 50
       */
      max_messages: number;
      /**
       * Max Cost Usd
       * @default 1
       */
      max_cost_usd: number;
      /** Password */
      password?: string | null;
      /** Accepted Tools */
      accepted_tools?: string[];
    };
    /** ShareLinkPreview */
    ShareLinkPreview: {
      /** Writes */
      writes: string[];
      /** Removed */
      removed: string[];
      /** Problem */
      problem: string | null;
    };
    /** ShareLinkResponse */
    ShareLinkResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Title */
      title: string;
      /**
       * Version Id
       * Format: uuid
       */
      version_id: string;
      /** Version Number */
      version_number: number;
      /**
       * Status
       * @enum {string}
       */
      status: "active" | "expired" | "revoked" | "exhausted";
      /** Has Password */
      has_password: boolean;
      /** Max Messages */
      max_messages: number;
      /** Messages Used */
      messages_used: number;
      /** Max Cost Usd */
      max_cost_usd: number;
      /** Spent Usd */
      spent_usd: number;
      /** Visitors */
      visitors: number;
      /** Comments */
      comments: number;
      /** Accepted Tools */
      accepted_tools: string[];
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /**
       * Expires At
       * Format: date-time
       */
      expires_at: string;
      /** Revoked At */
      revoked_at: string | null;
    };
    /** ShareTurnPage */
    ShareTurnPage: {
      /** Turns */
      turns: components["schemas"]["ShareTurnResponse"][];
      /** Next Before */
      next_before: string | null;
    };
    /** ShareTurnResponse */
    ShareTurnResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Run Id */
      run_id: string | null;
      /** Visitor */
      visitor: string | null;
      /** Status */
      status: string;
      /** Message */
      message: string | null;
      /** Answer */
      answer: string | null;
      feedback: components["schemas"]["ShareComment"] | null;
      /** Can Become Case */
      can_become_case: boolean;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
    };
    /** SimulatedRuleResponse */
    SimulatedRuleResponse: {
      /** Rule */
      rule: string;
      /**
       * Mode
       * @enum {string}
       */
      mode: "enforced" | "observed" | "off";
      /**
       * Outcome
       * @enum {string}
       */
      outcome: "passed" | "masked" | "blocked" | "removed" | "not_run" | "unavailable";
      /** Detail */
      detail?: string | null;
      /** Excerpt */
      excerpt?: string | null;
    };
    /** SimulationInput */
    SimulationInput: {
      /** Text */
      text: string;
      /**
       * Stage
       * @default input
       * @enum {string}
       */
      stage: "input" | "tool_result" | "output";
      /** Version Id */
      version_id?: string | null;
      guardrails?: components["schemas"]["GuardrailSettings"] | null;
      /**
       * External Checks
       * @default false
       */
      external_checks: boolean;
    };
    /** SimulationResponse */
    SimulationResponse: {
      /**
       * Version Id
       * Format: uuid
       */
      version_id: string;
      /** Rules */
      rules: components["schemas"]["SimulatedRuleResponse"][];
    };
    /** StepNode */
    StepNode: {
      /**
       * @description discriminator enum property added by openapi-typescript
       * @enum {string}
       */
      type: "step";
      /** Name */
      name: string;
      /** Agent Id */
      agent_id?: string | null;
      /** Team Id */
      team_id?: string | null;
      /** Version Id */
      version_id?: string | null;
      /**
       * On Error
       * @default stop
       * @enum {string}
       */
      on_error: "stop" | "continue";
      /**
       * Max Retries
       * @default 0
       */
      max_retries: number;
      review?: components["schemas"]["StepReview"] | null;
      /**
       * Input
       * @default previous
       * @enum {string}
       */
      input: "previous" | "original" | "template";
      /** Template */
      template?: string | null;
    };
    /**
     * StepReview
     * @description Pausa humana na etapa (ADR-0023): confirma antes de rodar ou aprova a saída.
     */
    StepReview: {
      /**
       * When
       * @enum {string}
       */
      when: "before" | "after";
      /**
       * Message
       * @default
       */
      message: string;
      /**
       * On Reject
       * @default cancel
       * @enum {string}
       */
      on_reject: "skip" | "cancel" | "retry";
      /** Timeout Hours */
      timeout_hours?: number | null;
    };
    /**
     * StepsCheck
     * @description Etapas do workflow que precisam ter rodado (ADR-0022).
     */
    StepsCheck: {
      /**
       * @description discriminator enum property added by openapi-typescript
       * @enum {string}
       */
      type: "steps";
      /** Steps */
      steps: string[];
      /**
       * Exclusive
       * @default false
       */
      exclusive: boolean;
    };
    /** StoppedSuite */
    StoppedSuite: {
      /**
       * Config Id
       * Format: uuid
       */
      config_id: string;
      /** Name */
      name: string;
      /** Kind */
      kind: string;
      /**
       * Blocked At
       * Format: date-time
       */
      blocked_at: string;
    };
    /** SubjectIdsInput */
    SubjectIdsInput: {
      /** User Ids */
      user_ids: string[];
    };
    /** SubjectInventory */
    SubjectInventory: {
      /** User Id */
      user_id: string;
      /** Counts */
      counts: {
        [key: string]: number;
      };
      /** Total */
      total: number;
    };
    /** SubjectRequestInput */
    SubjectRequestInput: {
      /**
       * Kind
       * @enum {string}
       */
      kind: "export" | "erase";
      /** User Ids */
      user_ids: string[];
      /** Confirm */
      confirm?: string[] | null;
    };
    /** SubjectsInventory */
    SubjectsInventory: {
      /** Subjects */
      subjects: components["schemas"]["SubjectInventory"][];
      /** Counts */
      counts: {
        [key: string]: number;
      };
      /** Total */
      total: number;
    };
    /** SuiteResult */
    SuiteResult: {
      /** Status */
      status: string;
      /** Total */
      total: number;
      /** Passed */
      passed: number;
      /** Failed */
      failed: number;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
    };
    /**
     * SuiteTool
     * @description Ferramenta MCP que a suíte alcança no agente, nos membros ou nas etapas.
     */
    SuiteTool: {
      /** Name */
      name: string;
      /** Read Only */
      read_only: boolean | null;
      /** Requires Confirmation */
      requires_confirmation: boolean;
      /** Simulated Cases */
      simulated_cases: number;
      /** Real */
      real: boolean;
    };
    /**
     * SuiteToolsReport
     * @description O que a suíte executa de verdade numa versão (ADR-0064).
     */
    SuiteToolsReport: {
      /** Version Id */
      version_id: string | null;
      /** Total Cases */
      total_cases: number;
      /** Tools */
      tools: components["schemas"]["SuiteTool"][];
      /** Real */
      real: string[];
      /** Writes */
      writes: string[];
      /** Unmatched */
      unmatched: string[];
    };
    /** TeamMember */
    TeamMember: {
      /**
       * Agent Id
       * Format: uuid
       */
      agent_id: string;
      /** Version Id */
      version_id?: string | null;
    };
    /**
     * TeamSettings
     * @description Seção de time do payload. Só existe em config de kind=team.
     */
    TeamSettings: {
      /**
       * Mode
       * @default coordinate
       * @enum {string}
       */
      mode: "coordinate" | "route" | "broadcast" | "tasks";
      /** Members */
      members: components["schemas"]["TeamMember"][];
      /**
       * Max Iterations
       * @default 10
       */
      max_iterations: number;
      /**
       * Share Member Interactions
       * @default false
       */
      share_member_interactions: boolean;
    };
    /** TemplateInput */
    TemplateInput: {
      /**
       * Request Id
       * Format: uuid
       */
      request_id: string;
      /** Name */
      name: string;
      /** Language */
      language: string;
      /** Values */
      values?: {
        [key: string]: string;
      };
    };
    /** TemplateList */
    TemplateList: {
      /** Templates */
      templates: components["schemas"]["MessageTemplate"][];
      /** Truncated */
      truncated: boolean;
    };
    /** TemplateVariable */
    TemplateVariable: {
      /** Key */
      key: string;
      /**
       * Part
       * @enum {string}
       */
      part: "header" | "body";
      /** Name */
      name: string;
      /** Example */
      example: string | null;
    };
    /** TestCallInput */
    TestCallInput: {
      /**
       * Config Id
       * Format: uuid
       */
      config_id: string;
      /** Message */
      message: string;
    };
    /** TestCallResult */
    TestCallResult: {
      /**
       * Status
       * @enum {string}
       */
      status: "success" | "paused" | "cancelled" | "error" | "refused";
      /** Http Status */
      http_status: number;
      /** Content */
      content: string;
      /** Run Id */
      run_id: string | null;
      /** Session Id */
      session_id: string | null;
    };
    /**
     * TextCheck
     * @description Regra sobre a resposta, a mesma dos workflows; "sempre" não entra, passaria sem checar.
     */
    TextCheck: {
      /**
       * @description discriminator enum property added by openapi-typescript
       * @enum {string}
       */
      type: "text";
      /**
       * Kind
       * @enum {string}
       */
      kind: "contains" | "not_contains" | "starts_with" | "empty" | "not_empty";
      /**
       * Value
       * @default
       */
      value: string;
      /** Step */
      step?: string | null;
    };
    /** TextContentInput */
    TextContentInput: {
      /** Name */
      name: string;
      /** Text */
      text: string;
      /** Fields */
      fields?: {
        [key: string]: string;
      } | null;
    };
    /** TokenResponse */
    TokenResponse: {
      /** Access Token */
      access_token: string;
      /**
       * Token Type
       * @default bearer
       */
      token_type: string;
      /**
       * Must Change Password
       * @default false
       */
      must_change_password: boolean;
    };
    /**
     * ToolCompression
     * @description Resultado de tool resumido por um modelo antes de seguir no contexto (ADR-0029).
     */
    ToolCompression: {
      /**
       * After Results
       * @default 3
       */
      after_results: number;
      /** Token Limit */
      token_limit?: number | null;
      /** Model Id */
      model_id?: string | null;
    };
    /**
     * ToolResultScreening
     * @description Resultado de tool examinado antes de voltar ao modelo (ADR-0030).
     */
    ToolResultScreening: {
      /**
       * Terms
       * @default true
       */
      terms: boolean;
      /**
       * Classifier
       * @default false
       */
      classifier: boolean;
    };
    /**
     * ToolsCheck
     * @description Tools que o run precisa chamar (ReliabilityEval do Agno).
     */
    ToolsCheck: {
      /**
       * @description discriminator enum property added by openapi-typescript
       * @enum {string}
       */
      type: "tools";
      /** Tools */
      tools: string[];
      /**
       * Allow Additional
       * @default true
       */
      allow_additional: boolean;
    };
    /** TraceSpan */
    TraceSpan: {
      /** Id */
      id: string;
      /** Name */
      name: string;
      /** Type */
      type: string;
      /** Duration */
      duration: string;
      /** Status */
      status: string;
      /**
       * Start Time
       * Format: date-time
       */
      start_time: string;
      /**
       * End Time
       * Format: date-time
       */
      end_time: string;
      /** Input */
      input?: string | null;
      /** Output */
      output?: string | null;
      /** Error */
      error?: string | null;
      /** Spans */
      spans?: components["schemas"]["TraceSpan"][];
    };
    /** TranscriptionModel */
    TranscriptionModel: {
      /** Id */
      id: string;
      /** Usd Per Minute */
      usd_per_minute: number;
    };
    /** UpdateUserInput */
    UpdateUserInput: {
      role?: components["schemas"]["UserRole"] | null;
      /** Is Active */
      is_active?: boolean | null;
    };
    /** UrlContentInput */
    UrlContentInput: {
      /**
       * Url
       * Format: uri
       */
      url: string;
      /** Name */
      name?: string | null;
      /** Refresh Every Hours */
      refresh_every_hours?: number | null;
      /** Fields */
      fields?: {
        [key: string]: string;
      } | null;
    };
    /** UserResponse */
    UserResponse: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /** Email */
      email: string;
      role: components["schemas"]["UserRole"];
      /** Is Active */
      is_active: boolean;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /** Last Login At */
      last_login_at?: string | null;
      /**
       * Sso
       * @default false
       */
      sso: boolean;
    };
    /**
     * UserRole
     * @enum {string}
     */
    UserRole: "owner" | "editor" | "viewer";
    /** ValidationError */
    ValidationError: {
      /** Location */
      loc: (string | number)[];
      /** Message */
      msg: string;
      /** Error Type */
      type: string;
      /** Input */
      input?: unknown;
      /** Context */
      ctx?: Record<string, never>;
    };
    /** VersionMcpCheck */
    VersionMcpCheck: {
      /** Issues */
      issues: string[];
    };
    /** VersionStats */
    VersionStats: {
      /**
       * Version Id
       * Format: uuid
       */
      version_id: string;
      /** Version Number */
      version_number: number;
      /** Runs */
      runs: number;
      /** Errors */
      errors: number;
      /** Error Rate */
      error_rate: number;
      /** P50 Ms */
      p50_ms: number | null;
      /** P95 Ms */
      p95_ms: number | null;
      /** Avg Cost */
      avg_cost: number | null;
      suite: components["schemas"]["SuiteResult"] | null;
    };
    /** VisitorConversation */
    VisitorConversation: {
      /** Title */
      title: string;
      /** Code */
      code: string;
      /**
       * Expires At
       * Format: date-time
       */
      expires_at: string;
      /** Messages Left */
      messages_left: number;
      /** Turns */
      turns: components["schemas"]["VisitorTurn"][];
    };
    /** VisitorFeedbackInput */
    VisitorFeedbackInput: {
      /**
       * Rating
       * @enum {string}
       */
      rating: "good" | "bad";
      /** Reason */
      reason?: ("incorrect" | "incomplete" | "off_topic" | "tone" | "slow" | "other") | null;
      /** Comment */
      comment?: string | null;
    };
    /** VisitorMessageInput */
    VisitorMessageInput: {
      /** Text */
      text: string;
    };
    /** VisitorOpenInput */
    VisitorOpenInput: {
      /** Secret */
      secret: string;
      /** Password */
      password?: string | null;
    };
    /** VisitorOpened */
    VisitorOpened: {
      /** Title */
      title: string;
      /** Code */
      code: string;
      /**
       * Expires At
       * Format: date-time
       */
      expires_at: string;
      /** Messages Left */
      messages_left: number;
      /** Turns */
      turns: components["schemas"]["VisitorTurn"][];
      /** Credential */
      credential: string;
    };
    /** VisitorReply */
    VisitorReply: {
      /** Run Id */
      run_id: string;
      /**
       * Status
       * @enum {string}
       */
      status: "answered" | "blocked" | "failed";
      /** Text */
      text: string;
    };
    /** VisitorTurn */
    VisitorTurn: {
      /** Run Id */
      run_id: string;
      /**
       * Status
       * @enum {string}
       */
      status: "answered" | "blocked" | "failed";
      /** Text */
      text: string;
      /** Message */
      message: string;
      feedback: components["schemas"]["ShareComment"] | null;
    };
    /**
     * WebSettings
     * @description Opções do canal `web`. Limites e teto não têm padrão: quem cria precisa escolher.
     */
    WebSettings: {
      /** Origins */
      origins: string[];
      /** Title */
      title: string;
      /**
       * Color
       * @default #1d4ed8
       */
      color: string;
      /**
       * Position
       * @default right
       * @enum {string}
       */
      position: "right" | "left";
      /**
       * Greeting
       * @default
       */
      greeting: string;
      /** Monthly Usd */
      monthly_usd: number;
      /** Daily Messages Per Visitor */
      daily_messages_per_visitor: number;
      /** Daily Messages */
      daily_messages: number;
    };
    /** WebhookInput */
    WebhookInput: {
      /** Url */
      url: string;
    };
    /** WebhookIssued */
    WebhookIssued: {
      /** Host */
      host: string;
      /** Secret */
      secret: string;
    };
    /** WebhookTestResult */
    WebhookTestResult: {
      /** Status */
      status: string;
      /** Delivered */
      delivered: boolean;
    };
    /** WidgetConversation */
    WidgetConversation: {
      /** Code */
      code: string;
      /** Identified */
      identified: boolean;
      /** Greeting */
      greeting: string;
      /** Status */
      status: string;
      /** Waiting */
      waiting: boolean;
      /** Messages */
      messages: components["schemas"]["WidgetMessage"][];
    };
    /** WidgetFeedbackInput */
    WidgetFeedbackInput: {
      /**
       * Rating
       * @enum {string}
       */
      rating: "good" | "bad";
    };
    /** WidgetFrame */
    WidgetFrame: {
      /** Title */
      title: string;
      /** Color */
      color: string;
      /** Text Color */
      text_color: string;
      /**
       * Position
       * @enum {string}
       */
      position: "right" | "left";
      /** Origins */
      origins: string[];
      /** Ticket */
      ticket: string;
    };
    /** WidgetFrameInput */
    WidgetFrameInput: {
      /** Origin */
      origin: string;
    };
    /** WidgetMessage */
    WidgetMessage: {
      /**
       * Id
       * Format: uuid
       */
      id: string;
      /**
       * Author
       * @enum {string}
       */
      author: "visitor" | "assistant" | "attendant" | "system";
      /** Text */
      text: string;
      /**
       * Created At
       * Format: date-time
       */
      created_at: string;
      /** Can Rate */
      can_rate: boolean;
      /** Rating */
      rating: ("good" | "bad") | null;
    };
    /** WidgetMessageInput */
    WidgetMessageInput: {
      /** Text */
      text: string;
      /**
       * Client Id
       * Format: uuid
       */
      client_id: string;
    };
    /** WidgetOpened */
    WidgetOpened: {
      /** Code */
      code: string;
      /** Identified */
      identified: boolean;
      /** Greeting */
      greeting: string;
      /** Status */
      status: string;
      /** Waiting */
      waiting: boolean;
      /** Messages */
      messages: components["schemas"]["WidgetMessage"][];
      /** Credential */
      credential: string;
    };
    /** WidgetSent */
    WidgetSent: {
      /** Ended */
      ended: boolean;
    };
    /** WidgetSessionInput */
    WidgetSessionInput: {
      /** Ticket */
      ticket: string;
      /** Identity */
      identity?: string | null;
    };
    /**
     * WorkflowRule
     * @description Condição avaliada em código nosso, sem CEL; texto comparado sem maiúsculas.
     */
    WorkflowRule: {
      /**
       * Kind
       * @default always
       * @enum {string}
       */
      kind: "always" | "contains" | "not_contains" | "starts_with" | "empty" | "not_empty";
      /**
       * Source
       * @default previous
       * @enum {string}
       */
      source: "input" | "previous";
      /**
       * Value
       * @default
       */
      value: string;
    };
    /**
     * WorkflowSettings
     * @description Seção de workflow do payload. Só existe em config de kind=workflow.
     */
    WorkflowSettings: {
      /** Steps */
      steps: (
        | components["schemas"]["StepNode"]
        | components["schemas"]["ParallelNode"]
        | components["schemas"]["ConditionNode"]
        | components["schemas"]["LoopNode"]
        | components["schemas"]["RouterNode"]
      )[];
      /**
       * History Runs
       * @default 0
       */
      history_runs: number;
    };
  };
  responses: never;
  parameters: never;
  requestBodies: never;
  headers: never;
  pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
  channels_api_v1_alert_destinations_channels_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AlertChannels"];
        };
      };
    };
  };
  list_destinations_api_v1_alert_destinations_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AlertDestinationResponse"][];
        };
      };
    };
  };
  create_destination_api_v1_alert_destinations_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["AlertDestinationCreate"];
      };
    };
    responses: {
      /** @description Successful Response */
      201: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AlertDestinationIssued"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  update_destination_api_v1_alert_destinations__destination_id__put: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        destination_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["AlertDestinationUpdate"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AlertDestinationResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  delete_destination_api_v1_alert_destinations__destination_id__delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        destination_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  test_destination_api_v1_alert_destinations__destination_id__test_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        destination_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AlertTestResult"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  read_limits_api_v1_alert_thresholds_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AlertLimitsResponse"];
        };
      };
    };
  };
  update_instance_limits_api_v1_alert_thresholds_instance_put: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["AlertLimits"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AlertLimitsResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  update_config_limits_api_v1_alert_thresholds_configs__config_id__put: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["AlertLimits"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AlertLimitsResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  delete_config_limits_api_v1_alert_thresholds_configs__config_id__delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AlertLimitsResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_pending_api_v1_approvals_get: {
    parameters: {
      query?: {
        agent_id?: string | null;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ApprovalItem"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_events_api_v1_audit_get: {
    parameters: {
      query?: {
        actor?: string | null;
        config_id?: string | null;
        action?: string | null;
        since?: string | null;
        until?: string | null;
        cursor?: string | null;
        limit?: number;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AuditPage"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  export_events_api_v1_audit_export_get: {
    parameters: {
      query?: {
        actor?: string | null;
        config_id?: string | null;
        action?: string | null;
        since?: string | null;
        until?: string | null;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  read_destination_api_v1_audit_destination_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AuditDestination"] | null;
        };
      };
    };
  };
  save_destination_api_v1_audit_destination_put: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["AuditDestinationInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AuditDestinationSaved"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  delete_destination_api_v1_audit_destination_delete: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
    };
  };
  set_destination_status_api_v1_audit_destination_patch: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["AuditDestinationStatus"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AuditDestination"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  test_destination_api_v1_audit_destination_test_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AlertTestResult"];
        };
      };
    };
  };
  read_budget_api_v1_configs__config_id__budget_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["BudgetResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  update_budget_api_v1_configs__config_id__budget_put: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["BudgetInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["BudgetResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_canary_api_v1_configs__config_id__canary_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["CanaryState"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  start_canary_api_v1_configs__config_id__canary_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["CanaryStart"];
      };
    };
    responses: {
      /** @description Successful Response */
      201: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["CanaryState"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  stop_api_v1_configs__config_id__canary_delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["CanaryState"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  change_percent_api_v1_configs__config_id__canary_patch: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["CanaryPercent"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["CanaryState"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  promote_api_v1_configs__config_id__canary_promote_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["CanaryState"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_channels_api_v1_channels_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ChannelResponse"][];
        };
      };
    };
  };
  create_channel_api_v1_channels_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["ChannelInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      201: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ChannelResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_transcription_models_api_v1_channels_transcription_models_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["TranscriptionModel"][];
        };
      };
    };
  };
  update_channel_api_v1_channels__channel_id__put: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        channel_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["ChannelUpdate"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ChannelResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  delete_channel_api_v1_channels__channel_id__delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        channel_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  create_identity_key_api_v1_channels__channel_id__identity_key_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        channel_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["IdentityKey"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  delete_identity_key_api_v1_channels__channel_id__identity_key_delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        channel_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  test_channel_api_v1_channels__channel_id__test_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        channel_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ChannelTest"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_budgets_api_v1_caller_budgets_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["CallerBudgetResponse"][];
        };
      };
    };
  };
  put_budget_api_v1_caller_budgets__subject__put: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        subject: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["CallerBudgetInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["CallerBudgetResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  delete_budget_api_v1_caller_budgets__subject__delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        subject: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  duplicate_config_api_v1_configs__config_id__duplicate_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      201: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AgentConfigResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  archive_config_api_v1_configs__config_id__archive_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AgentConfigResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  unarchive_config_api_v1_configs__config_id__archive_delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AgentConfigResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  export_api_v1_configs__config_id__export_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ConfigPackage"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  preview_import_api_v1_configs_import_preview_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["ConfigPackage"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ImportResult"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  import_config_api_v1_configs_import_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["ConfigPackage"];
      };
    };
    responses: {
      /** @description Successful Response */
      201: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ImportResult"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_configs_api_v1_configs_get: {
    parameters: {
      query?: {
        page?: number;
        page_size?: number;
        /** @description Busca por nome (substring) ou ID exato */
        q?: string | null;
        status?: components["schemas"]["ConfigPayloadStatus"] | null;
        kind?: components["schemas"]["ConfigKind"] | null;
        /** @description Só os arquivados */
        archived?: boolean;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AgentConfigPage"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  create_config_api_v1_configs_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["CreateConfigInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      201: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AgentConfigResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_config_api_v1_configs__config_id__get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AgentConfigDetail"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_effective_guardrails_api_v1_configs__config_id__guardrails_effective_get: {
    parameters: {
      query?: {
        draft?: boolean;
      };
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["EffectiveGuardrails"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_teams_using_api_v1_configs__config_id__teams_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AgentConfigResponse"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_agent_dependencies_api_v1_configs__config_id__dependencies_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AgentDependencies"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_publication_impact_api_v1_configs__config_id__publication_impact_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AgentDependencies"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_versions_api_v1_configs__config_id__versions_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AgentConfigVersionDetail"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  publish_draft_api_v1_configs__config_id__publish_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: {
      content: {
        "application/json": components["schemas"]["PublishInput"] | null;
      };
    };
    responses: {
      /** @description Successful Response */
      201: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AgentConfigVersionSummary"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  check_version_mcp_api_v1_configs__config_id__versions__version_id__mcp_check_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
        version_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["VersionMcpCheck"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  rollback_api_v1_configs__config_id__rollback_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["RollbackInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AgentConfigVersionSummary"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  save_draft_api_v1_configs__config_id__draft_put: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["DraftInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      201: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AgentConfigVersionSummary"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_conversations_api_v1_conversations_get: {
    parameters: {
      query?: {
        status?: ("bot" | "human" | "closed") | null;
        channel_id?: string | null;
        limit?: number;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ConversationSummary"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_conversation_api_v1_conversations__conversation_id__get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        conversation_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ConversationDetail"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  take_api_v1_conversations__conversation_id__take_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        conversation_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ConversationDetail"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  release_api_v1_conversations__conversation_id__release_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        conversation_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ConversationDetail"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  close_api_v1_conversations__conversation_id__close_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        conversation_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ConversationDetail"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  reply_api_v1_conversations__conversation_id__reply_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        conversation_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["ReplyInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ConversationDetail"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_templates_api_v1_conversations__conversation_id__templates_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        conversation_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["TemplateList"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  send_template_api_v1_conversations__conversation_id__template_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        conversation_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["TemplateInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ConversationDetail"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_subject_api_v1_data_subjects__user_id__get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        user_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["SubjectInventory"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  export_subject_api_v1_data_subjects__user_id__export_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        user_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      202: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["DataSubjectRequestResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  erase_subject_api_v1_data_subjects__user_id__erase_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        user_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["EraseInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      202: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["DataSubjectRequestResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_subjects_api_v1_data_subjects_inventory_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["SubjectIdsInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["SubjectsInventory"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_requests_api_v1_data_subject_requests_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["DataSubjectRequestResponse"][];
        };
      };
    };
  };
  create_request_api_v1_data_subject_requests_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["SubjectRequestInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      202: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["DataSubjectRequestResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  retry_request_api_v1_data_subject_requests__request_id__retry_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        request_id: string;
      };
      cookie?: never;
    };
    requestBody?: {
      content: {
        "application/json": components["schemas"]["RetryInput"] | null;
      };
    };
    responses: {
      /** @description Successful Response */
      202: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["DataSubjectRequestResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  receipt_api_v1_data_subject_requests__request_id__receipt_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        request_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "text/html": unknown;
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  download_api_v1_data_subject_requests__request_id__download_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        request_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
          "application/gzip": unknown;
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  my_inventory_api_v1_me_data_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["SubjectInventory"];
        };
      };
    };
  };
  my_export_api_v1_me_data_export_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      202: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["DataSubjectRequestResponse"];
        };
      };
    };
  };
  my_erase_api_v1_me_data_erase_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["MeEraseInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      202: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["DataSubjectRequestResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  my_requests_api_v1_me_data_requests_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["DataSubjectRequestResponse"][];
        };
      };
    };
  };
  my_retry_api_v1_me_data_requests__request_id__retry_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        request_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      202: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["DataSubjectRequestResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  my_receipt_api_v1_me_data_requests__request_id__receipt_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        request_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "text/html": unknown;
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  my_download_api_v1_me_data_requests__request_id__download_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        request_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
          "application/gzip": unknown;
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  rate_run_api_v1_runs__run_id__feedback_post: {
    parameters: {
      query?: never;
      header?: {
        /** @description Pessoa atrás do token, quando a conversa foi aberta com end_user */
        "X-Automata-End-User"?: string | null;
      };
      path: {
        run_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["FeedbackInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["FeedbackResult"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  undo_rating_api_v1_runs__run_id__feedback_delete: {
    parameters: {
      query?: never;
      header?: {
        /** @description Pessoa atrás do token, quando a conversa foi aberta com end_user */
        "X-Automata-End-User"?: string | null;
      };
      path: {
        run_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  simulate_guardrails_api_v1_configs__config_id__guardrails_simulate_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["SimulationInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["SimulationResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  review_block_api_v1_configs__config_id__runs__run_id__block_review_put: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
        run_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["BlockReviewInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["BlockReviewResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_floor_api_v1_instance_guardrails_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["InstanceGuardrailsResponse"];
        };
      };
    };
  };
  put_floor_api_v1_instance_guardrails_put: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["InstanceGuardrailsInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["InstanceGuardrailsResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  instance_health_api_v1_instance_health_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["InstanceHealth"];
        };
      };
    };
  };
  instance_setup_api_v1_instance_setup_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["SetupStep"][];
        };
      };
    };
  };
  read_instance_budget_api_v1_instance_budget_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["InstanceBudgetResponse"];
        };
      };
    };
  };
  update_instance_budget_api_v1_instance_budget_put: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["InstanceBudgetInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["InstanceBudgetResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_queue_api_v1_queue_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["QueueSummary"];
        };
      };
    };
  };
  requeue_job_api_v1_queue_jobs__job_id__requeue_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        job_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      202: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": {
            [key: string]: string;
          };
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_cases_api_v1_configs__config_id__eval_cases_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["EvalCaseResponse"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  create_case_api_v1_configs__config_id__eval_cases_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["EvalCaseInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      201: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["EvalCaseResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  suggest_case_api_v1_configs__config_id__eval_cases_suggestion_get: {
    parameters: {
      query: {
        run_id: string;
      };
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["EvalCaseSuggestion"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  suggest_cases_api_v1_configs__config_id__eval_cases_suggestions_get: {
    parameters: {
      query?: {
        limit?: number;
      };
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["EvalCaseSuggestion"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  export_cases_api_v1_configs__config_id__eval_cases_export_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  import_cases_api_v1_configs__config_id__eval_cases_import_post: {
    parameters: {
      query?: {
        dry_run?: boolean;
      };
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "multipart/form-data": components["schemas"]["Body_import_cases_api_v1_configs__config_id__eval_cases_import_post"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["CaseImportReport"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  update_case_api_v1_configs__config_id__eval_cases__case_id__put: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
        case_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["EvalCaseInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["EvalCaseResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  delete_case_api_v1_configs__config_id__eval_cases__case_id__delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
        case_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_runs_api_v1_configs__config_id__eval_runs_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["EvalRunSummary"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  start_run_api_v1_configs__config_id__eval_runs_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["EvalRunCreate"];
      };
    };
    responses: {
      /** @description Successful Response */
      202: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["EvalRunSummary"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  start_case_retry_api_v1_configs__config_id__eval_runs__run_id__cases__case_id__retry_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
        run_id: string;
        case_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      202: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["EvalRunSummary"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  compare_runs_api_v1_configs__config_id__eval_runs_compare_get: {
    parameters: {
      query: {
        base: string;
        target: string;
      };
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["EvalComparison"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_run_api_v1_configs__config_id__eval_runs__run_id__get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
        run_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["EvalRunDetail"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  read_schedule_api_v1_configs__config_id__eval_schedule_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["EvalScheduleResponse"] | null;
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  save_schedule_api_v1_configs__config_id__eval_schedule_put: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["EvalScheduleInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["EvalScheduleResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  delete_schedule_api_v1_configs__config_id__eval_schedule_delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  save_webhook_api_v1_configs__config_id__eval_schedule_webhook_put: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["WebhookInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["WebhookIssued"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  delete_webhook_api_v1_configs__config_id__eval_schedule_webhook_delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  test_webhook_api_v1_configs__config_id__eval_schedule_webhook_test_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["WebhookTestResult"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  read_eval_settings_api_v1_configs__config_id__eval_settings_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["EvalSettings"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  update_settings_api_v1_configs__config_id__eval_settings_put: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["EvalSettingsInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["EvalSettings"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_suite_status_api_v1_eval_status_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["EvalSuiteStatus"][];
        };
      };
    };
  };
  suite_tools_api_v1_configs__config_id__eval_tools_get: {
    parameters: {
      query?: {
        target?: ("draft" | "current") | null;
      };
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["SuiteToolsReport"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_comparisons_api_v1_configs__config_id__eval_model_comparisons_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ModelComparison"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  start_comparison_api_v1_configs__config_id__eval_model_comparisons_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["ModelComparisonCreate"];
      };
    };
    responses: {
      /** @description Successful Response */
      202: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ModelComparison"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_comparison_api_v1_configs__config_id__eval_model_comparisons__comparison_id__get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
        comparison_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ModelComparison"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_integrations_api_v1_integrations_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["IntegrationResponse"][];
        };
      };
    };
  };
  issue_api_v1_integrations_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["IntegrationInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      201: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["IssuedIntegration"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  update_access_api_v1_integrations__integration_id__put: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        integration_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["IntegrationUpdate"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["IntegrationResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  revoke_api_v1_integrations__integration_id__delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        integration_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["IntegrationResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  renew_api_v1_integrations__integration_id__credentials_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        integration_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["CredentialRenewal"];
      };
    };
    responses: {
      /** @description Successful Response */
      201: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["IssuedIntegration"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  revoke_credential_api_v1_integrations__integration_id__credentials__credential_id__delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        integration_id: string;
        credential_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["IntegrationResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  api_address_api_v1_integrations_kit_address_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ApiAddress"];
        };
      };
    };
  };
  test_call_api_v1_integrations__integration_id__test_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        integration_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["TestCallInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["TestCallResult"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  save_webhook_api_v1_integrations__integration_id__webhook_put: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        integration_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["OutboundWebhookInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["SavedOutboundWebhook"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  delete_webhook_api_v1_integrations__integration_id__webhook_delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        integration_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  test_webhook_api_v1_integrations__integration_id__webhook_test_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        integration_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AlertTestResult"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  rotation_status_api_v1_key_rotation_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["KeyRotationStatus"];
        };
      };
    };
  };
  get_base_dependencies_api_v1_knowledge_bases__base_id__dependencies_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["DependencyLink"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_embedders_api_v1_knowledge_bases_embedders_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["EmbedderInfo"][];
        };
      };
    };
  };
  get_field_values_api_v1_knowledge_bases__base_id__fields_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": {
            [key: string]: string[];
          };
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_cross_encoders_api_v1_knowledge_bases_cross_encoders_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["CrossEncoderInfo"][];
        };
      };
    };
  };
  list_bases_api_v1_knowledge_bases_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["KnowledgeBaseResponse"][];
        };
      };
    };
  };
  create_base_api_v1_knowledge_bases_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["KnowledgeBaseCreate"];
      };
    };
    responses: {
      /** @description Successful Response */
      201: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["KnowledgeBaseResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_base_api_v1_knowledge_bases__base_id__get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["KnowledgeBaseResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  update_base_api_v1_knowledge_bases__base_id__put: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["KnowledgeBaseUpdate"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["KnowledgeBaseResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  delete_base_api_v1_knowledge_bases__base_id__delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_gaps_api_v1_knowledge_bases__base_id__gaps_get: {
    parameters: {
      query?: {
        days?: number;
      };
      header?: never;
      path: {
        base_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["KnowledgeGapGroup"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  dismiss_gap_api_v1_knowledge_bases__base_id__gaps__group_key__delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
        group_key: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  search_api_v1_knowledge_bases__base_id__search_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["SearchInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["SearchHit"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  compare_search_api_v1_knowledge_bases__base_id__search_compare_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["SearchInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["SearchComparison"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  chunk_preview_api_v1_knowledge_bases__base_id__chunk_preview_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["ChunkPreviewInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ChunkPreview"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  reprocess_base_api_v1_knowledge_bases__base_id__reprocess_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      202: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ReprocessResult"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_connectors_api_v1_knowledge_bases__base_id__connectors_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ConnectorResponse"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  create_connector_api_v1_knowledge_bases__base_id__connectors_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["ConnectorInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      201: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ConnectorResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  update_connector_api_v1_knowledge_bases__base_id__connectors__connector_id__put: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
        connector_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["ConnectorInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ConnectorResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  delete_connector_api_v1_knowledge_bases__base_id__connectors__connector_id__delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
        connector_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  test_connector_api_v1_knowledge_bases__base_id__connectors__connector_id__test_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
        connector_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ConnectorTestResult"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  create_webhook_api_v1_knowledge_bases__base_id__connectors__connector_id__webhook_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
        connector_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ConnectorWebhook"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  delete_webhook_api_v1_knowledge_bases__base_id__connectors__connector_id__webhook_delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
        connector_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  sync_connector_api_v1_knowledge_bases__base_id__connectors__connector_id__sync_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
        connector_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      202: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ConnectorResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_contents_api_v1_knowledge_bases__base_id__contents_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["KnowledgeContentResponse"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_content_api_v1_knowledge_bases__base_id__contents__content_id__get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
        content_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["KnowledgeContentResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  delete_content_api_v1_knowledge_bases__base_id__contents__content_id__delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
        content_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  upload_file_api_v1_knowledge_bases__base_id__contents_file_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "multipart/form-data": components["schemas"]["Body_upload_file_api_v1_knowledge_bases__base_id__contents_file_post"];
      };
    };
    responses: {
      /** @description Successful Response */
      202: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["KnowledgeContentResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  add_url_api_v1_knowledge_bases__base_id__contents_url_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["UrlContentInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      202: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["KnowledgeContentResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  add_text_api_v1_knowledge_bases__base_id__contents_text_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["TextContentInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      202: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["KnowledgeContentResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  update_fields_api_v1_knowledge_bases__base_id__contents__content_id__fields_put: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
        content_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["ContentFieldsInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["KnowledgeContentResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  update_schedule_api_v1_knowledge_bases__base_id__contents__content_id__schedule_put: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
        content_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["ContentScheduleInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["KnowledgeContentResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  refresh_content_api_v1_knowledge_bases__base_id__contents__content_id__refresh_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        base_id: string;
        content_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      202: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["KnowledgeContentResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_prices_api_v1_models_prices_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": {
            [key: string]: {
              [key: string]: number;
            };
          };
        };
      };
    };
  };
  list_shutdowns_api_v1_models_shutdowns_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": {
            [key: string]: components["schemas"]["ModelShutdown"];
          };
        };
      };
    };
  };
  list_price_table_api_v1_models_price_table_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ModelPriceRow"][];
        };
      };
    };
  };
  list_capabilities_api_v1_models_capabilities_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": {
            [key: string]: {
              [key: string]: boolean;
            };
          };
        };
      };
    };
  };
  list_availability_api_v1_models_availability_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": {
            [key: string]: boolean;
          };
        };
      };
    };
  };
  run_linter_api_v1_linter_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["ConfigPayload"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["LintWarning"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_servers_api_v1_mcp_servers_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["McpServerResponse"][];
        };
      };
    };
  };
  create_server_api_v1_mcp_servers_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["McpServerInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      201: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["McpServerResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_server_api_v1_mcp_servers__server_id__get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        server_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["McpServerResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  update_server_api_v1_mcp_servers__server_id__put: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        server_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["McpServerInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["McpServerResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  delete_server_api_v1_mcp_servers__server_id__delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        server_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  discover_api_v1_mcp_servers__server_id__discover_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        server_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["McpServerResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  tool_impact_api_v1_mcp_servers__server_id__tool_impact_get: {
    parameters: {
      query: {
        tool: string;
      };
      header?: never;
      path: {
        server_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["McpToolImpact"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  tool_review_approvers_api_v1_mcp_servers__server_id__tool_review_approvers_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        server_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["McpToolReviewApprover"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  tool_review_history_api_v1_mcp_servers__server_id__tool_review_history_get: {
    parameters: {
      query?: {
        cursor?: string | null;
        limit?: number;
        approver?: string | null;
      };
      header?: never;
      path: {
        server_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["McpToolReviewPage"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  approve_tool_change_api_v1_mcp_servers__server_id__approve_tool_change_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        server_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["McpToolApproval"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["McpServerResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_agent_memories_api_v1_configs__config_id__memories_get: {
    parameters: {
      query?: {
        user_id?: string | null;
      };
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["MemoryItem"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  forget_user_api_v1_configs__config_id__memories_delete: {
    parameters: {
      query: {
        user_id: string;
      };
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  delete_agent_memory_api_v1_configs__config_id__memories__memory_id__delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
        memory_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_my_memories_api_v1_me_memories_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["MemoryItem"][];
        };
      };
    };
  };
  forget_me_api_v1_me_memories_delete: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
    };
  };
  delete_my_memory_api_v1_me_memories__memory_id__delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        memory_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_summary_api_v1_metrics_summary_get: {
    parameters: {
      query?: {
        agent_id?: string | null;
        period?: string;
        start?: string | null;
        end?: string | null;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["GlobalMetricsSummary"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_by_agent_api_v1_metrics_by_agent_get: {
    parameters: {
      query?: {
        agent_id?: string | null;
        period?: string;
        start?: string | null;
        end?: string | null;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AgentBreakdownItem"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_timeseries_api_v1_metrics_timeseries_get: {
    parameters: {
      query?: {
        agent_id?: string | null;
        period?: string;
        start?: string | null;
        end?: string | null;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["DailyMetricsPoint"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_reconciliation_api_v1_metrics_reconciliation_get: {
    parameters: {
      query?: {
        days?: number | null;
        period?: string;
        start?: string | null;
        end?: string | null;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["Reconciliation"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  compare_periods_api_v1_metrics_comparison_get: {
    parameters: {
      query?: {
        agent_id?: string | null;
        period?: string;
        start?: string | null;
        end?: string | null;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["PeriodComparison"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  day_runs_api_v1_metrics_day_runs_get: {
    parameters: {
      query: {
        day: string;
        page?: number;
        agent_id?: string | null;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["DayRuns"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  analytics_costs_api_v1_metrics_costs_get: {
    parameters: {
      query?: {
        period?: string;
        start?: string | null;
        end?: string | null;
        source?: ("runs" | "evals" | "embeddings") | null;
        kind?: ("agent" | "team" | "workflow") | null;
        name?: string | null;
        model?: string | null;
        version?: number | null;
        agent_id?: string | null;
        billing_origin?:
          | (
              | "openai"
              | "azure_openai"
              | "external"
              | "anthropic"
              | "voyage"
              | "rerank_cohere"
              | "rerank_bedrock"
              | "replay"
              | "unknown"
            )
          | null;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AnalyticsCostRow"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  export_costs_api_v1_metrics_costs_export_get: {
    parameters: {
      query?: {
        period?: string;
        start?: string | null;
        end?: string | null;
        source?: ("runs" | "evals" | "embeddings") | null;
        kind?: ("agent" | "team" | "workflow") | null;
        name?: string | null;
        model?: string | null;
        version?: number | null;
        agent_id?: string | null;
        billing_origin?:
          | (
              | "openai"
              | "azure_openai"
              | "external"
              | "anthropic"
              | "voyage"
              | "rerank_cohere"
              | "rerank_bedrock"
              | "replay"
              | "unknown"
            )
          | null;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  failed_runs_api_v1_operations_failed_runs_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["FailedRun"][];
        };
      };
    };
  };
  failed_syncs_api_v1_operations_failed_syncs_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["FailedSync"][];
        };
      };
    };
  };
  failed_channels_api_v1_operations_failed_channels_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["FailedChannel"][];
        };
      };
    };
  };
  stopped_suites_api_v1_operations_stopped_suites_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["StoppedSuite"][];
        };
      };
    };
  };
  otlp_queue_health_api_v1_operations_otlp_queue_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["OtlpQueueHealth"];
        };
      };
    };
  };
  get_results_api_v1_results_get: {
    parameters: {
      query?: {
        agent_id?: string | null;
        period?: string;
        start?: string | null;
        end?: string | null;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["Results"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  export_results_api_v1_results_export_get: {
    parameters: {
      query?: {
        agent_id?: string | null;
        period?: string;
        start?: string | null;
        end?: string | null;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_metrics_api_v1_configs__config_id__metrics_get: {
    parameters: {
      query?: {
        period?: string;
      };
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AgentMetricsResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_runs_api_v1_configs__config_id__runs_get: {
    parameters: {
      query?: {
        page?: number;
        page_size?: number;
        status?: string | null;
        since?: string | null;
        until?: string | null;
        record_id?: string | null;
        observed?: boolean;
        feedback?: ("good" | "bad") | null;
      };
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["RunsPage"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_run_comparison_metrics_api_v1_configs__config_id__runs__run_id__metrics_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
        run_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["RunComparisonMetrics"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_session_detail_api_v1_sessions__session_id__get: {
    parameters: {
      query?: {
        before?: string | null;
        limit?: number;
      };
      header?: never;
      path: {
        session_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["SessionDetail"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_links_api_v1_configs__config_id__share_links_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ShareLinkResponse"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  create_link_api_v1_configs__config_id__share_links_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["ShareLinkInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      201: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ShareLinkCreated"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  preview_link_api_v1_configs__config_id__share_links_preview_get: {
    parameters: {
      query: {
        version_id: string;
      };
      header?: never;
      path: {
        config_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ShareLinkPreview"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  revoke_link_api_v1_configs__config_id__share_links__link_id__delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        config_id: string;
        link_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_turns_api_v1_configs__config_id__share_links__link_id__turns_get: {
    parameters: {
      query?: {
        before?: string | null;
        commented?: boolean;
        limit?: number;
      };
      header?: never;
      path: {
        config_id: string;
        link_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ShareTurnPage"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_templates_api_v1_templates_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["AgentTemplate"][];
        };
      };
    };
  };
  create_from_template_api_v1_templates__key__post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        key: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      201: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["CreatedFromTemplate"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_run_trace_api_v1_runs__run_id__trace_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        run_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["RunTrace"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_run_reviews_api_v1_runs__run_id__reviews_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        run_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["ReviewEntry"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  get_rollup_api_v1_usage_rollup_get: {
    parameters: {
      query?: {
        /** @description Período no formato YYYYMM. Vazio = mês corrente. */
        period?: string;
        agent_id?: string | null;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["RollupItem"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  export_usage_api_v1_usage_export_get: {
    parameters: {
      query?: {
        /** @description Período no formato YYYYMM. Vazio = mês corrente. */
        period?: string;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_invites_api_v1_users_invites_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["InviteResponse"][];
        };
      };
    };
  };
  create_invite_api_v1_users_invites_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["InviteInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      201: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["InviteLinkResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  resend_invite_api_v1_users_invites__invite_id__resend_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        invite_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["InviteLinkResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  cancel_invite_api_v1_users_invites__invite_id__delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        invite_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_user_sessions_api_v1_users__user_id__sessions_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        user_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["SessionResponse"][];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  end_user_sessions_api_v1_users__user_id__sessions_delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        user_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["EndedSessions"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  end_user_session_api_v1_users__user_id__sessions__session_id__delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        user_id: string;
        session_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_users_api_v1_users_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["UserResponse"][];
        };
      };
    };
  };
  create_user_api_v1_users_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["CreateUserInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      201: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["UserResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  delete_user_api_v1_users__user_id__delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        user_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  update_user_api_v1_users__user_id__patch: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        user_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["UpdateUserInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["UserResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  reset_password_api_v1_users__user_id__password_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        user_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["ResetPasswordInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["UserResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  me_api_v1_me_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["MeResponse"];
        };
      };
    };
  };
  change_own_password_api_v1_me_password_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["ChangePasswordInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["TokenResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  list_own_sessions_api_v1_me_sessions_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["SessionResponse"][];
        };
      };
    };
  };
  end_other_sessions_api_v1_me_sessions_delete: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["EndedSessions"];
        };
      };
    };
  };
  end_own_session_api_v1_me_sessions__session_id__delete: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        session_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  login_api_v1_auth_login_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["LoginInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["TokenResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  forgot_password_api_v1_auth_password_forgot_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["ForgotPasswordInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      202: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  reset_password_with_token_api_v1_auth_password_reset_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["ResetWithTokenInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["TokenResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  accept_invite_api_v1_auth_invite_accept_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["AcceptInviteInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["TokenResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  renew_session_api_v1_auth_session_renew_post: {
    parameters: {
      query?: never;
      header: {
        authorization: string;
      };
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["RenewResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  logout_api_v1_auth_logout_post: {
    parameters: {
      query?: never;
      header: {
        authorization: string;
      };
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  create_user_api_v1_auth_users_post: {
    parameters: {
      query?: never;
      header: {
        authorization: string;
      };
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["CreateUserInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      201: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["UserResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  oidc_info_api_v1_auth_oidc_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["OidcInfo"];
        };
      };
    };
  };
  oidc_start_api_v1_auth_oidc_start_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["OidcStartInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["OidcStart"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  oidc_callback_api_v1_auth_oidc_callback_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["OidcCallback"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["TokenResponse"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  instance_info_api_v1_auth_instance_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["InstanceInfo"];
        };
      };
    };
  };
  open_link_share__link_id__open_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        link_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["VisitorOpenInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["VisitorOpened"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  read_conversation_share__link_id__conversation_get: {
    parameters: {
      query?: never;
      header?: {
        "x-share-visitor"?: string;
      };
      path: {
        link_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["VisitorConversation"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  send_message_share__link_id__messages_post: {
    parameters: {
      query?: never;
      header?: {
        "x-share-visitor"?: string;
      };
      path: {
        link_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["VisitorMessageInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["VisitorReply"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  comment_answer_share__link_id__messages__run_id__feedback_put: {
    parameters: {
      query?: never;
      header?: {
        "x-share-visitor"?: string;
      };
      path: {
        link_id: string;
        run_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["VisitorFeedbackInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  open_frame_widget__channel_id__frame_post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        channel_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["WidgetFrameInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["WidgetFrame"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  open_session_widget__channel_id__session_post: {
    parameters: {
      query?: never;
      header?: {
        "x-widget-visitor"?: string;
      };
      path: {
        channel_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["WidgetSessionInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["WidgetOpened"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  read_conversation_widget__channel_id__conversation_get: {
    parameters: {
      query?: never;
      header?: {
        "x-widget-visitor"?: string;
      };
      path: {
        channel_id: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["WidgetConversation"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  send_message_widget__channel_id__messages_post: {
    parameters: {
      query?: never;
      header?: {
        "x-widget-visitor"?: string;
      };
      path: {
        channel_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["WidgetMessageInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      202: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["WidgetSent"];
        };
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
  rate_answer_widget__channel_id__messages__message_id__feedback_put: {
    parameters: {
      query?: never;
      header?: {
        "x-widget-visitor"?: string;
      };
      path: {
        channel_id: string;
        message_id: string;
      };
      cookie?: never;
    };
    requestBody: {
      content: {
        "application/json": components["schemas"]["WidgetFeedbackInput"];
      };
    };
    responses: {
      /** @description Successful Response */
      204: {
        headers: {
          [name: string]: unknown;
        };
        content?: never;
      };
      /** @description Validation Error */
      422: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["HTTPValidationError"];
        };
      };
    };
  };
}

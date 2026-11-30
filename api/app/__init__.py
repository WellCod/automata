"""Configuração do processo da aplicação."""

import os

# O SDK relê essa variável ao executar agentes, times e workflows, inclusive
# fora do AgentOS. A exportação OTLP do Automata tem configuração própria.
os.environ["AGNO_TELEMETRY"] = "false"

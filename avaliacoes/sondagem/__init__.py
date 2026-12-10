"""Suíte de sondas das fichas do agent-core (docs/CONTRATO.md, seção "Avaliação das fichas").

Cada sonda é uma situação fictícia com checagens feitas por código sobre os marcadores fixos do contrato. O executor
gera os agentes com o gerador do adaptador, oferece ferramentas simuladas que registram as ações sem efeito e chama
a Messages API. Só usa a biblioteca padrão.
"""

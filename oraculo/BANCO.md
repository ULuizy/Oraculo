# Como o banco da empresa se organiza

O Oráculo lê as linhas que começam com "- " para escolher tabelas e escrever o SQL.
Acrescente uma linha quando ele confundir alguma tabela. Frases curtas: cada uma
gasta tempo de leitura em toda pergunta.

- Produtos de um lead: leads_lead, kanban_leadetapa (lead_id), kanban_produtoleadetapa (lead_etapa_id, quantidade, valor) e kanban_produtokanban (nome do produto).
- Valor de um produto para um lead: kanban_produtoleadetapa.valor (kanban_produtokanban.valor é só o preço de catálogo).
- Valor do orçamento de um lead: kanban_leadetapa.orcamento_valor.
- produtos_produto são os planos que a plataforma vende aos clientes dela (contratos_contrato); não têm ligação com leads.
- Leads apagados (leads_lead.apagado = true) ficam fora de contagens e rankings: filtre apagado IS NOT TRUE, a menos que a pessoa peça os apagados.
- "Lead com o produto de maior valor" é MAX(kanban_produtoleadetapa.valor) por lead; SUM(valor) é outra coisa (total em produtos).
- "Quantidade de produtos de um lead" é SUM(kanban_produtoleadetapa.quantidade), em unidades; não use COUNT.

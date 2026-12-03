# Proposta técnica — Sistema de Análise de Matrículas Imobiliárias

Setor de Cadastro Imobiliário — Prefeitura de Porto Belo/SC
Versão 1 · dezembro/2026

---

## 1. Premissas

1. **Os documentos não saem da rede da prefeitura por padrão.** Leitura, OCR, interpretação, cálculo de geometria e geração de relatórios rodam no servidor interno.
2. **Nada é inventado.** Todo valor exibido carrega a página e o ato (R‑n / AV‑n) de onde veio e o trecho literal do documento. O que não for encontrado aparece como *Não localizado*.
3. **O sistema auxilia; o servidor decide.** Nenhum resultado é considerado apto para o cadastro oficial sem a marcação explícita de *conferido* por um servidor identificado.
4. **Custo zero de licença.** Todo o software é livre/gratuito. Custos só aparecem se a prefeitura optar por IA via API externa (seção 5).

## 2. Arquitetura escolhida

```
 Navegador (rede interna)
   │  Dashboard · Nova análise · Resultado · Croqui e mapa · Histórico
   ▼
 Servidor interno (Windows ou Linux) ─ Python 3.12 + FastAPI (um único serviço)
   ├─ 1. Leitura do PDF ......... PyMuPDF (camada de texto)  ─┐ por página
   │                              Tesseract OCR (por) 300 dpi ─┘ texto ou OCR
   ├─ 2. Segmentação ............ abertura da matrícula + atos R‑n / AV‑n, com página
   ├─ 3. Interpretação por regras  imóvel, áreas, medidas, confrontantes, pessoas,
   │                              CPF/CNPJ, regime, frações, natureza de cada ato
   ├─ 4. Cadeia dominial ......... motor cronológico: compra e venda, doação,
   │                              partilha/inventário, frações parciais, usufruto,
   │                              alienação fiduciária/consolidação, cancelamentos
   ├─ 5. IA opcional (2ª leitura)  Ollama local  OU  API Claude (só com autorização)
   │                              → comparada com as regras; divergência = alerta
   ├─ 6. Geometria .............. UTM / geográficas / azimutes e rumos / medidas
   │                              SIRGAS 2000, SAD 69, Córrego Alegre, WGS 84 → WGS 84
   │                              fechamento do polígono, área, diferença p/ registro
   ├─ 7. Exportações ............ relatório PDF, croqui PDF/PNG/SVG, KML, GeoJSON
   └─ 8. Banco .................. SQLite (arquivo único) → migrável p/ PostgreSQL/PostGIS
```

### Por que essa arquitetura

| Decisão | Motivo |
|---|---|
| **Python + FastAPI, um único processo** | Melhor ecossistema para PDF/OCR/geodésia; instala como serviço do Windows ou systemd; sem dependência de nuvem. |
| **PyMuPDF antes do OCR** | Matrículas emitidas digitalmente (e‑Cartório/ONR) já têm texto: leitura exata e instantânea. OCR só nas páginas sem texto. |
| **Tesseract 5 (português)** | Gratuito, maduro, ótimo em texto datilografado/impresso — o caso típico de matrícula. Roda em CPU comum, ~2–5 s por página. |
| **Regras determinísticas como base** | Resultado reproduzível, auditável e explicável (cada campo aponta o trecho). Não alucina: se o padrão não existe no texto, o campo fica *Não localizado*. |
| **IA como segunda leitura, não como fonte única** | Matrículas antigas têm redação livre que regras não cobrem 100%. A IA lê o documento inteiro e devolve cada informação com o **trecho literal** que a sustenta; o sistema **verifica se o trecho existe no documento** e descarta o que não existir. Onde IA e regras discordam, o campo vai para *Pendências*. |
| **Geodésia implementada no próprio sistema** | Conversões UTM ↔ geográficas (Krüger) e de datum (parâmetros oficiais IBGE) sem bibliotecas nativas, o que simplifica a instalação no servidor. |
| **SQLite** | Zero administração, backup = copiar um arquivo. A camada de banco é isolada para migrar a PostgreSQL/PostGIS quando integrar com logradouros e vistorias. |
| **Front-end sem build (HTML + JS + Leaflet locais)** | Nada carregado de CDN; funciona na intranet; manutenção simples. |
| **API REST documentada (`/docs`)** | Ponto de integração com os sistemas de logradouros e vistorias (consulta por matrícula, inscrição, GeoJSON do lote). |

## 3. Opções de IA avaliadas

| Opção | Precisão esperada na cadeia dominial | Privacidade | Custo | Requisito |
|---|---|---|---|---|
| **A. Somente regras (padrão)** | Boa em matrículas padronizadas; fraca em redação livre antiga | Total (local) | R$ 0 | Nenhum |
| **B. Regras + IA local (Ollama, ex.: Qwen 2.5 14B)** | Boa a muito boa; modelos locais erram mais em frações e cronologia longa | Total (local) | R$ 0 por documento; hardware | GPU 12–16 GB (≈ R$ 2.500–4.500) para ~1 min/matrícula. Em CPU funciona, mas leva 5–15 min por matrícula |
| **C. Regras + API Claude (com autorização)** | A melhor das três em leitura de redação livre e cronologia | Texto (não o PDF) sai da rede; CPF/CNPJ são **mascarados antes do envio** e restaurados localmente; contrato com cláusulas LGPD necessário | Ver seção 5 | Internet + chave de API |

**Recomendação:** iniciar com **A** (já funcional nesta versão) em produção assistida, medindo em 50–100 matrículas reais quantos campos precisam de correção manual. Se a correção da cadeia dominial for frequente, habilitar **B** (se houver GPU) ou **C** (se a prefeitura formalizar a autorização de tratamento de dados). O sistema já suporta as três opções por configuração, sem mudança de código.

## 4. Proteção de dados (LGPD)

- Documentos e resultados ficam no servidor interno (`dados/`), fora da pasta pública.
- Envio externo bloqueado por padrão: exige `PERMITIR_ENVIO_EXTERNO=1` na configuração **e** confirmação por análise na tela de upload.
- Mascaramento de CPF/CNPJ antes de qualquer envio externo.
- Registro (log) de quem analisou, editou e conferiu cada matrícula.
- Mapas de satélite: o navegador baixa **apenas imagens de mapa** da área (nenhum dado da matrícula é enviado). Pode ser desligado ou apontado para um servidor de imagens próprio/SIG municipal.
- Recomenda-se publicar o sistema só na rede interna, atrás do login corporativo (proxy com AD/LDAP) — previsto para a próxima versão.

## 5. Custos de processamento

### 5.1 Infraestrutura local (opções A e B)

| Item | Custo |
|---|---|
| Software (Python, Tesseract, SQLite, Leaflet, PyMuPDF\*) | R$ 0 |
| Servidor existente (4 vCPU, 8 GB RAM, 50 GB disco) | R$ 0 adicional |
| Processamento por matrícula de 10 páginas digitalizadas | ~20–60 s de CPU, R$ 0 |
| GPU opcional para IA local | R$ 2.500–4.500 (uma vez) |

\* PyMuPDF é AGPL: uso interno, sem distribuição a terceiros, não gera obrigação. Se o sistema for distribuído a outros órgãos, trocar por `pypdfium2` (Apache/BSD) — a camada de leitura está isolada em um único arquivo.

### 5.2 API Claude (opção C) — estimativa por matrícula

Base: matrícula de 10 páginas ≈ 12 mil tokens de texto + 3 mil de instruções = **~15 mil tokens de entrada**; resposta estruturada + raciocínio ≈ **~6 mil tokens de saída**. Câmbio de referência: US$ 1 = R$ 5,50.

| Modelo | Preço (US$/milhão tokens, entrada / saída) | Por matrícula | 1.000 matrículas | Com Batch (‑50%) |
|---|---|---|---|---|
| Claude Opus 5.5 (padrão do sistema) | 4 / 20 | ≈ US$ 0,18 (≈ R$ 1,00) | ≈ R$ 1.000 | ≈ R$ 500 |
| Claude Sonnet 5.5 | 2 / 10 | ≈ US$ 0,09 (≈ R$ 0,50) | ≈ R$ 500 | ≈ R$ 250 |
| Claude Haiku 5.5 | 0,10 / 0,50 | ≈ US$ 0,005 (≈ R$ 0,03) | ≈ R$ 30 | ≈ R$ 15 |

Matrículas longas (30+ páginas, muitos atos) custam proporcionalmente mais (≈ 3×). O OCR continua local em todos os casos — só o texto extraído é enviado. Preços de referência de novembro/2026; confirmar na contratação.

**Leitura prática:** mesmo com o modelo mais caro, analisar todo o estoque de uma atualização cadastral grande (5.000 matrículas) custaria ≈ R$ 2.500–5.000, valor pequeno diante de horas de servidor. A decisão é sobretudo de **privacidade/contratação**, não de custo.

## 6. Limites conhecidos desta primeira versão

- Interpretação por regras cobre os padrões mais comuns de redação dos cartórios de SC; redações atípicas resultam em *Não localizado* ou alerta — nunca em valor inventado.
- Percentuais não declarados no ato **não** são presumidos: o sistema mostra "não declarado" e cita a presunção legal (CC art. 1.315, parágrafo único) apenas como observação para o conferente.
- Croqui por medidas lineares sem ângulos só é desenhado quando a geometria é inequívoca (retângulo confirmado pela área registrada); caso contrário, informa que não é possível.
- O croqui é **representação para conferência cadastral** e não substitui levantamento topográfico.
- Sem autenticação própria nesta versão (prevista integração com AD/LDAP).

## 7. Próximas etapas sugeridas

1. Testar com 30–50 matrículas reais do Cartório de Registro de Imóveis da comarca e ajustar padrões de redação.
2. Aplicar a identidade visual oficial (cores, brasão, tipografia) — os tokens de cor já estão centralizados em `web/app.css`.
3. Login integrado ao AD da prefeitura; perfis *analista* e *conferente*.
4. Integração: endpoint para o sistema de logradouros validar o endereço e para o de vistorias receber o croqui/GeoJSON.
5. Migrar para PostgreSQL/PostGIS quando houver integração geoespacial com o SIG municipal.

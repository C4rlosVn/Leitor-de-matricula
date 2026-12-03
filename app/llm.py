"""Segunda leitura por IA (opcional). A IA nunca é fonte única: cada valor deve vir com o trecho literal
do documento, que é verificado aqui; valores sem trecho verificável são descartados."""
import json
import re

import httpx

from . import config
from .parsing.texto import RE_CNPJ, RE_CPF, fold, so_digitos

PROMPT = """Você é um analista de cadastro imobiliário municipal. Leia a matrícula de registro de imóveis abaixo
(texto obtido por leitura/OCR, com marcadores de página) e extraia as informações pedidas.

Regras obrigatórias:
- Use SOMENTE o que está escrito no documento. Nunca deduza, complete ou invente valores.
- Para cada valor, copie em "trecho" um fragmento LITERAL e contíguo do documento (10 a 200 caracteres) que o comprove, e informe a página.
- Se a informação não existir, use null.
- Proprietários atuais: percorra cronologicamente a abertura, os registros (R-n) e as averbações (AV-n). Considere vendas, doações,
  partilhas, inventários, transferências de frações, usufrutos, alienação fiduciária e cancelamentos. Não confunda antigos
  proprietários, cônjuges, procuradores, anuentes, credores ou usufrutuários com proprietários atuais.
- Percentual: informe apenas se estiver declarado ou se for resultado aritmético direto de frações declaradas; explique a
  conta em "percentual_fundamentacao". Se não houver base documental, use null.
- Números de CPF/CNPJ podem aparecer mascarados como [DOC_n]; copie o marcador como está.
"""

CAMPO = {"type": "object", "additionalProperties": False, "required": ["valor", "pagina", "trecho"],
         "properties": {"valor": {"type": ["string", "null"]}, "pagina": {"type": ["integer", "null"]},
                        "trecho": {"type": ["string", "null"]}}}

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["imovel", "proprietarios_atuais", "cadeia_dominial", "observacoes"],
    "properties": {
        "imovel": {"type": "object", "additionalProperties": False,
                   "required": ["matricula", "inscricao_imobiliaria", "endereco", "bairro", "lote", "quadra", "loteamento",
                                "area_terreno_m2", "area_construida_m2"],
                   "properties": {k: CAMPO for k in ["matricula", "inscricao_imobiliaria", "endereco", "bairro", "lote", "quadra",
                                                     "loteamento", "area_terreno_m2", "area_construida_m2"]}},
        "proprietarios_atuais": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["nome", "documento", "percentual", "percentual_fundamentacao", "conjuge", "regime_bens",
                         "data_aquisicao", "ato_aquisicao", "pagina", "trecho"],
            "properties": {"nome": {"type": "string"}, "documento": {"type": ["string", "null"]},
                           "percentual": {"type": ["number", "null"]}, "percentual_fundamentacao": {"type": ["string", "null"]},
                           "conjuge": {"type": ["string", "null"]}, "regime_bens": {"type": ["string", "null"]},
                           "data_aquisicao": {"type": ["string", "null"]}, "ato_aquisicao": {"type": ["string", "null"]},
                           "pagina": {"type": ["integer", "null"]}, "trecho": {"type": ["string", "null"]}}}},
        "cadeia_dominial": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["ato", "natureza", "resumo"],
            "properties": {"ato": {"type": "string"}, "natureza": {"type": "string"}, "resumo": {"type": "string"}}}},
        "observacoes": {"type": "array", "items": {"type": "string"}},
    },
}


def mascarar(texto):
    mapa = {}

    def sub(m):
        d = so_digitos(m.group(1))
        if d not in mapa:
            mapa[d] = f"[DOC_{len(mapa) + 1}]"
        return mapa[d]
    t = RE_CNPJ.sub(sub, texto)
    t = RE_CPF.sub(sub, t)
    inverso = {v: k for k, v in mapa.items()}
    return t, inverso


def restaurar(obj, inverso):
    if isinstance(obj, str):
        return re.sub(r"\[DOC_\d+\]", lambda m: inverso.get(m.group(0), m.group(0)), obj)
    if isinstance(obj, list):
        return [restaurar(x, inverso) for x in obj]
    if isinstance(obj, dict):
        return {k: restaurar(v, inverso) for k, v in obj.items()}
    return obj


def _compacto(s):
    return re.sub(r"[^A-Z0-9]", "", fold(s or ""))


def trecho_existe(trecho, doc_compacto):
    t = _compacto(trecho)
    if len(t) < 6:
        return False
    if t in doc_compacto:
        return True
    # tolerância a pequenas diferenças de OCR: aceita se 90% de janelas de 12 caracteres existirem
    janelas = [t[i:i + 12] for i in range(0, max(1, len(t) - 11), 6)]
    ok = sum(1 for j in janelas if j in doc_compacto)
    return ok / len(janelas) >= 0.9


def texto_para_ia(paginas):
    return "\n\n".join(f"=== PÁGINA {p['n']} ===\n{p.get('texto') or ''}" for p in paginas)


def _chamar_anthropic(texto):
    import anthropic
    client = anthropic.Anthropic()
    try:
        resp = client.beta.messages.create(
            model=config.ANTHROPIC_MODELO,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "high", "format": {"type": "json_schema", "schema": SCHEMA}},
            system=PROMPT,
            messages=[{"role": "user", "content": texto}],
        )
    except anthropic.RateLimitError as e:
        raise RuntimeError("Limite de requisições da API atingido; tente novamente mais tarde.") from e
    except anthropic.APIStatusError as e:
        raise RuntimeError(f"Erro da API ({e.status_code}).") from e
    except anthropic.APIConnectionError as e:
        raise RuntimeError("Sem conexão com a API externa.") from e
    if resp.stop_reason == "refusal":
        raise RuntimeError("A IA recusou a solicitação.")
    txt = next((b.text for b in resp.content if b.type == "text"), None)
    if not txt:
        raise RuntimeError("Resposta vazia da IA.")
    uso = {"entrada": resp.usage.input_tokens, "saida": resp.usage.output_tokens, "modelo": resp.model}
    return json.loads(txt), uso


def _chamar_ollama(texto):
    r = httpx.post(f"{config.OLLAMA_URL}/api/chat", timeout=1800, json={
        "model": config.OLLAMA_MODELO, "stream": False, "format": SCHEMA,
        "options": {"temperature": 0, "num_ctx": 32768},
        "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": texto}],
    })
    r.raise_for_status()
    data = r.json()
    return json.loads(data["message"]["content"]), {"modelo": config.OLLAMA_MODELO,
                                                    "entrada": data.get("prompt_eval_count"), "saida": data.get("eval_count")}


def provedor_disponivel():
    p = config.IA_PROVEDOR
    if p == "anthropic":
        return {"provedor": "anthropic", "externo": True, "habilitado": config.PERMITIR_ENVIO_EXTERNO,
                "modelo": config.ANTHROPIC_MODELO}
    if p == "ollama":
        try:
            httpx.get(f"{config.OLLAMA_URL}/api/tags", timeout=2).raise_for_status()
            ok = True
        except Exception:  # noqa: BLE001
            ok = False
        return {"provedor": "ollama", "externo": False, "habilitado": ok, "modelo": config.OLLAMA_MODELO}
    return {"provedor": "nenhum", "externo": False, "habilitado": False, "modelo": None}


def segunda_leitura(paginas, autorizado_externo=False):
    """Retorna {'ok', 'dados', 'uso', 'erro', 'descartados'}; dados com campo 'verificado' por item."""
    prov = provedor_disponivel()
    if not prov["habilitado"]:
        return {"ok": False, "erro": "IA não habilitada no servidor.", "provedor": prov["provedor"]}
    texto = texto_para_ia(paginas)
    inverso = {}
    if prov["externo"]:
        if not (config.PERMITIR_ENVIO_EXTERNO and autorizado_externo):
            return {"ok": False, "erro": "Envio a serviço externo não autorizado para esta análise.", "provedor": prov["provedor"]}
        texto, inverso = mascarar(texto)
    try:
        dados, uso = _chamar_anthropic(texto) if prov["provedor"] == "anthropic" else _chamar_ollama(texto)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "erro": str(e), "provedor": prov["provedor"]}
    dados = restaurar(dados, inverso)
    doc_c = _compacto("\n".join(p.get("texto") or "" for p in paginas))
    descartados = 0
    for k, c in (dados.get("imovel") or {}).items():
        c["verificado"] = bool(c.get("valor")) and trecho_existe(c.get("trecho"), doc_c)
        if c.get("valor") and not c["verificado"]:
            descartados += 1
    for p in dados.get("proprietarios_atuais") or []:
        p["verificado"] = trecho_existe(p.get("trecho"), doc_c)
        if not p["verificado"]:
            descartados += 1
    return {"ok": True, "dados": dados, "uso": uso, "descartados": descartados, "provedor": prov["provedor"],
            "externo": prov["externo"], "mascarado": bool(inverso)}

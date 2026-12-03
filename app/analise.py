"""Orquestração: PDF → texto → atos → imóvel → proprietários → croqui → IA (opcional) → pendências."""
import copy
import datetime as dt
import re

from . import config, llm
from .parsing.atos import segmentar
from .parsing.geo import montar_croqui
from .parsing.imovel import extrair_imovel
from .parsing.proprietarios import analisar_proprietarios
from .parsing.texto import Documento, fold, fonte, norm_nome, num_br, so_digitos
from .pdfread import ler_pdf, ocr_disponivel

ROTULOS_CAMPOS = {
    "matricula": "Número da matrícula", "inscricao_imobiliaria": "Inscrição imobiliária", "endereco": "Endereço",
    "bairro": "Bairro", "lote": "Lote", "quadra": "Quadra", "loteamento": "Loteamento",
}


def _pend(lst, nivel, msg, fnt=None, campo=None, origem="sistema"):
    lst.append({"nivel": nivel, "mensagem": msg, "fonte": fnt, "campo": campo, "origem": origem})


def analisar_paginas(paginas, nome_arquivo=None, sistema_manual=None):
    doc = Documento(paginas)
    abertura, atos = segmentar(doc)
    imovel = extrair_imovel(doc, abertura, atos)
    props = analisar_proprietarios(doc, abertura, atos)
    area_reg = imovel["terreno"]["area"]["valor"]
    croqui = montar_croqui(doc, imovel, area_reg, sistema_manual)

    # coordenadas e confrontantes listados também na seção "Coordenadas e confrontantes"
    pend = []
    for p in paginas:
        if p.get("aviso"):
            _pend(pend, "erro" if p["metodo"] == "falha" else "alerta", f"Página {p['n']}: {p['aviso']}",
                  {"pagina": p["n"], "ato": None, "trecho": None}, origem="leitura")
    if not atos:
        _pend(pend, "alerta", "Nenhum registro (R-n) ou averbação (AV-n) identificado. Verifique a qualidade da leitura.", origem="leitura")
    for a in atos:
        if a.get("cabecalho_reconstruido"):
            _pend(pend, "alerta", f"{a['id']}: cabeçalho do ato ilegível na leitura; identificado pela numeração entre os atos "
                  f"vizinhos e classificado como {'registro' if a['tipo'] == 'R' else 'averbação'} pelo conteúdo. Conferir no original.",
                  fonte(doc, a["ini"], a["ini"] + 200, a["id"]), origem="leitura")
        if a["natureza"] == "unificacao" and re.search(r"ENCERRA", fold(a["texto"])):
            _pend(pend, "erro", f"{a['id']}: a matrícula foi ENCERRADA (unificação/desmembramento/transporte). "
                  "Os dados podem não refletir a situação atual do imóvel.", fonte(doc, a["ini"], a["ini"] + 200, a["id"]))
    for k, rot in ROTULOS_CAMPOS.items():
        c = imovel["identificacao"][k]
        if c["status"] == "nao_localizado" and k in ("matricula", "inscricao_imobiliaria", "endereco"):
            _pend(pend, "info", f"{rot}: não localizado no documento.", campo=f"imovel.identificacao.{k}")
        elif c["status"] == "duvidoso":
            _pend(pend, "alerta", f"{rot}: {c.get('obs') or 'interpretação duvidosa'}", c["fonte"], f"imovel.identificacao.{k}")
    for k in ("area",):
        c = imovel["terreno"][k]
        if c["status"] == "nao_localizado":
            _pend(pend, "alerta", "Área do terreno não localizada.", campo="imovel.terreno.area")
    ac = imovel["edificacoes"]["area_construida"]
    if ac["status"] == "duvidoso":
        _pend(pend, "alerta", f"Área construída: {ac['obs']}", ac["fonte"], "imovel.edificacoes.area_construida")
    for lado, d in imovel["terreno"]["medidas"].items():
        for sub in ("medida", "confrontante"):
            if d[sub]["status"] == "duvidoso":
                _pend(pend, "alerta", f"{lado.replace('_', ' ').capitalize()} ({sub}): {d[sub]['obs']}", d[sub]["fonte"],
                      f"imovel.terreno.medidas.{lado}.{sub}")
    for a in props["alertas"]:
        _pend(pend, a["nivel"], a["mensagem"], a.get("fonte"), a.get("campo") or "proprietarios", "cadeia_dominial")
    for a in croqui["alertas"]:
        _pend(pend, a["nivel"], a["mensagem"], a.get("fonte"), "croqui", "croqui")
    if not croqui["possivel"]:
        _pend(pend, "info", f"Croqui não gerado: {croqui['motivo']}", campo="croqui", origem="croqui")

    return {
        "versao": config.VERSAO,
        "arquivo": nome_arquivo,
        "processado_em": dt.datetime.now().isoformat(timespec="seconds"),
        "leitura": {
            "paginas": [{"n": p["n"], "metodo": p["metodo"], "confianca": p.get("confianca"), "aviso": p.get("aviso"),
                         "caracteres": len(p.get("texto") or "")} for p in paginas],
            "ocr_disponivel": ocr_disponivel(),
        },
        "atos": [{k: a[k] for k in ("id", "tipo", "numero", "data", "natureza", "natureza_rotulo", "pagina", "pagina_fim", "cabecalho_reconstruido")}
                 | {"resumo": re.sub(r"\s+", " ", a["texto"])[:420]} for a in atos],
        "imovel": imovel,
        "proprietarios": props,
        "croqui": croqui,
        "ia": None,
        "pendencias": pend,
        "conferencia": {"status": "pendente", "por": None, "em": None, "observacao": None},
        "sistema_manual": sistema_manual,
    }


def _cmp_val(a, b):
    def n(x):
        x = str(x or "")
        v = num_br(re.sub(r"[^\d.,]", "", x)) if re.search(r"\d", x) and not re.search(r"[A-Za-z]{3,}", x) else None
        return round(v, 2) if v is not None else re.sub(r"[^A-Z0-9]", "", fold(x))
    return n(a) == n(b)


def mesclar_ia(res, ia):
    """Compara a leitura da IA com a das regras. Preenche campos não localizados apenas com valores cujo trecho
    foi verificado no documento; divergências viram pendência."""
    res["ia"] = {k: v for k, v in ia.items() if k != "dados"}
    if not ia.get("ok"):
        _pend(res["pendencias"], "info", f"Segunda leitura por IA não realizada: {ia.get('erro')}", origem="ia")
        return res
    d = ia["dados"]
    res["ia"]["proprietarios"] = d.get("proprietarios_atuais")
    res["ia"]["cadeia"] = d.get("cadeia_dominial")
    res["ia"]["observacoes"] = d.get("observacoes")
    mapa = {"matricula": "matricula", "inscricao_imobiliaria": "inscricao_imobiliaria", "endereco": "endereco",
            "bairro": "bairro", "lote": "lote", "quadra": "quadra", "loteamento": "loteamento"}
    ident = res["imovel"]["identificacao"]
    for k_ia, k in mapa.items():
        c_ia = (d.get("imovel") or {}).get(k_ia) or {}
        c = ident[k]
        if not c_ia.get("valor"):
            continue
        if not c_ia.get("verificado"):
            _pend(res["pendencias"], "info", f"IA sugeriu {ROTULOS_CAMPOS[k]} = '{c_ia['valor']}', mas o trecho citado não foi encontrado no documento (descartado).",
                  origem="ia", campo=f"imovel.identificacao.{k}")
            continue
        fnt = {"pagina": c_ia.get("pagina"), "ato": None, "trecho": c_ia.get("trecho")}
        if c["valor"] is None:
            ident[k] = {"valor": c_ia["valor"], "fonte": fnt, "status": "duvidoso",
                        "obs": "Localizado pela IA (trecho verificado no documento); não encontrado pelas regras. Conferir."}
        elif not _cmp_val(c["valor"], c_ia["valor"]):
            c["status"] = "duvidoso"
            c["divergencia_ia"] = {"valor": c_ia["valor"], "fonte": fnt}
            _pend(res["pendencias"], "alerta", f"{ROTULOS_CAMPOS[k]}: regras leram '{c['valor']}', IA leu '{c_ia['valor']}'.",
                  c["fonte"], f"imovel.identificacao.{k}", "ia")
    # proprietários
    atuais = res["proprietarios"]["atuais"]
    ia_props = [p for p in (d.get("proprietarios_atuais") or []) if p.get("verificado")]
    for p in d.get("proprietarios_atuais") or []:
        if not p.get("verificado"):
            _pend(res["pendencias"], "info", f"IA indicou proprietário '{p.get('nome')}' sem trecho verificável no documento (descartado).", origem="ia")

    def mesmo(a, b):
        da, db_ = so_digitos(a.get("documento")), so_digitos(b.get("documento"))
        if da and db_:
            return da == db_
        return norm_nome(a.get("nome") or "") == norm_nome(b.get("nome") or "")
    for p in ia_props:
        t = next((t for t in atuais if mesmo(t, p)), None)
        if not t:
            _pend(res["pendencias"], "erro", f"IA identifica '{p.get('nome')}' como proprietário atual, mas as regras não. Conferir a cadeia dominial.",
                  {"pagina": p.get("pagina"), "ato": p.get("ato_aquisicao"), "trecho": p.get("trecho")}, "proprietarios", "ia")
            continue
        t["ia_confirmou"] = True
        if p.get("percentual") is not None and t.get("percentual") is not None and abs(p["percentual"] - t["percentual"]) > 0.01:
            _pend(res["pendencias"], "erro", f"Percentual de {t['nome']}: regras {t['percentual']:g}%, IA {p['percentual']:g}% "
                  f"({p.get('percentual_fundamentacao') or 'sem fundamentação'}).", t.get("fonte"), "proprietarios", "ia")
        elif p.get("percentual") is not None and t.get("percentual") is None:
            t["percentual_sugerido_ia"] = p["percentual"]
            t["obs"].append(f"IA sugere {p['percentual']:g}%: {p.get('percentual_fundamentacao') or 'sem fundamentação'}.")
    for t in atuais:
        if not any(mesmo(t, p) for p in ia_props) and ia_props:
            _pend(res["pendencias"], "erro", f"As regras indicam '{t['nome']}' como proprietário atual, mas a IA não. Conferir.",
                  t.get("fonte"), "proprietarios", "ia")
    return res


def processar_pdf(caminho, nome_arquivo, usar_ia=False, autorizado_externo=False, progresso=None):
    paginas = ler_pdf(caminho, progresso)
    if progresso:
        progresso("Interpretando registros e averbações")
    res = analisar_paginas(paginas, nome_arquivo)
    if usar_ia:
        if progresso:
            progresso("Segunda leitura por IA")
        res = mesclar_ia(res, llm.segunda_leitura(paginas, autorizado_externo))
    return res, paginas


# ------------------------- edições humanas -------------------------

def _get(obj, caminho):
    for p in caminho.split("."):
        obj = obj[int(p)] if isinstance(obj, list) else obj[p]
    return obj


def aplicar_edicao(res, caminho, valor, usuario):
    """Edita um campo padronizado (dict com 'valor'), preservando o valor original para auditoria."""
    c = _get(res, caminho)
    if not isinstance(c, dict) or "valor" not in c:
        raise ValueError("Campo não editável.")
    if "original" not in c:
        c["original"] = {"valor": c.get("valor"), "status": c.get("status")}
    c["valor"] = valor if valor not in ("", None) else None
    c["status"] = "editado"
    c["editado_por"] = usuario
    c["editado_em"] = dt.datetime.now().isoformat(timespec="seconds")
    return res


def recalcular_soma(res):
    atuais = res["proprietarios"]["atuais"]
    pcts = [t.get("percentual") for t in atuais]
    res["proprietarios"]["soma_percentual"] = round(sum(pcts), 4) if pcts and all(p is not None for p in pcts) else None
    return res


def recalcular_croqui(res, paginas, sistema_manual=None):
    """Recalcula o croqui usando valores editados (medidas, área) e o sistema de referência informado."""
    doc = Documento(paginas)
    imovel = copy.deepcopy(res["imovel"])
    area = imovel["terreno"]["area"]["valor"]
    try:
        area = float(str(area).replace(".", "").replace(",", ".")) if isinstance(area, str) else area
    except ValueError:
        area = None
    for d in imovel["terreno"]["medidas"].values():
        v = d["medida"]["valor"]
        if isinstance(v, str):
            d["medida"]["valor"] = num_br(v)
    novo = montar_croqui(doc, imovel, area, sistema_manual)
    res["croqui"] = novo
    res["sistema_manual"] = sistema_manual
    res["pendencias"] = [p for p in res["pendencias"] if p.get("origem") != "croqui"]
    for a in novo["alertas"]:
        _pend(res["pendencias"], a["nivel"], a["mensagem"], a.get("fonte"), "croqui", "croqui")
    if not novo["possivel"]:
        _pend(res["pendencias"], "info", f"Croqui não gerado: {novo['motivo']}", campo="croqui", origem="croqui")
    return res

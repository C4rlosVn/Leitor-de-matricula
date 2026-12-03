"""Cadeia dominial: identifica pessoas nos atos e aplica cronologicamente as transmissões
para determinar os proprietários atuais, com percentuais apenas quando fundamentados no documento."""
import re

from .atos import TRANSMISSIVAS
from .texto import (RE_CNPJ, RE_CPF, RE_CPF_OCR, Documento, cnpj_valido, cpf_corrigido_ocr, cpf_valido, data_br,
                    fmt_cnpj, fmt_cpf, fonte, limpa, norm_nome, so_digitos)

PAPEL_ADQ = (r"(?:ADQUIRENTE|[A-Z]{0,3}[QO]UIRENTE|COMPRADOR|OUTORGAD[OA]S?(?:\s*\(?S?\)?)?\s+COMPRADOR|DONATARI[OA]|HERDEIR[OA]|MEEIR[OA]|"
             r"ADJUDICATARI[OA]|ARREMATANTE|CESSIONARI[OA]|PERMUTANTE|NU-?\s?PROPRIETARI[OA]|USUCAPIENTE|"
             r"CREDOR[A]?\s+FIDUCIARI[OA]|BENEFICIARI[OA]|SUBSCRITOR|SOCIEDADE\s+ADQUIRENTE|PARTILHAD[OA]|QUINHOEIR[OA])")
PAPEL_TRANS = (r"(?:TRANSMITENTE|T?RANSM[A-Z]{1,4}ENTE|T?RANSMITENT|VENDEDOR|OUTORGANTE(?:S)?(?:\s*\(?S?\)?)?(?:\s+VENDEDOR)?|DOADOR|ESPOLIO(?:\s+DE)?|DE\s+CUJUS|"
               r"AUTOR[A]?\s+DA\s+HERANCA|FALECID[OA]|INVENTARIAD[OA]|EXECUTAD[OA]|DEVEDOR[A]?\s+FIDUCIANTE|FIDUCIANTE|"
               r"CEDENTE|SOCIO\s+SUBSCRITOR|CONFERENTE)")
PAPEL_PROP = r"(?:PROPRIETARI[OA]|TITULAR|PROPRIEDADE\s+DE)"
SUFIXO = r"\w*\s*(?:\(\s*[SA]\s*\)|\(\s*ES\s*\)|\(\s*AS\s*\))?\s*(?:[:\-–]|\s+(?=[A-Z]{2,}))"
FIM_SECAO = (r"(?:\bTITULO\b|\b\w?NUENTES?\b|\bINTERVENIENTES?\b|\bOBS\b|FORMA\s+DO\s+TITULO|\bVALOR\b|\bPRECO\b|\bCONDICOES\b|\bITBI\b|\bIMPOSTO\b|EMOLUMENTO|"
             r"\bDOCUMENTOS?\s+APRESENTADO|\bPROTOCOLO\b|\bOBJETO\b|\bOBSERVAC|\bSELO\b|\bCUSTAS\b|\bO\s+REFERIDO\s+E\s+VERDADE|"
             r"\bDOU\s+FE\b|\bESCREVENTE\b|\bOFICIAL\b|\bREGISTRADOR)")

RE_REGIME = re.compile(r"(?:REGIME|SOB\s+O\s+REGIME)\s+D[AE]\s+(COMUNHAO\s+(?:PARCIAL|UNIVERSAL)|SEPARACAO\s+(?:TOTAL|OBRIGATORIA|LEGAL|CONVENCIONAL|ABSOLUTA)?|PARTICIPACAO\s+FINAL\s+NOS\s+AQUESTOS)(?:\s+DE\s+BENS)?")
REGIME_ROTULO = {
    "COMUNHAO PARCIAL": "Comunhão parcial de bens", "COMUNHAO UNIVERSAL": "Comunhão universal de bens",
    "SEPARACAO TOTAL": "Separação total de bens", "SEPARACAO OBRIGATORIA": "Separação obrigatória de bens",
    "SEPARACAO LEGAL": "Separação legal de bens", "SEPARACAO CONVENCIONAL": "Separação convencional de bens",
    "SEPARACAO ABSOLUTA": "Separação absoluta de bens", "SEPARACAO": "Separação de bens",
    "PARTICIPACAO FINAL NOS AQUESTOS": "Participação final nos aquestos",
}
RE_CONJ = re.compile(r"(?:CASAD[OA]\s+(?:COM|C/)|CONVIVENTE\s+(?:EM\s+UNIAO\s+ESTAVEL\s+)?COM|UNIAO\s+ESTAVEL\s+COM|"
                     r"(?:E|COM)\s+S/\s?M\b\.?|(?:E|COM)\s+(?:S[UI]A|SEU)\s+(?:ESPOSA|MULHER|MARIDO|ESPOSO|CONJUGE|COMPANHEIR[OA])|CONJUGE\s*[:\-]?)\s+(?:A\s+SRA\.?\s+|O\s+SR\.?\s+|SRA?\.?\s+)?")
RE_INICIO_CONJ = re.compile(r"^\W*(?:E\s+)?S/\s?M\b|^\W*(?:E\s+)?(?:S[UI]A|SEU)\s+(?:ESPOSA|MULHER|MARIDO|ESPOSO|CONJUGE|COMPANHEIR[OA])\b|^\W*(?:CASAD[OA]\s+COM|CONJUGE\b)")
RE_PCT = re.compile(r"(\d{1,3}(?:[.,]\d{1,6})?)\s*%")
RE_FRAC = re.compile(r"(?<![\d/])(\d{1,2})\s*/\s*(\d{1,3})(?![\d/])")
PALAVRAS_FRAC = [
    (r"\bMETADE\b", 50.0), (r"\bUM\s+TERCO\b", 100 / 3), (r"\bDOIS\s+TERCOS\b", 200 / 3), (r"\bUM\s+QUARTO\b", 25.0),
    (r"\bTRES\s+QUARTOS\b", 75.0), (r"\bUM\s+QUINTO\b", 20.0), (r"\bUM\s+SEXTO\b", 100 / 6), (r"\bUM\s+OITAVO\b", 12.5),
]
QUALIF = re.compile(r",|\s(?:BRASILEIR|PORTUGUES|ARGENTIN|ITALIAN|ALEMA|SOLTEIR|CASAD|DIVORCIAD|SEPARAD|VIUV|MAIOR|MENOR|"
                    r"PORTADOR|INSCRIT|RESIDENTE|DOMICILIAD|NASCID|FILH[OA]\s+DE|PESSOA\s+JURIDICA|EMPRESARI|COMERCIANTE|"
                    r"APOSENTAD|DO\s+LAR|PROFESSOR|AGRICULTOR|ENGENHEIR|ADVOGAD|MEDIC|MOTORISTA|PEDREIR|AUTONOM|CPF|RG\b|CI\b|C\.I|CNPJ|SOCIEDADE|LTDA|S/A|S\.A|EIRELI|ME\b|EPP\b|NESTE\s+ATO)")
PREFIXOS = re.compile(r"^(?:[\W\d]*(?:(?:E|OS?|AS?|SR\.?|SRA\.?|SENHOR[A]?|DR\.?|DRA\.?|A\s+EMPRESA|A\s+PESSOA\s+JURIDICA|POR\s+SEU\s+SOCIO|"
                      r"(?:E\s+)?(?:S/\s?M|(?:S[UI]A|SEU)\s+(?:ESPOSA|MULHER|MARIDO|ESPOSO|CONJUGE|COMPANHEIR[OA])))(?=\W)|(?:"
                      + PAPEL_ADQ + "|" + PAPEL_TRANS + "|" + PAPEL_PROP + r")\w*)\s*(?:\(\s*[SA]\s*\)|\(\s*ES\s*\)|\(\s*AS\s*\))?\s*[:\-–]?\s*)+")


def _pct_de_texto(f):
    """Percentual/fração explícita em trecho normalizado. Retorna (valor_em_pct, trecho_reconhecido) ou (None, None)."""
    m = RE_PCT.search(f)
    if m:
        v = float(m.group(1).replace(",", "."))
        if 0 < v <= 100:
            return v, m.group(0)
    m = RE_FRAC.search(f)
    if m and int(m.group(2)) > 0 and int(m.group(1)) <= int(m.group(2)) and int(m.group(2)) <= 360:
        ctx = f[max(0, m.start() - 40): m.start()]
        if re.search(r"FRACAO|PARTE|PROPORCAO|RAZAO|QUOTA|COTA|CORRESPONDENTE|EQUIVALENTE|IDEAL|\(", ctx) or "IDEAL" in f[m.end(): m.end() + 15]:
            return 100.0 * int(m.group(1)) / int(m.group(2)), m.group(0)
    for pat, v in PALAVRAS_FRAC:
        mm = re.search(pat, f)
        if mm:
            return v, mm.group(0)
    return None, None


def _nome_do_segmento(orig, f):
    """Nome = texto inicial do segmento até a primeira qualificação."""
    m = PREFIXOS.match(f)
    ini = m.end() if m else 0
    # Trecho de qualificação separado por engano ("residente e domiciliado na Rua ...") não é nome de pessoa
    if re.match(r"\W*(?:DOMICILIAD|RESIDENTE|ESTABELECID|SEDIAD|NA\s|NO\s|EM\s|COM\s+SEDE|AMBOS\b|DO\s+LAR\b)", f[ini:]):
        return None
    q = QUALIF.search(f, ini)
    fim = q.start() if q else min(len(f), ini + 80)
    # Pessoa jurídica: mantém sufixos societários no nome
    pj = re.match(r"\s*(LTDA|S/A|S\.A\.?|EIRELI|ME\b|EPP\b|SOCIEDADE\s+ANONIMA)", f[fim: fim + 25])
    if pj:
        fim = fim + pj.end()
    nome = limpa(orig[ini:fim])
    nome = re.sub(r"^\(?\s*\d+\s*[).\-]\s*", "", nome)  # "1) FULANO"
    nome = re.sub(r"\s*[|“”\"]+\s*", " ", nome).strip(" .-")  # ruído de OCR ("FABIO |FELIPE")
    if len(re.findall(r"[A-Za-zÀ-ÿ]{2,}", nome)) < 2 or len(nome) > 110:
        return None
    return nome


def _regime(f):
    m = RE_REGIME.search(f)
    if not m:
        return None
    k = re.sub(r"\s+", " ", m.group(1)).strip()
    return REGIME_ROTULO.get(k, k.title())


def _conjuge(orig, f):
    m = RE_CONJ.search(f)
    if not m:
        return None
    q = QUALIF.search(f, m.end())
    fim = q.start() if q else min(len(f), m.end() + 70)
    nome = limpa(orig[m.end():fim])
    nome = re.sub(r"\s+(?:PELO|SOB|NO)\s+REGIME.*$", "", nome, flags=re.I)
    return nome if len(re.findall(r"[A-Za-zÀ-ÿ]{2,}", nome)) >= 2 else None


def partes(doc: Documento, ini, fim, ato_id):
    """Pessoas qualificadas no trecho [ini, fim). Cada pessoa: nome, documento, cônjuge, regime, pct explícito."""
    f, o = doc.fold, doc.texto
    ancoras = []
    for rx, tipo in ((RE_CNPJ, "CNPJ"), (RE_CPF, "CPF")):
        for m in rx.finditer(f, ini, fim):
            if any(a[0] <= m.start() < a[1] for a in ancoras):
                continue
            ancoras.append((m.start(), m.end(), tipo, m.group(1)))
    for m in RE_CPF_OCR.finditer(f, ini, fim):
        if any(a[0] <= m.start() < a[1] for a in ancoras):
            continue
        corrigido = cpf_corrigido_ocr(m.group(1))
        if corrigido:
            ancoras.append((m.start(), m.end(), "CPF_OCR", corrigido))
    ancoras.sort()
    pessoas = []
    cursor = ini
    for k, (a_ini, a_fim, tipo, numero) in enumerate(ancoras):
        seg_f, seg_o = f[cursor:a_fim], o[cursor:a_fim]
        prox = ancoras[k + 1][0] if k + 1 < len(ancoras) else fim
        cauda_f = f[a_fim: prox]
        # Cauda após o documento até início do próximo nome: "..., casado com X, regime ..., na proporção de 50%; e"
        corte = re.search(r";|\s+E\s+(?=[A-Z]{2,}\s+[A-Z]{2,})|" + PAPEL_ADQ + "|" + PAPEL_TRANS, cauda_f)
        cauda_f = cauda_f[: corte.start()] if corte else cauda_f[:220]
        digitos = so_digitos(numero)
        corrigido_ocr = tipo == "CPF_OCR"
        tipo = "CPF" if corrigido_ocr else tipo
        valido = cpf_valido(digitos) if tipo == "CPF" else cnpj_valido(digitos)
        doc_fmt = fmt_cpf(digitos) if tipo == "CPF" else fmt_cnpj(digitos)
        eh_conjuge = bool(RE_INICIO_CONJ.search(seg_f[:60]))
        nome = _nome_do_segmento(seg_o, seg_f)
        if pessoas and (eh_conjuge or nome is None):
            # Documento pertence ao cônjuge da pessoa anterior (ex.: "..., casado com MARIA, CPF 222")
            p = pessoas[-1]
            if p.get("conjuge_doc") is None and (eh_conjuge or p.get("conjuge")):
                if eh_conjuge and nome:
                    p["conjuge"] = p.get("conjuge") or nome
                p["conjuge_doc"] = doc_fmt
                p["_fim"] = a_fim
                p["regime"] = p["regime"] or _regime(seg_f + cauda_f)
                cursor = a_fim
                continue
        pct, pct_txt = _pct_de_texto(seg_f[-160:] + " " + cauda_f)
        pessoa = {
            "nome": nome,
            "documento": doc_fmt,
            "tipo_documento": tipo,
            "documento_valido": valido,
            "documento_corrigido_ocr": corrigido_ocr,
            "conjuge": _conjuge(seg_o + o[a_fim:a_fim + len(cauda_f)], seg_f + cauda_f),
            "conjuge_doc": None,
            "regime": _regime(seg_f + cauda_f),
            "pct_explicito": pct,
            "pct_trecho": pct_txt,
            "_ini": cursor, "_fim": a_fim + len(cauda_f),
            "ato": ato_id,
        }
        if pessoa["conjuge"] and nome and norm_nome(pessoa["conjuge"]) == norm_nome(nome):
            pessoa["conjuge"] = None
        pessoas.append(pessoa)
        cursor = a_fim + len(cauda_f)
    if not ancoras:
        # Sem CPF/CNPJ: separa nomes por ';' e por ' e ' / ' e sua esposa ' entre nomes em maiúsculas
        rx = re.compile(r";|,?\s+E\s+(?:(?:S/\s?M\.?|(?:S[UI]A|SEU)\s+(?:ESPOSA|MULHER|MARIDO|ESPOSO|CONJUGE))\s+)?(?=[A-Z]{2,}\s+[A-Z]{2,})")
        cortes = sorted({ini, fim} | {m.start() for m in rx.finditer(f, ini, fim)})
        anterior = None
        for a, b in zip(cortes, cortes[1:]):
            nome = _nome_do_segmento(o[a:b], f[a:b])
            if not nome:
                continue
            pct, pct_txt = _pct_de_texto(f[a:b])
            p = {"nome": nome, "documento": None, "tipo_documento": None, "documento_valido": None,
                 "conjuge": _conjuge(o[a:b], f[a:b]), "conjuge_doc": None, "regime": _regime(f[a:b]),
                 "pct_explicito": pct, "pct_trecho": pct_txt, "_ini": a, "_fim": b, "ato": ato_id}
            if anterior and RE_INICIO_CONJ.search(f[a:a + 40]) and not anterior.get("conjuge"):
                anterior["conjuge"] = nome
            pessoas.append(p)
            anterior = p
    for p in pessoas:
        p["fonte"] = fonte(doc, p["_ini"], p["_fim"], ato_id)
    return pessoas


def _secoes(doc, ini, fim):
    """Encontra seções por papel dentro de um ato: {'adq': [(i,f)], 'trans': [(i,f)], 'prop': [(i,f)]}."""
    f = doc.fold
    marcas = []
    for papel, pat in (("adq", PAPEL_ADQ), ("trans", PAPEL_TRANS), ("prop", PAPEL_PROP)):
        for m in re.finditer(r"(?<![A-Z])" + pat + SUFIXO, f[ini:fim]):
            # ignora menções no meio de frases ("em favor do adquirente")
            antes = f[max(ini, ini + m.start() - 3): ini + m.start()]
            if re.search(r"[A-Z]$", antes.strip()) and not re.search(r"[:;.\n,]\s*$", f[max(ini, ini + m.start() - 6): ini + m.start()]):
                if not f[ini + m.start(): ini + m.end()].rstrip().endswith(":"):
                    continue
            marcas.append((ini + m.start(), ini + m.end(), papel))
    marcas.sort()
    res = {"adq": [], "trans": [], "prop": []}
    for k, (a, b, papel) in enumerate(marcas):
        lim = marcas[k + 1][0] if k + 1 < len(marcas) else fim
        mf = re.search(FIM_SECAO, f[b:lim])
        lim2 = b + mf.start() if mf else lim
        if lim2 - b > 5:
            res[papel].append((b, lim2))
    return res


def _chave(p):
    if p.get("documento"):
        return "D:" + so_digitos(p["documento"])
    return "N:" + norm_nome(p.get("nome") or "")


def _mesma_pessoa(a, b):
    if a.get("documento") and b.get("documento"):
        return so_digitos(a["documento"]) == so_digitos(b["documento"])
    na, nb = norm_nome(a.get("nome") or ""), norm_nome(b.get("nome") or "")
    if not na or not nb:
        return False
    if na == nb:
        return True
    ta, tb = set(na.split()), set(nb.split())
    if len(ta & tb) / max(len(ta), len(tb)) >= 0.75 and na.split()[0] == nb.split()[0]:
        return True
    return nomes_semelhantes(na, nb)


def nomes_semelhantes(na, nb, limite=0.85):
    """Mesmo nome com pequenas diferenças de leitura (OCR: LINDOMAR KRAUS / LINDONAR KRAUZ, ABIO / FABIO FELIPE).
    Exige ao menos dois nomes e o mesmo último sobrenome aproximado."""
    from difflib import SequenceMatcher
    pa, pb = na.split(), nb.split()
    if len(pa) < 2 or len(pb) < 2:
        return False
    if SequenceMatcher(None, pa[-1], pb[-1]).ratio() < 0.75:
        return False
    return SequenceMatcher(None, na, nb).ratio() >= limite


def _fracao_do_ato(doc, ato, secoes):
    """Fração do imóvel objeto do ato (fora das qualificações das partes)."""
    f = doc.fold
    ini, fim = ato["ini"], ato["fim"]
    mascaras = [r for lst in secoes.values() for r in lst]

    def fora(pos):
        return not any(a <= pos < b for a, b in mascaras)

    pat = (r"(?:FRACAO|PARTE|QUOTA|COTA)\s+(?:IDEAL\s+)?(?:DE\s+|CORRESPONDENTE\s+A\s+|EQUIVALENTE\s+A\s+)?"
           r"(\d{1,3}(?:[.,]\d+)?\s*%|\d{1,2}\s*/\s*\d{1,3}|METADE|UM\s+TERCO|DOIS\s+TERCOS|UM\s+QUARTO|TRES\s+QUARTOS)")
    for m in re.finditer(pat, f[ini:fim]):
        if fora(ini + m.start()):
            v, _ = _pct_de_texto(m.group(1) if "%" in m.group(1) or "/" in m.group(1) else m.group(0))
            if v:
                return v, fonte(doc, ini + m.start(), ini + m.end(), ato["id"], folga=30), "fracao"
    # "OBS.: Refere-se a 50% do imóvel" (forma usual em matrículas antigas de SC)
    m = re.search(r"REFER\w{0,2}\s*-\s*SE\s+(?:A\s+)?(?:FRACAO\s+(?:IDEAL\s+)?(?:DE\s+)?)?(\d{1,3}(?:[.,]\d+)?\s*%)", f[ini:fim])
    if m and fora(ini + m.start()):
        v, _ = _pct_de_texto(m.group(1))
        if v:
            return v, fonte(doc, ini + m.start(), ini + m.end(), ato["id"], folga=30), "fracao"
    m = re.search(r"\b(?:A\s+)?METADE\s+(?:IDEAL\s+)?D[OA]\s+IMOVEL", f[ini:fim])
    if m and fora(ini + m.start()):
        return 50.0, fonte(doc, ini + m.start(), ini + m.end(), ato["id"], folga=30), "fracao"
    m = re.search(r"(?:A\s+)?TOTALIDADE|\b100\s*%|IMOVEL\s+(?:OBJETO\s+)?DESTA\s+MATRICULA|IMOVEL\s+(?:ACIMA|SUPRA)\s+(?:DESCRITO|MATRICULADO|CARACTERIZADO)|O\s+IMOVEL\s+OBJETO|O\s+IMOVEL\s+DESCRITO", f[ini:fim])
    if m and fora(ini + m.start()):
        return 100.0, fonte(doc, ini + m.start(), ini + m.end(), ato["id"], folga=30), "totalidade"
    return None, None, None


def _alerta(lista, nivel, msg, fnt=None, campo_=None):
    lista.append({"nivel": nivel, "mensagem": msg, "fonte": fnt, "campo": campo_})


def _titular(p, pct, ato, origem_pct, obs=None):
    return {
        "nome": p.get("nome"), "documento": p.get("documento"), "tipo_documento": p.get("tipo_documento"),
        "documento_valido": p.get("documento_valido"), "conjuge": p.get("conjuge"), "conjuge_doc": p.get("conjuge_doc"),
        "regime": p.get("regime"), "percentual": pct, "origem_percentual": origem_pct,
        "data_aquisicao": ato.get("data") if ato else None, "ato_aquisicao": ato["id"] if ato else "Abertura",
        "natureza_aquisicao": ato.get("natureza_rotulo") if ato else "Abertura da matrícula",
        "fonte": p.get("fonte"), "obs": [o for o in [obs] if o], "nua_propriedade": False,
    }


def analisar_proprietarios(doc: Documento, abertura, atos):
    alertas = []
    historico = []
    onus = []
    titulares = []

    # ---------- 1) Proprietário(s) na abertura ----------
    sec = _secoes(doc, abertura["ini"], abertura["fim"])
    pessoas_ab = []
    for a, b in sec["prop"]:
        pessoas_ab += partes(doc, a, b, "Abertura")
    if not pessoas_ab and not atos:
        _alerta(alertas, "erro", "Não foi possível identificar proprietários na matrícula.")
    for p in pessoas_ab:
        titulares.append(_titular(p, p["pct_explicito"], None, "declarado" if p["pct_explicito"] else None))
    if len(titulares) == 1 and titulares[0]["percentual"] is None:
        titulares[0]["percentual"] = 100.0
        titulares[0]["origem_percentual"] = "unico_titular"
    elif len(titulares) > 1 and any(t["percentual"] is None for t in titulares):
        for t in titulares:
            if t["percentual"] is None:
                t["origem_percentual"] = "nao_declarado"
    if pessoas_ab:
        historico.append({"ato": "Abertura", "natureza": "Proprietário(s) na abertura", "data": None,
                          "pagina": pessoas_ab[0]["fonte"]["pagina"],
                          "adquirentes": [p["nome"] for p in pessoas_ab], "transmitentes": [], "fracao": None})

    # ---------- 2) Atos em ordem de lançamento ----------
    for ato in atos:
        nat = ato["natureza"]
        f_ato = doc.fold[ato["ini"]:ato["fim"]]
        sec = _secoes(doc, ato["inicio_corpo"], ato["fim"])

        extingue_usuf = re.search(r"USUFRUTO", f_ato[:600]) and re.search(r"EXTIN|OBITO|RENUNCIA|CANCELA", f_ato[:600])
        if extingue_usuf and nat in ("usufruto", "cancelamento", "estado_civil", "outro"):
            for o in onus:
                if o["ativo"] and o["tipo"].startswith("Usufruto"):
                    o["ativo"] = False
                    o["cancelado_por"] = ato["id"]
            for t in titulares:
                if t["nua_propriedade"]:
                    t["nua_propriedade"] = False
                    t["obs"].append(f"Usufruto extinto em {ato['id']}: propriedade plena.")
            historico.append({"ato": ato["id"], "natureza": "Extinção/cancelamento de usufruto", "data": ato["data"],
                              "pagina": ato["pagina"], "adquirentes": [], "transmitentes": [], "fracao": None})
            continue

        if nat == "cancelamento":
            refs = set(re.findall(r"\b(R|AV)\s*[.\-–]?\s*0*(\d{1,3})\b", f_ato[8:]))
            cancelou = False
            for o in onus:
                if o["ativo"] and any(o["ato"] == f"{t}-{int(n)}" for t, n in refs):
                    o["ativo"] = False
                    o["cancelado_por"] = ato["id"]
                    cancelou = True
            if not cancelou and refs:
                _alerta(alertas, "info", f"{ato['id']} cancela ato(s) {', '.join(f'{t}-{int(n)}' for t, n in sorted(refs))} que não constam como ônus ativo.",
                        fonte(doc, ato["ini"], ato["ini"] + 160, ato["id"]))
            elif not refs:
                _alerta(alertas, "alerta", f"{ato['id']}: cancelamento sem referência identificável ao ato cancelado.",
                        fonte(doc, ato["ini"], ato["ini"] + 200, ato["id"]))
            continue

        if nat in ("hipoteca", "penhora", "indisponibilidade", "alienacao_fiduciaria", "usufruto", "cedula"):
            credor = None
            pess = []
            for a, b in sec["adq"]:
                pess += partes(doc, a, b, ato["id"])
            mcred = re.search(r"(?:CREDOR[A]?|EXEQUENTE|FIDUCIARI[OA]|EM\s+FAVOR\s+D[OEA]S?|USUFRUTUARI[OA]S?)\s*(?:\(S\))?\s*[:\-]?\s*", f_ato)
            if pess:
                credor = ", ".join(p["nome"] or p["documento"] for p in pess)
            elif mcred:
                q = QUALIF.search(f_ato, mcred.end())
                credor = limpa(doc.texto[ato["ini"] + mcred.end(): ato["ini"] + (q.start() if q else mcred.end() + 80)])[:120]
            onus.append({"ato": ato["id"], "tipo": ato["natureza_rotulo"], "favorecido": credor, "ativo": True,
                         "data": ato["data"], "fonte": fonte(doc, ato["ini"], ato["ini"] + 220, ato["id"])})
            historico.append({"ato": ato["id"], "natureza": ato["natureza_rotulo"], "data": ato["data"], "pagina": ato["pagina"],
                              "adquirentes": [], "transmitentes": [], "fracao": None, "obs": "Ônus/gravame — não altera a titularidade."})
            continue

        if nat == "estado_civil":
            _alerta(alertas, "alerta", f"{ato['id']}: averbação de alteração de estado civil/óbito. Conferir cônjuge, regime e titularidade.",
                    fonte(doc, ato["ini"], ato["ini"] + 250, ato["id"]))
            historico.append({"ato": ato["id"], "natureza": ato["natureza_rotulo"], "data": ato["data"], "pagina": ato["pagina"],
                              "adquirentes": [], "transmitentes": [], "fracao": None})
            continue

        if nat not in TRANSMISSIVAS:
            continue

        # ---- transmissão ----
        adq, trans = [], []
        for a, b in sec["adq"]:
            adq += partes(doc, a, b, ato["id"])
        for a, b in sec["trans"]:
            trans += partes(doc, a, b, ato["id"])
        # remove duplicatas (mesma pessoa listada duas vezes)
        def _dedup(lst):
            out = []
            for p in lst:
                if not any(_mesma_pessoa(p, q) for q in out):
                    out.append(p)
            return out
        adq, trans = _dedup(adq), _dedup(trans)
        fnt_ato = fonte(doc, ato["ini"], min(ato["fim"], ato["ini"] + 300), ato["id"])

        if nat == "consolidacao_fiduciaria" and not trans:
            trans = [dict(t) for t in titulares]  # consolida contra todos os fiduciantes

        if not adq:
            _alerta(alertas, "erro", f"{ato['id']} ({ato['natureza_rotulo']}): adquirente(s) não identificado(s). "
                    "A titularidade após este ato precisa ser conferida manualmente.", fnt_ato, "proprietarios")
            historico.append({"ato": ato["id"], "natureza": ato["natureza_rotulo"], "data": ato["data"], "pagina": ato["pagina"],
                              "adquirentes": [], "transmitentes": [p["nome"] for p in trans], "fracao": None,
                              "obs": "Adquirentes não identificados automaticamente."})
            for t in titulares:
                t["obs"].append(f"Titularidade incerta após {ato['id']}.")
            continue

        fracao, fnt_frac, tipo_frac = _fracao_do_ato(doc, ato, sec)

        # Identifica transmitentes entre os titulares atuais
        tr_tit = []
        for p in trans:
            match = next((t for t in titulares if _mesma_pessoa(p, t)), None)
            if match:
                tr_tit.append(match)
            else:
                # transmitente pode ser o cônjuge de um titular (anuência) — não é falha
                if not any(t.get("conjuge") and norm_nome(t["conjuge"]) == norm_nome(p.get("nome") or "") for t in titulares):
                    _alerta(alertas, "alerta", f"{ato['id']}: transmitente '{p.get('nome')}' não consta como titular antes deste ato "
                            "(pode ser espólio, cônjuge anuente ou falha de leitura).", p["fonte"], "proprietarios")
        if not trans and titulares:
            # sem seção de transmitentes: procura nomes de titulares citados no ato,
            # exceto quando citados como anuentes/intervenientes (consentem, mas não transmitem)
            citado = re.sub(r"\b\w?NUENTES?\b.*?(?:\.\s*-|\.\s|\n|$)|\bINTERVENIENTES?\b.*?(?:\.\s*-|\.\s|\n|$)", " ",
                            doc.fold[ato["ini"]:ato["fim"]])
            for t in titulares:
                if t["nome"] and norm_nome(t["nome"]) and norm_nome(t["nome"]) in norm_nome(citado):
                    tr_tit.append(t)
            if tr_tit:
                _alerta(alertas, "alerta", f"{ato['id']}: transmitentes identificados pela citação do nome no texto (sem seção 'transmitente').", fnt_ato)

        soma_tr = None
        if tr_tit and all(t["percentual"] is not None for t in tr_tit):
            soma_tr = sum(t["percentual"] for t in tr_tit)

        # Quanto do imóvel foi transmitido (T)
        if fracao is not None and tipo_frac == "fracao":
            T = fracao
        elif soma_tr is not None:
            T = soma_tr
            if tipo_frac != "totalidade" and abs(soma_tr - 100) > 0.01:
                _alerta(alertas, "info", f"{ato['id']}: fração transmitida não declarada; considerada a parte dos transmitentes ({soma_tr:g}%).", fnt_ato)
        elif fracao is not None:
            T = fracao
        else:
            T = None
        if T is None and not titulares:
            T = 100.0 if tipo_frac == "totalidade" else None

        # Retira dos transmitentes
        incerto = False
        if tr_tit:
            if fracao is not None and tipo_frac == "fracao" and soma_tr is not None and len(tr_tit) == 1:
                t = tr_tit[0]
                t["percentual"] = round(t["percentual"] - fracao, 6)
                if t["percentual"] < -0.01:
                    _alerta(alertas, "erro", f"{ato['id']}: transmitente aliena {fracao:g}% mas detinha {t['percentual'] + fracao:g}%.", fnt_frac)
                    t["percentual"] = 0
            elif fracao is not None and tipo_frac == "fracao" and soma_tr is not None and abs(soma_tr - fracao) > 0.01:
                incerto = True
                _alerta(alertas, "alerta", f"{ato['id']}: {len(tr_tit)} transmitentes alienam {fracao:g}% do imóvel sem indicar a parte de cada um.", fnt_frac)
                for t in tr_tit:
                    t["percentual"] = None
                    t["origem_percentual"] = "incerto"
                    t["obs"].append(f"Parte remanescente incerta após {ato['id']}.")
            else:
                for t in tr_tit:
                    t["percentual"] = 0
        elif titulares and fracao is not None and tipo_frac == "totalidade":
            for t in titulares:
                t["percentual"] = 0
        elif titulares:
            incerto = True
            _alerta(alertas, "erro", f"{ato['id']}: não foi possível relacionar os transmitentes aos titulares anteriores.", fnt_ato, "proprietarios")

        titulares = [t for t in titulares if t["percentual"] is None or t["percentual"] > 0.0001]

        # Atribui aos adquirentes
        expl = [p["pct_explicito"] for p in adq]
        novos = []
        if all(v is not None for v in expl) and expl:
            s = sum(expl)
            for p in adq:
                v = p["pct_explicito"]
                if T is not None and abs(s - 100) < 0.05 and abs(T - 100) > 0.05:
                    pct = round(v * T / 100, 6)
                    obs = f"{v:g}% da fração transmitida de {T:g}% = {pct:g}% do imóvel."
                    origem = "calculado"
                elif T is not None and abs(s - T) < 0.05:
                    pct, obs, origem = v, None, "declarado"
                else:
                    pct, obs, origem = v, None, "declarado"
                    if T is not None:
                        incerto = True
                        _alerta(alertas, "alerta", f"{ato['id']}: percentuais dos adquirentes somam {s:g}% e a fração transmitida é {T:g}%.", fnt_ato)
                novos.append(_titular(p, pct, ato, origem, obs))
        elif len(adq) == 1:
            if T is None:
                _alerta(alertas, "alerta", f"{ato['id']}: fração adquirida por {adq[0]['nome']} não pôde ser determinada.", fnt_ato)
            novos.append(_titular(adq[0], T, ato, "fracao_transmitida" if T is not None else "nao_declarado"))
        else:
            for p in adq:
                t = _titular(p, p["pct_explicito"], ato, "declarado" if p["pct_explicito"] else "nao_declarado")
                if p["pct_explicito"] is None:
                    t["obs"].append("Percentual não declarado no ato. Presunção legal de partes iguais (CC art. 1.315, p. único) "
                                    + (f"resultaria em {T / len(adq):.4g}% — " if T else "")
                                    + "não aplicada automaticamente; requer conferência.")
                novos.append(t)
            if any(p["pct_explicito"] is None for p in adq):
                _alerta(alertas, "alerta", f"{ato['id']}: {len(adq)} adquirentes sem percentual individual declarado.", fnt_ato, "proprietarios")

        # Doação com reserva de usufruto / nua-propriedade
        if re.search(r"RESERVA\s+D[EO]\s+USUFRUTO|NUA[\s-]+PROPRIEDADE|NU[\s-]+PROPRIETARI", f_ato):
            usuf = ", ".join(p["nome"] or "" for p in trans) or "transmitente(s)"
            onus.append({"ato": ato["id"], "tipo": "Usufruto (reserva)", "favorecido": usuf, "ativo": True, "data": ato["data"],
                         "fonte": fonte(doc, ato["ini"], ato["ini"] + 260, ato["id"])})
            for t in novos:
                t["nua_propriedade"] = True
                t["obs"].append(f"Nua-propriedade; usufruto reservado a {usuf} ({ato['id']}).")

        for n in novos:
            exist = next((t for t in titulares if _mesma_pessoa(n, t)), None)
            if exist:
                if exist["percentual"] is not None and n["percentual"] is not None:
                    exist["percentual"] = round(exist["percentual"] + n["percentual"], 6)
                else:
                    exist["percentual"] = None
                exist["obs"].append(f"Ampliou sua parte em {ato['id']}.")
                exist["ato_aquisicao"] = f"{exist['ato_aquisicao']} e {ato['id']}"
                exist["data_aquisicao"] = n["data_aquisicao"]
            else:
                titulares.append(n)
        if incerto:
            for t in titulares:
                if not any("incert" in o for o in t["obs"]):
                    t["obs"].append(f"Interpretação de {ato['id']} requer conferência.")

        historico.append({"ato": ato["id"], "natureza": ato["natureza_rotulo"], "data": ato["data"], "pagina": ato["pagina"],
                          "adquirentes": [p["nome"] for p in adq], "transmitentes": [p["nome"] for p in trans],
                          "fracao": fracao, "fonte": fnt_ato})

    # ---------- 3) Usufruto extinto por óbito/renúncia averbado sem 'cancelamento' no título ----------
    for ato in atos:
        if ato["natureza"] in ("estado_civil", "outro") and re.search(r"USUFRUTO", doc.fold[ato["ini"]:ato["fim"]]) and \
                re.search(r"EXTIN|OBITO|RENUNCIA|CONSOLIDA", doc.fold[ato["ini"]:ato["fim"]]):
            for o in onus:
                if o["ativo"] and o["tipo"].startswith("Usufruto"):
                    o["ativo"] = False
                    o["cancelado_por"] = ato["id"]
            for t in titulares:
                if t["nua_propriedade"]:
                    t["nua_propriedade"] = False
                    t["obs"].append(f"Usufruto extinto em {ato['id']}: propriedade plena.")

    # ---------- 4) Validações finais ----------
    ativos_usuf = [o for o in onus if o["ativo"] and o["tipo"].startswith("Usufruto")]
    if ativos_usuf:
        for o in ativos_usuf:
            _alerta(alertas, "alerta", f"Usufruto ativo ({o['ato']}) em favor de {o['favorecido']}. "
                    "O usufrutuário NÃO é proprietário; confira quem deve constar como contribuinte.", o["fonte"], "proprietarios")
    for o in onus:
        if o["ativo"] and o["tipo"] == "Alienação fiduciária":
            _alerta(alertas, "info", f"Alienação fiduciária ativa ({o['ato']}) em favor de {o['favorecido']}. "
                    "Titulares listados são os devedores fiduciantes.", o["fonte"])

    pcts = [t["percentual"] for t in titulares]
    soma = round(sum(p for p in pcts if p is not None), 4) if pcts else None
    if not titulares:
        _alerta(alertas, "erro", "Nenhum proprietário atual identificado.", None, "proprietarios")
    elif any(p is None for p in pcts):
        _alerta(alertas, "alerta", "Há proprietário(s) sem percentual fundamentado no documento — soma não verificável.", None, "proprietarios")
    elif abs(soma - 100) > 0.01:
        _alerta(alertas, "erro", f"Soma dos percentuais dos proprietários atuais = {soma:g}% (esperado 100%).", None, "proprietarios")

    for t in titulares:
        if t["documento"] and t["documento_valido"] is False:
            _alerta(alertas, "alerta", f"{t['tipo_documento']} {t['documento']} de {t['nome']} com dígito verificador inválido (possível erro de leitura).",
                    t["fonte"], "proprietarios")
        if not t["documento"]:
            t["obs"].append("CPF/CNPJ não localizado no ato de aquisição.")
        if t["percentual"] is not None:
            t["percentual"] = round(t["percentual"], 4)
        t["data_aquisicao_br"] = data_br(t["data_aquisicao"])

    return {
        "atuais": titulares,
        "soma_percentual": soma if not any(p is None for p in pcts) else None,
        "historico": historico,
        "onus": onus,
        "alertas": alertas,
    }

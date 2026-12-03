"""Extração das características do imóvel: identificação, áreas, medidas, confrontantes, edificações."""
import re

from .texto import Documento, campo, fmt_num, fonte, limpa, num_br

NUM = r"(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)"
UN_AREA = r"\s*(?:M2|M²|M\s?²|METROS?\s+QUADRADOS?|MTS?2)"
LOGR = (r"(?:RUA|AVENIDA|AV\.|TRAVESSA|TV\.|ESTRADA|ESTR\.|RODOVIA|ROD\.|SERVIDAO|ALAMEDA|PRACA|BECO|ACESSO|"
        r"VIA|LADEIRA|CAMINHO|R\.)")


def _busca(doc, pat, ini, fim, flags=0):
    return re.compile(pat, flags).search(doc.fold, ini, fim)


def _todos(doc, pat, ini, fim):
    return list(re.compile(pat).finditer(doc.fold, ini, fim))


def _orig(doc, m, g=1):
    return doc.texto[m.start(g): m.end(g)]


RE_CONTEXTO_CONF = re.compile(r"(?:CONFRONT\w*|DIVIS\w*|EXTREM\w*|LIMITA\w*|DIVIDINDO|COM\s+TERRAS|DE\s+PROPRIEDADE)[^;]{0,60}$|\bCOM\s*(?:O|A|OS|AS)?\s*$")


def _primeiro_fora_confrontacao(doc, pat, ini, fim):
    """Primeira ocorrência que não esteja descrevendo um confrontante ('confrontando com o Lote 08...')."""
    for m in re.compile(pat).finditer(doc.fold, ini, fim):
        antes = doc.fold[max(ini, m.start() - 70): m.start()]
        if RE_CONTEXTO_CONF.search(antes):
            continue
        return m
    return None


def numero_matricula(doc, abertura, atos):
    m = _busca(doc, r"MATRICULA\s*(?:N[º°O.]*|NUMERO|NR\.?)?\s*[:\-]?\s*(\d{1,3}(?:\.\d{3})+|\d{1,7})\b", 0, min(len(doc.fold), 3000))
    if m:
        return campo(_orig(doc, m).strip(), fonte(doc, m.start(), m.end()))
    refs = [a["matricula_ref"] for a in atos if a.get("matricula_ref")]
    if refs:
        a = next(a for a in atos if a.get("matricula_ref"))
        return campo(refs[0], fonte(doc, a["ini"], a["ini"] + 30, a["id"]),
                     obs="Número obtido da referência dos atos (cabeçalho não localizado).", status="duvidoso")
    return campo()


def cnm(doc):
    m = _busca(doc, r"\bCNM\s*[:\-]?\s*(\d{6}\.\d\.\d{7}-\d{2})", 0, len(doc.fold))
    return campo(_orig(doc, m), fonte(doc, m.start(), m.end())) if m else campo()


def cartorio(doc):
    m = _busca(doc, r"((?:(?:OFICIO|CARTORIO|SERVICO)\s+(?:D[EO]\s+)?)?(?:REGISTRO\s+DE\s+IMOVEIS|REGISTRO\s+IMOBILIARIO)[^\n]{0,80})", 0, min(len(doc.fold), 2500))
    return campo(limpa(_orig(doc, m)), fonte(doc, m.start(), m.end())) if m else campo()


def _ultimo_por_atos(doc, atos, naturezas, pat):
    """Valor mais recente atualizado por averbação (ex.: inscrição imobiliária, novo logradouro)."""
    achado = None
    for a in atos:
        if a["natureza"] not in naturezas:
            continue
        m = _busca(doc, pat, a["ini"], a["fim"])
        if m:
            achado = (a, m)
    return achado


RE_INSCR = (r"(?:INSCRI[CÇ]AO|INSCRITO|CADASTRAD[OA])\s+(?:IMOBILIARIA|CADASTRAL|MUNICIPAL|NA\s+PREFEITURA[^\n]{0,40}?SOB)"
            r"(?:\s+(?:MUNICIPAL|N[º°O.]*|SOB\s+O\s+N[º°O.]*|DE\s+N[º°O.]*))*\s*[:\-]?\s*(\d[\d.\-/ ]{3,28}\d)")
RE_INSCR2 = r"CADASTRO\s+(?:MUNICIPAL|IMOBILIARIO)\s*(?:N[º°O.]*)?\s*[:\-]?\s*(\d[\d.\-/ ]{3,28}\d)"


def inscricao(doc, abertura, atos):
    ach = _ultimo_por_atos(doc, atos, {"inscricao", "logradouro", "construcao", "retificacao", "outro"}, RE_INSCR)
    ach = ach or _ultimo_por_atos(doc, atos, {"inscricao", "outro"}, RE_INSCR2)
    if ach:
        a, m = ach
        return campo(limpa(_orig(doc, m)), fonte(doc, m.start(), m.end(), a["id"], folga=40))
    m = _busca(doc, RE_INSCR, abertura["ini"], abertura["fim"]) or _busca(doc, RE_INSCR2, abertura["ini"], abertura["fim"])
    if m:
        return campo(limpa(_orig(doc, m)), fonte(doc, m.start(), m.end(), "Abertura", folga=40))
    return campo()


RE_END = (r"(?:SITUAD[OA]|LOCALIZAD[OA]|COM\s+FRENTE\s+PARA|FAZENDO\s+FRENTE\s+PARA|SITO|SITA|A|À|NA|NO)\s+(?:A\s+|NA\s+|NO\s+)?"
          r"(" + LOGR + r"\s+[^,;]{3,70}?(?:,\s*(?:N[º°O.]*|NUMERO)\s*\d+[A-Z]?)?)"
          r"(?=\s*[,;.]|\s+(?:N[º°O]\.?\s*\d|NO\s+BAIRRO|BAIRRO|LOTE|ESQUINA|COM\s+A\s+AREA|MEDINDO|EM\s+|NESTA|NESTE|CONSTITUID))")


def endereco(doc, abertura, atos):
    ach = _ultimo_por_atos(doc, atos, {"logradouro"}, r"(?:PASSOU\s+A\s+DENOMINAR-SE|DENOMINAD[OA]|ATUAL(?:MENTE)?|PARA\s+A?)\s+(" + LOGR + r"\s+[^,;.]{3,70}?)(?=\s*[,;.]|$)")
    m = _primeiro_fora_confrontacao(doc, RE_END, abertura["ini"], abertura["fim"])
    num = None
    if m:
        n2 = re.compile(r"\s*,?\s*(?:N[º°O.]+|NUMERO|PREDIAL\s+N[º°O.]*)\s*(\d{1,6}[A-Z]?)\b").match(doc.fold, m.end(1))
        if n2 and not re.search(r"N[º°O.]*\s*\d", doc.fold[m.start(1):m.end(1)]):
            num = _orig(doc, n2)
    if ach:
        a, m2 = ach
        val = limpa(_orig(doc, m2))
        return campo(val, fonte(doc, m2.start(), m2.end(), a["id"], folga=30),
                     obs="Logradouro atualizado por averbação." + (f" Endereço original: {limpa(_orig(doc, m))}" if m else ""))
    if m:
        val = limpa(_orig(doc, m))
        # corta a continuação da descrição de medidas ("... Servidão X e com igual metragem nos fundos")
        val = re.split(r"(?i)\s+(?:e\s+)?com\s+igual\b|\s+e\s+com\s|\s+igual\s+m|\s+(?:nos|aos)\s+fundos\b|\s+medindo\b", val)[0].strip(" ,;-")
        if num and num not in val:
            val += f", nº {num}"
        return campo(val, fonte(doc, m.start(), m.end(), "Abertura", folga=30))
    return campo()


def bairro(doc, abertura, atos):
    m = _busca(doc, r"\b(?:BAIRRO|LOCALIDADE)\s*(?:DE\s+|DO\s+|DA\s+|DENOMINADO\s+)?[:\-]?\s*([A-Z][A-Z .'\n-]{2,40}?)(?=\s*[,;.(]|\s+(?:NESTA|NESTE|NO\s+MUNICIPIO|MUNICIPIO|EM\s+|COM\s+|LOTE|QUADRA))",
               abertura["ini"], abertura["fim"])
    return campo(limpa(_orig(doc, m)).title(), fonte(doc, m.start(), m.end(), "Abertura", folga=20)) if m else campo()


def lote_quadra(doc, abertura):
    res = {}
    m = _primeiro_fora_confrontacao(doc, r"\bLOTE\s*(?:DE\s+TERRAS?\s+)?(?:N[º°O.]*|NUMERO|SOB\s+O\s+N[º°O.]*)?\s*[:\-]?\s*(\d{1,4}[A-Z]?(?:-[A-Z0-9]+)?)\b", abertura["ini"], abertura["fim"])
    res["lote"] = campo(_orig(doc, m), fonte(doc, m.start(), m.end(), "Abertura", folga=20)) if m else campo()
    m = _primeiro_fora_confrontacao(doc, r"\bQUADRA\s*(?:N[º°O.]*|NUMERO)?\s*[:\-]?\s*([A-Z0-9]{1,4}(?:-[A-Z0-9]+)?)\b", abertura["ini"], abertura["fim"])
    res["quadra"] = campo(_orig(doc, m), fonte(doc, m.start(), m.end(), "Abertura", folga=20)) if m else campo()
    m = _busca(doc, r"\b(?:LOTEAMENTO|CONDOMINIO|DESMEMBRAMENTO|JARDIM|RESIDENCIAL|PARQUE)\s+(?:DENOMINADO\s+|RESIDENCIAL\s+)?[\"“']?([A-Z0-9][A-Z0-9 .'\n-]{2,50}?)[\"”']?(?=\s*[,;.(]|\s+(?:NESTA|NO\s+|SITUAD|LOCALIZ|APROVAD|REGISTRAD|INSCRIT|COM\s))",
               abertura["ini"], abertura["fim"])
    res["loteamento"] = campo(limpa(_orig(doc, m)).title(), fonte(doc, m.start(), m.end(), "Abertura", folga=25)) if m else campo()
    return res


RE_AREA = r"\bAREA\s+(?:TOTAL\s+|SUPERFICIAL\s+|DE\s+TERRAS?\s+|DO\s+TERRENO\s+|REAL\s+)?(?:DE\s+|COM\s+|=\s*|:\s*)?" + NUM + UN_AREA
RE_AREA_HA = r"\bAREA\s+(?:TOTAL\s+|SUPERFICIAL\s+)?(?:DE\s+)?" + NUM + r"\s*(?:HA\b|HECTARES?)"


def area_terreno(doc, abertura, atos):
    # Retificação de área por averbação prevalece sobre a abertura
    for a in reversed(atos):
        if a["natureza"] == "retificacao":
            m = _busca(doc, r"(?:PASSOU\s+A\s+TER|PASSA\s+A\s+TER|RETIFICAD[AO]\s+PARA|AREA\s+RETIFICADA)[^.;]{0,60}?" + NUM + UN_AREA, a["ini"], a["fim"])
            if m:
                return campo(num_br(_orig(doc, m)), fonte(doc, m.start(), m.end(), a["id"], folga=20), unidade="m²",
                             obs="Área retificada por averbação.")
    # Descrição do terreno na abertura: ignora áreas construídas
    for m in _todos(doc, RE_AREA, abertura["ini"], abertura["fim"]):
        antes = doc.fold[max(0, m.start() - 40): m.start()]
        if re.search(r"CONSTRU|EDIFICA|PRIVATIV|COMUM", antes + doc.fold[m.start(): m.start() + 25]):
            continue
        return campo(num_br(_orig(doc, m)), fonte(doc, m.start(), m.end(), "Abertura", folga=20), unidade="m²")
    m = _busca(doc, RE_AREA_HA, abertura["ini"], abertura["fim"])
    if m:
        ha = num_br(_orig(doc, m))
        return campo(round(ha * 10000, 2) if ha is not None else None, fonte(doc, m.start(), m.end(), "Abertura", folga=20),
                     unidade="m²", obs=f"Informada em hectares ({_orig(doc, m)} ha).")
    return campo()


RE_CONSTR = r"(?:AREA\s+(?:TOTAL\s+)?CONSTRUIDA|AREA\s+EDIFICADA|COM\s+(?:A\s+)?AREA(?:\s+TOTAL)?)\s*(?:DE\s+|:\s*)?" + NUM + UN_AREA


def edificacoes(doc, abertura, atos):
    """Lista de averbações de construção/ampliação/demolição com a área de cada uma."""
    itens = []
    for a in atos:
        if a["natureza"] != "construcao":
            continue
        f = doc.fold[a["ini"]: a["fim"]]
        m = _busca(doc, RE_CONSTR, a["ini"], a["fim"]) or _busca(doc, NUM + UN_AREA, a["ini"], a["fim"])
        tipo = "demolicao" if "DEMOLI" in f else "ampliacao" if "AMPLIA" in f else "construcao"
        desc_m = re.search(r"(CASA|RESIDENCIA|PREDIO|EDIFICIO|GALPAO|SALA|APARTAMENTO|EDIFICACAO|CONSTRUCAO)[^.;]{0,140}", f)
        desc = limpa(doc.texto[a["ini"] + desc_m.start(): a["ini"] + desc_m.end()]) if desc_m else None
        total = None
        mt = re.search(r"AREA\s+TOTAL\s+CONSTRUIDA\s*(?:DE\s+|:\s*)?" + NUM + UN_AREA, f)
        if mt:
            total = num_br(mt.group(1))
        itens.append({
            "ato": a["id"], "tipo": tipo, "descricao": desc,
            "area": num_br(_orig(doc, m)) if m else None,
            "area_total_declarada": total,
            "fonte": fonte(doc, m.start() if m else a["ini"], m.end() if m else min(a["fim"], a["ini"] + 200),
                           a["id"], folga=30),
        })
    # construção descrita já na abertura ("com uma casa de alvenaria de 80,00m²")
    m = _busca(doc, r"(?:AREA\s+(?:TOTAL\s+)?CONSTRUIDA|AREA\s+EDIFICADA)\s*(?:DE\s+|:\s*)?" + NUM + UN_AREA,
               abertura["ini"], abertura["fim"])
    if m:
        itens.insert(0, {"ato": "Abertura", "tipo": "construcao", "descricao": None, "area": num_br(_orig(doc, m)),
                         "area_total_declarada": None, "fonte": fonte(doc, m.start(), m.end(), "Abertura", folga=40)})
    return itens


def area_construida(itens):
    if not itens:
        return campo(obs="Nenhuma averbação de construção localizada na matrícula.")
    declarada = [i for i in itens if i["area_total_declarada"]]
    if declarada:
        u = declarada[-1]
        return campo(u["area_total_declarada"], u["fonte"], unidade="m²", obs="Área total construída declarada na averbação.")
    if any(i["tipo"] == "demolicao" for i in itens):
        return campo(None, itens[-1]["fonte"], status="duvidoso", unidade="m²",
                     obs="Há averbação de demolição: área construída atual exige conferência.")
    areas = [i["area"] for i in itens if i["area"]]
    if not areas:
        return campo(None, itens[-1]["fonte"], status="duvidoso", obs="Averbação de construção sem área identificada.")
    if len(areas) == 1:
        return campo(areas[0], itens[0]["fonte"], unidade="m²")
    soma = round(sum(areas), 2)
    return campo(soma, itens[-1]["fonte"], status="duvidoso", unidade="m²",
                 obs="Soma das áreas averbadas (" + " + ".join(fmt_num(a) for a in areas) + "). Verificar se as averbações são acréscimos.")


# ---------------- Medidas e confrontantes (descrição por lados) ----------------

LADOS = [
    ("frente", r"\bFRENTE\b"),
    ("fundos", r"\bFUNDOS?\b"),
    ("lateral_direita", r"\b(?:LADO|LATERAL|DIVISA)\s+DIREIT[OA]\b|\bA\s+DIREITA\b|\bPELA\s+DIREITA\b"),
    ("lateral_esquerda", r"\b(?:LADO|LATERAL|DIVISA)\s+ESQUERD[OA]\b|\bA\s+ESQUERDA\b|\bPELA\s+ESQUERDA\b"),
]
RE_MED = r"(?<![\d.,])" + NUM + r"\s*(?:M\b|MTS?\b|METROS?\b|M\s*\()"
RE_CONF = r"(?:CONFRONTA(?:NDO)?(?:-SE)?\s+COM|EXTREMANDO\s+COM|DIVIDINDO\s+COM|DIVISANDO\s+COM|LIMITANDO-SE\s+COM|COM\s+FRENTE\s+PARA|PARA\s+(?:A|O)|COM\s+(?:O|A|OS|AS|TERRAS|TERRENO|IMOVEL|LOTE|PROPRIEDADE|ESPOLIO|HERDEIROS)\b)\s*(.{3,120}?)(?=\s*[;]|\.\s|,\s*(?:E\s+)?(?:FUNDOS|LADO|LATERAL|PELA|A\s+DIREITA|A\s+ESQUERDA|MEDINDO|E\s+\d)|\s+E\s+(?:FUNDOS|LADO|LATERAL|PELA|DE\s+OUTRO|A\s+DIREITA|A\s+ESQUERDA)|$)"


def medidas_confrontantes(doc, abertura):
    ini, fim = abertura["ini"], abertura["fim"]
    f = doc.fold
    ocorr = []
    for lado, pat in LADOS:
        for m in re.finditer(pat, f[ini:fim]):
            ocorr.append((ini + m.start(), ini + m.end(), lado))
    ocorr.sort()
    res = {lado: {"medida": campo(unidade="m"), "confrontante": campo()} for lado, _ in LADOS}
    if not ocorr:
        return res, []

    # janelas: de uma ocorrência até a próxima ocorrência de lado (ou ';' fim de frase)
    usados = set()
    trechos = []
    for i, (a, b, lado) in enumerate(ocorr):
        if lado in usados:
            continue
        prox = ocorr[i + 1][0] if i + 1 < len(ocorr) else min(fim, b + 300)
        # início: limite da cláusula anterior (para "medindo 12,00m de frente")
        ant_lim = max(f.rfind(";", ini, a), f.rfind(", E ", ini, a), ocorr[i - 1][1] if i > 0 else ini)
        antes = f[max(ant_lim, a - 60): a]
        depois = f[b: prox]
        med = None
        md = re.search(RE_MED, depois[:80])
        mb = list(re.finditer(RE_MED, antes))
        if md and not re.search(r"CONFRONT|COM\s+O\s|COM\s+A\s", depois[: md.start()]):
            med = (b + md.start(1), b + md.end(1))
        elif mb:
            med = (max(ant_lim, a - 60) + mb[-1].start(1), max(ant_lim, a - 60) + mb[-1].end(1))
        elif md:
            med = (b + md.start(1), b + md.end(1))
        igual = re.search(r"IGUAL\s+MEDIDA|MESMA\s+MEDIDA|IGUAL\s+METRAGEM", depois[:60] + antes[-40:])
        conf = re.search(RE_CONF, depois, re.S)
        janela_ini, janela_fim = min(a, med[0] if med else a), max(b, (b + conf.end(1)) if conf else b + 40)
        fnt = fonte(doc, janela_ini, janela_fim, "Abertura")
        if med:
            res[lado]["medida"] = campo(num_br(doc.texto[med[0]:med[1]]), fnt, unidade="m")
        elif igual:
            res[lado]["medida"] = campo(None, fnt, status="duvidoso", unidade="m", igual_a="frente",
                                        obs="Descrita como 'igual medida' — confira o lado de referência.")
        if conf:
            val = re.sub(r"^(?:o|a|os|as)\s+", "", limpa(doc.texto[b + conf.start(1): b + conf.end(1)]), flags=re.I)
            val = re.split(r",?\s+(?:com\s+(?:a\s+)?área|medindo|com\s+\d)", val, flags=re.I)[0]
            val = re.sub(r"[\s,;]+(?:com|e|e\s+com)$", "", val, flags=re.I).strip(" ,;")
            res[lado]["confrontante"] = campo(val, fnt)
        usados.add(lado)
        trechos.append(fnt)

    # "igual medida" nos fundos referindo-se à frente
    for lado in ("fundos",):
        c = res[lado]["medida"]
        if c.get("igual_a") == "frente" and res["frente"]["medida"]["valor"] is not None:
            c.update(valor=res["frente"]["medida"]["valor"], status="extraido", obs="'Igual medida' à frente, conforme descrição.")

    # "de ambos os lados" / "em cada lado" / "por X m da frente aos fundos" → aplica às duas laterais
    m = re.search(r"(?:POR\s+)?" + NUM + r"\s*(?:M\b|METROS?\b)[^;]{0,60}?(?:DA\s+FRENTE\s+AOS\s+FUNDOS|DE\s+AMBOS\s+OS\s+LADOS|EM\s+AMBOS\s+OS\s+LADOS|DE\s+CADA\s+LADO|NAS\s+LATERAIS|EXTENSAO)", f[ini:fim])
    if m:
        v = num_br(m.group(1))
        fnt = fonte(doc, ini + m.start(), ini + m.end(), "Abertura")
        for lado in ("lateral_direita", "lateral_esquerda"):
            if res[lado]["medida"]["valor"] is None:
                res[lado]["medida"] = campo(v, fnt, unidade="m", obs="Medida comum às duas laterais, conforme descrição.")
    # "de um lado com X e de outro lado com Y" (sem direita/esquerda definidos)
    m = re.search(r"DE\s+UM\s+LADO\s*,?\s*COM\s+(.{3,100}?)\s*,?\s*E\s*,?\s+(?:DE|DO)\s+OUTRO(?:\s+LADO)?\s*,?\s*COM\s+(.{3,100}?)(?=[;.]\s|,\s*(?:E\s+)?FUNDOS|$)", f[ini:fim], re.S)
    if m:
        fnt = fonte(doc, ini + m.start(), ini + m.end(), "Abertura")
        for lado, g in (("lateral_direita", 1), ("lateral_esquerda", 2)):
            if res[lado]["confrontante"]["valor"] is None:
                res[lado]["confrontante"] = campo(limpa(doc.texto[ini + m.start(g): ini + m.end(g)]), fnt, status="duvidoso",
                                                  obs="A matrícula diz 'de um lado'/'de outro lado', sem indicar direita/esquerda.")
    return res, trechos


def _conferir_numero(c_mat, c_cnm, atos):
    """Confere o número lido na abertura com o CNM (os 7 dígitos após o tipo de livro) e com o sufixo dos atos
    ("R-9-561"). Se o número lido diverge e o CNM e os atos concordam entre si, adota o do CNM, como duvidoso."""
    lido = re.sub(r"\D", "", str(c_mat.get("valor") or "")).lstrip("0")
    m = re.search(r"\d{6}\.\d\.(\d{7})-\d{2}", c_cnm.get("valor") or "")
    pelo_cnm = m.group(1).lstrip("0") if m else None
    sufixos = [re.sub(r"\D", "", a.get("matricula_ref") or "").lstrip("0") for a in atos if a.get("matricula_ref")]
    pelos_atos = max(set(sufixos), key=sufixos.count) if sufixos else None
    if not pelo_cnm or pelo_cnm == lido:
        return c_mat
    if pelos_atos and pelos_atos != pelo_cnm:
        return c_mat  # fontes discordam entre si: mantém a leitura e deixa para a conferência
    valor = fmt_num(int(pelo_cnm), 0) if len(pelo_cnm) > 3 else pelo_cnm
    obs = (f"Número lido na abertura ({c_mat.get('valor') or 'não localizado'}) diverge do CNM"
           + (" e da numeração dos atos" if pelos_atos else "") + f"; adotado {valor}. Conferir no original.")
    return campo(valor, c_cnm.get("fonte"), status="duvidoso", obs=obs)


def extrair_imovel(doc: Documento, abertura, atos):
    lq = lote_quadra(doc, abertura)
    edifs = edificacoes(doc, abertura, atos)
    medidas, _ = medidas_confrontantes(doc, abertura)
    m = _busca(doc, r"\b(URBANO|RURAL)\b", abertura["ini"], abertura["fim"])
    m_desc = _busca(doc, r"\bIMOVEL\s*[:\-]\s*", abertura["ini"], abertura["fim"])
    descricao = None
    if m_desc:
        descricao = campo(limpa(doc.texto[m_desc.end(): min(abertura["fim"], m_desc.end() + 1500)]).split("PROPRIETARI")[0][:1500],
                          fonte(doc, m_desc.start(), m_desc.end() + 60, "Abertura"))
    c_mat, c_cnm = numero_matricula(doc, abertura, atos), cnm(doc)
    c_mat = _conferir_numero(c_mat, c_cnm, atos)
    return {
        "identificacao": {
            "matricula": c_mat,
            "cnm": c_cnm,
            "cartorio": cartorio(doc),
            "inscricao_imobiliaria": inscricao(doc, abertura, atos),
            "endereco": endereco(doc, abertura, atos),
            "bairro": bairro(doc, abertura, atos),
            "lote": lq["lote"],
            "quadra": lq["quadra"],
            "loteamento": lq["loteamento"],
            "zona": campo(m.group(1).title(), fonte(doc, m.start(), m.end(), "Abertura", folga=30)) if m else campo(),
        },
        "terreno": {
            "area": area_terreno(doc, abertura, atos),
            "descricao": descricao or campo(),
            "medidas": medidas,
        },
        "edificacoes": {
            "area_construida": area_construida(edifs),
            "itens": edifs,
        },
    }

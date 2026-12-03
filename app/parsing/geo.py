"""Coordenadas, memorial descritivo e polígono do croqui. Nunca completa dados ausentes:
se não houver informação suficiente, retorna `possivel=False` com o motivo."""
import math
import re

from .. import config
from ..geodesy import DATUMS, NOME_DATUM, epsg_utm, fator_escala, geo_para_utm, utm_para_wgs84
from .texto import Documento, fmt_num, fonte, limpa, num_br

NUMC = r"(\d{1,3}(?:[.\s]\d{3})+(?:[.,]\d{1,4})?|\d{5,8}(?:[.,]\d{1,4})?)"
RE_E_N = re.compile(r"\b(?:E|ESTE|X)\s*[=:]?\s*" + NUMC + r"\s*(?:M\b)?[\s,;e]*(?:E\s+)?(?:\bN|NORTE|\bY)\s*[=:]?\s*" + NUMC)
RE_N_E = re.compile(r"\b(?:N|NORTE|Y)\s*[=:]?\s*" + NUMC + r"\s*(?:M\b)?[\s,;e]*(?:E\s+)?(?:\bE|ESTE|\bX)\s*[=:]?\s*" + NUMC)
RE_ROTULO = re.compile(r"(?:VERTICE|PONTO|MARCO|ESTACA|PIQUETE)\s*[-.:]?\s*([A-Z]{0,3}[-.]?\d{1,4}[A-Z]?)|\b((?:V|P|M|PT|MP|E)[-.]?\d{1,4}[A-Z]?)\b")
DMS = r"(\d{1,3})\s*[°º]\s*(\d{1,2})\s*['’′]\s*(\d{1,2}(?:[.,]\d+)?)?\s*(?:\"|''|”|″)?"
RE_LAT = re.compile(r"LAT(?:ITUDE)?\s*[:=]?\s*(?:" + DMS + r"\s*([NS])?|(-?\d{1,2}[.,]\d{4,}))")
RE_LON = re.compile(r"LONG(?:ITUDE)?\s*[:=]?\s*(?:" + DMS + r"\s*([WOE])?|(-?\d{1,3}[.,]\d{4,}))")
RE_AZ = re.compile(r"AZIMUTE\s*(?:PLANO\s*|VERDADEIRO\s*|DE\s*)?(?:DE\s*)?" + DMS)
RE_RUMO = re.compile(r"RUMO\s*(?:DE\s*)?" + DMS + r"\s*(NE|SE|SW|SO|NW|NO|N\s*E|S\s*E|S\s*W|S\s*O|N\s*W|N\s*O)")
RE_DIST = re.compile(r"(?:DISTANCIA|EXTENSAO|MEDINDO|COM)\s*(?:DE\s*)?(\d{1,5}(?:[.,]\d{1,4})?)\s*(?:M\b|METROS?)")
RE_CONF_SEG = re.compile(r"CONFRONTA(?:NDO)?(?:-SE)?\s+COM\s+(.{3,140}?)(?=\s*[;]|\.\s|,\s*(?:DAI|DESTE|DESSE|SEGUE|ATE|MEDINDO|NA\s+DISTANCIA|COM\s+(?:DISTANCIA|EXTENSAO|AZIMUTE|RUMO))|"
                         r"\s+(?:DAI|DESTE|DESSE)\b|\s+(?:COM|NA|NUMA)\s+(?:DISTANCIA|EXTENSAO|AZIMUTE|RUMO)|\s+MEDINDO|\s+ATE\s+(?:O|A)\s+(?:VERTICE|MARCO|PONTO|ESTACA)|$)", re.S)


def _dms(g, m, s):
    return int(g) + int(m) / 60 + (float(str(s).replace(",", ".")) if s else 0) / 3600


def detectar_sistema(doc: Documento, ini=0, fim=None):
    f = doc.fold[ini:fim]
    datum, fuso, d_trecho, f_trecho = None, None, None, None
    pats = [("SIRGAS2000", r"SIRGAS\s*[-/]?\s*2000|\bSIRGAS\b"), ("SAD69", r"SAD\s*[-/]?\s*69|SAD-?1969"),
            ("CORREGO_ALEGRE", r"CORREGO\s+ALEGRE"), ("WGS84", r"WGS\s*[-/]?\s*84")]
    achados = [(m.start(), k, m) for k, p in pats for m in re.finditer(p, f)]
    if achados:
        nomes = {k for _, k, _ in achados}
        pos, datum, m = sorted(achados)[0]
        d_trecho = fonte(doc, ini + m.start(), ini + m.end(), folga=40)
        if len(nomes) > 1:
            d_trecho["obs"] = "Mais de um datum citado no documento: " + ", ".join(NOME_DATUM[n] for n in sorted(nomes))
    m = re.search(r"FUSO\s*(?:UTM\s*)?[:\-]?\s*(\d{2})\s*([NS])?|ZONA\s*(?:UTM\s*)?[:\-]?\s*(\d{2})\s*([NS])?", f)
    if m:
        fuso = int(m.group(1) or m.group(3))
        f_trecho = fonte(doc, ini + m.start(), ini + m.end(), folga=30)
    else:
        m = re.search(r"(?:\bMC\b|MERIDIANO\s+CENTRAL)\s*(?:DE\s*)?[:=\-]?\s*-?\s*(\d{2})\s*[°º]?\s*(?:W|WGR|O)?", f)
        if m and int(m.group(1)) in (33, 39, 45, 51, 57, 63, 69, 75):
            fuso = int((183 - int(m.group(1))) / 6)
            f_trecho = fonte(doc, ini + m.start(), ini + m.end(), folga=30)
    return datum, fuso, d_trecho, f_trecho


def _rotulo_antes(f, pos):
    janela = f[max(0, pos - 60): pos]
    ms = list(RE_ROTULO.finditer(janela))
    if not ms:
        return None
    m = ms[-1]
    return re.sub(r"[-.\s]", "", m.group(1) or m.group(2))


def coordenadas_utm(doc: Documento):
    pts = []
    usados = []
    for rx, ordem in ((RE_E_N, "EN"), (RE_N_E, "NE")):
        for m in rx.finditer(doc.fold):
            if any(a <= m.start() < b for a, b in usados):
                continue
            a_, b_ = num_br(m.group(1).replace(" ", "")), num_br(m.group(2).replace(" ", ""))
            E, N = (a_, b_) if ordem == "EN" else (b_, a_)
            if E is None or N is None or not (100000 <= E <= 900000) or not (1000000 <= N <= 10000000):
                continue
            usados.append((m.start(), m.end()))
            pts.append({"pos": m.start(), "E": E, "N": N, "rotulo": _rotulo_antes(doc.fold, m.start()),
                        "fonte": fonte(doc, m.start(), m.end(), folga=25)})
    pts.sort(key=lambda p: p["pos"])
    return pts


def coordenadas_geo(doc: Documento):
    pts = []
    for ml in RE_LAT.finditer(doc.fold):
        mlon = RE_LON.search(doc.fold, ml.end(), ml.end() + 120)
        if not mlon:
            continue
        if ml.group(5):
            lat = num_br(ml.group(5))
        else:
            lat = _dms(ml.group(1), ml.group(2), ml.group(3))
            if (ml.group(4) or "S") == "S":
                lat = -abs(lat)
        if mlon.group(5):
            lon = num_br(mlon.group(5))
        else:
            lon = _dms(mlon.group(1), mlon.group(2), mlon.group(3))
            if (mlon.group(4) or "W") in ("W", "O"):
                lon = -abs(lon)
        if lat is None or lon is None or not (-35 <= lat <= 6) or not (-75 <= lon <= -30):
            continue
        pts.append({"pos": ml.start(), "lat": lat, "lon": lon, "rotulo": _rotulo_antes(doc.fold, ml.start()),
                    "fonte": fonte(doc, ml.start(), mlon.end(), folga=20)})
    return pts


def segmentos_memorial(doc: Documento, ini=0, fim=None):
    """Segmentos 'azimute/rumo + distância (+ confrontante)' na ordem do memorial."""
    fim = fim or len(doc.fold)
    f = doc.fold
    segs = []
    marcas = [(m.start(), m.end(), "az", m) for m in RE_AZ.finditer(f, ini, fim)] + \
             [(m.start(), m.end(), "rumo", m) for m in RE_RUMO.finditer(f, ini, fim)]
    marcas.sort()
    for k, (a, b, tipo, m) in enumerate(marcas):
        lim = marcas[k + 1][0] if k + 1 < len(marcas) else min(fim, b + 300)
        ang = _dms(m.group(1), m.group(2), m.group(3))
        if tipo == "rumo":
            q = re.sub(r"\s", "", m.group(4)).replace("O", "W")
            az = {"NE": ang, "SE": 180 - ang, "SW": 180 + ang, "NW": 360 - ang}[q]
        else:
            az = ang
        if not 0 <= az < 360:
            continue
        # distância: depois do ângulo, ou imediatamente antes (no mesmo trecho)
        md = RE_DIST.search(f, b, lim)
        if not md:
            prev_lim = marcas[k - 1][1] if k > 0 else max(ini, a - 160)
            cands = list(RE_DIST.finditer(f, max(prev_lim, a - 160), a))
            md = cands[-1] if cands else None
        if not md:
            continue
        dist = num_br(md.group(1))
        mc = RE_CONF_SEG.search(f, a, lim) or RE_CONF_SEG.search(f, max(ini, a - 200), a)
        conf = limpa(doc.texto[mc.start(1): mc.end(1)]) if mc else None
        segs.append({"azimute": az, "distancia": dist, "confrontante": conf, "tipo_angulo": tipo,
                     "fonte": fonte(doc, min(a, md.start()), max(b, md.end()), folga=10)})
    return segs


# ------------------------------- geometria -------------------------------

def area_shoelace(pts):
    s = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        s += x1 * y2 - x2 * y1
    return abs(s) / 2


def _inter(p1, p2, p3, p4):
    def ccw(a, b, c):
        return (c[1] - a[1]) * (b[0] - a[0]) - (b[1] - a[1]) * (c[0] - a[0])
    d1, d2, d3, d4 = ccw(p3, p4, p1), ccw(p3, p4, p2), ccw(p1, p2, p3), ccw(p1, p2, p4)
    return (d1 * d2 < 0) and (d3 * d4 < 0)


def auto_intersecao(pts):
    n = len(pts)
    for i in range(n):
        for j in range(i + 1, n):
            if abs(i - j) <= 1 or (i == 0 and j == n - 1):
                continue
            if _inter(pts[i], pts[(i + 1) % n], pts[j], pts[(j + 1) % n]):
                return (i, j)
    return None


def azimute(p, q):
    return (math.degrees(math.atan2(q[0] - p[0], q[1] - p[1])) + 360) % 360


def az_dms(az):
    g = int(az)
    m = int((az - g) * 60)
    s = (az - g - m / 60) * 3600
    if s >= 59.995:
        s, m = 0, m + 1
    if m >= 60:
        m, g = 0, g + 1
    return f"{g}°{m:02d}'{s:05.2f}\"".replace(".", ",")


def _alerta(lst, nivel, msg, fnt=None):
    lst.append({"nivel": nivel, "mensagem": msg, "fonte": fnt, "campo": "croqui"})


def _lados_poligono(pts, confs=None):
    lados = []
    n = len(pts)
    for i in range(n):
        p, q = pts[i], pts[(i + 1) % n]
        lados.append({"de": i, "para": (i + 1) % n, "distancia": round(math.dist(p, q), 3), "azimute": azimute(p, q),
                      "azimute_dms": az_dms(azimute(p, q)), "confrontante": (confs[i] if confs and i < len(confs) else None)})
    return lados


def montar_croqui(doc: Documento, imovel, area_registrada, sistema_manual=None):
    """Retorna dict com geometria e validações. `sistema_manual` = {'datum':..., 'fuso':...} vindo de edição humana."""
    alertas = []
    datum, fuso, d_fonte, f_fonte = detectar_sistema(doc)
    origem_sistema = "documento"
    if sistema_manual and sistema_manual.get("datum"):
        datum = sistema_manual["datum"]
        fuso = sistema_manual.get("fuso") or fuso
        origem_sistema = "informado_pelo_usuario"
    utm = coordenadas_utm(doc)
    geo = coordenadas_geo(doc)
    segs = segmentos_memorial(doc)
    res = {
        "possivel": False, "motivo": None, "metodo": None, "georreferenciado": False,
        "sistema": {"datum": datum, "datum_nome": NOME_DATUM.get(datum), "fuso": fuso, "hemisferio": "S",
                    "epsg": None, "origem": origem_sistema, "fonte_datum": d_fonte, "fonte_fuso": f_fonte,
                    "precisao_datum": DATUMS[datum][2] if datum else None},
        "vertices": [], "lados": [], "area_calculada": None, "area_registrada": area_registrada,
        "diferenca_area": None, "diferenca_area_pct": None, "perimetro": None, "fechamento": None,
        "orientacao": None, "alertas": alertas, "segmentos_memorial": segs,
        "coordenadas_encontradas": len(utm) + len(geo),
    }

    pts, rotulos, confs, fontes = None, [], None, []

    # ---------- A) vértices com coordenadas UTM ----------
    if len(utm) >= 3:
        seq = []
        for p in utm:
            if seq and abs(seq[-1]["E"] - p["E"]) < 0.001 and abs(seq[-1]["N"] - p["N"]) < 0.001:
                continue
            seq.append(p)
        fechado = len(seq) > 3 and math.dist((seq[0]["E"], seq[0]["N"]), (seq[-1]["E"], seq[-1]["N"])) < 0.01
        if fechado:
            seq = seq[:-1]
        # vértice repetido no meio (citação dupla do mesmo vértice) → remove repetições posteriores
        vistos, uniq = set(), []
        for p in seq:
            k = (round(p["E"], 2), round(p["N"], 2))
            if k in vistos:
                _alerta(alertas, "info", f"Coordenada repetida ignorada (E {fmt_num(p['E'], 3)}, N {fmt_num(p['N'], 3)}).", p["fonte"])
                continue
            vistos.add(k)
            uniq.append(p)
        seq = uniq
        if len(seq) >= 3:
            pts = [(p["E"], p["N"]) for p in seq]
            rotulos = [p["rotulo"] for p in seq]
            fontes = [p["fonte"] for p in seq]
            res["metodo"] = "coordenadas_utm"
            res["orientacao"] = "norte_quadricula"
            # extensões de E/N muito grandes → mistura de pontos que não são do imóvel
            span = max(max(p[0] for p in pts) - min(p[0] for p in pts), max(p[1] for p in pts) - min(p[1] for p in pts))
            if span > 5000:
                _alerta(alertas, "erro", f"Coordenadas abrangem {span / 1000:.1f} km — provavelmente há pontos que não pertencem ao perímetro.")
            if segs and len(segs) == len(pts):
                confs = [s["confrontante"] for s in segs]
                dists_mem = [(s["distancia"], s["fonte"]) for s in segs]
            else:
                # memorial "do vértice Vn (coordenadas) segue confrontando com X, distância D até Vn+1"
                confs, dists_mem = [], []
                for i, p in enumerate(seq):
                    fim_trecho = seq[i + 1]["pos"] if i + 1 < len(seq) else min(len(doc.fold), p["pos"] + 400)
                    mc = RE_CONF_SEG.search(doc.fold, p["pos"], fim_trecho)
                    confs.append(limpa(doc.texto[mc.start(1): mc.end(1)]) if mc else None)
                    md = RE_DIST.search(doc.fold, p["pos"] + 20, fim_trecho)
                    dists_mem.append((num_br(md.group(1)), fonte(doc, md.start(), md.end(), folga=20)) if md else (None, None))
            # confere distâncias do memorial com as calculadas
            for i, (dm, fd) in enumerate(dists_mem[:len(pts)]):
                d = math.dist(pts[i], pts[(i + 1) % len(pts)])
                if dm and abs(d - dm) > max(0.05, 0.005 * dm):
                    _alerta(alertas, "alerta", f"Lado {i + 1}: distância no memorial {fmt_num(dm)} m × calculada pelas coordenadas {fmt_num(d)} m.", fd)

    # ---------- B) vértices em coordenadas geográficas ----------
    if pts is None and len(geo) >= 3:
        z = config.FUSO_MUNICIPIO
        datum_g = datum or None
        pts = []
        for p in geo:
            E, N, _, _ = geo_para_utm(p["lat"], p["lon"], z)
            pts.append((E, N))
        rotulos = [p["rotulo"] for p in geo]
        fontes = [p["fonte"] for p in geo]
        res["metodo"] = "coordenadas_geograficas"
        res["orientacao"] = "norte_quadricula"
        res["_geo_direto"] = [(p["lat"], p["lon"]) for p in geo]
        if fuso is None:
            fuso = z
            res["sistema"]["fuso"] = z
        _ = datum_g

    # ---------- C) memorial por azimutes/rumos + distâncias ----------
    if pts is None and len(segs) >= 3:
        x, y = 0.0, 0.0
        origem = None
        if len(utm) >= 1:
            origem = utm[0]
            x, y = origem["E"], origem["N"]
        pts = [(x, y)]
        for s in segs:
            x += s["distancia"] * math.sin(math.radians(s["azimute"]))
            y += s["distancia"] * math.cos(math.radians(s["azimute"]))
            pts.append((x, y))
        erro = math.dist(pts[0], pts[-1])
        perim = sum(s["distancia"] for s in segs)
        res["fechamento"] = {"erro_linear": round(erro, 3), "precisao": f"1:{int(perim / erro):,}".replace(",", ".") if erro > 1e-6 else "exata"}
        if erro > max(0.10, perim / 2000):
            _alerta(alertas, "erro" if erro > perim / 200 else "alerta",
                    f"Polígono do memorial não fecha: erro de {fmt_num(erro)} m em perímetro de {fmt_num(perim)} m.")
        pts = pts[:-1]
        confs = [s["confrontante"] for s in segs]
        fontes = [s["fonte"] for s in segs]
        rotulos = [None] * len(pts)
        res["metodo"] = "memorial_azimutes"
        res["orientacao"] = "azimutes_do_memorial"
        if not origem:
            res["sistema"]["obs"] = "Memorial sem coordenada de partida: croqui em coordenadas locais (não posicionado no mapa)."

    # ---------- D) medidas lineares (somente retângulo inequívoco) ----------
    if pts is None:
        med = imovel["terreno"]["medidas"]
        F = med["frente"]["medida"]["valor"]
        B = med["fundos"]["medida"]["valor"]
        D = med["lateral_direita"]["medida"]["valor"]
        L = med["lateral_esquerda"]["medida"]["valor"]
        if None not in (F, B, D, L):
            ret = abs(F - B) < 0.011 and abs(D - L) < 0.011
            area_ok = area_registrada is not None and abs(F * D - area_registrada) <= max(0.5, 0.01 * area_registrada)
            if ret and area_ok:
                pts = [(0, 0), (F, 0), (F, D), (0, D)]
                confs = [med["frente"]["confrontante"]["valor"], med["lateral_direita"]["confrontante"]["valor"],
                         med["fundos"]["confrontante"]["valor"], med["lateral_esquerda"]["confrontante"]["valor"]]
                rotulos = [None] * 4
                fontes = [med[k]["medida"]["fonte"] for k in ("frente", "lateral_direita", "fundos", "lateral_esquerda")]
                res["metodo"] = "medidas_retangulo"
                res["orientacao"] = "nao_determinada"
                _alerta(alertas, "info", "Croqui esquemático: lados opostos iguais e frente × lateral = área registrada, o que caracteriza "
                        "um retângulo. Sem coordenadas, a orientação em relação ao norte não é conhecida.")
            else:
                motivos = []
                if not ret:
                    motivos.append("lados opostos com medidas diferentes (sem ângulos, a forma não é determinável)")
                if not area_ok:
                    motivos.append("produto das medidas não confere com a área registrada" if area_registrada else "área registrada não localizada para validar a forma")
                res["motivo"] = "Medidas lineares sem ângulos: " + "; ".join(motivos) + "."
        else:
            faltam = [n for n, v in (("frente", F), ("fundos", B), ("lateral direita", D), ("lateral esquerda", L)) if v is None]
            res["motivo"] = ("Matrícula sem coordenadas, sem memorial com azimutes/rumos e sem todas as medidas dos lados "
                             f"(não localizado: {', '.join(faltam)}).")

    if pts is None:
        res["possivel"] = False
        return res

    # ---------- geometria final ----------
    n = len(pts)
    res["possivel"] = True
    area = area_shoelace(pts)
    res["area_calculada"] = round(area, 2)
    perim = sum(math.dist(pts[i], pts[(i + 1) % n]) for i in range(n))
    res["perimetro"] = round(perim, 2)
    lados = _lados_poligono(pts, confs)
    if res["metodo"] == "medidas_retangulo":
        for l, nome in zip(lados, ("Frente", "Lateral direita", "Fundos", "Lateral esquerda")):
            l["azimute"] = None
            l["azimute_dms"] = None
            l["descricao"] = nome
    res["lados"] = lados
    if area_registrada:
        dif = area - area_registrada
        if abs(dif) < 0.005:
            dif = 0.0
        res["diferenca_area"] = round(dif, 2)
        res["diferenca_area_pct"] = round(100 * dif / area_registrada, 2)
        if abs(dif) / area_registrada > 0.05:
            _alerta(alertas, "erro", f"Área calculada ({fmt_num(area)} m²) difere {res['diferenca_area_pct']:+.2f}% da registrada ({fmt_num(area_registrada)} m²).")
        elif abs(dif) / area_registrada > 0.01:
            _alerta(alertas, "alerta", f"Área calculada difere {res['diferenca_area_pct']:+.2f}% da registrada.")
    else:
        _alerta(alertas, "alerta", "Área registrada não localizada: não foi possível comparar com a área calculada.")
    x = auto_intersecao(pts)
    if x:
        _alerta(alertas, "erro", f"O polígono se autointercepta (lados {x[0] + 1} e {x[1] + 1}): ordem dos vértices inconsistente.")
    for i, l in enumerate(lados):
        if l["distancia"] < 0.05:
            _alerta(alertas, "alerta", f"Lado {i + 1} com comprimento quase nulo ({l['distancia']} m).")

    # georreferenciamento
    vertices = []
    geo_direto = res.pop("_geo_direto", None)
    georef = False
    if res["metodo"] in ("coordenadas_utm", "memorial_azimutes") and res["metodo"] != "medidas_retangulo":
        tem_origem = res["metodo"] == "coordenadas_utm" or (res["metodo"] == "memorial_azimutes" and utm)
        if tem_origem:
            if datum and fuso:
                georef = True
            elif datum and not fuso:
                _alerta(alertas, "alerta", f"Fuso UTM não informado no documento. Para posicionar no mapa, confirme o fuso "
                        f"(o município de {config.MUNICIPIO} está no fuso {config.FUSO_MUNICIPIO}).")
            else:
                _alerta(alertas, "alerta", "Datum das coordenadas não identificado no documento: o croqui é gerado, mas o imóvel "
                        "só é posicionado no mapa após o usuário informar o sistema de referência.")
    if res["metodo"] == "coordenadas_geograficas":
        georef = datum is not None
        if not datum:
            _alerta(alertas, "alerta", "Datum das coordenadas geográficas não identificado; posicionamento exige confirmação.")

    for i, (xv, yv) in enumerate(pts):
        v = {"id": f"V{i + 1}", "rotulo_documento": rotulos[i] if rotulos and i < len(rotulos) else None,
             "x": round(xv, 3), "y": round(yv, 3), "lat": None, "lon": None,
             "fonte": fontes[i] if fontes and i < len(fontes) else None}
        if georef:
            if geo_direto:
                from ..geodesy import para_sirgas
                v["lat"], v["lon"] = para_sirgas(geo_direto[i][0], geo_direto[i][1], datum)
            else:
                v["lat"], v["lon"] = utm_para_wgs84(xv, yv, fuso, datum)
        vertices.append(v)
    res["vertices"] = vertices
    res["georreferenciado"] = georef
    if georef:
        res["sistema"]["epsg"] = epsg_utm(datum, fuso) if res["metodo"] != "coordenadas_geograficas" else {
            "SIRGAS2000": 4674, "WGS84": 4326, "SAD69": 4618, "CORREGO_ALEGRE": 4225}.get(datum)
        lat0, lon0, lat1, lon1 = config.MUNICIPIO_BBOX
        fora = [v["id"] for v in vertices if not (lat0 <= v["lat"] <= lat1 and lon0 <= v["lon"] <= lon1)]
        if fora:
            _alerta(alertas, "erro", f"Vértices fora do território de {config.MUNICIPIO} ({', '.join(fora[:5])}): "
                    "verifique datum, fuso ou leitura das coordenadas.")
        if res["metodo"] != "coordenadas_geograficas":
            k = fator_escala(sum(p[0] for p in pts) / n)
            res["fator_escala_utm"] = round(k, 6)
            res["area_calculada_obs"] = (f"Área calculada no plano UTM (fator de escala ≈ {k:.5f}). A área no terreno "
                                         f"difere em ≈ {abs(1 - 1 / (k * k)) * 100:.2f}%.")
    return res

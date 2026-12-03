"""Exportações: relatório PDF, croqui PDF, KML e GeoJSON."""
import datetime as dt
import io
import json
import math
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle)
from reportlab.platypus.flowables import Flowable

from . import config
from .parsing.texto import data_br, fmt_num

AVISO_CROQUI = ("Representação para conferência cadastral, elaborada a partir das informações da matrícula. "
                "Não substitui levantamento topográfico oficial.")
AVISO_RELATORIO = ("Documento auxiliar gerado automaticamente. As informações devem ser conferidas por servidor responsável "
                   "antes de qualquer uso no cadastro imobiliário oficial.")

# Identidade visual — Governo de Porto Belo (paleta oficial: Sol, Cultura, Areia, Natureza, Mar, Pesca)
PB_SOL = colors.HexColor("#FFCB04")
PB_CULTURA = colors.HexColor("#F15A30")
PB_AREIA = colors.HexColor("#FFF0D9")
PB_NATUREZA = colors.HexColor("#00A77E")
PB_MAR = colors.HexColor("#0072BC")
PB_PESCA = colors.HexColor("#00AEEF")
FAIXA_MARCA = (PB_SOL, PB_CULTURA, PB_NATUREZA, PB_MAR)

COR_PRIMARIA = PB_MAR
COR_DESTAQUE = colors.HexColor("#C8441C")   # Cultura escurecida (rótulos de vértices)
COR_TEXTO = colors.HexColor("#1F2933")
COR_SUAVE = colors.HexColor("#5A6470")
COR_LINHA = colors.HexColor("#E3E0D8")
COR_ERRO = colors.HexColor("#B42318")
COR_ALERTA = colors.HexColor("#A14A00")
COR_PREENCHIMENTO = colors.HexColor("#E6F1F9")
COR_CABECALHO_TABELA = colors.HexColor("#F4F1EA")

MARCA_DIR = Path(__file__).resolve().parent.parent / "web" / "marca"
SELO_GOVERNO = MARCA_DIR / "governo-porto-belo-branco.png"


def _cabecalho(c, W, H, altura, titulo, tam_titulo):
    """Faixa institucional: barra Mar, selo do Governo de Porto Belo e faixa com as cores da marca."""
    c.setFillColor(COR_PRIMARIA)
    c.rect(0, H - altura, W, altura, stroke=0, fill=1)
    faixa = 1.4 * mm
    for k, cor in enumerate(FAIXA_MARCA):
        c.setFillColor(cor)
        c.rect(k * W / 4, H - altura - faixa, W / 4 + 0.5, faixa, stroke=0, fill=1)
    x_dir = W - 14 * mm
    if SELO_GOVERNO.exists():
        from reportlab.lib.utils import ImageReader
        img = ImageReader(str(SELO_GOVERNO))
        iw, ih = img.getSize()
        h_selo = altura - 6 * mm
        w_selo = h_selo * iw / ih
        c.drawImage(img, x_dir - w_selo, H - altura + 3 * mm, w_selo, h_selo, mask="auto")
        x_dir -= w_selo + 4 * mm
    c.setFillColor(colors.white)
    c.setFont(FONTE_B, tam_titulo)
    c.drawString(14 * mm, H - altura / 2 - tam_titulo * 0.35, _t(titulo))
    c.setFont(FONTE, 8)
    c.setFillColor(PB_AREIA)
    c.drawRightString(x_dir, H - altura / 2 - 3, _t("Cadastro Imobiliário"))


def _registrar_fontes():
    cands = [
        ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ("/usr/share/fonts/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"),
    ]
    for reg, bold in cands:
        if Path(reg).exists() and Path(bold).exists():
            try:
                pdfmetrics.registerFont(TTFont("Base", reg))
                pdfmetrics.registerFont(TTFont("Base-Bold", bold))
                from reportlab.pdfbase.pdfmetrics import registerFontFamily
                registerFontFamily("Base", normal="Base", bold="Base-Bold", italic="Base", boldItalic="Base-Bold")
                return "Base", "Base-Bold", True
            except Exception:  # noqa: BLE001
                pass
    return "Helvetica", "Helvetica-Bold", False


FONTE, FONTE_B, UNICODE = _registrar_fontes()


def _t(s):
    """Texto seguro para a fonte em uso."""
    if s is None:
        return ""
    s = str(s)
    if not UNICODE:
        s = s.replace("≈", "aprox.").replace("×", "x").replace("Δ", "dif.")
    return s


def _v(c, sufixo=""):
    if c is None:
        return "Não localizado"
    if isinstance(c, dict):
        v = c.get("valor")
    else:
        v = c
    if v is None or v == "":
        return "Não localizado"
    if isinstance(v, float):
        return fmt_num(v) + sufixo
    return str(v) + sufixo


def _orig(c):
    if not isinstance(c, dict) or not c.get("fonte"):
        return ""
    f = c["fonte"]
    partes = []
    if f.get("ato"):
        partes.append(str(f["ato"]))
    if f.get("pagina"):
        partes.append(f"p. {f['pagina']}")
    st = {"duvidoso": " · DUVIDOSO", "editado": " · EDITADO"}.get(c.get("status"), "")
    return " · ".join(partes) + st


# ------------------------------- croqui -------------------------------

def _escala_grafica(largura_m):
    alvo = largura_m / 4
    p = 10 ** math.floor(math.log10(alvo)) if alvo > 0 else 1
    for m in (1, 2, 5, 10):
        if m * p >= alvo:
            return m * p
    return 10 * p


def desenhar_croqui(c, cr, x0, y0, w, h, matricula=None, compacto=False):
    """Desenha o polígono do croqui no retângulo (x0, y0, w, h) em pontos."""
    vs = cr["vertices"]
    pts = [(v["x"], v["y"]) for v in vs]
    minx, maxx = min(p[0] for p in pts), max(p[0] for p in pts)
    miny, maxy = min(p[1] for p in pts), max(p[1] for p in pts)
    dx, dy = max(maxx - minx, 0.01), max(maxy - miny, 0.01)
    margem = 0.26
    esc = min(w * (1 - 2 * margem) / dx, h * (1 - 2 * margem) / dy)
    cx, cy = (minx + maxx) / 2, (miny + maxy) / 2

    def T(p):
        return x0 + w / 2 + (p[0] - cx) * esc, y0 + h / 2 + (p[1] - cy) * esc

    tp = [T(p) for p in pts]
    gx, gy = sum(p[0] for p in tp) / len(tp), sum(p[1] for p in tp) / len(tp)
    c.setStrokeColor(COR_PRIMARIA)
    c.setFillColor(COR_PREENCHIMENTO)
    c.setLineWidth(1.4)
    path = c.beginPath()
    path.moveTo(*tp[0])
    for p in tp[1:]:
        path.lineTo(*p)
    path.close()
    c.drawPath(path, stroke=1, fill=1)

    fs = 7 if compacto else 8
    for i, l in enumerate(cr["lados"]):
        a, b = tp[l["de"]], tp[l["para"]]
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        ex, ey = b[0] - a[0], b[1] - a[1]
        n = math.hypot(ex, ey) or 1
        nx, ny = -ey / n, ex / n
        if (mx + nx - gx) ** 2 + (my + ny - gy) ** 2 < (mx - nx - gx) ** 2 + (my - ny - gy) ** 2:
            nx, ny = -nx, -ny
        ang = math.degrees(math.atan2(ey, ex))
        if ang > 90 or ang < -90:
            ang += 180
        c.saveState()
        c.translate(mx + nx * 9, my + ny * 9)
        c.rotate(ang)
        c.setFillColor(COR_TEXTO)
        c.setFont(FONTE_B, fs)
        c.drawCentredString(0, -3, f"{fmt_num(l['distancia'])} m")
        if l.get("confrontante"):
            c.setFont(FONTE, fs - 1)
            c.setFillColor(COR_SUAVE)
            off = 11 if (nx * math.sin(math.radians(ang)) * -1 + ny * math.cos(math.radians(ang))) > 0 else -11
            txt = l["confrontante"] if len(l["confrontante"]) < 60 else l["confrontante"][:57] + "…"
            c.drawCentredString(0, -3 + off, _t(txt))
        c.restoreState()

    for v, p in zip(vs, tp):
        c.setFillColor(COR_PRIMARIA)
        c.circle(p[0], p[1], 2.2, stroke=0, fill=1)
        vx, vy = p[0] - gx, p[1] - gy
        nv = math.hypot(vx, vy) or 1
        c.setFont(FONTE_B, fs)
        c.setFillColor(COR_DESTAQUE)
        c.drawCentredString(p[0] + vx / nv * 11, p[1] + vy / nv * 11 - 3, v["id"])

    # Norte
    if cr.get("orientacao") in ("norte_quadricula", "azimutes_do_memorial"):
        nx0, ny0 = x0 + w - 28, y0 + h - 44
        c.setFillColor(COR_TEXTO)
        p = c.beginPath()
        p.moveTo(nx0, ny0 + 30)
        p.lineTo(nx0 - 7, ny0)
        p.lineTo(nx0, ny0 + 7)
        p.lineTo(nx0 + 7, ny0)
        p.close()
        c.drawPath(p, stroke=0, fill=1)
        c.setFont(FONTE_B, 10)
        c.drawCentredString(nx0, ny0 + 34, "N")
        c.setFont(FONTE, 6)
        c.drawCentredString(nx0, ny0 - 9, "quadrícula UTM" if cr["orientacao"] == "norte_quadricula" else "azimutes")
    else:
        c.setFont(FONTE, 7)
        c.setFillColor(COR_SUAVE)
        c.drawRightString(x0 + w - 6, y0 + h - 14, _t("Orientação ao norte não determinada"))

    # Escala gráfica
    largura_m = w / esc
    L = _escala_grafica(largura_m)
    lp = L * esc
    bx, by = x0 + 10, y0 + 12
    c.setStrokeColor(COR_TEXTO)
    c.setLineWidth(0.8)
    for k in range(4):
        c.setFillColor(COR_TEXTO if k % 2 == 0 else colors.white)
        c.rect(bx + k * lp / 4, by, lp / 4, 4, stroke=1, fill=1)
    c.setFont(FONTE, 6.5)
    c.setFillColor(COR_TEXTO)
    c.drawString(bx, by + 7, "0")
    c.drawCentredString(bx + lp, by + 7, f"{fmt_num(L, 0) if L >= 1 else fmt_num(L)} m")
    c.drawString(bx + lp + 14, by + 1, f"1:{int(round(1 / (esc / (72 / 0.0254)))):,}".replace(",", "."))
    if matricula and not compacto:
        c.setFont(FONTE_B, 9)
        c.drawString(x0 + 8, y0 + h - 14, f"Matrícula nº {matricula}")


def croqui_pdf(res):
    cr = res["croqui"]
    mat = res["imovel"]["identificacao"]["matricula"]["valor"] or "—"
    buf = io.BytesIO()
    W, H = landscape(A4)
    c = rl_canvas.Canvas(buf, pagesize=(W, H))
    c.setTitle(f"Croqui - Matrícula {mat}")
    m = 14 * mm
    # cabeçalho
    _cabecalho(c, W, H, 18 * mm, f"Croqui do terreno — Matrícula nº {mat}", 13)
    area_w = W * 0.62
    caixa_y, caixa_h = 22 * mm, H - 46 * mm
    c.setStrokeColor(COR_LINHA)
    c.rect(m, caixa_y, area_w - m, caixa_h, stroke=1, fill=0)
    desenhar_croqui(c, cr, m, caixa_y, area_w - m, caixa_h, matricula=mat)

    # painel lateral
    px = area_w + 8 * mm
    y = H - 28 * mm
    sis = cr["sistema"]

    def linha(rot, val, bold=False, cor=COR_TEXTO):
        nonlocal y
        c.setFont(FONTE, 7.5)
        c.setFillColor(COR_SUAVE)
        c.drawString(px, y, _t(rot))
        c.setFont(FONTE_B if bold else FONTE, 8.5)
        c.setFillColor(cor)
        c.drawString(px + 48 * mm, y, _t(val))
        y -= 12

    metodo = {"coordenadas_utm": "Coordenadas UTM da matrícula", "coordenadas_geograficas": "Coordenadas geográficas",
              "memorial_azimutes": "Memorial (azimutes/rumos e distâncias)", "medidas_retangulo": "Medidas lineares (retângulo)"}
    linha("Origem da geometria", metodo.get(cr["metodo"], "—"))
    linha("Área calculada", f"{fmt_num(cr['area_calculada'])} m²", True)
    linha("Área registrada", f"{fmt_num(cr['area_registrada'])} m²" if cr.get("area_registrada") else "Não localizada", True)
    if cr.get("diferenca_area") is not None:
        cor = COR_ERRO if abs(cr["diferenca_area_pct"]) > 5 else COR_ALERTA if abs(cr["diferenca_area_pct"]) > 1 else COR_TEXTO
        linha("Diferença", f"{fmt_num(cr['diferenca_area'])} m² ({cr['diferenca_area_pct']:+.2f}%)".replace(".", ","), True, cor)
    linha("Perímetro", f"{fmt_num(cr['perimetro'])} m")
    if cr.get("fechamento"):
        linha("Erro de fechamento", f"{fmt_num(cr['fechamento']['erro_linear'], 3)} m ({cr['fechamento']['precisao']})")
    linha("Datum", sis.get("datum_nome") or "Não identificado")
    linha("Fuso UTM", f"{sis['fuso']} S" if sis.get("fuso") else "Não identificado")
    if sis.get("epsg"):
        linha("EPSG", str(sis["epsg"]))
    if sis.get("origem") == "informado_pelo_usuario":
        linha("Sistema de referência", "informado pelo usuário", cor=COR_ALERTA)
    y -= 4
    # tabela de vértices
    c.setFont(FONTE_B, 8)
    c.setFillColor(COR_PRIMARIA)
    c.drawString(px, y, "Vértices e lados")
    y -= 11
    c.setFont(FONTE_B, 6.8)
    c.setFillColor(COR_SUAVE)
    geo = cr.get("georreferenciado")
    cab = ["Vért.", "E / x (m)", "N / y (m)", "Lado", "Dist. (m)"]
    xs = [px, px + 11 * mm, px + 33 * mm, px + 57 * mm, px + 71 * mm]
    for xx, t in zip(xs, cab):
        c.drawString(xx, y, t)
    y -= 9
    c.setFont(FONTE, 6.8)
    c.setFillColor(COR_TEXTO)
    n = len(cr["vertices"])
    for i, v in enumerate(cr["vertices"]):
        if y < 34 * mm:
            c.drawString(px, y, f"... (+{n - i} vértices no relatório)")
            y -= 9
            break
        l = cr["lados"][i]
        vals = [v["id"], fmt_num(v["x"], 3), fmt_num(v["y"], 3), f"{v['id']}-{cr['vertices'][l['para']]['id']}", fmt_num(l["distancia"])]
        for xx, t in zip(xs, vals):
            c.drawString(xx, y, t)
        y -= 9
    if not geo:
        c.setFont(FONTE, 6.5)
        c.setFillColor(COR_SUAVE)
        c.drawString(px, y - 2, _t("Coordenadas locais (x, y) — imóvel não georreferenciado." if cr["metodo"] != "coordenadas_utm"
                                    else "Coordenadas UTM sem datum identificado."))
    # rodapé
    st = ParagraphStyle("av", fontName=FONTE, fontSize=7.5, leading=9.5, textColor=COR_ALERTA)
    p = Paragraph(_t("<b>ATENÇÃO:</b> " + AVISO_CROQUI), st)
    pw, ph = p.wrap(W - 2 * m, 30)
    p.drawOn(c, m, 8 * mm)
    c.setFont(FONTE, 6.5)
    c.setFillColor(COR_SUAVE)
    c.drawRightString(W - m, 5 * mm, f"Gerado em {dt.datetime.now().strftime('%d/%m/%Y %H:%M')} · Sistema de Análise de Matrículas v{config.VERSAO}")
    c.showPage()
    c.save()
    return buf.getvalue()


# ------------------------------- relatório -------------------------------

class CroquiFlowable(Flowable):
    def __init__(self, cr, mat, w, h):
        super().__init__()
        self.cr, self.mat, self.width, self.height = cr, mat, w, h

    def draw(self):
        self.canv.setStrokeColor(COR_LINHA)
        self.canv.rect(0, 0, self.width, self.height)
        desenhar_croqui(self.canv, self.cr, 0, 0, self.width, self.height, self.mat, compacto=True)


def relatorio_pdf(res, auditoria=None):
    buf = io.BytesIO()
    mat = res["imovel"]["identificacao"]["matricula"]["valor"] or "—"
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=24 * mm, bottomMargin=18 * mm,
                            title=f"Análise da Matrícula {mat}", author=f"Prefeitura de {config.MUNICIPIO}")
    s_h1 = ParagraphStyle("h1", fontName=FONTE_B, fontSize=11.5, textColor=COR_PRIMARIA, spaceBefore=10, spaceAfter=5)
    s_n = ParagraphStyle("n", fontName=FONTE, fontSize=8.5, leading=11, textColor=COR_TEXTO, alignment=TA_LEFT)
    s_p = ParagraphStyle("p", parent=s_n, fontSize=7.5, leading=9.5, textColor=COR_SUAVE)
    s_b = ParagraphStyle("b", parent=s_n, fontName=FONTE_B)
    P = lambda t, st=s_n: Paragraph(_t(escape(str(t)) if t is not None else ""), st)  # noqa: E731

    def tabela(linhas, larg, cab=None):
        data = ([[P(h, s_b) for h in cab]] if cab else []) + [[x if isinstance(x, (Flowable, list)) else P(x) for x in ln] for ln in linhas]
        t = Table(data, colWidths=larg, repeatRows=1 if cab else 0)
        estilo = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, COR_LINHA),
                  ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
        if cab:
            estilo.append(("BACKGROUND", (0, 0), (-1, 0), COR_CABECALHO_TABELA))
        t.setStyle(TableStyle(estilo))
        return t

    el = []
    conf = res.get("conferencia") or {}
    st_conf = "CONFERIDO" if conf.get("status") == "conferido" else "PENDENTE DE CONFERÊNCIA"
    cor_conf = "#067647" if conf.get("status") == "conferido" else "#B42318"
    el.append(Paragraph(_t(f"<font color='{cor_conf}'><b>{st_conf}</b></font>"
                           + (f" — por {escape(conf.get('por') or '')} em {escape((conf.get('em') or '')[:16].replace('T', ' '))}" if conf.get("status") == "conferido" else "")
                           ), s_n))
    el.append(Paragraph(_t(AVISO_RELATORIO), s_p))

    ident = res["imovel"]["identificacao"]
    terreno = res["imovel"]["terreno"]
    edif = res["imovel"]["edificacoes"]
    L2 = [48 * mm, 92 * mm, 38 * mm]
    el.append(Paragraph("1. Identificação do imóvel", s_h1))
    rot = [("matricula", "Matrícula"), ("cnm", "CNM"), ("cartorio", "Cartório"), ("inscricao_imobiliaria", "Inscrição imobiliária"),
           ("endereco", "Endereço"), ("bairro", "Bairro"), ("lote", "Lote"), ("quadra", "Quadra"), ("loteamento", "Loteamento"),
           ("zona", "Zona")]
    el.append(tabela([[r, _v(ident[k]), _orig(ident[k])] for k, r in rot], L2))

    el.append(Paragraph("2. Proprietários atuais", s_h1))
    props = res["proprietarios"]
    linhas = []
    for p in props["atuais"]:
        nome = (p.get("nome") or "Não localizado") + (" (nua-propriedade)" if p.get("nua_propriedade") else "")
        doc_ = p.get("documento") or "Não localizado"
        pct = f"{fmt_num(p['percentual'], 4).rstrip('0').rstrip(',')}%" if p.get("percentual") is not None else "Não declarado"
        conj = (p.get("conjuge") or "—") + (f" · {p['regime']}" if p.get("regime") else "")
        aq = f"{p.get('ato_aquisicao') or '—'} · {data_br(p.get('data_aquisicao')) or 's/ data'}"
        obs = "; ".join(p.get("obs") or [])
        linhas.append([[P(nome, s_b)] + ([P(obs, s_p)] if obs else []), doc_, pct, conj, aq])
    if not linhas:
        linhas = [["Nenhum proprietário identificado", "", "", "", ""]]
    el.append(tabela(linhas, [48 * mm, 30 * mm, 20 * mm, 45 * mm, 35 * mm], ["Nome", "CPF/CNPJ", "Percentual", "Cônjuge · regime", "Aquisição"]))
    soma = props.get("soma_percentual")
    el.append(Paragraph(_t(f"Soma dos percentuais: <b>{fmt_num(soma) + '%' if soma is not None else 'não verificável'}</b>"), s_n))
    onus = [o for o in props.get("onus") or []]
    if onus:
        el.append(Spacer(1, 4))
        el.append(tabela([[o["ato"], o["tipo"], o.get("favorecido") or "—", "Ativo" if o["ativo"] else f"Cancelado ({o.get('cancelado_por')})"] for o in onus],
                         [18 * mm, 45 * mm, 80 * mm, 35 * mm], ["Ato", "Ônus/gravame", "Favorecido", "Situação"]))

    el.append(Paragraph("3. Características do terreno", s_h1))
    linhas = [["Área do terreno", _v(terreno["area"], " m²"), _orig(terreno["area"])]]
    for lado, nome in (("frente", "Frente"), ("fundos", "Fundos"), ("lateral_direita", "Lateral direita"), ("lateral_esquerda", "Lateral esquerda")):
        d = terreno["medidas"][lado]
        linhas.append([nome, f"{_v(d['medida'], ' m')} — confrontante: {_v(d['confrontante'])}", _orig(d["medida"]) or _orig(d["confrontante"])])
    el.append(tabela(linhas, L2))

    el.append(Paragraph("4. Edificações", s_h1))
    linhas = [["Área construída", _v(edif["area_construida"], " m²"), _orig(edif["area_construida"])]]
    for it in edif["itens"]:
        linhas.append([f"{it['ato']} ({it['tipo']})", f"{fmt_num(it['area']) + ' m²' if it.get('area') else 'área não identificada'} — {it.get('descricao') or ''}",
                       f"p. {it['fonte']['pagina']}" if it.get("fonte") else ""])
    el.append(tabela(linhas, L2))

    el.append(Paragraph("5. Coordenadas e confrontantes", s_h1))
    cr = res["croqui"]
    if cr["possivel"]:
        el.append(Paragraph(_t(f"Área calculada: <b>{fmt_num(cr['area_calculada'])} m²</b> · registrada: "
                               f"<b>{fmt_num(cr['area_registrada']) + ' m²' if cr.get('area_registrada') else 'não localizada'}</b>"
                               + (f" · diferença {cr['diferenca_area_pct']:+.2f}%".replace(".", ",") if cr.get("diferenca_area_pct") is not None else "")
                               + f" · Datum: {cr['sistema'].get('datum_nome') or 'não identificado'}"
                               + (f" · Fuso {cr['sistema']['fuso']}S" if cr['sistema'].get('fuso') else "")), s_n))
        el.append(Spacer(1, 4))
        el.append(KeepTogether([CroquiFlowable(cr, mat, 178 * mm, 95 * mm)]))
        el.append(Spacer(1, 4))
        linhas = []
        for i, v in enumerate(cr["vertices"]):
            l = cr["lados"][i]
            linhas.append([v["id"], fmt_num(v["x"], 3), fmt_num(v["y"], 3),
                           f"{v['lat']:.7f}, {v['lon']:.7f}" if v.get("lat") is not None else "—",
                           fmt_num(l["distancia"]), l.get("azimute_dms") or l.get("descricao") or "—", l.get("confrontante") or "Não localizado"])
        el.append(tabela(linhas, [11 * mm, 21 * mm, 23 * mm, 32 * mm, 15 * mm, 25 * mm, 51 * mm],
                         ["Vért.", "E / x", "N / y", "Lat, Lon (WGS84)", "Lado (m)", "Azimute", "Confrontante"]))
        el.append(Paragraph(_t(AVISO_CROQUI), s_p))
    else:
        el.append(Paragraph(_t(f"Não foi possível gerar o croqui: {cr.get('motivo') or ''}"), s_n))

    el.append(Paragraph("6. Pendências e observações", s_h1))
    pend = sorted(res.get("pendencias") or [], key=lambda p: {"erro": 0, "alerta": 1, "info": 2}[p["nivel"]])
    if pend:
        cores = {"erro": "#B42318", "alerta": "#B54708", "info": "#475467"}
        el.append(tabela([[Paragraph(_t(f"<font color='{cores[p['nivel']]}'><b>{p['nivel'].upper()}</b></font>"), s_n), p["mensagem"],
                           (f"{p['fonte'].get('ato') or ''} p. {p['fonte'].get('pagina')}" if p.get("fonte") else "")] for p in pend],
                         [18 * mm, 132 * mm, 28 * mm]))
    else:
        el.append(Paragraph("Nenhuma pendência automática identificada.", s_n))

    el.append(Paragraph("7. Cadeia de atos considerada", s_h1))
    hist = res["proprietarios"].get("historico") or []
    el.append(tabela([[h["ato"], data_br(h.get("data")) or "—", h["natureza"], ", ".join(x or "?" for x in h.get("transmitentes") or []) or "—",
                       ", ".join(x or "?" for x in h.get("adquirentes") or []) or "—"] for h in hist] or [["—", "", "", "", ""]],
                     [16 * mm, 20 * mm, 38 * mm, 52 * mm, 52 * mm], ["Ato", "Data", "Natureza", "Transmitente(s)", "Adquirente(s)"]))

    leitura = res.get("leitura") or {}
    el.append(Paragraph("8. Leitura do documento", s_h1))
    el.append(Paragraph(_t(f"Arquivo: {res.get('arquivo') or '—'} · {len(leitura.get('paginas') or [])} página(s) · processado em "
                           f"{(res.get('processado_em') or '')[:16].replace('T', ' ')} · "
                           + ", ".join(f"p.{p['n']}: {p['metodo']}" + (f" ({p['confianca']:.0f}%)" if p.get('confianca') else "") for p in leitura.get("paginas") or [])), s_p))
    ia = res.get("ia")
    if ia:
        el.append(Paragraph(_t(f"Segunda leitura por IA: {'realizada' if ia.get('ok') else 'não realizada'} ({ia.get('provedor')})"
                               + (" — CPF/CNPJ mascarados antes do envio" if ia.get("mascarado") else "")), s_p))
    if auditoria:
        el.append(Paragraph("9. Registro de alterações", s_h1))
        el.append(tabela([[a["quando"][:16].replace("T", " "), a.get("usuario") or "—", a["acao"], (a.get("detalhe") or "")[:160]] for a in auditoria[:40]],
                         [28 * mm, 30 * mm, 30 * mm, 90 * mm]))

    def cab_rod(c, d):
        c.saveState()
        W, H = A4
        _cabecalho(c, W, H, 16 * mm, f"Análise de Matrícula nº {mat}", 11)
        c.setFillColor(COR_SUAVE)
        c.setFont(FONTE, 7)
        c.drawString(16 * mm, 10 * mm, _t(f"Gerado em {dt.datetime.now().strftime('%d/%m/%Y %H:%M')} · documento auxiliar sujeito a conferência"))
        c.drawRightString(W - 16 * mm, 10 * mm, f"Página {d.page}")
        c.restoreState()

    doc.build(el, onFirstPage=cab_rod, onLaterPages=cab_rod)
    return buf.getvalue()


# ------------------------------- KML / GeoJSON -------------------------------

def _anel(cr):
    vs = cr["vertices"]
    anel = [[round(v["lon"], 8), round(v["lat"], 8)] for v in vs]
    return anel + [anel[0]]


def geojson(res):
    cr = res["croqui"]
    ident = res["imovel"]["identificacao"]
    props = {
        "matricula": ident["matricula"]["valor"], "inscricao_imobiliaria": ident["inscricao_imobiliaria"]["valor"],
        "endereco": ident["endereco"]["valor"], "area_calculada_m2": cr["area_calculada"], "area_registrada_m2": cr.get("area_registrada"),
        "diferenca_area_pct": cr.get("diferenca_area_pct"), "datum_origem": cr["sistema"].get("datum_nome"),
        "fuso_utm": cr["sistema"].get("fuso"), "epsg_origem": cr["sistema"].get("epsg"),
        "conferencia": (res.get("conferencia") or {}).get("status"), "aviso": AVISO_CROQUI,
    }
    feats = [{"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [_anel(cr)]}, "properties": props}]
    for i, v in enumerate(cr["vertices"]):
        l = cr["lados"][i]
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(v["lon"], 8), round(v["lat"], 8)]},
                      "properties": {"vertice": v["id"], "rotulo_documento": v.get("rotulo_documento"), "E": v["x"], "N": v["y"],
                                     "distancia_ao_proximo_m": l["distancia"], "confrontante": l.get("confrontante")}})
    return json.dumps({"type": "FeatureCollection", "name": f"matricula_{props['matricula']}", "features": feats}, ensure_ascii=False, indent=1)


def kml(res):
    cr = res["croqui"]
    ident = res["imovel"]["identificacao"]
    mat = escape(str(ident["matricula"]["valor"] or ""))
    coords = " ".join(f"{x},{y},0" for x, y in _anel(cr))
    desc = escape(f"Área calculada: {fmt_num(cr['area_calculada'])} m² | Registrada: {fmt_num(cr.get('area_registrada')) if cr.get('area_registrada') else 'não localizada'} m² | "
                  f"Datum de origem: {cr['sistema'].get('datum_nome')} | {AVISO_CROQUI}")
    pontos = "".join(
        f"<Placemark><name>{escape(v['id'])}</name><description>{escape((cr['lados'][i].get('confrontante') or ''))}</description>"
        f"<styleUrl>#v</styleUrl><Point><coordinates>{v['lon']:.8f},{v['lat']:.8f},0</coordinates></Point></Placemark>"
        for i, v in enumerate(cr["vertices"]))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>Matrícula {mat}</name>
<Style id="lote"><LineStyle><color>ff5c3b0b</color><width>2.5</width></LineStyle><PolyStyle><color>553b9be0</color></PolyStyle></Style>
<Style id="v"><IconStyle><scale>0.6</scale></IconStyle></Style>
<Placemark><name>Matrícula {mat}</name><description>{desc}</description><styleUrl>#lote</styleUrl>
<Polygon><outerBoundaryIs><LinearRing><coordinates>{coords}</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>
<Folder><name>Vértices</name>{pontos}</Folder></Document></kml>"""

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
# Mesmo padrão visual da interface (Portal de Logradouros): cartões claros, selos coloridos,
# títulos de seção numerados e tabelas com cabeçalho azul-claro.

R_TEXTO = colors.HexColor("#17212B")
R_SUAVE = colors.HexColor("#6A7581")
R_BORDA = colors.HexColor("#E3E7EB")
R_FUNDO = colors.HexColor("#F8FAFB")
R_MAR50 = colors.HexColor("#EAF3FA")
R_MAR100 = colors.HexColor("#D4E7F5")
R_MAR700 = colors.HexColor("#005A95")
R_OK, R_OK_F = colors.HexColor("#00785B"), colors.HexColor("#E2F5EE")
R_ERRO, R_ERRO_F = colors.HexColor("#C0391B"), colors.HexColor("#FDECE6")
R_AVISO, R_AVISO_F = colors.HexColor("#7A5A00"), colors.HexColor("#FFF6D6")
R_ALERTA, R_ALERTA_F = colors.HexColor("#9A4A00"), colors.HexColor("#FFF4E0")
LARGURA_UTIL = 178 * mm

ROTULO_ORIGEM_PCT = {
    "declarado": "declarado no ato", "calculado": "calculado das frações declaradas", "fracao_transmitida": "fração transmitida no ato",
    "unico_titular": "único titular", "nao_declarado": "não declarado no documento", "incerto": "incerto",
}
TIPO_EDIFICACAO = {"construcao": "Construção", "ampliacao": "Ampliação", "demolicao": "Demolição"}
CHAVES_AUDITORIA = {
    "paginas": "páginas", "ocr": "com OCR", "ia": "IA", "arquivo": "arquivo", "bytes": "tamanho", "usar_ia": "segunda leitura por IA",
    "campo": "campo", "de": "de", "para": "para", "matricula": "matrícula", "datum": "datum", "fuso": "fuso",
    "itens": "itens conferidos", "observacao": "observação",
}


class CroquiFlowable(Flowable):
    def __init__(self, cr, mat, w, h):
        super().__init__()
        self.cr, self.mat, self.width, self.height = cr, mat, w, h

    def draw(self):
        self.canv.setStrokeColor(R_BORDA)
        self.canv.setLineWidth(0.6)
        self.canv.roundRect(0, 0, self.width, self.height, 6, stroke=1, fill=0)
        desenhar_croqui(self.canv, self.cr, 0, 0, self.width, self.height, self.mat, compacto=True)


class _CanvasNumerado(rl_canvas.Canvas):
    """Guarda as páginas para escrever "Página X de Y" no rodapé depois de saber o total."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._paginas = []

    def showPage(self):
        self._paginas.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._paginas)
        for estado in self._paginas:
            self.__dict__.update(estado)
            self.setFont(FONTE, 7)
            self.setFillColor(R_SUAVE)
            self.drawRightString(A4[0] - 16 * mm, 9 * mm, f"Página {self._pageNumber} de {total}")
            super().showPage()
        super().save()


def _data_hora(iso):
    if not iso:
        return "—"
    s = str(iso)
    d = data_br(s[:10]) or s[:10]
    return d + (" " + s[11:16] if len(s) > 15 else "")


def _detalhe_auditoria(txt):
    """Detalhe gravado em JSON vira texto legível ("1 página · 0 com OCR")."""
    if not txt:
        return ""
    try:
        v = json.loads(txt)
    except (TypeError, ValueError):
        return str(txt)
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        partes = []
        for k, x in v.items():
            if x is None or x == "" or x is False:
                continue
            if k == "bytes" and isinstance(x, (int, float)):
                x = f"{x / 1048576:.1f} MB".replace(".", ",") if x >= 1048576 else f"{max(1, round(x / 1024))} KB"
            elif x is True:
                x = "sim"
            elif isinstance(x, (list, dict)):
                x = json.dumps(x, ensure_ascii=False)[:90]
            partes.append(f"{CHAVES_AUDITORIA.get(k, k)}: {x}")
        return " · ".join(partes)
    return json.dumps(v, ensure_ascii=False)[:160]


def relatorio_pdf(res, auditoria=None):
    buf = io.BytesIO()
    ident = res["imovel"]["identificacao"]
    terreno = res["imovel"]["terreno"]
    edif = res["imovel"]["edificacoes"]
    props = res["proprietarios"]
    mat = ident["matricula"]["valor"] or "—"
    agora = dt.datetime.now().strftime("%d/%m/%Y %H:%M")
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=26 * mm, bottomMargin=18 * mm,
                            title=f"Análise da Matrícula {mat}", author=f"Prefeitura de {config.MUNICIPIO}")

    # estilos
    s_n = ParagraphStyle("n", fontName=FONTE, fontSize=8.6, leading=11.4, textColor=R_TEXTO, alignment=TA_LEFT)
    s_b = ParagraphStyle("b", parent=s_n, fontName=FONTE_B)
    s_p = ParagraphStyle("p", parent=s_n, fontSize=7.4, leading=9.6, textColor=R_SUAVE)
    s_rot = ParagraphStyle("rot", parent=s_n, fontSize=7, leading=9, textColor=R_SUAVE)
    s_th = ParagraphStyle("th", parent=s_n, fontName=FONTE_B, fontSize=7, leading=9, textColor=R_MAR700)
    s_sec = ParagraphStyle("sec", parent=s_n, fontName=FONTE_B, fontSize=11.5, leading=14, textColor=R_TEXTO)
    s_num = ParagraphStyle("num", parent=s_n, fontName=FONTE_B, fontSize=9, leading=11, textColor=colors.white, alignment=1)
    s_titulo = ParagraphStyle("tit", parent=s_n, fontName=FONTE_B, fontSize=20, leading=24, textColor=R_TEXTO)
    s_sobre = ParagraphStyle("sobre", parent=s_n, fontName=FONTE_B, fontSize=7.5, leading=10, textColor=COR_PRIMARIA)
    s_kpi = ParagraphStyle("kpi", parent=s_n, fontName=FONTE_B, fontSize=15, leading=18, textColor=R_TEXTO)
    s_pct = ParagraphStyle("pct", parent=s_n, fontName=FONTE_B, fontSize=15, leading=18, textColor=COR_PRIMARIA, alignment=2)

    def P(t, st=s_n):
        return Paragraph(_t(escape(str(t)) if t is not None else ""), st)

    def H(t, st=s_n):  # texto já com marcação (<b>, <font>)
        return Paragraph(_t(t), st)

    def tabela(linhas, larg, cab=None, zebra=True):
        data = ([[P(h, s_th) for h in cab]] if cab else []) + [[x if isinstance(x, (Flowable, list)) else P(x) for x in ln] for ln in linhas]
        t = Table(data, colWidths=larg, repeatRows=1 if cab else 0)
        est = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, R_BORDA),
               ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
               ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5)]
        ini = 1 if cab else 0
        if cab:
            est += [("BACKGROUND", (0, 0), (-1, 0), R_MAR50), ("LINEBELOW", (0, 0), (-1, 0), 0.6, R_MAR100)]
        if zebra:
            for i in range(ini + 1, len(data), 2):
                est.append(("BACKGROUND", (0, i), (-1, i), R_FUNDO))
        t.setStyle(TableStyle(est))
        return t

    def secao(n, titulo, sub=None):
        num = Table([[P(str(n), s_num)]], colWidths=[6.2 * mm], rowHeights=[6.2 * mm])
        num.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), COR_PRIMARIA), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                 ("ROUNDEDCORNERS", [3, 3, 3, 3]), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
        cel = [P(titulo, s_sec)] + ([P(sub, s_p)] if sub else [])
        t = Table([[num, cel]], colWidths=[9 * mm, LARGURA_UTIL - 9 * mm])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 5), ("LINEBELOW", (0, 0), (-1, 0), 0.8, R_BORDA)]))
        # o título nunca fica sozinho no pé da página: vai junto com o que vem depois
        t.keepWithNext = True
        esp = Spacer(1, 6)
        esp.keepWithNext = True
        return [Spacer(1, 11), t, esp]

    def caixa(conteudo, fundo, borda, larg=LARGURA_UTIL, barra=None, pad=7):
        t = Table([[conteudo]], colWidths=[larg])
        est = [("BACKGROUND", (0, 0), (-1, -1), fundo), ("BOX", (0, 0), (-1, -1), 0.6, borda), ("ROUNDEDCORNERS", [5, 5, 5, 5]),
               ("TOPPADDING", (0, 0), (-1, -1), pad), ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
               ("LEFTPADDING", (0, 0), (-1, -1), pad + 2), ("RIGHTPADDING", (0, 0), (-1, -1), pad + 2)]
        if barra is not None:
            est.append(("LINEBEFORE", (0, 0), (0, -1), 3, barra))
        t.setStyle(TableStyle(est))
        return t

    def selo(texto, cor, fundo, larg=None):
        t = Table([[H(f"<font color='{cor.hexval().replace('0x', '#')}'><b>{escape(texto)}</b></font>", s_rot)]], colWidths=[larg] if larg else None)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), fundo), ("ROUNDEDCORNERS", [6, 6, 6, 6]),
                               ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                               ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5), ("ALIGN", (0, 0), (-1, -1), "CENTER")]))
        return t

    def origem(c):
        o = _orig(c)
        return P(o, s_p) if o else P("—", s_p)

    el = []
    conf = res.get("conferencia") or {}
    conferido = conf.get("status") == "conferido"
    pend = sorted(res.get("pendencias") or [], key=lambda p: {"erro": 0, "alerta": 1, "info": 2}[p["nivel"]])
    n_erro = sum(1 for p in pend if p["nivel"] == "erro")
    n_alerta = sum(1 for p in pend if p["nivel"] == "alerta")
    soma = props.get("soma_percentual")
    soma_ok = soma is not None and abs(soma - 100) < 0.01

    # ---------- abertura: título, situação e resumo ----------
    local = " · ".join(x for x in [ident["endereco"].get("valor"), ident["bairro"].get("valor"),
                                    f"Lote {ident['lote']['valor']}" if ident["lote"].get("valor") else None,
                                    f"Quadra {ident['quadra']['valor']}" if ident["quadra"].get("valor") else None] if x)
    el += [P("RELATÓRIO DE ANÁLISE DE MATRÍCULA", s_sobre), P(f"Matrícula nº {mat}", s_titulo),
           P(local or "Endereço não localizado no documento", ParagraphStyle("loc", parent=s_n, fontSize=9.5, leading=13, textColor=R_SUAVE)),
           Spacer(1, 8)]
    if conferido:
        txt = (f"<b>Conferido</b> por {escape(conf.get('por') or '')} em {_data_hora(conf.get('em'))}"
               + (f" — {escape(conf.get('observacao'))}" if conf.get("observacao") else ""))
        el.append(caixa(H(f"<font color='#0B4F3D'>{txt}</font>"), R_OK_F, R_OK_F, barra=R_OK))
    else:
        el.append(caixa(H("<font color='#5C4400'><b>Pendente de conferência.</b> " + escape(AVISO_RELATORIO) + "</font>"),
                        R_AVISO_F, R_AVISO_F, barra=colors.HexColor("#E8B021")))
    el.append(Spacer(1, 8))

    def kpi(rot, valor, det, cor_det=R_SUAVE):
        return [P(rot, s_rot), P(valor, s_kpi), H(f"<font color='{cor_det.hexval().replace('0x', '#')}'>{escape(det)}</font>", s_p)]
    larg_kpi = (LARGURA_UTIL - 3 * 4 * mm) / 4
    nprop = len(props["atuais"])
    area = terreno["area"].get("valor")
    ac = edif["area_construida"].get("valor")
    kpis = [
        kpi("Proprietários atuais", str(nprop or "—"), f"Soma {fmt_num(soma)}%" if soma is not None else "Soma não verificável",
            R_OK if soma_ok else R_ERRO if soma is not None else R_ALERTA),
        kpi("Área do terreno", f"{fmt_num(area)} m²" if isinstance(area, (int, float)) else "—", "conforme a matrícula" if isinstance(area, (int, float)) else "não localizada"),
        kpi("Área construída", f"{fmt_num(ac)} m²" if isinstance(ac, (int, float)) else "—", "averbada" if ac else "não localizada"),
        kpi("Pendências", f"{n_erro} crítica{'s' if n_erro != 1 else ''}", f"{n_alerta} alerta{'s' if n_alerta != 1 else ''} para conferir",
            R_ERRO if n_erro else R_SUAVE),
    ]
    linha_kpi = []
    for i, k in enumerate(kpis):
        linha_kpi.append(k)
        if i < 3:
            linha_kpi.append("")
    tk = Table([linha_kpi], colWidths=[larg_kpi, 4 * mm] * 3 + [larg_kpi])
    est = [("VALIGN", (0, 0), (-1, -1), "TOP")]
    for i in range(0, 7, 2):
        est += [("BOX", (i, 0), (i, 0), 0.6, R_BORDA), ("ROUNDEDCORNERS", [5, 5, 5, 5]),
                ("TOPPADDING", (i, 0), (i, 0), 7), ("BOTTOMPADDING", (i, 0), (i, 0), 7), ("LEFTPADDING", (i, 0), (i, 0), 8)]
    est += [("BACKGROUND", (0, 0), (0, 0), R_MAR50), ("BOX", (0, 0), (0, 0), 0.6, R_MAR100)]
    tk.setStyle(TableStyle(est))
    el.append(tk)

    # ---------- 1. identificação ----------
    el += secao(1, "Identificação do imóvel")
    pares = [("matricula", "Matrícula"), ("inscricao_imobiliaria", "Inscrição imobiliária"), ("endereco", "Endereço"), ("bairro", "Bairro"),
             ("lote", "Lote"), ("quadra", "Quadra"), ("loteamento", "Loteamento"), ("zona", "Zona"), ("cartorio", "Cartório"), ("cnm", "CNM")]

    def celula_campo(k, rot):
        c = ident[k]
        v = _v(c)
        st = c.get("status") if isinstance(c, dict) else None
        cor = "#A0A8B3" if v == "Não localizado" else "#17212B"
        marca = " <font color='#9A4A00'><b>· conferir</b></font>" if st == "duvidoso" else " <font color='#005A95'><b>· editado</b></font>" if st == "editado" else ""
        o = _orig(c).replace(" · DUVIDOSO", "").replace(" · EDITADO", "")
        return [P(rot, s_rot), H(f"<font color='{cor}'><b>{escape(v)}</b></font>{marca}", s_n)] + ([P(o, s_p)] if o else [])
    linhas = []
    for i in range(0, len(pares), 2):
        linhas.append([celula_campo(*pares[i]), celula_campo(*pares[i + 1])])
    t = Table(linhas, colWidths=[LARGURA_UTIL / 2] * 2)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -2), 0.4, R_BORDA),
                           ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                           ("LEFTPADDING", (0, 0), (-1, -1), 2)]))
    el.append(t)

    # ---------- 2. proprietários ----------
    el += secao(2, "Proprietários atuais", "Determinados pela leitura cronológica da abertura, dos registros e das averbações.")
    larg_c = LARGURA_UTIL
    for p in props["atuais"]:
        nome = p.get("nome") or "Nome não localizado"
        pct = f"{fmt_num(p['percentual'], 4).rstrip('0').rstrip(',')}%" if p.get("percentual") is not None else "não declarado"
        selos = []
        if p.get("nua_propriedade"):
            selos.append("nua-propriedade")
        if p.get("editado_por"):
            selos.append("editado")
        topo = Table([[[P(nome, ParagraphStyle("pn", parent=s_b, fontSize=10, leading=13))]
                        + ([P(" · ".join(selos), ParagraphStyle("ps", parent=s_p, textColor=R_ALERTA))] if selos else []),
                       P(pct, s_pct if p.get("percentual") is not None else ParagraphStyle("pnd", parent=s_p, textColor=R_ALERTA, alignment=2))]],
                     colWidths=[larg_c - 40 * mm - 16, 40 * mm])
        topo.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                  ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        doc_ = p.get("documento") or "Não localizado"
        if p.get("documento_valido") is False:
            doc_ += " (dígito verificador inválido)"
        if p.get("documento_corrigido_ocr"):
            doc_ += " (corrigido pelo dígito verificador)"
        nat, ato_aq = p.get("natureza_aquisicao") or "", p.get("ato_aquisicao") or ""
        if ato_aq and ato_aq.lower() in nat.lower():  # "Abertura da matrícula · Abertura" repetia o ato
            ato_aq = ""
        aq = " · ".join(x for x in [nat, ato_aq, data_br(p.get("data_aquisicao")) or "data não localizada"] if x)
        conj = (p.get("conjuge") or "—") + (f" ({p['conjuge_doc']})" if p.get("conjuge_doc") else "")
        w4 = (larg_c - 16) / 4
        det = Table([[[P(p.get("tipo_documento") or "CPF/CNPJ", s_rot), P(doc_)], [P("Cônjuge", s_rot), P(conj)],
                      [P("Regime de bens", s_rot), P(p.get("regime") or "—")], [P("Origem do percentual", s_rot), P(ROTULO_ORIGEM_PCT.get(p.get("origem_percentual"), p.get("origem_percentual") or "—"))]],
                     [[P("Aquisição", s_rot), P(aq)], "", "", ""]],
                    colWidths=[w4 * 1.05, w4 * 1.15, w4 * 0.95, w4 * 0.85])
        det.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("SPAN", (0, 1), (-1, 1)), ("LINEABOVE", (0, 0), (-1, 0), 0.4, R_BORDA),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                                 ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        corpo = [topo, det] + ([Spacer(1, 3), P("; ".join(p["obs"]), s_p)] if p.get("obs") else [])
        el.append(KeepTogether([caixa(corpo, colors.white, R_BORDA, larg=larg_c, pad=6), Spacer(1, 5)]))
    if not props["atuais"]:
        el.append(caixa(P("Nenhum proprietário atual identificado automaticamente. Verifique os atos na matrícula."), R_ERRO_F, R_ERRO_F, barra=R_ERRO))
    cor_s, fundo_s = (R_OK, R_OK_F) if soma_ok else (R_ERRO, R_ERRO_F) if soma is not None else (R_ALERTA, R_ALERTA_F)
    ts = Table([[P("Soma dos percentuais", s_b), P(f"{fmt_num(soma)}%" if soma is not None else "não verificável", ParagraphStyle("sv", parent=s_b, alignment=2))]],
               colWidths=[LARGURA_UTIL / 2] * 2)
    ts.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), fundo_s), ("TEXTCOLOR", (0, 0), (-1, -1), cor_s), ("ROUNDEDCORNERS", [5, 5, 5, 5]),
                            ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5), ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8)]))
    for cel in ts._cellvalues[0]:
        cel.style = ParagraphStyle("sc", parent=cel.style, textColor=cor_s)
    el.append(ts)
    onus = props.get("onus") or []
    if onus:
        el.append(Spacer(1, 8))
        tit = P("Ônus e gravames", ParagraphStyle("st", parent=s_b, fontSize=9, spaceAfter=3))
        tit.keepWithNext = True
        el.append(tit)
        el.append(tabela([[o["ato"], o["tipo"], o.get("favorecido") or "—",
                           selo("Ativo", R_ALERTA, R_ALERTA_F) if o["ativo"] else selo(f"Cancelado ({o.get('cancelado_por') or ''})", R_SUAVE, R_FUNDO)] for o in onus],
                         [16 * mm, 42 * mm, 82 * mm, 38 * mm], ["Ato", "Ônus / gravame", "Favorecido", "Situação"]))

    # ---------- 3. terreno e edificações ----------
    el += secao(3, "Terreno e edificações")
    linhas = [["Área do terreno", _v(terreno["area"], " m²"), "—", origem(terreno["area"])]]
    for lado, nome in (("frente", "Frente"), ("fundos", "Fundos"), ("lateral_direita", "Lateral direita"), ("lateral_esquerda", "Lateral esquerda")):
        d = terreno["medidas"][lado]
        linhas.append([nome, _v(d["medida"], " m"), _v(d["confrontante"]), origem(d["medida"] if _orig(d["medida"]) else d["confrontante"])])
    linhas.append(["Área construída", _v(edif["area_construida"], " m²"), "—", origem(edif["area_construida"])])
    el.append(tabela(linhas, [34 * mm, 34 * mm, 82 * mm, 28 * mm], ["Item", "Medida", "Confrontante", "Origem"]))
    if edif["itens"]:
        el.append(Spacer(1, 6))
        el.append(tabela([[it["ato"], TIPO_EDIFICACAO.get(it["tipo"], it["tipo"]), it.get("descricao") or "—", fmt_num(it["area"]) + " m²" if it.get("area") else "—"] for it in edif["itens"]],
                         [16 * mm, 34 * mm, 100 * mm, 28 * mm], ["Ato", "Averbação", "Descrição", "Área"]))

    # ---------- 4. croqui ----------
    cr = res["croqui"]
    bloco = secao(4, "Croqui e coordenadas")
    if cr["possivel"]:
        resumo = (f"Área calculada <b>{fmt_num(cr['area_calculada'])} m²</b> · registrada <b>{fmt_num(cr['area_registrada']) + ' m²' if cr.get('area_registrada') else 'não localizada'}</b>"
                  + (f" · diferença {cr['diferenca_area_pct']:+.2f}%".replace(".", ",") if cr.get("diferenca_area_pct") is not None else "")
                  + f" · {escape(cr['sistema'].get('datum_nome') or 'datum não identificado')}"
                  + (f" · fuso {cr['sistema']['fuso']}S" if cr["sistema"].get("fuso") else ""))
        bloco += [H(resumo), Spacer(1, 5), CroquiFlowable(cr, mat, LARGURA_UTIL, 88 * mm), Spacer(1, 3), P(AVISO_CROQUI, s_p)]
        el.append(KeepTogether(bloco))
        el.append(Spacer(1, 6))
        s_cel = ParagraphStyle("cel", parent=s_n, fontSize=7.6, leading=9.6)
        Pn = lambda t: P(t, ParagraphStyle("celn", parent=s_cel, alignment=2))  # noqa: E731
        linhas = []
        for i, v in enumerate(cr["vertices"]):
            l = cr["lados"][i]
            linhas.append([P(v["id"], ParagraphStyle("vid", parent=s_cel, fontName=FONTE_B, textColor=COR_PRIMARIA)), Pn(fmt_num(v["x"], 3)), Pn(fmt_num(v["y"], 3)),
                           P(f"{v['lat']:.7f}, {v['lon']:.7f}" if v.get("lat") is not None else "—", s_cel), Pn(fmt_num(l["distancia"])),
                           P(l.get("azimute_dms") or l.get("descricao") or "—", s_cel), P(l.get("confrontante") or "Não localizado", s_cel)])
        el.append(tabela(linhas, [10 * mm, 23 * mm, 25 * mm, 41 * mm, 14 * mm, 22 * mm, 43 * mm],
                         ["Vért.", "E / x", "N / y", "Lat, Lon (WGS 84)", "Lado (m)", "Azimute", "Confrontante"]))
    else:
        el += bloco + [caixa(P(f"Não foi possível gerar o croqui: {cr.get('motivo') or ''} O sistema não completa coordenadas, medidas ou ângulos ausentes."),
                             R_MAR50, R_MAR100)]

    # ---------- 5. pendências ----------
    el += secao(5, "Pendências e observações", f"{n_erro} crítica(s) · {n_alerta} alerta(s) · {len(pend) - n_erro - n_alerta} informativa(s)")
    if pend:
        rot = {"erro": ("Crítica", R_ERRO, R_ERRO_F), "alerta": ("Alerta", R_ALERTA, R_ALERTA_F), "info": ("Info", R_SUAVE, R_FUNDO)}
        el.append(tabela([[selo(*rot[p["nivel"]], larg=16 * mm), p["mensagem"],
                           P(f"{p['fonte'].get('ato') or ''} p. {p['fonte'].get('pagina')}".strip() if p.get("fonte") else "—", s_p)] for p in pend],
                         [21 * mm, 133 * mm, 24 * mm], zebra=False))
    else:
        el.append(caixa(P("Nenhuma pendência automática. A conferência humana continua obrigatória."), R_OK_F, R_OK_F, barra=R_OK))

    # ---------- 6. cadeia de atos ----------
    el += secao(6, "Cadeia de atos considerada", "Ordem de lançamento na matrícula.")
    hist = props.get("historico") or []
    el.append(tabela([[P(h["ato"], ParagraphStyle("ha", parent=s_b, textColor=COR_PRIMARIA)), data_br(h.get("data")) or "—", h["natureza"],
                       ", ".join(x or "?" for x in h.get("transmitentes") or []) or "—",
                       ", ".join(x or "?" for x in h.get("adquirentes") or []) or "—"] for h in hist] or [["—", "", "", "", ""]],
                     [17 * mm, 19 * mm, 38 * mm, 52 * mm, 52 * mm], ["Ato", "Data", "Natureza", "Transmitente(s)", "Adquirente(s)"]))

    # ---------- 7. leitura e histórico ----------
    leitura = res.get("leitura") or {}
    pags = leitura.get("paginas") or []
    n_ocr = sum(1 for p in pags if p.get("metodo") == "ocr")
    confs = [p["confianca"] for p in pags if p.get("confianca")]
    el += secao(7, "Leitura do documento e histórico")
    info = [["Arquivo", res.get("arquivo") or "—"], ["Páginas", f"{len(pags)} · {'todas lidas' if n_ocr == len(pags) else str(n_ocr) + (' lida' if n_ocr == 1 else ' lidas')} por OCR" + (f" · confiança média {sum(confs) / len(confs):.0f}%" if confs else "") if n_ocr else f"{len(pags)} · texto digital"],
            ["Processado em", _data_hora(res.get("processado_em"))]]
    ia = res.get("ia")
    if ia:
        info.append(["Segunda leitura por IA", f"{'realizada' if ia.get('ok') else 'não realizada'} ({ia.get('provedor')})" + (" — CPF/CNPJ mascarados antes do envio" if ia.get("mascarado") else "")])
    el.append(tabela([[P(a, s_rot), b] for a, b in info], [40 * mm, 138 * mm], zebra=False))
    if auditoria:
        el.append(Spacer(1, 8))
        el.append(tabela([[_data_hora(a["quando"]), a.get("usuario") or "—", a["acao"], P(_detalhe_auditoria(a.get("detalhe"))[:220], s_p)] for a in auditoria[:40]],
                         [31 * mm, 32 * mm, 38 * mm, 77 * mm], ["Quando", "Servidor", "Ação", "Detalhe"]))

    # ---------- conferência (assinatura) ----------
    s_ass = ParagraphStyle("ass", parent=s_rot, alignment=1)
    s_val = ParagraphStyle("av", parent=s_n, alignment=1)
    val = lambda v: P(v, s_val) if v else ""  # noqa: E731
    ta = Table([[val(conf.get("por") if conferido else ""), "", val(_data_hora(conf.get("em")) if conferido else ""), "", ""],
                [P("Servidor responsável pela conferência", s_ass), "", P("Data", s_ass), "", P("Assinatura", s_ass)]],
               colWidths=[66 * mm, 8 * mm, 38 * mm, 8 * mm, 58 * mm], rowHeights=[16 * mm, None])
    ta.setStyle(TableStyle([("VALIGN", (0, 0), (-1, 0), "BOTTOM"), ("LINEBELOW", (0, 0), (0, 0), 0.7, R_SUAVE),
                            ("LINEBELOW", (2, 0), (2, 0), 0.7, R_SUAVE), ("LINEBELOW", (4, 0), (4, 0), 0.7, R_SUAVE),
                            ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    el += secao(8, "Conferência")
    el.append(KeepTogether([P("Declaro que conferi os dados deste relatório com a matrícula original antes do uso no cadastro imobiliário oficial.", s_n),
                            Spacer(1, 4), ta]))

    def cab_rod(c, d):
        c.saveState()
        W, H_ = A4
        _cabecalho(c, W, H_, 17 * mm, f"Análise de Matrícula nº {mat}", 11)
        c.setFillColor(R_SUAVE)
        c.setFont(FONTE, 7)
        c.drawString(16 * mm, 9 * mm, _t(f"Gerado em {agora} · Sistema de Análise de Matrículas v{config.VERSAO} · documento auxiliar sujeito a conferência"))
        c.setStrokeColor(R_BORDA)
        c.setLineWidth(0.5)
        c.line(16 * mm, 13 * mm, W - 16 * mm, 13 * mm)
        c.restoreState()

    doc.build(el, onFirstPage=cab_rod, onLaterPages=cab_rod, canvasmaker=_CanvasNumerado)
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

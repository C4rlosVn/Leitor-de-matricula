"""Gera PDFs de matrículas FICTÍCIAS para testes automatizados do motor de interpretação.
Nomes, CPFs e imóveis são inventados; os CPFs têm dígito verificador válido apenas para exercitar a validação.
Uso: python -m tests.gerar_matriculas_teste  (gera em tests/fixtures/)"""
import math
import random
import sys
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.pdfgen import canvas

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.geodesy import geo_para_utm  # noqa: E402

OUT = Path(__file__).parent / "fixtures"


def cpf(seed):
    r = random.Random(seed)
    d = [r.randint(0, 9) for _ in range(9)]
    for k in (9, 10):
        s = sum(d[i] * (k + 1 - i) for i in range(k))
        d.append((s * 10) % 11 % 10)
    s = "".join(map(str, d))
    return f"{s[:3]}.{s[3:6]}.{s[6:9]}-{s[9:]}"


def pdf(nome, texto, imagem=False):
    OUT.mkdir(exist_ok=True)
    c = canvas.Canvas(str(OUT / nome), pagesize=A4)
    w, h = A4
    y = h - 2 * cm
    c.setFont("Helvetica", 10)
    import textwrap
    for par in texto.strip().split("\n"):
        linhas = textwrap.wrap(par, 88) or [""]
        for ln in linhas:
            if y < 2 * cm:
                c.showPage()
                c.setFont("Helvetica", 10)
                y = h - 2 * cm
            c.drawString(2 * cm, y, ln)
            y -= 13
    c.save()


CPF = {k: cpf(k) for k in range(1, 20)}


def mat1():
    return f"""
REGISTRO DE IMÓVEIS DA COMARCA DE PORTO BELO - SC
MATRÍCULA Nº 10.501 - FICHA 01 - LIVRO 2 - REGISTRO GERAL
IMÓVEL: Um terreno urbano, situado no Bairro Perequê, neste Município de Porto Belo/SC, na Rua das Gaivotas, constituído pelo Lote nº 12 da Quadra 04 do Loteamento Jardim Atlântico, com a área de 360,00m² (trezentos e sessenta metros quadrados), medindo 12,00m (doze metros) de frente para a Rua das Gaivotas; 12,00m nos fundos, confrontando com o Lote 05; 30,00m pelo lado direito, confrontando com o Lote 13; e 30,00m pelo lado esquerdo, confrontando com o Lote 11.
PROPRIETÁRIO: ANTÔNIO CARLOS PEREIRA, brasileiro, viúvo, aposentado, inscrito no CPF sob nº {CPF[1]}, residente em Porto Belo/SC.
REGISTRO ANTERIOR: Matrícula 8.900 deste Ofício. Porto Belo, 10 de março de 1998. O Oficial.
R-1-10.501 - Em 15/06/2005. COMPRA E VENDA. Por escritura pública lavrada no Tabelionato de Notas de Porto Belo, o proprietário vendeu o imóvel objeto desta matrícula. TRANSMITENTE: ANTÔNIO CARLOS PEREIRA, brasileiro, viúvo, CPF {CPF[1]}. ADQUIRENTE: JOÃO MARCOS DA SILVA, brasileiro, comerciante, portador do CPF nº {CPF[2]}, casado com MARIA HELENA DA SILVA, do lar, CPF nº {CPF[3]}, pelo regime de comunhão parcial de bens, residentes em Porto Belo/SC. VALOR: R$ 45.000,00. O Oficial.
AV-2-10.501 - Em 20/09/2007. CONSTRUÇÃO. Procede-se a esta averbação para constar que sobre o terreno foi edificada uma casa residencial de alvenaria com área construída de 120,50m², conforme Habite-se nº 210/2007. O Oficial.
AV-3-10.501 - Em 21/09/2007. INSCRIÇÃO IMOBILIÁRIA. O imóvel encontra-se cadastrado na Prefeitura Municipal sob inscrição imobiliária nº 01.04.012.0360.001. O Oficial.
R-4-10.501 - Em 02/02/2012. ALIENAÇÃO FIDUCIÁRIA. DEVEDORES FIDUCIANTES: JOÃO MARCOS DA SILVA e MARIA HELENA DA SILVA. CREDORA FIDUCIÁRIA: BANCO FICTÍCIO DE CRÉDITO S.A., CNPJ 11.222.333/0001-81. Valor da dívida R$ 80.000,00. O Oficial.
AV-5-10.501 - Em 10/10/2019. CANCELAMENTO. Fica cancelada a alienação fiduciária objeto do R-4, por autorização da credora. O Oficial.
R-6-10.501 - Em 05/05/2021. COMPRA E VENDA. TRANSMITENTE: JOÃO MARCOS DA SILVA, CPF {CPF[2]}, e sua esposa MARIA HELENA DA SILVA, CPF {CPF[3]}. ADQUIRENTE: PEDRO HENRIQUE SOUZA, brasileiro, solteiro, engenheiro, CPF nº {CPF[4]}. OBJETO: a fração ideal de 50% (cinquenta por cento) do imóvel. VALOR: R$ 150.000,00. O Oficial.
"""


def mat2():
    # Lote georreferenciado próximo ao centro de Porto Belo (coordenadas UTM SIRGAS 2000, fuso 22S)
    lat0, lon0 = -27.15850, -48.55300
    E0, N0, _, _ = geo_para_utm(lat0, lon0, 22)
    ang = math.radians(20)
    loc = [(0, 0), (15, 0), (15, 32), (0, 30)]
    pts = [(E0 + x * math.cos(ang) - y * math.sin(ang), N0 + x * math.sin(ang) + y * math.cos(ang)) for x, y in loc]
    area = 0.5 * abs(sum(loc[i][0] * loc[(i + 1) % 4][1] - loc[(i + 1) % 4][0] * loc[i][1] for i in range(4)))

    def f(v):
        s = f"{v:,.3f}"
        return s.replace(",", "X").replace(".", ",").replace("X", ".")
    confs = ["Rua Ernesto Fictício", "Lote 08 de propriedade de Clara Mendes", "terras de Paulo Ramos", "Lote 06 de Jorge Lima"]
    memorial = "; ".join(
        f"do vértice V{i + 1}, de coordenadas E={f(pts[i][0])} m e N={f(pts[i][1])} m, segue confrontando com {confs[i]}"
        f" com distância de {f(math.dist(pts[i], pts[(i + 1) % 4]))[:-1]} m até o vértice V{(i + 1) % 4 + 1}"
        for i in range(4))
    texto = f"""
OFÍCIO DE REGISTRO DE IMÓVEIS DE PORTO BELO
MATRÍCULA: 22.340
IMÓVEL: Terreno urbano situado no Bairro Centro, Município de Porto Belo, com frente para a Rua Ernesto Fictício, nº 455, com área total de {f(area)[:-1]}m², com o seguinte memorial descritivo, coordenadas referidas ao Sistema Geodésico SIRGAS 2000, projeção UTM, fuso 22 Sul: {memorial}, ponto inicial da descrição deste perímetro.
PROPRIETÁRIOS: CARLOS ALBERTO MENDES, brasileiro, aposentado, CPF {CPF[5]}, casado com LÚCIA MENDES, CPF {CPF[6]}, sob o regime de comunhão universal de bens.
R-1-22.340 - Em 12/08/2015. DOAÇÃO COM RESERVA DE USUFRUTO. DOADORES: CARLOS ALBERTO MENDES e sua esposa LÚCIA MENDES. DONATÁRIOS: ANA PAULA MENDES, brasileira, solteira, CPF {CPF[7]}, na proporção de 50%; e RICARDO MENDES, brasileiro, solteiro, CPF {CPF[8]}, na proporção de 50%. Os doadores reservam para si o usufruto vitalício do imóvel. O Oficial.
AV-2-22.340 - Em 03/03/2023. EXTINÇÃO DE USUFRUTO. Averba-se o óbito de CARLOS ALBERTO MENDES e de LÚCIA MENDES, ficando extinto o usufruto instituído no R-1, consolidando-se a propriedade plena nos nu-proprietários. O Oficial.
"""
    return texto, area


def mat3():
    return f"""
REGISTRO DE IMÓVEIS - PORTO BELO/SC
MATRÍCULA Nº 5.077
IMÓVEL: Um terreno situado na localidade de Araçá, Município de Porto Belo, com a área de 1.250,00m², com a seguinte descrição: partindo do marco M1, segue com azimute de 90°00'00" e distância de 25,00m confrontando com a Estrada Geral do Araçá; daí segue com azimute de 180°00'00" e distância de 50,00m confrontando com terras de Ernesto Vieira; daí segue com azimute de 270°00'00" e distância de 25,00m confrontando com terras de Dalva Rocha; daí segue com azimute de 0°00'00" e distância de 50,00m confrontando com terras de Sebastião Costa, até o ponto de partida.
PROPRIETÁRIO: JOSÉ RIBAMAR COSTA, brasileiro, pescador, CPF {CPF[9]}, casado com TEREZA COSTA sob o regime de comunhão parcial de bens.
R-1-5.077 - Em 14/04/2018. PARTILHA. Nos autos de inventário dos bens deixados por JOSÉ RIBAMAR COSTA, o imóvel foi partilhado. TRANSMITENTE: ESPÓLIO DE JOSÉ RIBAMAR COSTA, CPF {CPF[9]}. HERDEIROS: MARCOS COSTA, brasileiro, casado, CPF {CPF[10]}; JULIANA COSTA, brasileira, solteira, CPF {CPF[11]}; e TEREZA COSTA, brasileira, viúva, CPF {CPF[12]}. O Oficial.
"""


if __name__ == "__main__":
    pdf("matricula_teste_1.pdf", mat1())
    t2, _ = mat2()
    pdf("matricula_teste_2.pdf", t2)
    pdf("matricula_teste_3.pdf", mat3())
    print("Gerados em", OUT)

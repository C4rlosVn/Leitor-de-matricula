"""Testes do motor de interpretação com matrículas FICTÍCIAS. Executar: python -m unittest discover -s tests -v"""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.analise import analisar_paginas  # noqa: E402
from app.geodesy import geo_para_utm, utm_para_geo, utm_para_wgs84  # noqa: E402
from app.parsing.texto import cpf_valido, num_br  # noqa: E402
from tests.gerar_matriculas_teste import CPF, mat1, mat2, mat3  # noqa: E402


def analisar(texto):
    return analisar_paginas([{"n": 1, "metodo": "texto", "texto": texto}], "teste.pdf")


def props(r):
    return {p["nome"]: p for p in r["proprietarios"]["atuais"]}


class TestTexto(unittest.TestCase):
    def test_numeros(self):
        self.assertEqual(num_br("1.234,56"), 1234.56)
        self.assertEqual(num_br("360,00"), 360.0)
        self.assertEqual(num_br("6.993.644,782"), 6993644.782)
        self.assertEqual(num_br("742481.558"), 742481.558)

    def test_cpf(self):
        self.assertTrue(cpf_valido(CPF[1]))
        self.assertFalse(cpf_valido("123.456.789-00"))


class TestGeodesia(unittest.TestCase):
    def test_ida_volta_utm(self):
        E, N, fuso, sul = geo_para_utm(-27.1585, -48.553)
        self.assertEqual(fuso, 22)
        lat, lon = utm_para_geo(E, N, 22)
        self.assertAlmostEqual(lat, -27.1585, places=8)
        self.assertAlmostEqual(lon, -48.553, places=8)

    def test_sad69_desloca_dezenas_de_metros(self):
        E, N, _, _ = geo_para_utm(-27.1585, -48.553)
        lat, lon = utm_para_wgs84(E, N, 22, "SAD69")
        d = math.hypot((lat + 27.1585) * 111320, (lon + 48.553) * 111320 * math.cos(math.radians(27.16)))
        self.assertTrue(30 < d < 90, d)  # SAD69 → SIRGAS desloca ~ 60 m no sul do Brasil


class TestMatricula1(unittest.TestCase):
    """Venda de fração ideal de 50% com transmitente casado; alienação fiduciária cancelada."""

    @classmethod
    def setUpClass(cls):
        cls.r = analisar(mat1())

    def test_identificacao(self):
        i = self.r["imovel"]["identificacao"]
        self.assertEqual(i["matricula"]["valor"], "10.501")
        self.assertEqual(i["inscricao_imobiliaria"]["valor"], "01.04.012.0360.001")
        self.assertEqual(i["lote"]["valor"], "12")
        self.assertEqual(i["quadra"]["valor"], "04")
        self.assertIn("Gaivotas", i["endereco"]["valor"])

    def test_areas(self):
        self.assertEqual(self.r["imovel"]["terreno"]["area"]["valor"], 360.0)
        self.assertEqual(self.r["imovel"]["edificacoes"]["area_construida"]["valor"], 120.5)

    def test_proprietarios(self):
        p = props(self.r)
        self.assertEqual(set(p), {"JOÃO MARCOS DA SILVA", "PEDRO HENRIQUE SOUZA"})
        self.assertEqual(p["JOÃO MARCOS DA SILVA"]["percentual"], 50.0)
        self.assertEqual(p["PEDRO HENRIQUE SOUZA"]["percentual"], 50.0)
        self.assertEqual(p["JOÃO MARCOS DA SILVA"]["conjuge"], "MARIA HELENA DA SILVA")
        self.assertEqual(p["JOÃO MARCOS DA SILVA"]["regime"], "Comunhão parcial de bens")
        self.assertEqual(self.r["proprietarios"]["soma_percentual"], 100.0)
        # cônjuge e antigo proprietário não podem aparecer como titulares
        self.assertNotIn("MARIA HELENA DA SILVA", p)
        self.assertNotIn("ANTÔNIO CARLOS PEREIRA", p)

    def test_onus_cancelado(self):
        on = self.r["proprietarios"]["onus"]
        self.assertEqual(len(on), 1)
        self.assertFalse(on[0]["ativo"])

    def test_croqui_retangulo(self):
        c = self.r["croqui"]
        self.assertTrue(c["possivel"])
        self.assertEqual(c["metodo"], "medidas_retangulo")
        self.assertEqual(c["area_calculada"], 360.0)
        self.assertFalse(c["georreferenciado"])


class TestMatricula2(unittest.TestCase):
    """Doação com reserva de usufruto (50%/50%) e extinção do usufruto; lote georreferenciado SIRGAS 2000."""

    @classmethod
    def setUpClass(cls):
        texto, cls.area = mat2()
        cls.r = analisar(texto)

    def test_proprietarios(self):
        p = props(self.r)
        self.assertEqual(set(p), {"ANA PAULA MENDES", "RICARDO MENDES"})
        self.assertTrue(all(x["percentual"] == 50.0 for x in p.values()))
        self.assertTrue(all(not x["nua_propriedade"] for x in p.values()))
        self.assertFalse(any(o["ativo"] for o in self.r["proprietarios"]["onus"]))

    def test_croqui_georreferenciado(self):
        c = self.r["croqui"]
        self.assertEqual(c["metodo"], "coordenadas_utm")
        self.assertTrue(c["georreferenciado"])
        self.assertEqual(c["sistema"]["datum"], "SIRGAS2000")
        self.assertEqual(c["sistema"]["fuso"], 22)
        self.assertEqual(c["sistema"]["epsg"], 31982)
        self.assertAlmostEqual(c["area_calculada"], self.area, places=1)
        self.assertAlmostEqual(c["vertices"][0]["lat"], -27.1585, places=6)
        self.assertEqual(len(c["vertices"]), 4)
        self.assertEqual(c["lados"][0]["confrontante"], "Rua Ernesto Fictício")
        self.assertFalse([a for a in c["alertas"] if a["nivel"] == "erro"])


class TestMatricula3(unittest.TestCase):
    """Partilha sem percentuais declarados; memorial com azimutes, sem coordenadas."""

    @classmethod
    def setUpClass(cls):
        cls.r = analisar(mat3())

    def test_percentuais_nao_presumidos(self):
        p = props(self.r)
        self.assertEqual(set(p), {"MARCOS COSTA", "JULIANA COSTA", "TEREZA COSTA"})
        self.assertTrue(all(x["percentual"] is None for x in p.values()))
        self.assertIsNone(self.r["proprietarios"]["soma_percentual"])
        self.assertNotIn("JOSÉ RIBAMAR COSTA", p)

    def test_croqui_azimutes(self):
        c = self.r["croqui"]
        self.assertEqual(c["metodo"], "memorial_azimutes")
        self.assertEqual(c["area_calculada"], 1250.0)
        self.assertEqual(c["fechamento"]["erro_linear"], 0.0)
        self.assertFalse(c["georreferenciado"])

    def test_confrontante_nao_vira_endereco(self):
        self.assertIsNone(self.r["imovel"]["identificacao"]["endereco"]["valor"])


class TestSemDados(unittest.TestCase):
    def test_nao_inventa(self):
        r = analisar("MATRÍCULA Nº 999\nIMÓVEL: Um terreno com a área de 300,00m², medindo 10,00m de frente e 30,00m de fundos.\n"
                     f"PROPRIETÁRIO: FULANO DE TAL, CPF {CPF[13]}.")
        self.assertFalse(r["croqui"]["possivel"])
        self.assertIsNone(r["imovel"]["identificacao"]["inscricao_imobiliaria"]["valor"])
        p = r["proprietarios"]["atuais"]
        self.assertEqual(len(p), 1)
        self.assertEqual(p[0]["percentual"], 100.0)

    def test_soma_errada_sinalizada(self):
        r = analisar(f"MATRÍCULA Nº 1.000\nIMÓVEL: terreno.\nPROPRIETÁRIO: ANA SOUZA, CPF {CPF[14]}.\n"
                     f"R-1-1.000 - Em 01/02/2020. COMPRA E VENDA. TRANSMITENTE: ANA SOUZA, CPF {CPF[14]}. "
                     f"ADQUIRENTES: BRUNO LIMA, CPF {CPF[15]}, na proporção de 60%; e CARLA DIAS, CPF {CPF[16]}, na proporção de 60%. "
                     "OBJETO: o imóvel objeto desta matrícula.")
        niveis = [x["nivel"] for x in r["pendencias"] if "Soma" in x["mensagem"] or "somam" in x["mensagem"]]
        self.assertTrue(niveis)


class TestLeituraOCR(unittest.TestCase):
    """Matrícula FICTÍCIA datilografada com os defeitos típicos de OCR observados em matrículas digitalizadas reais:
    rótulos truncados, cabeçalho sem o "R", "s/m", CPF com caractere trocado, anuente citado, fração em "Refere-se a"."""

    @classmethod
    def setUpClass(cls):
        cpf_ocr = CPF[17][:5] + ")" + CPF[17][6:]  # um dígito lido como ")"
        cls.cpf_ocr = CPF[17]
        cls.r = analisar(
            "MATRÍCULA Nº 4.321.\nIMÓVEL: LOTE 05, com área de 300,00m2.\n"
            f"Proprietário: JOSE ANTUNES ROCHA, brasileiro, CPF-{CPF[10]}.\n"
            "R-1-4321, 10.01.2001.- COMPRA E VENDA: Escritura Pública.\n"
            "RANSMÁLENTES : Jose Antunes Rocha e sua mulher Maria Rocha.-\n"
            f"MOUIRENTE: CARLOS ALBERTO VIEIRA, brasileiro, CPF-{CPF[11]}.-\n"
            "R-2-4321, 10.01.2002.- COMPRA E VENDA: Escritura Pública.\n"
            "TRANSMITENTES: Carlos Alberto Vieira e s/m Rita Vieira.-\n"
            f"ADQUIRENTE: PEDRO PAULO LIMA, brasileiro, CPF-{CPF[12]}.-\nOBS.: Refere-se a 50% do imóvel.-\n"
            "-3-4321, 10.01.2003.- COMPRA E VENDA: Escritura Pública.\n"
            "RANSMITENTSZS: Carlos Alberto Vieira e s/m Rita Vieira.-\nWNUENTE: Pedro Paulo Lima.-\n"
            f"ADQUIRENTE: LUCAS MARTINS SOUZA, brasileiro, residente e domiciliado na Rua A, CPF-{CPF[13]}.-\n"
            "OBS.: Refere-se a 50% do imóvel.-\n"
            "AV-4-4321, 10.01.2004.- CASAMENTO de Lucas Martins Souza.\n"
            "R-5-4321, 10.01.2005.- COMPRA E VENDA. TRANSMITENTES: PEDRO |PAULO LIMA e sia esposa ANA LIMA. "
            f"ADQUIRENTES: RAFAEL COSTA NUNES, inscrito no CPF/MF sob o nº {cpf_ocr}, "
            f"e sua esposa BIANCA NUNES, inscrita no CPF/MF sob o nº {CPF[18]}, residentes na Rua B. "
            "OBJETO: A fração ideal de 50% do imóvel.\n")

    def test_cadeia(self):
        p = props(self.r)
        self.assertEqual(set(p), {"LUCAS MARTINS SOUZA", "RAFAEL COSTA NUNES"})
        self.assertEqual(p["LUCAS MARTINS SOUZA"]["percentual"], 50.0)
        self.assertEqual(p["RAFAEL COSTA NUNES"]["percentual"], 50.0)
        self.assertEqual(self.r["proprietarios"]["soma_percentual"], 100.0)

    def test_cpf_corrigido_e_conjuge(self):
        p = props(self.r)["RAFAEL COSTA NUNES"]
        self.assertEqual(p["documento"], self.cpf_ocr)
        self.assertEqual(p["conjuge"], "BIANCA NUNES")

    def test_cabecalho_reconstruido(self):
        a = next(a for a in self.r["atos"] if a["id"] == "R-3")
        self.assertTrue(a["cabecalho_reconstruido"])
        self.assertTrue(any("R-3: cabeçalho" in x["mensagem"] for x in self.r["pendencias"]))

    def test_sem_erro_critico(self):
        self.assertFalse([x for x in self.r["pendencias"] if x["nivel"] == "erro"], self.r["pendencias"])


class TestNumeroPeloCNM(unittest.TestCase):
    def test_numero_divergente_usa_cnm(self):
        r = analisar("CNM: 999999.2.0000731-55\nMATRÍCULA Nº 90731.\nIMÓVEL: LOTE 1.\n"
                     f"PROPRIETÁRIO: FULANO DE TAL, CPF {CPF[13]}.\n"
                     "AV-1-731, em 01/01/2001. CONSTRUÇÃO de casa.\nAV-2-00731, em 01/01/2002. CONSTRUÇÃO de garagem.\n")
        c = r["imovel"]["identificacao"]["matricula"]
        self.assertEqual(c["valor"], "731")
        self.assertEqual(c["status"], "duvidoso")


class TestMarcaVisualizacao(unittest.TestCase):
    def test_remove_marca_ri_digital(self):
        from app.pdfread import remover_marcas
        t = remover_marcas("Visualização disponibilizada pelo RI Digital (ridigital.org.br)-Visualizado em:03/12/2026 08:57:47\n"
                           "MATRÍCULA Nº 1")
        self.assertEqual(t.strip(), "MATRÍCULA Nº 1")


if __name__ == "__main__":
    unittest.main(verbosity=2)

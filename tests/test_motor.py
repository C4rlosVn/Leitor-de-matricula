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


if __name__ == "__main__":
    unittest.main(verbosity=2)

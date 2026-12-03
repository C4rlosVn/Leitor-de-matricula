"""Segmentação da matrícula em abertura + atos (R-n registros e AV-n averbações)."""
import re

from .texto import Documento, primeira_data

# Início de ato: no começo de linha, "R-1", "R.01", "R1", "AV-2", "Av.3", "AV 4", seguido opcionalmente
# do número da matrícula ("-12.345", "/12345", "/M-12.345") e de separador.
RE_ATO = re.compile(
    r"(?m)^[ \t>\-–•*]*(?P<tipo>R|AV)\s*[.\-–]?\s*0*(?P<num>\d{1,3})"
    r"(?:\s*[\-–/.]\s*(?:M\s*[.\-–]?\s*)?(?P<mat>\d{1,3}(?:\.\d{3})+|\d{3,7}))?"
    r"(?=\s*[\-–:.),]|\s+(?:EM|DATA|PROTOCOLO|PRENOTA|COMPRA|DOA|VENDA|CONSTRU|INSCRI|CANCEL|HIPOTEC|ALIENA|PENHORA|USUFRUTO|PARTILHA|TRANSMI)\b)"
)

# Natureza do ato, por ordem de prioridade (verificada no cabeçalho do ato)
NATUREZAS = [
    ("cancelamento", r"\bCANCELAMENTO\b|\bFICA\s+CANCELAD|\bCANCELA-SE\b|\bBAIXA\s+D[AE]\b"),
    ("consolidacao_fiduciaria", r"CONSOLIDA\w*\s+D[AE]\s+PROPRIEDADE"),
    ("alienacao_fiduciaria", r"ALIENA\w*\s+FIDUCI"),
    ("hipoteca", r"\bHIPOTECA"),
    ("penhora", r"\bPENHORA\b|\bARRESTO\b|\bSEQUESTRO\b"),
    ("indisponibilidade", r"INDISPONIBILIDADE"),
    ("doacao", r"\bDOACAO\b|\bDOADOR|\bDONATARI"),
    ("usufruto", r"\bINSTITUI\w*\s+D[EO]\s+USUFRUTO|\bUSUFRUTO\b"),
    ("compra_venda", r"COMPRA\s+E\s+VENDA|\bVENDA\b|\bVENDEDOR|\bCOMPRADOR"),
    ("partilha", r"\bPARTILHA\b|\bINVENTARIO\b|\bARROLAMENTO\b|\bSUCESS|\bHERDEIR"),
    ("adjudicacao", r"ADJUDICA"),
    ("arrematacao", r"ARREMATA"),
    ("usucapiao", r"USUCAPI"),
    ("permuta", r"\bPERMUTA\b"),
    ("dacao", r"DACAO\s+EM\s+PAGAMENTO"),
    ("integralizacao", r"INTEGRALIZA|CONFERENCIA\s+DE\s+BENS"),
    ("divisao", r"\bDIVISAO\b|\bEXTIN\w*\s+D[EO]\s+CONDOM"),
    ("transmissao", r"\bTRANSMI(?:TENTE|SSAO|TE)\b|\bADQUIRENTE"),
    ("construcao", r"CONSTRU[CÇ]|EDIFICA|\bHABITE-SE\b|AMPLIACAO|DEMOLI"),
    ("inscricao", r"INSCRICAO\s+(?:IMOBILI|CADASTRA|MUNICIP)|CADASTRO\s+(?:MUNICIPAL|IMOBILI)"),
    ("logradouro", r"DENOMINACAO|LOGRADOURO|EMPLACAMENTO|NUMERACAO\s+PREDIAL"),
    ("retificacao", r"RETIFICA|GEORREFERENCI"),
    ("estado_civil", r"CASAMENTO|DIVORCIO|SEPARACAO|\bOBITO|VIUV"),
    ("unificacao", r"UNIFICA|FUSAO\s+DE\s+MATR|DESMEMBRA|REMEMBRA|ENCERRA"),
    ("cedula", r"CEDULA"),
]

TRANSMISSIVAS = {
    "compra_venda", "doacao", "partilha", "adjudicacao", "arrematacao", "usucapiao", "permuta",
    "dacao", "integralizacao", "divisao", "transmissao", "consolidacao_fiduciaria",
}

ROTULO_NATUREZA = {
    "cancelamento": "Cancelamento", "consolidacao_fiduciaria": "Consolidação da propriedade fiduciária",
    "alienacao_fiduciaria": "Alienação fiduciária", "hipoteca": "Hipoteca", "penhora": "Penhora/constrição",
    "indisponibilidade": "Indisponibilidade", "usufruto": "Usufruto", "doacao": "Doação",
    "compra_venda": "Compra e venda", "partilha": "Partilha/inventário", "adjudicacao": "Adjudicação",
    "arrematacao": "Arrematação", "usucapiao": "Usucapião", "permuta": "Permuta", "dacao": "Dação em pagamento",
    "integralizacao": "Integralização de capital", "divisao": "Divisão/extinção de condomínio",
    "transmissao": "Transmissão", "construcao": "Construção/edificação", "inscricao": "Inscrição imobiliária",
    "logradouro": "Logradouro/numeração", "retificacao": "Retificação/georreferenciamento",
    "estado_civil": "Alteração de estado civil", "unificacao": "Unificação/desmembramento/encerramento",
    "cedula": "Cédula de crédito", "outro": "Outro",
}


def classificar(fold_txt):
    """A natureza é a que aparece primeiro no cabeçalho do ato (o título vem antes das menções acessórias,
    ex.: 'COMPRA E VENDA ... livre de hipoteca'). Empate de posição → ordem de prioridade da lista."""
    cabeca = fold_txt[:500]
    melhor = None
    for prio, (nome, pat) in enumerate(NATUREZAS):
        m = re.search(pat, cabeca)
        if m and (melhor is None or (m.start(), prio) < melhor[:2]):
            melhor = (m.start(), prio, nome)
    return melhor[2] if melhor else "outro"


class _Marca:
    """Cabeçalho reconstruído com a mesma interface de re.Match usada em segmentar()."""

    def __init__(self, ini, fim, num, mat):
        self._ini, self._fim, self._g = ini, fim, {"tipo": None, "num": str(num), "mat": mat}

    def start(self):
        return self._ini

    def end(self):
        return self._fim

    def group(self, k):
        return self._g[k]


def _cabecalhos_danificados(doc, marcas):
    """Procura atos faltantes na numeração (ex.: R-6, [falta 7], AV-8) cujo cabeçalho perdeu o "R"/"AV" na leitura,
    exigindo o número do ato seguido do número desta matrícula, entre o ato anterior e o seguinte."""
    mats = [m.group("mat") for m in marcas if m.group("mat")]
    if len(mats) < 2:
        return []
    mat = max(set(mats), key=mats.count).replace(".", "").lstrip("0")
    if not mat:
        return []
    nums = sorted((int(m.group("num")), m.start()) for m in marcas)
    existentes = {n for n, _ in nums}
    novos = []
    for (n1, p1), (n2, p2) in zip(nums, nums[1:]):
        for falta in range(n1 + 1, n2):
            if falta in existentes or p2 <= p1:
                continue
            rx = re.compile(r"(?m)^[ \t\W]{0,4}0*" + str(falta) + r"\s*[\-–/.]\s*0*" + mat + r"\b")
            achou = rx.search(doc.fold, p1 + 1, p2)
            if achou:
                novos.append(_Marca(achou.start(), achou.end(), falta, mat))
                existentes.add(falta)
    return novos


def segmentar(doc: Documento):
    """Retorna (abertura, atos) em ordem de lançamento. Cada item tem ini/fim em offsets do documento."""
    marcas = []
    for m in RE_ATO.finditer(doc.fold):
        resto = doc.fold[m.end(): m.end() + 12]
        # Evita "AV. 7 DE SETEMBRO" (avenida) e "R. 15 DE NOVEMBRO" (rua)
        if re.match(r"\s*[\-–.]?\s*DE\s", resto) and not m.group("mat"):
            continue
        marcas.append(m)

    filtradas, vistos = [], set()
    for m in marcas:
        chave = (m.group("tipo"), int(m.group("num")))
        if chave in vistos:
            continue  # repetição (ex.: cabeçalho de continuação "R-3 (continuação)")
        vistos.add(chave)
        filtradas.append(m)

    filtradas = filtradas + _cabecalhos_danificados(doc, filtradas)
    filtradas.sort(key=lambda m: m.start())

    fim_abertura = filtradas[0].start() if filtradas else len(doc.texto)
    abertura = {"ini": 0, "fim": fim_abertura, "texto": doc.texto[:fim_abertura]}

    atos = []
    for i, m in enumerate(filtradas):
        ini = m.start()
        fim = filtradas[i + 1].start() if i + 1 < len(filtradas) else len(doc.texto)
        reconstruido = m.group("tipo") is None
        tipo = "R" if m.group("tipo") == "R" else "AV"
        num = int(m.group("num"))
        f = doc.fold[ini:fim]
        data_iso, _ = primeira_data(f[:600])
        nat = classificar(f[m.end() - ini:])
        if reconstruido:
            # Prefixo ilegível: atos transmissivos são registros (R); os demais, averbações (AV)
            tipo = "R" if nat in TRANSMISSIVAS else "AV"
        atos.append({
            "id": f"{tipo}-{num}",
            "tipo": tipo,
            "numero": num,
            "matricula_ref": m.group("mat"),
            "ini": ini,
            "fim": fim,
            "inicio_corpo": m.end(),
            "pagina": doc.pagina(ini),
            "pagina_fim": doc.pagina(max(ini, fim - 1)),
            "data": data_iso,
            "natureza": nat,
            "natureza_rotulo": ROTULO_NATUREZA.get(nat, nat),
            "texto": doc.texto[ini:fim].strip(),
            "cabecalho_reconstruido": reconstruido,
        })
    # A ordem de lançamento na matrícula (posição no documento) é a ordem cronológica dos atos.
    return abertura, atos

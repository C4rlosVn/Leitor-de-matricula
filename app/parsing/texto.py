"""Utilitários de texto: documento com mapeamento de páginas, normalização, números pt-BR, CPF/CNPJ."""
import re
import unicodedata

NAO_LOCALIZADO = "Não localizado"


def fold(s: str) -> str:
    """Remove acentos e passa a maiúsculas preservando o comprimento (1 caractere → 1 caractere)."""
    out = []
    for c in s:
        d = unicodedata.normalize("NFD", c)
        b = d[0] if d else c
        out.append(b.upper() if len(b.upper()) == 1 else b)
    return "".join(out)


def limpa(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip(" ,;:.-–\n\t")


def norm_nome(s: str) -> str:
    s = fold(limpa(s))
    s = re.sub(r"[^A-Z ]", " ", s)
    s = re.sub(r"\b(DE|DA|DO|DOS|DAS|E)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def num_br(s):
    """'1.234,56' → 1234.56; '15,00' → 15.0; '735123.45' → 735123.45. Retorna None se inválido."""
    if s is None:
        return None
    s = str(s).strip().replace(" ", "")
    s = s.rstrip(".,")
    if not s or not re.search(r"\d", s):
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    else:
        # só pontos: se houver mais de um, ou se o último grupo tem 3 dígitos e há >1 grupos → milhar
        parts = s.split(".")
        if len(parts) > 2:
            s = "".join(parts[:-1]) + "." + parts[-1] if len(parts[-1]) != 3 else "".join(parts)
        elif len(parts) == 2 and len(parts[1]) == 3 and len(parts[0]) <= 3 and parts[0] != "0":
            # ambíguo: '1.234' → milhar (padrão brasileiro)
            s = parts[0] + parts[1]
    try:
        return float(s)
    except ValueError:
        return None


def fmt_num(v, casas=2):
    if v is None:
        return None
    s = f"{v:,.{casas}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


# Aceita "CPF-078.829.040-15" (hífen após a sigla), mas não um número colado a outro ("123-456.789.012-34")
RE_CPF = re.compile(r"(?<![\d./])(?<!\d-)(\d{3}\.?\d{3}\.?\d{3}\s?-\s?\d{2})(?![\d/])")
RE_CNPJ = re.compile(r"(?<![\d./])(?<!\d-)(\d{2}\.?\d{3}\.?\d{3}\s?/\s?\d{4}\s?-\s?\d{2})(?!\d)")
# CPF com um caractere trocado pelo OCR ("221.95).689-49"): só é aceito se uma única correção for válida
_D = r"[\dOILS|)\]}(\[]"
RE_CPF_OCR = re.compile(r"(?<![\d./])(?<!\d-)(" + _D + r"{3}\." + _D + r"{3}\." + _D + r"{3}\s?-\s?" + _D + r"{2})(?![\d/])")


def cpf_corrigido_ocr(trecho):
    """Retorna o CPF corrigido quando exatamente um caractere não numérico admite uma única correção válida."""
    bruto = re.sub(r"[.\s-]", "", trecho)
    ruins = [i for i, c in enumerate(bruto) if not c.isdigit()]
    if len(bruto) != 11 or len(ruins) != 1:
        return None
    i = ruins[0]
    validos = [bruto[:i] + str(d) + bruto[i + 1:] for d in range(10) if cpf_valido(bruto[:i] + str(d) + bruto[i + 1:])]
    return validos[0] if len(validos) == 1 else None


def so_digitos(s):
    return re.sub(r"\D", "", s or "")


def cpf_valido(cpf):
    d = so_digitos(cpf)
    if len(d) != 11 or d == d[0] * 11:
        return False
    for k in (9, 10):
        soma = sum(int(d[i]) * (k + 1 - i) for i in range(k))
        dv = (soma * 10) % 11 % 10
        if dv != int(d[k]):
            return False
    return True


def cnpj_valido(cnpj):
    d = so_digitos(cnpj)
    if len(d) != 14 or d == d[0] * 14:
        return False
    pesos1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    pesos2 = [6] + pesos1
    for pesos, k in ((pesos1, 12), (pesos2, 13)):
        soma = sum(int(d[i]) * pesos[i] for i in range(k))
        r = soma % 11
        dv = 0 if r < 2 else 11 - r
        if dv != int(d[k]):
            return False
    return True


def fmt_cpf(d):
    d = so_digitos(d)
    return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}" if len(d) == 11 else d


def fmt_cnpj(d):
    d = so_digitos(d)
    return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}" if len(d) == 14 else d


MESES = {
    "JANEIRO": 1, "FEVEREIRO": 2, "MARCO": 3, "ABRIL": 4, "MAIO": 5, "JUNHO": 6, "JULHO": 7,
    "AGOSTO": 8, "SETEMBRO": 9, "OUTUBRO": 10, "NOVEMBRO": 11, "DEZEMBRO": 12,
}
RE_DATA_NUM = re.compile(r"(?<!\d)(\d{1,2})\s?[/.\-]\s?(\d{1,2})\s?[/.\-]\s?(\d{4}|\d{2})(?!\d)")
RE_DATA_EXT = re.compile(r"(?<!\d)(\d{1,2})(?:º|°|O)?\s+DE\s+(" + "|".join(MESES) + r")\s+DE\s+(\d{4})")


def primeira_data(fold_txt):
    """Procura a primeira data (dd/mm/aaaa ou por extenso) em texto já normalizado. Retorna (iso, pos)."""
    cands = []
    m = RE_DATA_NUM.search(fold_txt)
    if m:
        d, mth, y = int(m.group(1)), int(m.group(2)), m.group(3)
        y = int(y) + (1900 if len(y) == 2 and int(y) > 30 else 2000 if len(y) == 2 else 0)
        if 1 <= d <= 31 and 1 <= mth <= 12 and 1890 <= y <= 2100:
            cands.append((m.start(), f"{y:04d}-{mth:02d}-{d:02d}"))
    m = RE_DATA_EXT.search(fold_txt)
    if m:
        d, mth, y = int(m.group(1)), MESES[m.group(2)], int(m.group(3))
        if 1 <= d <= 31:
            cands.append((m.start(), f"{y:04d}-{mth:02d}-{d:02d}"))
    if not cands:
        return None, None
    pos, iso = min(cands)
    return iso, pos


def data_br(iso):
    if not iso:
        return None
    y, m, d = iso.split("-")
    return f"{d}/{m}/{y}"


class Documento:
    """Texto completo com mapeamento offset → página. `fold` tem o mesmo comprimento de `texto`."""

    SEP = "\n\n"

    def __init__(self, paginas):
        self.paginas = paginas
        partes, self.inicios = [], []
        pos = 0
        for p in paginas:
            t = (p.get("texto") or "").replace("\r", "")
            # Junta hifenização de fim de linha: "propri-\nedade" → "propriedade"
            t = re.sub(r"(\w)-\n(\w)", r"\1\2", t)
            self.inicios.append(pos)
            partes.append(t)
            pos += len(t) + len(self.SEP)
        self.texto = self.SEP.join(partes)
        self.fold = fold(self.texto)

    def pagina(self, offset):
        n = 1
        for i, ini in enumerate(self.inicios):
            if offset >= ini:
                n = self.paginas[i]["n"]
        return n

    def trecho(self, ini, fim, folga=0):
        a = max(0, ini - folga)
        b = min(len(self.texto), fim + folga)
        return limpa(self.texto[a:b])


def fonte(doc: Documento, ini, fim, ato=None, folga=0, trecho=None):
    return {
        "pagina": doc.pagina(ini),
        "ato": ato,
        "trecho": trecho if trecho is not None else doc.trecho(ini, fim, folga)[:400],
    }


def campo(valor=None, fonte_=None, status=None, obs=None, **extra):
    """Campo padronizado do resultado."""
    if status is None:
        status = "extraido" if valor not in (None, "", []) else "nao_localizado"
    c = {"valor": valor if valor not in ("", []) else None, "fonte": fonte_, "status": status, "obs": obs}
    c.update(extra)
    return c

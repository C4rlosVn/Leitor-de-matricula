"""Leitura de PDF: camada de texto (PyMuPDF) e OCR (Tesseract) página a página."""
import io
import os
import re

import pymupdf

from . import config


class PaginaLida(dict):
    """{'n': int, 'metodo': 'texto'|'ocr'|'falha', 'confianca': float|None, 'texto': str, 'aviso': str|None}"""


def _texto_util(s: str) -> int:
    return len(re.sub(r"\s+", "", s or ""))


# Marcas que plataformas de visualização sobrepõem às páginas digitalizadas (não fazem parte da matrícula).
MARCAS_VISUALIZACAO = [
    re.compile(r"^.*Visualiza[çc][ãa]o\s+disponibilizada\s+pelo\s+RI\s*Digital.*$", re.I | re.M),
    re.compile(r"^.*ridigital\.org\.br.*Visualizado\s+em.*$", re.I | re.M),
]


def remover_marcas(texto: str) -> str:
    for rx in MARCAS_VISUALIZACAO:
        texto = rx.sub("", texto or "")
    return texto.strip("\n")


def _imagem_ocupa_pagina(page, fracao=0.5):
    area = abs(page.rect)
    try:
        for info in page.get_image_info():
            if abs(pymupdf.Rect(info["bbox"]) & page.rect) >= fracao * area:
                return True
    except Exception:  # noqa: BLE001
        pass
    return False


def ocr_situacao():
    """{'disponivel': bool, 'motivo': str|None}. Confere o executável e os idiomas configurados (OCR_IDIOMA)."""
    exe = config.find_tesseract()
    if not exe:
        return {"disponivel": False, "motivo": "Tesseract não instalado no servidor."}
    idiomas = [x for x in config.OCR_LANG.split("+") if x]
    if config.tessdata_dir():
        return {"disponivel": True, "motivo": None}
    try:
        import subprocess
        out = subprocess.run([exe, "--list-langs"], capture_output=True, text=True, timeout=15,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        instalados = {ln.strip() for ln in (out.stdout + out.stderr).splitlines()[1:] if ln.strip()}
    except Exception as e:  # noqa: BLE001
        return {"disponivel": False, "motivo": f"Não foi possível consultar o Tesseract: {e}"}
    faltam = [i for i in idiomas if i not in instalados]
    if faltam:
        return {"disponivel": False,
                "motivo": f"Tesseract instalado, mas sem o idioma {', '.join(faltam)} (arquivo {faltam[0]}.traineddata)."}
    return {"disponivel": True, "motivo": None}


def ocr_disponivel():
    return ocr_situacao()["disponivel"]


def _ocr_pagina(page, dpi):
    import pytesseract
    from PIL import Image, ImageOps

    pytesseract.pytesseract.tesseract_cmd = config.find_tesseract()
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    img = ImageOps.autocontrast(img)
    if config.OCR_LIMIAR:
        # Binarização: remove o fundo amarelado e as manchas de carimbo das matrículas datilografadas.
        # Em teste com matrícula real digitalizada (RI Digital), dobrou a leitura correta dos rótulos dos atos.
        img = img.point(lambda v: 255 if v > config.OCR_LIMIAR else 0)
    # --psm 6: bloco uniforme de texto (layout típico de matrícula); preserva espaços entre palavras
    cfg = "--oem 1 --psm 6 -c preserve_interword_spaces=1"
    td = config.tessdata_dir()
    if td:
        # via variável de ambiente: o pytesseract não aceita caminho com aspas/espaços em --tessdata-dir no Windows
        os.environ["TESSDATA_PREFIX"] = td
    data = pytesseract.image_to_data(img, lang=config.OCR_LANG, config=cfg, output_type=pytesseract.Output.DICT)
    linhas = {}
    confs = []
    for i, w in enumerate(data["text"]):
        if not w.strip():
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        linhas.setdefault(key, []).append(w)
        try:
            c = float(data["conf"][i])
            if c >= 0:
                confs.append(c)
        except (TypeError, ValueError):
            pass
    texto = "\n".join(" ".join(ws) for _, ws in sorted(linhas.items()))
    conf = round(sum(confs) / len(confs), 1) if confs else None
    return texto, conf


def ler_pdf(caminho, progresso=None):
    """Retorna lista de PaginaLida. Usa OCR apenas nas páginas sem camada de texto útil."""
    doc = pymupdf.open(caminho)
    paginas = []
    situacao = ocr_situacao()
    tem_ocr = situacao["disponivel"]
    total = len(doc)
    for i, page in enumerate(doc):
        n = i + 1
        if progresso:
            progresso(f"Lendo página {n} de {total}")
        texto = remover_marcas(page.get_text("text", sort=True) or "")
        util = _texto_util(texto)
        # Página escaneada com pouca camada de texto (carimbos, marcas) também vai para OCR
        digitalizada = _imagem_ocupa_pagina(page) and util < config.MIN_TEXT_CHARS_COM_IMAGEM
        if util >= config.MIN_TEXT_CHARS and not digitalizada:
            paginas.append(PaginaLida(n=n, metodo="texto", confianca=None, texto=texto, aviso=None))
            continue
        if not tem_ocr:
            paginas.append(PaginaLida(
                n=n, metodo="falha", confianca=None, texto=texto,
                aviso=f"Página digitalizada e o OCR não está disponível: {situacao['motivo']}",
            ))
            continue
        try:
            if progresso:
                progresso(f"OCR da página {n} de {total}")
            t, conf = _ocr_pagina(page, config.OCR_DPI)
            t = remover_marcas(t)
            aviso = None
            if conf is not None and conf < 70:
                aviso = f"Qualidade de OCR baixa ({conf:.0f}%). Conferir esta página com atenção."
            paginas.append(PaginaLida(n=n, metodo="ocr", confianca=conf, texto=t, aviso=aviso))
        except Exception as e:  # noqa: BLE001
            paginas.append(PaginaLida(n=n, metodo="falha", confianca=None, texto=texto, aviso=f"Falha no OCR: {e}"))
    doc.close()
    return paginas

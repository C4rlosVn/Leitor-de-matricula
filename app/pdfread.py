"""Leitura de PDF: camada de texto (PyMuPDF) e OCR (Tesseract) página a página."""
import io
import re

import pymupdf

from . import config


class PaginaLida(dict):
    """{'n': int, 'metodo': 'texto'|'ocr'|'falha', 'confianca': float|None, 'texto': str, 'aviso': str|None}"""


def _texto_util(s: str) -> int:
    return len(re.sub(r"\s+", "", s or ""))


def ocr_disponivel():
    return config.find_tesseract() is not None


def _ocr_pagina(page, dpi):
    import pytesseract
    from PIL import Image, ImageOps

    pytesseract.pytesseract.tesseract_cmd = config.find_tesseract()
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    img = ImageOps.autocontrast(img)
    # --psm 6: bloco uniforme de texto (layout típico de matrícula); preserva espaços entre palavras
    cfg = "--oem 1 --psm 6 -c preserve_interword_spaces=1"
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
    tem_ocr = ocr_disponivel()
    total = len(doc)
    for i, page in enumerate(doc):
        n = i + 1
        if progresso:
            progresso(f"Lendo página {n} de {total}")
        texto = page.get_text("text", sort=True) or ""
        if _texto_util(texto) >= config.MIN_TEXT_CHARS:
            paginas.append(PaginaLida(n=n, metodo="texto", confianca=None, texto=texto, aviso=None))
            continue
        if not tem_ocr:
            paginas.append(PaginaLida(
                n=n, metodo="falha", confianca=None, texto=texto,
                aviso="Página digitalizada e o OCR (Tesseract) não está instalado no servidor.",
            ))
            continue
        try:
            if progresso:
                progresso(f"OCR da página {n} de {total}")
            t, conf = _ocr_pagina(page, config.OCR_DPI)
            aviso = None
            if conf is not None and conf < 70:
                aviso = f"Qualidade de OCR baixa ({conf:.0f}%). Conferir esta página com atenção."
            paginas.append(PaginaLida(n=n, metodo="ocr", confianca=conf, texto=t, aviso=aviso))
        except Exception as e:  # noqa: BLE001
            paginas.append(PaginaLida(n=n, metodo="falha", confianca=None, texto=texto, aviso=f"Falha no OCR: {e}"))
    doc.close()
    return paginas

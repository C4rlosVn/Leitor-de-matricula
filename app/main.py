"""API e servidor web. Executar: python -m app  (ou iniciar.bat)."""
import hashlib
import queue
import threading
import traceback
import urllib.parse
import uuid
from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import analise, config, db, exports, llm
from .pdfread import ocr_situacao

WEB = config.BASE_DIR / "web"
app = FastAPI(title="Análise de Matrículas — Cadastro Imobiliário", version=config.VERSAO,
              description="API interna. Base para integração com os sistemas de logradouros e vistorias.")
app.mount("/static", StaticFiles(directory=WEB), name="static")

fila: "queue.Queue[int]" = queue.Queue()


def _usuario(x_usuario):
    return urllib.parse.unquote(x_usuario).strip()[:80] if x_usuario else "não identificado"


# ------------------------------- processamento em segundo plano -------------------------------

def _worker():
    while True:
        aid = fila.get()
        try:
            reg = db.obter(aid)
            if not reg:
                continue
            db.atualizar(aid, status="processando", progresso="Iniciando leitura", erro=None)

            def prog(msg):
                db.atualizar(aid, progresso=msg)
            res, paginas = analise.processar_pdf(config.PDF_DIR / reg["arquivo_salvo"], reg["arquivo"],
                                                 usar_ia=bool(reg["usar_ia"]), autorizado_externo=bool(reg["autorizado_externo"]),
                                                 progresso=prog)
            # preserva edições/conferência de um processamento anterior? Não: reprocessar gera leitura nova (auditado).
            db.salvar_resultado(aid, res, paginas)
            db.atualizar(aid, status="concluida", progresso="Concluída")
            db.auditar(aid, "sistema", "processamento concluído",
                       {"paginas": len(paginas), "ocr": sum(1 for p in paginas if p["metodo"] == "ocr"),
                        "ia": (res.get("ia") or {}).get("provedor")})
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            db.atualizar(aid, status="erro", progresso="Falha", erro=f"{type(e).__name__}: {e}")
        finally:
            fila.task_done()


@app.on_event("startup")
def _startup():
    db.iniciar()
    for aid in db.pendentes_processamento():
        fila.put(aid)
    threading.Thread(target=_worker, daemon=True, name="processador").start()


# ------------------------------- páginas -------------------------------

@app.get("/", response_class=HTMLResponse)
def index():
    return (WEB / "index.html").read_text(encoding="utf-8")


@app.get("/api/status")
def status():
    ia = llm.provedor_disponivel()
    return {
        "versao": config.VERSAO, "municipio": config.MUNICIPIO, "ocr_disponivel": (ocr := ocr_situacao())["disponivel"], "ocr_motivo": ocr["motivo"], "ia": ia,
        "permitir_envio_externo": config.PERMITIR_ENVIO_EXTERNO,
        "mapa": {"habilitado": config.MAPA_HABILITADO, "satelite": config.MAPA_SATELITE_URL, "ruas": config.MAPA_RUAS_URL},
        "fila": fila.qsize(),
    }


@app.get("/api/dashboard")
def dashboard():
    return {"estatisticas": db.estatisticas(), "recentes": db.listar(limite=8)}


# ------------------------------- análises -------------------------------

@app.post("/api/analises")
async def nova_analise(arquivos: List[UploadFile] = File(...), usar_ia: bool = Form(False),
                       autorizar_envio_externo: bool = Form(False), x_usuario: Optional[str] = Header(None)):
    usuario = _usuario(x_usuario)
    criados = []
    for up in arquivos:
        dados = await up.read()
        if not dados.startswith(b"%PDF"):
            criados.append({"arquivo": up.filename, "erro": "Arquivo não é um PDF válido."})
            continue
        h = hashlib.sha256(dados).hexdigest()
        anterior = db.por_hash(h)
        nome_salvo = f"{uuid.uuid4().hex}.pdf"
        (config.PDF_DIR / nome_salvo).write_bytes(dados)
        externo = bool(autorizar_envio_externo and config.PERMITIR_ENVIO_EXTERNO and usar_ia)
        aid = db.criar(Path(up.filename or "matricula.pdf").name, nome_salvo, h, usuario, usar_ia, externo)
        db.auditar(aid, usuario, "envio do documento", {"arquivo": up.filename, "bytes": len(dados), "usar_ia": usar_ia,
                                                         "envio_externo_autorizado": externo})
        fila.put(aid)
        criados.append({"id": aid, "arquivo": up.filename, "ja_analisado": anterior})
    return {"analises": criados}


@app.get("/api/analises")
def listar(busca: Optional[str] = None, status: Optional[str] = None, conferencia: Optional[str] = None,
           limite: int = 200, offset: int = 0, critica: bool = False):
    return db.listar(busca, status, conferencia, min(max(limite, 1), 1000), max(offset, 0), critica)


def _obter(aid, com_paginas=False):
    r = db.obter(aid, com_paginas)
    if not r:
        raise HTTPException(404, "Análise não encontrada.")
    return r


@app.get("/api/analises/{aid}")
def obter(aid: int):
    r = _obter(aid)
    r["auditoria"] = db.auditoria(aid)
    return r


@app.get("/api/analises/{aid}/pdf")
def pdf_original(aid: int):
    r = _obter(aid)
    return FileResponse(config.PDF_DIR / r["arquivo_salvo"], media_type="application/pdf",
                        headers={"Content-Disposition": f"inline; filename*=UTF-8''{urllib.parse.quote(r['arquivo'])}"})


@app.get("/api/analises/{aid}/texto")
def texto_paginas(aid: int):
    r = _obter(aid, com_paginas=True)
    return [{"n": p["n"], "metodo": p["metodo"], "texto": p.get("texto")} for p in r.get("paginas") or []]


class Edicao(BaseModel):
    caminho: str
    valor: Optional[str | float | int] = None


def _resultado(r):
    if r["status"] != "concluida" or not r.get("resultado"):
        raise HTTPException(409, "Análise ainda não concluída.")
    return r["resultado"]


def _desmarcar_conferencia(res, usuario, aid):
    if res["conferencia"]["status"] == "conferido":
        res["conferencia"] = {"status": "pendente", "por": None, "em": None,
                              "observacao": f"Conferência anulada por alteração de {usuario}."}
        db.auditar(aid, usuario, "conferência anulada", "dados alterados após conferência")


@app.patch("/api/analises/{aid}/campo")
def editar_campo(aid: int, ed: Edicao, x_usuario: Optional[str] = Header(None)):
    usuario = _usuario(x_usuario)
    r = _obter(aid)
    res = _resultado(r)
    try:
        antigo = analise._get(res, ed.caminho).get("valor")
        analise.aplicar_edicao(res, ed.caminho, ed.valor, usuario)
    except (KeyError, IndexError, ValueError, AttributeError) as e:
        raise HTTPException(400, f"Campo inválido: {e}")
    _desmarcar_conferencia(res, usuario, aid)
    if ed.caminho.startswith("imovel.terreno"):
        rp = _obter(aid, com_paginas=True)
        analise.recalcular_croqui(res, rp["paginas"], res.get("sistema_manual"))
    db.salvar_resultado(aid, res)
    db.auditar(aid, usuario, "edição de campo", {"campo": ed.caminho, "de": antigo, "para": ed.valor})
    return res


class Proprietarios(BaseModel):
    atuais: list


@app.put("/api/analises/{aid}/proprietarios")
def editar_proprietarios(aid: int, body: Proprietarios, x_usuario: Optional[str] = Header(None)):
    usuario = _usuario(x_usuario)
    r = _obter(aid)
    res = _resultado(r)
    antes = [(p.get("nome"), p.get("percentual")) for p in res["proprietarios"]["atuais"]]
    novos = []
    for p in body.atuais:
        if not (p.get("nome") or "").strip():
            continue
        pct = p.get("percentual")
        if isinstance(pct, str):
            pct = float(pct.replace(",", ".")) if pct.strip() else None
        p["percentual"] = pct
        p.setdefault("obs", [])
        p["editado_por"] = usuario
        novos.append(p)
    res["proprietarios"]["atuais"] = novos
    res["proprietarios"]["editado"] = True
    analise.recalcular_soma(res)
    _desmarcar_conferencia(res, usuario, aid)
    db.salvar_resultado(aid, res)
    db.auditar(aid, usuario, "edição de proprietários", {"antes": antes, "depois": [(p.get("nome"), p.get("percentual")) for p in novos]})
    return res


class Conferencia(BaseModel):
    status: str
    observacao: Optional[str] = None
    itens_conferidos: Optional[int] = None
    itens_total: Optional[int] = None


@app.post("/api/analises/{aid}/conferencia")
def conferir(aid: int, body: Conferencia, x_usuario: Optional[str] = Header(None)):
    usuario = _usuario(x_usuario)
    if usuario == "não identificado":
        raise HTTPException(400, "Identifique-se (nome do servidor) antes de registrar a conferência.")
    r = _obter(aid)
    res = _resultado(r)
    if body.status == "conferido":
        if body.itens_total is not None and (body.itens_conferidos or 0) < body.itens_total:
            raise HTTPException(400, "Ainda há itens não conferidos. Marque todos antes de registrar a conferência.")
        soma = res["proprietarios"].get("soma_percentual")
        if soma is None or abs(soma - 100) > 0.01:
            if not (body.observacao or "").strip():
                raise HTTPException(400, "A soma dos percentuais não é 100%. Registre uma observação justificando a conferência.")
        res["conferencia"] = {"status": "conferido", "por": usuario, "em": db.agora(), "observacao": body.observacao}
    else:
        res["conferencia"] = {"status": "pendente", "por": None, "em": None, "observacao": body.observacao}
    db.salvar_resultado(aid, res)
    detalhe = body.observacao
    if body.status == "conferido" and body.itens_total is not None:
        detalhe = {"itens": f"{body.itens_conferidos} de {body.itens_total}", "observacao": body.observacao}
    db.auditar(aid, usuario, "conferência" if body.status == "conferido" else "conferência reaberta", detalhe)
    return res


class Sistema(BaseModel):
    datum: Optional[str] = None
    fuso: Optional[int] = None


@app.post("/api/analises/{aid}/croqui/sistema")
def definir_sistema(aid: int, body: Sistema, x_usuario: Optional[str] = Header(None)):
    usuario = _usuario(x_usuario)
    r = _obter(aid, com_paginas=True)
    res = _resultado(r)
    if body.datum and body.datum not in ("SIRGAS2000", "SAD69", "WGS84", "CORREGO_ALEGRE"):
        raise HTTPException(400, "Datum inválido.")
    if body.fuso is not None and not 18 <= body.fuso <= 25:
        raise HTTPException(400, "Fuso inválido para o Brasil (18 a 25).")
    sm = {"datum": body.datum, "fuso": body.fuso} if body.datum else None
    analise.recalcular_croqui(res, r["paginas"], sm)
    _desmarcar_conferencia(res, usuario, aid)
    db.salvar_resultado(aid, res)
    db.auditar(aid, usuario, "sistema de referência informado", sm)
    return res


@app.post("/api/analises/{aid}/reprocessar")
def reprocessar(aid: int, x_usuario: Optional[str] = Header(None)):
    _obter(aid)
    db.atualizar(aid, status="fila", progresso="Aguardando reprocessamento")
    db.auditar(aid, _usuario(x_usuario), "reprocessamento solicitado", "edições anteriores substituídas por nova leitura")
    fila.put(aid)
    return {"ok": True}


@app.delete("/api/analises/{aid}")
def excluir(aid: int, x_usuario: Optional[str] = Header(None)):
    r = _obter(aid)
    db.auditar(aid, _usuario(x_usuario), "exclusão", {"arquivo": r["arquivo"], "matricula": r.get("matricula")})
    db.excluir(aid)
    try:
        (config.PDF_DIR / r["arquivo_salvo"]).unlink(missing_ok=True)
    except OSError:
        pass
    return {"ok": True}


# ------------------------------- exportações -------------------------------

def _nome(r, ext, pref):
    mat = (r.get("matricula") or str(r["id"])).replace("/", "-").replace(".", "")
    return f"{pref}_matricula_{mat}.{ext}"


def _download(conteudo, media, nome):
    return Response(conteudo, media_type=media,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{urllib.parse.quote(nome)}"})


@app.get("/api/analises/{aid}/relatorio.pdf")
def relatorio(aid: int):
    r = _obter(aid)
    return _download(exports.relatorio_pdf(_resultado(r), db.auditoria(aid)), "application/pdf", _nome(r, "pdf", "relatorio"))


def _croqui_ok(res, georef=False):
    cr = res["croqui"]
    if not cr["possivel"]:
        raise HTTPException(409, f"Croqui indisponível: {cr.get('motivo')}")
    if georef and not cr.get("georreferenciado"):
        raise HTTPException(409, "Imóvel não georreferenciado (sem coordenadas com sistema de referência identificado). "
                                 "KML/GeoJSON exigem posição geográfica.")


@app.get("/api/analises/{aid}/croqui.pdf")
def croqui_pdf(aid: int):
    r = _obter(aid)
    res = _resultado(r)
    _croqui_ok(res)
    return _download(exports.croqui_pdf(res), "application/pdf", _nome(r, "pdf", "croqui"))


@app.get("/api/analises/{aid}/croqui.kml")
def croqui_kml(aid: int):
    r = _obter(aid)
    res = _resultado(r)
    _croqui_ok(res, True)
    return _download(exports.kml(res).encode("utf-8"), "application/vnd.google-earth.kml+xml", _nome(r, "kml", "croqui"))


@app.get("/api/analises/{aid}/croqui.geojson")
def croqui_geojson(aid: int):
    r = _obter(aid)
    res = _resultado(r)
    _croqui_ok(res, True)
    return _download(exports.geojson(res).encode("utf-8"), "application/geo+json", _nome(r, "geojson", "croqui"))


# ------------------------------- integração -------------------------------

@app.get("/api/integracao/matricula/{numero}")
def integracao_matricula(numero: str):
    """Resumo da análise mais recente de uma matrícula (para os sistemas de logradouros e vistorias)."""
    alvo = numero.replace(".", "").strip()
    for r in db.listar(busca=None, status="concluida", limite=1000):
        if (r.get("matricula") or "").replace(".", "") == alvo:
            res = db.obter(r["id"])["resultado"]
            ident = res["imovel"]["identificacao"]
            return JSONResponse({
                "analise_id": r["id"], "conferencia": res["conferencia"],
                "matricula": ident["matricula"]["valor"], "inscricao_imobiliaria": ident["inscricao_imobiliaria"]["valor"],
                "endereco": ident["endereco"]["valor"], "bairro": ident["bairro"]["valor"],
                "area_terreno_m2": res["imovel"]["terreno"]["area"]["valor"],
                "area_construida_m2": res["imovel"]["edificacoes"]["area_construida"]["valor"],
                "proprietarios": [{k: p.get(k) for k in ("nome", "documento", "percentual", "conjuge", "regime", "ato_aquisicao", "data_aquisicao")}
                                  for p in res["proprietarios"]["atuais"]],
                "georreferenciado": res["croqui"].get("georreferenciado"),
                "geojson_url": f"/api/analises/{r['id']}/croqui.geojson" if res["croqui"].get("georreferenciado") else None,
            })
    raise HTTPException(404, "Matrícula não analisada.")

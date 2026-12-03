"""Persistência em SQLite (arquivo único em dados/). Camada isolada para futura migração a PostgreSQL."""
import datetime as dt
import json
import sqlite3
import threading

from . import config

_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS analises (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    arquivo TEXT NOT NULL,
    arquivo_salvo TEXT NOT NULL,
    hash TEXT,
    criado_em TEXT NOT NULL,
    atualizado_em TEXT NOT NULL,
    criado_por TEXT,
    status TEXT NOT NULL,              -- fila | processando | concluida | erro
    progresso TEXT,
    erro TEXT,
    usar_ia INTEGER DEFAULT 0,
    autorizado_externo INTEGER DEFAULT 0,
    matricula TEXT,
    inscricao TEXT,
    proprietarios TEXT,
    n_erros INTEGER DEFAULT 0,
    n_alertas INTEGER DEFAULT 0,
    conferencia TEXT DEFAULT 'pendente',
    conferido_por TEXT,
    conferido_em TEXT,
    resultado TEXT,
    paginas TEXT
);
CREATE INDEX IF NOT EXISTS ix_analises_matricula ON analises(matricula);
CREATE INDEX IF NOT EXISTS ix_analises_hash ON analises(hash);
CREATE TABLE IF NOT EXISTS auditoria (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analise_id INTEGER,
    quando TEXT NOT NULL,
    usuario TEXT,
    acao TEXT NOT NULL,
    detalhe TEXT
);
CREATE INDEX IF NOT EXISTS ix_auditoria_analise ON auditoria(analise_id);
"""


def agora():
    return dt.datetime.now().isoformat(timespec="seconds")


def conectar():
    con = sqlite3.connect(config.DB_PATH, timeout=30, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    return con


def iniciar():
    with conectar() as con:
        con.executescript(SCHEMA)


def auditar(analise_id, usuario, acao, detalhe=None):
    with _lock, conectar() as con:
        con.execute("INSERT INTO auditoria(analise_id, quando, usuario, acao, detalhe) VALUES (?,?,?,?,?)",
                    (analise_id, agora(), usuario, acao, json.dumps(detalhe, ensure_ascii=False) if detalhe is not None else None))


def criar(arquivo, arquivo_salvo, hash_, usuario, usar_ia, autorizado_externo):
    with _lock, conectar() as con:
        cur = con.execute(
            "INSERT INTO analises(arquivo, arquivo_salvo, hash, criado_em, atualizado_em, criado_por, status, progresso, usar_ia, autorizado_externo)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (arquivo, arquivo_salvo, hash_, agora(), agora(), usuario, "fila", "Aguardando processamento", int(usar_ia), int(autorizado_externo)))
        return cur.lastrowid


def atualizar(analise_id, **campos):
    if not campos:
        return
    campos["atualizado_em"] = agora()
    for k in ("resultado", "paginas"):
        if k in campos and not isinstance(campos[k], str) and campos[k] is not None:
            campos[k] = json.dumps(campos[k], ensure_ascii=False)
    sets = ", ".join(f"{k}=?" for k in campos)
    with _lock, conectar() as con:
        con.execute(f"UPDATE analises SET {sets} WHERE id=?", (*campos.values(), analise_id))


def salvar_resultado(analise_id, res, paginas=None):
    """Grava o resultado e os campos-resumo usados na listagem."""
    ident = res["imovel"]["identificacao"]
    pend = res.get("pendencias") or []
    props = res["proprietarios"]["atuais"]
    campos = dict(
        resultado=res,
        matricula=ident["matricula"]["valor"],
        inscricao=ident["inscricao_imobiliaria"]["valor"],
        proprietarios="; ".join(p.get("nome") or "?" for p in props),
        n_erros=sum(1 for p in pend if p["nivel"] == "erro"),
        n_alertas=sum(1 for p in pend if p["nivel"] == "alerta"),
        conferencia=res["conferencia"]["status"],
        conferido_por=res["conferencia"].get("por"),
        conferido_em=res["conferencia"].get("em"),
    )
    if paginas is not None:
        campos["paginas"] = paginas
    atualizar(analise_id, **campos)


def obter(analise_id, com_paginas=False):
    cols = "*" if com_paginas else ", ".join(c for c in COLS if c != "paginas")
    with conectar() as con:
        r = con.execute(f"SELECT {cols} FROM analises WHERE id=?", (analise_id,)).fetchone()
    if not r:
        return None
    d = dict(r)
    if d.get("resultado"):
        d["resultado"] = json.loads(d["resultado"])
    if com_paginas and d.get("paginas"):
        d["paginas"] = json.loads(d["paginas"])
    return d


COLS = ["id", "arquivo", "arquivo_salvo", "hash", "criado_em", "atualizado_em", "criado_por", "status", "progresso", "erro",
        "usar_ia", "autorizado_externo", "matricula", "inscricao", "proprietarios", "n_erros", "n_alertas", "conferencia",
        "conferido_por", "conferido_em", "resultado", "paginas"]
LISTA = [c for c in COLS if c not in ("resultado", "paginas")]


def listar(busca=None, status=None, conferencia=None, limite=200, offset=0, critica=False):
    sql = f"SELECT {', '.join(LISTA)} FROM analises WHERE 1=1"
    args = []
    if busca:
        sql += " AND (matricula LIKE ? OR inscricao LIKE ? OR proprietarios LIKE ? OR arquivo LIKE ?)"
        args += [f"%{busca}%"] * 4
    if status:
        sql += " AND status=?"
        args.append(status)
    # mesmos critérios dos indicadores do painel (estatisticas)
    if conferencia == "pendente":
        sql += " AND status='concluida' AND conferencia!='conferido'"
    elif conferencia:
        sql += " AND conferencia=?"
        args.append(conferencia)
    if critica:
        sql += " AND status='concluida' AND n_erros>0 AND conferencia!='conferido'"
    sql += " ORDER BY id DESC LIMIT ? OFFSET ?"
    args += [limite, offset]
    with conectar() as con:
        return [dict(r) for r in con.execute(sql, args).fetchall()]


def pendentes_processamento():
    with conectar() as con:
        return [r["id"] for r in con.execute("SELECT id FROM analises WHERE status IN ('fila','processando') ORDER BY id")]


def por_hash(h):
    with conectar() as con:
        r = con.execute("SELECT id, criado_em FROM analises WHERE hash=? AND status='concluida' ORDER BY id DESC LIMIT 1", (h,)).fetchone()
    return dict(r) if r else None


def excluir(analise_id):
    with _lock, conectar() as con:
        con.execute("DELETE FROM analises WHERE id=?", (analise_id,))


def estatisticas():
    with conectar() as con:
        g = lambda sql, *a: con.execute(sql, a).fetchone()[0]  # noqa: E731
        hoje = dt.date.today().isoformat()
        return {
            "total": g("SELECT COUNT(*) FROM analises"),
            "concluidas": g("SELECT COUNT(*) FROM analises WHERE status='concluida'"),
            "em_processamento": g("SELECT COUNT(*) FROM analises WHERE status IN ('fila','processando')"),
            "com_erro": g("SELECT COUNT(*) FROM analises WHERE status='erro'"),
            "aguardando_conferencia": g("SELECT COUNT(*) FROM analises WHERE status='concluida' AND conferencia!='conferido'"),
            "conferidas": g("SELECT COUNT(*) FROM analises WHERE conferencia='conferido'"),
            "com_pendencia_critica": g("SELECT COUNT(*) FROM analises WHERE status='concluida' AND n_erros>0 AND conferencia!='conferido'"),
            "hoje": g("SELECT COUNT(*) FROM analises WHERE criado_em LIKE ?", hoje + "%"),
        }


def auditoria(analise_id):
    with conectar() as con:
        return [dict(r) for r in con.execute("SELECT quando, usuario, acao, detalhe FROM auditoria WHERE analise_id=? ORDER BY id DESC", (analise_id,))]

/* Sistema de Análise de Matrículas — interface (sem build, sem dependências externas além do Leaflet local) */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const app = $("#app");
const NL = '<span class="nl">Não localizado</span>';
let STATUS = null;
let timers = [];
let mapa = null;

/* ------------------------------------------------------------ utilidades */
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function num(v, casas = 2) {
  if (v === null || v === undefined || v === "") return null;
  const n = typeof v === "number" ? v : Number(String(v).replace(/\./g, "").replace(",", "."));
  if (Number.isNaN(n)) return String(v);
  return n.toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas });
}
function pctFmt(v) {
  if (v === null || v === undefined) return null;
  return Number(v).toLocaleString("pt-BR", { maximumFractionDigits: 4 }) + "%";
}
function dataBr(iso) {
  if (!iso) return null;
  const [d] = String(iso).split("T");
  const [y, m, dd] = d.split("-");
  return dd ? `${dd}/${m}/${y}` : iso;
}
function dataHora(iso) { return iso ? dataBr(iso) + " " + String(iso).slice(11, 16) : ""; }
function usuario() { return localStorage.getItem("usuario") || ""; }
function toast(msg, erro = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "mostra" + (erro ? " erro" : "");
  clearTimeout(t._h);
  t._h = setTimeout(() => (t.className = ""), 3200);
}
async function api(caminho, opts = {}) {
  const h = Object.assign({}, opts.headers || {});
  if (usuario()) h["X-Usuario"] = encodeURIComponent(usuario());
  if (opts.json !== undefined) { h["Content-Type"] = "application/json"; opts.body = JSON.stringify(opts.json); }
  const r = await fetch(caminho, Object.assign({}, opts, { headers: h }));
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = j.detail || msg; } catch (_) { /* */ }
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  const ct = r.headers.get("content-type") || "";
  return ct.includes("json") ? r.json() : r;
}
function copiar(texto) {
  navigator.clipboard.writeText(texto).then(() => toast("Copiado"), () => {
    const ta = document.createElement("textarea"); ta.value = texto; document.body.appendChild(ta); ta.select();
    document.execCommand("copy"); ta.remove(); toast("Copiado");
  });
}
function limparTimers() { timers.forEach(clearInterval); timers = []; if (mapa) { mapa.remove(); mapa = null; } }
function seloStatus(r) {
  if (r.status === "fila") return '<span class="selo info">Na fila</span>';
  if (r.status === "processando") return '<span class="selo info">Processando</span>';
  if (r.status === "erro") return '<span class="selo erro">Falha</span>';
  return r.conferencia === "conferido" ? '<span class="selo ok">Conferida</span>' : '<span class="selo alerta">Aguardando conferência</span>';
}
function seloPend(r) {
  const p = [];
  if (r.n_erros) p.push(`<span class="selo erro">${r.n_erros} crítica${r.n_erros > 1 ? "s" : ""}</span>`);
  if (r.n_alertas) p.push(`<span class="selo alerta">${r.n_alertas} alerta${r.n_alertas > 1 ? "s" : ""}</span>`);
  return p.join(" ") || (r.status === "concluida" ? '<span class="suave peq">—</span>' : "");
}

/* ------------------------------------------------------------ ícones e clima de Natal */
// Ícones Lucide do mesmo conjunto do Portal de Logradouros (web/icones.svg).
const ic = (nome, classe = "icone") => `<svg class="${classe}" aria-hidden="true"><use href="/static/icones.svg#i-${nome}"/></svg>`;

// Clima de Natal: luzes, neve e pinheiro, de 1º de dezembro a 6 de janeiro, igual ao Portal de Logradouros.
// Usa só as cores institucionais, não mexe na marca e cada pessoa pode desligar no menu.
const NATAL_CHAVE = "natal-desligado";
const naEpoca = (d = new Date()) => d.getMonth() === 11 || (d.getMonth() === 0 && d.getDate() <= 6);
const natalDesligado = () => { try { return localStorage.getItem(NATAL_CHAVE) === "1"; } catch (_) { return false; } };
const natalLigado = () => naEpoca() && !natalDesligado();
const LAMPADAS = [[10, 8], [32, 17], [60, 21], [88, 17], [110, 8]];
const trechoLuzes = k => `<svg viewBox="0 0 120 36"><path d="M0 2 Q60 36 120 2" fill="none" stroke="#003d66" stroke-opacity=".6" stroke-width="2"/>${LAMPADAS.map(([x, y], n) =>
  `<g class="natal-l natal-l${(k * 5 + n) % 4}"><rect x="${x - 2}" y="${y - 3}" width="4" height="4" rx="1" fill="#003d66"/><ellipse cx="${x}" cy="${y + 6}" rx="4" ry="6"/></g>`).join("")}</svg>`;
const luzes = (n = 16) => `<div class="natal-luzes" aria-hidden="true">${Array.from({ length: n }, (_, k) => trechoLuzes(k)).join("")}</div>`;
// posições fixas (sem sorteio) para a neve não "pular" quando a tela é redesenhada
const neve = n => `<div class="natal-neve" aria-hidden="true">${Array.from({ length: n }, (_, i) => {
  const floco = i % 4 === 0;
  return `<i class="${floco ? "floco" : ""}" style="left:${(i * 37 + 4) % 98}%;--t:${floco ? 11 + (i % 3) * 3 : 3 + (i % 3)}px;--d:${10 + ((i * 5) % 9)}s;--a:-${(i * 7) % 19}s">${floco ? ic("floco") : ""}</i>`;
}).join("")}</div>`;
const BOLAS = [[84, 52, "f15a30"], [104, 46, "ffcb04"], [76, 82, "00bfd7"], [98, 80, "f15a30"], [116, 84, "ffcb04"], [64, 112, "ffcb04"], [86, 113, "f15a30"], [108, 110, "00bfd7"], [125, 115, "f15a30"]];
const cenaNatal = (classe = "natal-cena") => `<svg class="${classe}" viewBox="0 0 190 150" aria-hidden="true">
  <ellipse cx="95" cy="142" rx="92" ry="8" fill="#003d66" opacity=".18"/>
  <rect x="86" y="118" width="16" height="24" rx="2" fill="#7a4d0b"/>
  <path d="M94 62 L142 122 Q94 134 46 122 Z" fill="#008463"/><path d="M94 40 L132 92 Q94 103 56 92 Z" fill="#00966f"/><path d="M94 20 L122 63 Q94 72 66 63 Z" fill="#00a77e"/>
  <path d="M68 62 Q94 72 120 62 M58 91 Q94 104 130 91 M49 121 Q94 134 139 121" fill="none" stroke="#fff0d9" stroke-width="3" stroke-linecap="round"/>
  <path class="natal-estrela" d="M94 3 l4.6 9.6 10.6 1.4 -7.8 7.3 2 10.5 -9.4 -5.2 -9.4 5.2 2 -10.5 -7.8 -7.3 10.6 -1.4 z" fill="#ffcb04"/>
  ${BOLAS.map(([x, y, c], n) => `<circle class="natal-bola" style="--a:-${((n * 4) % 9) / 4}s" cx="${x}" cy="${y}" r="4.6" fill="#${c}"/>`).join("")}
  <rect x="22" y="114" width="36" height="28" rx="3" fill="#f15a30"/><rect x="36" y="114" width="8" height="28" fill="#ffcb04"/><path d="M40 114 q-16 -16 -14 -3 q2 5 14 3 q16 -16 14 -3 q-2 5 -14 3" fill="#ffcb04"/>
  <rect x="128" y="120" width="44" height="22" rx="3" fill="#0072bc" stroke="#fff" stroke-opacity=".35"/><rect x="145" y="120" width="9" height="22" fill="#00bfd7"/><path d="M149 120 q-15 -14 -13 -2 q2 4 13 2 q15 -14 13 -2 q-2 4 -13 2" fill="#00bfd7"/>
  <rect x="58" y="126" width="22" height="16" rx="2" fill="#ffcb04"/><rect x="67" y="126" width="5" height="16" fill="#f15a30"/>
</svg>`;
const CORES_FESTAO = ["f15a30", "ffcb04", "00bfd7", "f15a30", "ffcb04", "00bfd7", "f15a30", "ffcb04"];
const festao = () => `<div class="natal-festao" aria-hidden="true">${CORES_FESTAO.map((c, k) => `<svg viewBox="0 0 100 34">
  <path d="M0 5 Q50 30 100 5" fill="none" stroke="#006b50" stroke-width="10" stroke-linecap="round"/>
  <path d="M0 5 Q50 30 100 5" fill="none" stroke="#00a77e" stroke-width="6" stroke-dasharray="2 3" stroke-linecap="round"/>
  <rect x="47" y="17" width="6" height="4" rx="1" fill="#fff0d9"/><circle class="natal-bola" style="--a:-${k * 0.5}s" cx="50" cy="26" r="6" fill="#${c}"/>
  <ellipse cx="48" cy="24" rx="1.6" ry="2.4" fill="#fff" opacity=".5"/></svg>`).join("")}</div>`;
function mensagemNatal(d = new Date()) {
  if (d.getMonth() === 0) return "Feliz Ano Novo!";
  const faltam = 25 - d.getDate();
  if (faltam > 1) return `Faltam ${faltam} dias para o Natal`;
  if (faltam === 1) return "Amanhã é Natal!";
  return faltam === 0 ? "Feliz Natal!" : "Boas festas e feliz Ano Novo!";
}
const natalFaixa = () => (natalLigado() ? luzes() + neve(22) + cenaNatal() : "");
// pinheirinho colorido: o ícone de linha parecia um triângulo de alerta em tamanho pequeno
const ARVORE = `<svg class="arvore" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4 L17.5 11 H15 L19 17 H5 L9 11 H6.5 Z" fill="#00a77e" stroke="#fff" stroke-width=".8" stroke-linejoin="round"/><rect x="10.8" y="17" width="2.4" height="4" rx=".5" fill="#c98a2b"/><path d="M12 .8 l1 2 2.2.3-1.6 1.5.4 2.2-2-1.1-2 1.1.4-2.2-1.6-1.5 2.2-.3z" fill="#ffcb04"/><circle cx="10.5" cy="13.5" r="1" fill="#f15a30"/><circle cx="14" cy="15" r="1" fill="#ffcb04"/><circle cx="12.6" cy="9.6" r=".9" fill="#00bfd7"/></svg>`;
const natalMensagem = () => (natalLigado() ? `<span class="natal-msg">${ARVORE}${mensagemNatal()}</span>` : "");
const natalFestao = () => (natalLigado() ? festao() : "");
function iniciarNatal() {
  const lateral = $("#lateral"), botao = $("#menu-natal");
  const aplicar = () => {
    $$(":scope > .natal-luzes, :scope > .natal-neve, :scope > .natal-menu", lateral).forEach(e => e.remove());
    if (natalLigado()) {
      lateral.insertAdjacentHTML("afterbegin", luzes(4) + neve(16));
      $("#area-usuario").insertAdjacentHTML("beforebegin", cenaNatal("natal-menu"));
    }
    if ($(".menu-natal-ico", botao)) $(".menu-natal-ico", botao).outerHTML = ARVORE;
    botao.hidden = !naEpoca();
    botao.setAttribute("aria-pressed", String(natalLigado()));
    $("span", botao).textContent = natalLigado() ? "Desligar o clima de Natal" : "Ligar o clima de Natal";
  };
  botao.onclick = () => {
    try { natalDesligado() ? localStorage.removeItem(NATAL_CHAVE) : localStorage.setItem(NATAL_CHAVE, "1"); } catch (_) { /* */ }
    aplicar();
    navegar();
  };
  aplicar();
}

/* ------------------------------------------------------------ diálogo */
function dialogo({ titulo, corpo, ok = "Confirmar", cancelar = "Cancelar", aoAbrir, validar, perigo = false }) {
  return new Promise(resolve => {
    const d = $("#dlg");
    d.innerHTML = `<form method="dialog" novalidate>
      <div class="dlg-cab"><h2>${esc(titulo)}</h2><button type="button" class="icone-btn" data-x aria-label="Fechar">${ic("fechar")}</button></div>
      <div class="dlg-corpo">${corpo}<div class="campo-erro dlg-erro" role="alert"></div></div>
      <div class="dlg-acoes"><button class="btn" value="cancel" type="button" data-x>${esc(cancelar)}</button>
      <button class="btn ${perigo ? "perigo-cheio" : "primario"}" value="ok" type="submit">${esc(ok)}</button></div></form>`;
    const f = $("form", d);
    $$("[data-x]", d).forEach(b => (b.onclick = () => { d.close(); resolve(null); }));
    d.oncancel = () => resolve(null);
    f.onsubmit = e => {
      e.preventDefault();
      const dados = Object.fromEntries(new FormData(f).entries());
      const erro = validar ? validar(dados, f) : null;
      // o aviso fica dentro do diálogo: um toast ficaria atrás do fundo escuro do modal
      if (erro) { $(".dlg-erro", d).textContent = erro; return; }
      d.close(); resolve(dados);
    };
    d.showModal();
    if (aoAbrir) aoAbrir(d);
  });
}
async function exigirUsuario(trocar = false) {
  if (usuario() && !trocar) return true;
  const r = await dialogo({
    titulo: "Identificação do servidor",
    corpo: `<p class="suave">Seu nome fica registrado no histórico de cada análise, edição e conferência.</p>
            <label class="rotulo-campo" for="dlg-nome">Nome do servidor</label>
            <input type="text" id="dlg-nome" name="nome" autocomplete="name" autofocus placeholder="Ex.: Maria da Silva" value="${esc(usuario())}">
            <span class="ajuda-campo">Use o nome completo ou a matrícula funcional. Fica salvo neste computador.</span>`,
    ok: "Confirmar",
    validar: d => (d.nome || "").trim().length < 3 ? "Informe o nome do servidor." : null,
  });
  if (r && r.nome.trim()) { localStorage.setItem("usuario", r.nome.trim()); mostrarUsuario(); return true; }
  return false;
}
const iniciais = nome => (nome || "").trim().split(/\s+/).filter(Boolean).map(p => p[0]).filter((_, i, a) => i === 0 || i === a.length - 1).join("").toUpperCase();
function mostrarUsuario() {
  const u = usuario();
  $("#usuario-nome").textContent = u || "Não identificado";
  $("#usuario-avatar").textContent = u ? iniciais(u) : "?";
  const b = $("#btn-usuario");
  b.title = u ? "Trocar servidor" : "Identificar-se";
  b.setAttribute("aria-label", b.title);
}
$("#btn-usuario").onclick = async () => { await exigirUsuario(true); mostrarUsuario(); };

/* ------------------------------------------------------------ roteamento */
const TITULOS = { dashboard: "Painel", nova: "Nova análise", historico: "Histórico", analise: "Resultado", croqui: "Croqui e mapa" };
const rotas = [
  [/^#?\/?$/, paginaDashboard, "dashboard"],
  [/^#\/nova$/, paginaNova, "nova"],
  [/^#\/historico(?:\?(.*))?$/, paginaHistorico, "historico"],
  [/^#\/analise\/(\d+)$/, paginaResultado, "analise"],
  [/^#\/croqui\/(\d+)$/, paginaCroqui, "croqui"],
];
function navegar() {
  limparTimers();
  const h = location.hash || "#/";
  for (const [re, fn, nome] of rotas) {
    const m = h.match(re);
    if (m) {
      const temAnalise = nome === "analise" || nome === "croqui";
      if (temAnalise) localStorage.setItem("analiseAtual", m[1]);
      marcarMenu(nome);
      document.title = `${TITULOS[nome]} · Análise de Matrículas · Porto Belo`;
      app.scrollTop = 0;
      fn(m[1]).catch(e => {
        const sumiu = temAnalise && /not found|não encontrad/i.test(e.message);
        if (sumiu) { localStorage.removeItem("analiseAtual"); marcarMenu(nome); }
        app.innerHTML = `<div class="pagina"><div class="vazio painel">${ic("alerta")}
          <strong>${sumiu ? "Análise não encontrada" : "Não foi possível abrir esta página"}</strong>
          <span>${sumiu ? "Ela pode ter sido excluída." : esc(e.message)}</span>
          <div style="margin-top:16px"><a class="btn" href="#/historico">${ic("historico")}Ir para o histórico</a></div></div></div>`;
      });
      return;
    }
  }
  location.hash = "#/";
}
function marcarMenu(nome) {
  $$(".menu a").forEach(a => (a.dataset.rota === nome ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
  const id = localStorage.getItem("analiseAtual");
  for (const [sel, rota] of [["#menu-resultado", "analise"], ["#menu-croqui", "croqui"]]) {
    const a = $(sel);
    a.href = id ? `#/${rota}/${id}` : "#/historico";
    if (id) { a.removeAttribute("aria-disabled"); a.removeAttribute("tabindex"); }
    else { a.setAttribute("aria-disabled", "true"); a.setAttribute("tabindex", "-1"); }
  }
  fecharMenuMovel();
}
// menu lateral no celular
function fecharMenuMovel() {
  $("#lateral").classList.remove("aberta");
  $("#fundo-menu").hidden = true;
  $("#abrir-menu").setAttribute("aria-expanded", "false");
}
$("#abrir-menu").onclick = () => {
  $("#lateral").classList.add("aberta");
  $("#fundo-menu").hidden = false;
  $("#abrir-menu").setAttribute("aria-expanded", "true");
  $(".menu a", $("#lateral")).focus();
};
$("#fundo-menu").onclick = fecharMenuMovel;
document.addEventListener("keydown", e => { if (e.key === "Escape" && $("#lateral").classList.contains("aberta")) { fecharMenuMovel(); $("#abrir-menu").focus(); } });
window.addEventListener("hashchange", navegar);

async function carregarStatus() {
  try {
    STATUS = await api("/api/status");
    const ia = STATUS.ia;
    $("#status-servidor").innerHTML = `
      <span><i class="pt ${STATUS.ocr_disponivel ? "" : "off"}"></i>OCR ${STATUS.ocr_disponivel ? "disponível" : "indisponível"}</span>
      <span><i class="pt ${ia.habilitado ? "" : "off"}"></i>IA: ${ia.provedor === "nenhum" ? "desativada" : esc(ia.provedor) + (ia.habilitado ? "" : " (indisponível)")}</span>
      <span>v${esc(STATUS.versao)}</span>`;
  } catch (e) { $("#status-servidor").textContent = "Servidor indisponível"; }
}

/* ------------------------------------------------------------ PAINEL */
const saudacao = () => { const h = new Date().getHours(); return h < 12 ? "Bom dia" : h < 18 ? "Boa tarde" : "Boa noite"; };
async function paginaDashboard() {
  const d = await api("/api/dashboard");
  const e = d.estatisticas;
  const nome = usuario().trim().split(/\s+/)[0];
  const card = (rot, val, icone, sub, href, classe = "") => `
    <a class="painel indicador ${classe}" href="${href}">
      <div class="indicador-topo"><span class="indicador-rotulo">${rot}</span><span class="indicador-icone">${ic(icone)}</span></div>
      <div class="indicador-valor">${val}</div>
      <div class="indicador-sub">${sub}</div></a>`;
  app.innerHTML = `<div class="pagina">
    <section class="boas-vindas" aria-label="Boas-vindas">
      ${natalFaixa()}
      <div class="boas-vindas-txt">
        <span class="sobretitulo">Cadastro Imobiliário · Prefeitura de Porto Belo</span>
        <h1>${saudacao()}${nome ? ", " + esc(nome) : ""}</h1>
        <p>Análise de matrículas para atualização cadastral · ${esc(new Date().toLocaleDateString("pt-BR", { weekday: "long", day: "numeric", month: "long" }))}</p>
        ${natalMensagem()}
      </div>
      <div class="boas-vindas-acoes">
        <a class="btn btn-claro forte" href="#/nova">${ic("upload")}Nova análise</a>
        <a class="btn btn-claro" href="#/historico">${ic("historico")}Histórico</a>
      </div>
      <img class="boas-vindas-ondas" src="/static/marca/ondas.svg" alt="">
    </section>
    ${!STATUS?.ocr_disponivel ? `<div class="aviso alerta espaco">${ic("alerta")}<span><b>OCR indisponível.</b> ${esc(STATUS?.ocr_motivo || "Tesseract não instalado no servidor.")} Matrículas digitalizadas não poderão ser lidas; PDFs com texto funcionam normalmente. Veja o LEIA-ME.</span></div>` : ""}
    <section class="indicadores" aria-label="Indicadores">
      ${card("Matrículas analisadas", e.total, "doc", e.hoje ? `${e.hoje} hoje` : "Nenhuma hoje", "#/historico", "principal")}
      ${card("Aguardando conferência", e.aguardando_conferencia, "pendente", "Conferência obrigatória antes do uso", "#/historico?conf=pendente", e.aguardando_conferencia ? "alerta" : "")}
      ${card("Com pendência crítica", e.com_pendencia_critica, "alerta", "Ainda não conferidas", "#/historico?critica=1", e.com_pendencia_critica ? "critico" : "")}
      ${card("Conferidas", e.conferidas, "ok", "Prontas para o cadastro", "#/historico?conf=conferido", "ok")}
    </section>
    ${e.em_processamento ? `<div class="aviso info espaco">${ic("info")}<span>${e.em_processamento} documento(s) em processamento. Esta página se atualiza sozinha.</span></div>` : ""}
    <section class="painel"><header><h2>${ic("historico")}Análises recentes</h2><a href="#/historico" class="peq">Ver histórico completo</a></header>
      ${tabelaAnalises(d.recentes)}</section></div>`;
  ligarTabela();
  if (e.em_processamento) timers.push(setInterval(() => { if ((location.hash || "#/") === "#/") paginaDashboard(); }, 4000));
}
function tabelaAnalises(lista, filtrado = false) {
  if (!lista.length) return filtrado
    ? `<div class="vazio">${ic("busca")}<strong>Nenhuma análise encontrada</strong>Ajuste a busca ou os filtros.</div>`
    : `<div class="vazio">${ic("doc")}<strong>Nenhuma matrícula analisada ainda</strong><a href="#/nova">Enviar a primeira</a></div>`;
  return `<div class="tabela-wrap"><table class="lista"><thead><tr><th>Matrícula</th><th class="col-opc">Inscrição</th><th>Proprietários atuais</th><th>Situação</th><th class="col-opc">Pendências</th><th class="col-opc">Enviado</th></tr></thead><tbody>
    ${lista.map(r => `<tr class="clicavel" data-id="${r.id}" tabindex="0" aria-label="Abrir análise ${r.id}${r.matricula ? ", matrícula " + esc(r.matricula) : ""}">
      <td><span class="forte mono">${esc(r.matricula || "—")}</span><div class="suave peq">Análise nº ${r.id}</div></td>
      <td class="mono col-opc">${esc(r.inscricao || "—")}</td>
      <td>${r.status === "concluida" ? esc(r.proprietarios || "—") : `<span class="suave peq">${esc(r.progresso || "")}</span>${r.erro ? `<div class="peq" style="color:var(--cor-erro)">${esc(r.erro)}</div>` : ""}`}<div class="suave peq">${esc(r.arquivo)}</div></td>
      <td>${seloStatus(r)}</td><td class="col-opc">${seloPend(r)}</td><td class="suave peq col-opc">${dataHora(r.criado_em)}<br>${esc(r.criado_por || "")}</td></tr>`).join("")}
    </tbody></table></div>`;
}
function ligarTabela() {
  $$("tr.clicavel").forEach(tr => {
    tr.onclick = () => (location.hash = `#/analise/${tr.dataset.id}`);
    tr.onkeydown = e => { if (e.key === "Enter") tr.onclick(); };
  });
}

/* ------------------------------------------------------------ NOVA ANÁLISE */
const ICO = {
  pdf: `<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M6 2h8l6 6v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2z" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M14 2v6h6" fill="none" stroke="currentColor" stroke-width="1.6"/><text x="12" y="17.5" text-anchor="middle" font-size="5.6" font-weight="700" fill="currentColor" font-family="Arial">PDF</text></svg>`,
  enviar: `<svg viewBox="0 0 24 24" width="30" height="30" aria-hidden="true"><path d="M12 16V4M7 9l5-5 5 5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/><path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>`,
  x: `<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>`,
  externo: `<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M14 4h6v6M20 4l-9 9M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
  doc: `<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M7 3h7l5 5v13H7z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/><path d="M14 3v5h5M10 13h6M10 17h6" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>`,
  mapa: `<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M4 7l5-3 6 3 5-3v13l-5 3-6-3-5 3z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/><path d="M9 4v13M15 7v13" stroke="currentColor" stroke-width="1.7"/></svg>`,
  mais: `<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><circle cx="5" cy="12" r="1.8" fill="currentColor"/><circle cx="12" cy="12" r="1.8" fill="currentColor"/><circle cx="19" cy="12" r="1.8" fill="currentColor"/></svg>`,
  copiar: `<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M15 9V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h3" fill="none" stroke="currentColor" stroke-width="1.8"/></svg>`,
  editar: `<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><path d="M13.5 6.5l4 4" stroke="currentColor" stroke-width="1.8"/></svg>`,
  refazer: `<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.3-5.6M20 4v5h-5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
  lixo: `<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
  ok: `<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
  aviso: `<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M12 3l10 18H2z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><path d="M12 10v5M12 18v.5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>`,
};
const MAX_MB = 60;
function tamanho(b) { return b < 1048576 ? `${Math.max(1, Math.round(b / 1024))} KB` : `${(b / 1048576).toFixed(1).replace(".", ",")} MB`; }

async function paginaNova() {
  const ia = STATUS?.ia || { provedor: "nenhum", habilitado: false };
  const externo = ia.externo;
  const ocrOk = STATUS?.ocr_disponivel;
  app.innerHTML = `<div class="pagina pagina-form">
    <div class="cabecalho"><div><h1>Nova análise</h1>
      <div class="sub">Envie a certidão de inteiro teor da matrícula em PDF. É possível enviar várias de uma vez.</div></div></div>
    <div class="form-grade">
      <form class="form-card" id="form-nova" novalidate>${natalFestao()}
        <section class="form-etapa">
          <header><span class="etapa-n">1</span><div><h2>Documentos</h2><p>Matrículas em PDF, com texto ou digitalizadas. Até ${MAX_MB} MB por arquivo.</p></div></header>
          <label class="soltar" id="soltar" tabindex="0">
            <input type="file" id="arquivos" accept="application/pdf,.pdf" multiple hidden>
            <span class="soltar-ico">${ic("upload")}</span>
            <span class="soltar-titulo">Arraste os arquivos para esta área</span>
            <span class="soltar-sub">ou <span class="soltar-link">selecione no computador</span></span>
          </label>
          <ul class="arquivos" id="lista-arquivos" aria-live="polite"></ul>
          <div class="campo-erro" id="erro-arquivos" role="alert"></div>
        </section>

        <section class="form-etapa">
          <header><span class="etapa-n">2</span><div><h2>Leitura</h2><p>Como o sistema vai ler os documentos.</p></div></header>
          <div class="situacao ${ocrOk ? "ok" : "alerta"}">${ocrOk ? ICO.ok : ICO.aviso}
            <span>${ocrOk ? "<b>OCR disponível.</b> Páginas digitalizadas são convertidas em texto neste servidor."
                         : `<b>OCR indisponível.</b> ${esc(STATUS?.ocr_motivo || "")} Apenas PDFs com texto serão lidos.`}</span></div>
          <label class="opcao-chk ${ia.habilitado ? "" : "desab"}">
            <input type="checkbox" id="usar-ia" ${ia.habilitado ? "" : "disabled"}>
            <span><b>Segunda leitura por IA</b>${ia.provedor !== "nenhum" ? ` <span class="etiqueta">${esc(ia.provedor)}${externo ? " · externo" : " · local"}</span>` : ` <span class="etiqueta">não configurada</span>`}
              <small>${ia.habilitado ? "Lê o documento de forma independente e aponta divergências com a leitura por regras." : "A análise usa as regras de interpretação, com processamento 100% local."}</small></span>
          </label>
          ${externo && ia.habilitado ? `<label class="opcao-chk oculto" id="op-externo">
            <input type="checkbox" id="autorizo">
            <span><b>Autorizo o envio do texto a serviço externo de IA</b>
              <small>Somente o texto, com CPF e CNPJ mascarados; o PDF não é enviado. Exige base legal e contrato de tratamento de dados (LGPD).</small></span>
          </label>` : ""}
        </section>

        <section class="form-etapa">
          <header><span class="etapa-n">3</span><div><h2>Responsável</h2><p>Registrado no histórico da análise.</p></div></header>
          <div class="responsavel" id="responsavel"></div>
        </section>

        <footer class="form-rodape">
          <span id="resumo-envio" class="suave">Nenhum arquivo selecionado</span>
          <button class="btn primario grande" id="enviar" type="submit" disabled>Iniciar análise</button>
        </footer>
      </form>

      <aside class="form-lado painel">
        <h3>Como funciona</h3>
        <ol class="passos">
          <li><b>Leitura</b><span>Cada página é lida; as digitalizadas passam por OCR.</span></li>
          <li><b>Interpretação</b><span>Abertura, registros e averbações são aplicados em ordem para chegar aos proprietários atuais.</span></li>
          <li><b>Conferência</b><span>Um servidor confere os dados e as pendências antes do uso no cadastro.</span></li>
        </ol>
        <div class="lado-nota"><b>Privacidade</b><span>Os documentos ficam neste servidor. Nada é enviado para fora sem autorização expressa.</span></div>
      </aside>
    </div>
    <section class="painel oculto" id="painel-envios" style="margin-top:20px"><header><h2>${ic("historico")}Envios desta sessão</h2></header><div id="envios"></div></section>
  </div>`;

  const inp = $("#arquivos"), zona = $("#soltar");
  let arquivos = [];
  const resp = () => {
    const u = usuario();
    $("#responsavel").innerHTML = u
      ? `<span class="avatar">${esc(iniciais(u))}</span><span><b>${esc(u)}</b><small>Servidor identificado neste computador</small></span><button type="button" class="btn pequeno" id="trocar-usuario">Alterar</button>`
      : `<span class="avatar vazio-av">?</span><span><b>Não identificado</b><small>Será solicitado ao iniciar a análise.</small></span><button type="button" class="btn pequeno" id="trocar-usuario">Identificar-se</button>`;
    $("#trocar-usuario").onclick = async () => { await exigirUsuario(true); mostrarUsuario(); resp(); };
  };
  resp();
  const atualizar = () => {
    $("#lista-arquivos").innerHTML = arquivos.map((f, i) => `<li>
      <span class="arq-ico">${ICO.pdf}</span>
      <span class="arq-nome" title="${esc(f.name)}">${esc(f.name)}</span>
      <span class="arq-tam">${tamanho(f.size)}</span>
      <button type="button" class="btn-ico perigo arq-remover" data-i="${i}" title="Remover" aria-label="Remover ${esc(f.name)}">${ic("fechar")}</button></li>`).join("");
    $$(".arq-remover").forEach(b => (b.onclick = () => { arquivos.splice(+b.dataset.i, 1); atualizar(); }));
    const total = arquivos.reduce((s, f) => s + f.size, 0);
    $("#resumo-envio").textContent = arquivos.length ? `${arquivos.length} ${arquivos.length > 1 ? "arquivos" : "arquivo"} · ${tamanho(total)}` : "Nenhum arquivo selecionado";
    $("#enviar").disabled = !arquivos.length;
    zona.classList.toggle("compacta", arquivos.length > 0);
  };
  const adicionar = lista => {
    const erros = [];
    for (const f of lista) {
      if (!(/\.pdf$/i.test(f.name) || f.type === "application/pdf")) { erros.push(`${f.name}: não é PDF`); continue; }
      if (f.size > MAX_MB * 1048576) { erros.push(`${f.name}: maior que ${MAX_MB} MB`); continue; }
      if (arquivos.some(a => a.name === f.name && a.size === f.size)) continue;
      arquivos.push(f);
    }
    $("#erro-arquivos").textContent = erros.length ? `Não incluídos: ${erros.join("; ")}.` : "";
    atualizar();
  };
  inp.onchange = () => { adicionar([...inp.files]); inp.value = ""; };
  zona.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); inp.click(); } });
  ["dragenter", "dragover"].forEach(ev => zona.addEventListener(ev, e => { e.preventDefault(); zona.classList.add("sobre"); }));
  ["dragleave", "drop"].forEach(ev => zona.addEventListener(ev, e => { e.preventDefault(); zona.classList.remove("sobre"); }));
  zona.addEventListener("drop", e => adicionar([...e.dataTransfer.files]));
  const ia_ = $("#usar-ia"), ext = $("#op-externo");
  if (ia_ && ext) ia_.onchange = () => ext.classList.toggle("oculto", !ia_.checked);

  $("#form-nova").onsubmit = async e => {
    e.preventDefault();
    if (!arquivos.length) return;
    if (ia_?.checked && ext && !$("#autorizo").checked) { toast("Marque a autorização de envio externo ou desmarque a segunda leitura por IA.", true); return; }
    if (!(await exigirUsuario())) return;
    resp();
    const fd = new FormData();
    arquivos.forEach(f => fd.append("arquivos", f));
    fd.append("usar_ia", ia_?.checked ? "true" : "false");
    fd.append("autorizar_envio_externo", $("#autorizo")?.checked ? "true" : "false");
    const b = $("#enviar");
    b.disabled = true; b.textContent = "Enviando…";
    try {
      const r = await api("/api/analises", { method: "POST", body: fd });
      arquivos = []; atualizar();
      b.textContent = "Iniciar análise";
      acompanhar(r.analises);
    } catch (err) { toast(err.message, true); b.disabled = false; b.textContent = "Iniciar análise"; }
  };
}
function acompanhar(lista) {
  $("#painel-envios").classList.remove("oculto");
  const ids = lista.filter(a => a.id).map(a => a.id);
  const render = async () => {
    const todos = await api("/api/analises?limite=300");
    if (!$("#envios")) return;
    const mapa_ = Object.fromEntries(todos.map(r => [r.id, r]));
    $("#envios").innerHTML = `<div class="tabela-wrap"><table class="lista"><tbody>${lista.map(a => {
      if (!a.id) return `<tr><td>${esc(a.arquivo)}</td><td colspan="3"><span class="selo erro">${esc(a.erro)}</span></td></tr>`;
      const r = mapa_[a.id] || {};
      const fim = r.status === "concluida" || r.status === "erro";
      return `<tr><td>${esc(a.arquivo)}${a.ja_analisado ? `<div class="peq suave">Este mesmo arquivo já foi analisado em ${dataHora(a.ja_analisado.criado_em)} (#${a.ja_analisado.id}).</div>` : ""}</td>
        <td>${seloStatus(r)} ${fim ? "" : '<div class="barra" style="margin-top:6px"><i></i></div>'}</td>
        <td class="peq suave">${esc(r.progresso || "")}${r.erro ? `<div style="color:var(--cor-erro)">${esc(r.erro)}</div>` : ""}</td>
        <td class="num">${r.status === "concluida" ? `<a class="btn pequeno" href="#/analise/${a.id}">Abrir resultado</a>` : ""}</td></tr>`;
    }).join("")}</tbody></table></div>`;
    if (ids.every(id => ["concluida", "erro"].includes(mapa_[id]?.status))) limparTimers();
  };
  render();
  timers.push(setInterval(render, 2000));
}

/* ------------------------------------------------------------ HISTÓRICO */
async function paginaHistorico(qs) {
  const q0 = new URLSearchParams(qs || "");
  let filtro = q0.get("critica") ? "critica" : q0.get("conf") || "";
  const chips = [["", "Todas"], ["pendente", "Aguardando conferência"], ["critica", "Com pendência crítica"], ["conferido", "Conferidas"]];
  app.innerHTML = `<div class="pagina"><div class="cabecalho"><div><h1>Histórico</h1>
      <div class="sub">Todas as matrículas analisadas. Busque por matrícula, inscrição, proprietário ou nome do arquivo.</div></div>
      <div class="acoes"><a class="btn primario" href="#/nova">${ic("upload")}Nova análise</a></div></div>
    <section class="painel">
      <div class="filtros">
        <label class="busca">${ic("busca")}<span class="sr-only">Buscar</span><input type="search" id="busca" placeholder="Buscar matrícula, inscrição, proprietário…" value="${esc(q0.get("busca") || "")}"></label>
        <div class="chips" role="group" aria-label="Situação">${chips.map(([v, t]) => `<button type="button" class="chip" data-f="${v}" aria-pressed="${v === filtro}">${t}</button>`).join("")}</div>
      </div>
      <div class="resumo-filtro" id="resumo-filtro" aria-live="polite"></div>
      <div id="lista"><div class="carregando">Carregando…</div></div></section></div>`;
  const carregar = async () => {
    const q = new URLSearchParams();
    const b = $("#busca").value.trim();
    if (b) q.set("busca", b);
    if (filtro === "critica") q.set("critica", "true"); else if (filtro) q.set("conferencia", filtro);
    const lista = await api("/api/analises?" + q);
    if (!$("#lista")) return;
    $("#lista").innerHTML = tabelaAnalises(lista, !!(b || filtro));
    $("#resumo-filtro").innerHTML = `<strong>${lista.length}</strong> ${lista.length === 1 ? "análise" : "análises"}${filtro ? " · " + esc(chips.find(c => c[0] === filtro)[1].toLowerCase()) : ""}${b ? ` · busca “${esc(b)}”` : ""}`;
    ligarTabela();
  };
  let t;
  $("#busca").oninput = () => { clearTimeout(t); t = setTimeout(carregar, 250); };
  $$(".chip").forEach(c => (c.onclick = () => {
    filtro = c.dataset.f;
    $$(".chip").forEach(x => x.setAttribute("aria-pressed", String(x === c)));
    // mantém o filtro na URL (voltar do resultado reabre a mesma lista) sem recarregar a página
    history.replaceState(null, "", "#/historico" + (filtro === "critica" ? "?critica=1" : filtro ? "?conf=" + filtro : ""));
    carregar();
  }));
  await carregar();
}

/* ------------------------------------------------------------ RESULTADO */
let ATUAL = null;

// identificador curto de um texto (não guarda o conteúdo em si no navegador)
const hashTxt = s => { let h = 5381; for (const ch of String(s).replace(/\s+/g, " ").trim()) h = (h * 33 + ch.codePointAt(0)) >>> 0; return h.toString(36); };
function fonteBtn(f) {
  if (!f || !f.pagina) return "";
  const rot = `${f.ato ? f.ato + " · " : ""}p.${f.pagina}`;
  return `<button class="fonte" data-pagina="${f.pagina}" data-trecho="${esc(f.trecho || "")}" data-ato="${esc(f.ato || "")}" title="Ver no documento">${esc(rot)}</button>`;
}
function valorTxt(c, suf = "") {
  if (!c || c.valor === null || c.valor === undefined || c.valor === "") return null;
  if (typeof c.valor === "number") return num(c.valor) + suf;
  return String(c.valor) + (suf && /^[\d.,]+$/.test(String(c.valor)) ? suf : "");
}
function campoHTML(rotulo, c, caminho, opts = {}) {
  c = c || { valor: null, status: "nao_localizado" };
  const txt = valorTxt(c, opts.suf || "");
  const selos = [];
  if (c.status === "duvidoso") selos.push('<span class="selo alerta">Conferir</span>');
  if (c.status === "editado") selos.push(`<span class="selo editado" title="Original: ${esc(c.original?.valor ?? "não localizado")} · ${esc(c.editado_por || "")}">Editado</span>`);
  const obs = c.obs ? `<div class="obs ${c.status === "duvidoso" ? "" : "neutra"}">${esc(c.obs)}</div>` : "";
  const div = c.divergencia_ia ? `<div class="obs">IA leu: “${esc(c.divergencia_ia.valor)}” ${fonteBtn(c.divergencia_ia.fonte)}</div>` : "";
  const cls = ["campo", c.status === "duvidoso" ? "duvidoso" : "", opts.largo ? "largo" : ""].filter(Boolean).join(" ");
  return `<div class="${cls}"><div class="rot"><span>${esc(rotulo)}</span>${fonteBtn(c.fonte)}</div>
    <div class="val" data-caminho="${caminho || ""}"><div class="conteudo">${txt !== null ? esc(txt) : NL} ${selos.join(" ")}${obs}${div}</div>
    <div class="ferramentas">
      ${txt !== null ? `<button class="btn-ico" data-copiar="${esc(txt)}" title="Copiar" aria-label="Copiar ${esc(rotulo)}">${ICO.copiar}</button>` : ""}
      ${caminho && opts.editavel !== false ? `<button class="btn-ico" data-editar title="Editar" aria-label="Editar ${esc(rotulo)}">${ICO.editar}</button>` : ""}</div></div></div>`;
}

async function paginaResultado(id) {
  const r = await api(`/api/analises/${id}`);
  ATUAL = r;
  if (r.status !== "concluida") {
    app.innerHTML = `<div class="pagina"><a class="voltar" href="#/historico">${ic("voltar")}Histórico</a>
      <div class="cabecalho"><div><h1>${esc(r.arquivo)}</h1><div class="sub">Análise nº ${r.id} · enviada em ${dataHora(r.criado_em)}</div></div>
      <div class="acoes">${r.status === "erro" ? `<button class="btn" id="reproc">${ICO.refazer}Reprocessar</button>` : ""}</div></div>
      <div class="aviso ${r.status === "erro" ? "erro" : "info"}">${ic(r.status === "erro" ? "alerta" : "info")}<span>${r.status === "erro" ? "Falha no processamento: " + esc(r.erro) : esc(r.progresso || "Processando…") + ' <div class="barra" style="margin-top:8px"><i></i></div>'}</span></div></div>`;
    if ($("#reproc")) $("#reproc").onclick = () => reprocessar(id);
    if (r.status !== "erro") timers.push(setInterval(async () => {
      const s = await api(`/api/analises/${id}`);
      if (s.status === "concluida" || s.status === "erro") navegar();
    }, 2000));
    return;
  }
  const res = r.resultado;
  const pend = res.pendencias || [];
  const nErro = pend.filter(p => p.nivel === "erro").length, nAlerta = pend.filter(p => p.nivel === "alerta").length;
  const ident = res.imovel.identificacao;
  const conf = res.conferencia || {};
  const conferido = conf.status === "conferido";
  const pags = res.leitura.paginas;
  const nOcr = pags.filter(p => p.metodo === "ocr").length;
  const confs = pags.map(p => p.confianca).filter(v => v != null);
  const confMedia = confs.length ? Math.round(confs.reduce((a, b) => a + b, 0) / confs.length) : null;
  const props = res.proprietarios;
  const soma = props.soma_percentual;
  const somaCls = soma == null ? "alerta" : Math.abs(soma - 100) < 0.01 ? "ok" : "erro";
  const area = res.imovel.terreno.area, ac = res.imovel.edificacoes.area_construida;
  const sub = [ident.endereco.valor, ident.bairro.valor, ident.lote.valor ? "Lote " + ident.lote.valor : null, ident.quadra.valor ? "Quadra " + ident.quadra.valor : null].filter(Boolean);
  app.innerHTML = `<div class="resultado">
    <section class="dados" id="dados">
      <div class="dados-topo">
        <div class="topo-linha">
          <div class="topo-titulo">
            <div class="migalha"><a href="#/historico">Histórico</a><span>/</span>Análise nº ${r.id} · ${dataHora(r.criado_em)}</div>
            <h1>Matrícula ${esc(ident.matricula.valor || "não identificada")}
              <span class="status-pill ${conferido ? "ok" : "pendente"}">${conferido ? "Conferida" : "Aguardando conferência"}</span></h1>
            <div class="sub">${sub.length ? sub.map(esc).join(" · ") : '<span class="suave">Endereço não localizado</span>'}</div>
          </div>
          <div class="acoes">
            <button type="button" class="btn" id="ver-doc" aria-controls="visualizador" aria-expanded="false">${ic("doc")}<span>Ver documento</span></button>
            <a class="btn" href="/api/analises/${id}/relatorio.pdf">${ic("baixar")}Relatório</a>
            <a class="btn" href="#/croqui/${id}">${ICO.mapa}Croqui</a>
            <div class="menu-mais">
              <button class="btn btn-quad" id="btn-mais" aria-haspopup="menu" aria-expanded="false" title="Mais ações" aria-label="Mais ações">${ICO.mais}</button>
              <div class="menu-pop oculto" id="menu-mais" role="menu">
                <button role="menuitem" id="copiar-resumo">${ICO.copiar}Copiar resumo</button>
                <button role="menuitem" id="reproc">${ICO.refazer}Reprocessar leitura<small>Nova leitura do PDF; descarta edições</small></button>
                <hr><button role="menuitem" class="perigo" id="excluir">${ICO.lixo}Excluir análise</button>
              </div>
            </div>
            ${conferido ? `<button class="btn" id="reabrir">Reabrir conferência</button>` : `<button class="btn primario" id="conferir">${ICO.ok}Iniciar conferência</button>`}
          </div>
        </div>
        <nav class="abas" id="abas">
          <a href="#s-ident" data-s>Identificação</a>
          <a href="#s-prop" data-s>Proprietários <span class="n">${props.atuais.length}</span></a>
          <a href="#s-terreno" data-s>Terreno</a><a href="#s-edif" data-s>Edificações</a><a href="#s-coord" data-s>Coordenadas</a>
          <a href="#s-pend" data-s>Pendências ${nErro ? `<span class="n erro">${nErro}</span>` : ""}${nAlerta ? `<span class="n alerta">${nAlerta}</span>` : ""}</a>
          <a href="#s-atos" data-s>Atos <span class="n">${res.atos.length}</span></a><a href="#s-audit" data-s>Histórico</a></nav>
      </div>
      <div class="secoes">
        <div class="faixa-conf ${conferido ? "ok" : "pendente"}">${conferido ? ICO.ok : ICO.aviso}
          <span>${conferido
            ? `<b>Conferida</b> por ${esc(conf.por)} em ${dataHora(conf.em)}${conf.observacao ? ` — ${esc(conf.observacao)}` : ""}`
            : `<b>Dados não conferidos.</b> Não utilize no cadastro oficial antes da conferência por um servidor.`}</span></div>
        <div class="resumo-grade">
          <a class="resumo-card" href="#s-prop" data-s>
            <span class="rc-rot">Proprietários atuais</span>
            <span class="rc-valor">${props.atuais.length || "—"}<small>${props.atuais.length === 1 ? "titular" : "titulares"}</small></span>
            <span class="rc-det">${props.atuais.length ? props.atuais.slice(0, 2).map(t => esc((t.nome || "").split(" ").slice(0, 2).join(" "))).join(", ") + (props.atuais.length > 2 ? ` +${props.atuais.length - 2}` : "") : "não identificados"}</span>
            <span class="rc-selo ${somaCls}">${soma != null ? `Soma ${pctFmt(soma)}` : "Soma não verificável"}</span></a>
          <a class="resumo-card" href="#s-terreno" data-s>
            <span class="rc-rot">Área do terreno</span>
            <span class="rc-valor">${area.valor != null ? num(area.valor) : "—"}${area.valor != null ? "<small>m²</small>" : ""}</span>
            <span class="rc-det">Construída: ${ac.valor != null ? num(ac.valor) + " m²" : "não localizada"}</span></a>
          <a class="resumo-card" href="#s-pend" data-s>
            <span class="rc-rot">Pendências</span>
            <span class="rc-valor ${nErro ? "erro" : ""}">${nErro}<small>${nErro === 1 ? "crítica" : "críticas"}</small></span>
            <span class="rc-det">${nAlerta} ${nAlerta === 1 ? "alerta" : "alertas"} para conferir</span></a>
          <a class="resumo-card" href="#s-atos" data-s>
            <span class="rc-rot">Leitura do documento</span>
            <span class="rc-valor">${res.atos.length}<small>atos</small></span>
            <span class="rc-det">${pags.length} pág.${nOcr ? ` · OCR${confMedia != null ? ` ${confMedia}% de confiança` : ""}` : " · texto digital"}</span></a>
        </div>
        ${secaoIdent(res)}${secaoProprietarios(res)}${secaoTerreno(res)}${secaoEdif(res)}${secaoCoord(res, id)}${secaoPend(res)}${secaoAtos(res)}${secaoAudit(r)}
      </div>
      ${conferido ? "" : `<div class="barra-conf" id="barra-conf" hidden role="region" aria-label="Conferência em andamento">
        <span class="bc-ico">${ic("doc")}</span>
        <div class="bc-texto"><b id="bc-contagem">Conferência em andamento</b>
          <div class="bc-barra" aria-hidden="true"><i id="bc-progresso"></i></div>
          <span>Compare cada item com a matrícula original e marque ${ic("ok")} quando estiver correto.</span></div>
        <div class="bc-acoes">
          <button type="button" class="btn" id="cancelar-conf">Cancelar</button>
          <button type="button" class="btn" id="proximo-conf">Próximo item${ic("proximo")}</button>
          <button type="button" class="btn primario" id="concluir-conf">${ICO.ok}Concluir</button></div></div>`}</section>
    <section class="visualizador" id="visualizador" hidden aria-label="Documento original"><header>
        <span class="vis-ico">${ICO.pdf}</span>
        <span class="vis-nome" title="${esc(r.arquivo)}">${esc(r.arquivo)}</span>
        <span class="vis-info">${pags.length} pág.${nOcr ? ` · ${nOcr} com OCR` : ""}</span>
        <a class="btn-ico" href="/api/analises/${id}/pdf" target="_blank" rel="noopener" title="Abrir em nova aba" aria-label="Abrir PDF em nova aba">${ICO.externo}</a>
        <button type="button" class="btn-ico" id="fechar-doc" title="Fechar documento" aria-label="Fechar documento">${ic("fechar")}</button></header>
      <div class="trecho-visto oculto" id="trecho"></div>
      <iframe id="pdf" title="Matrícula em PDF"></iframe></section></div>`;
  ligarResultado(id, res);
}

function secaoIdent(res) {
  const i = res.imovel.identificacao, b = "imovel.identificacao.";
  return `<section class="painel secao" id="s-ident"><header><h2>Identificação do imóvel</h2></header><div class="corpo"><div class="campos">
    ${campoHTML("Número da matrícula", i.matricula, b + "matricula")}
    ${campoHTML("Inscrição imobiliária", i.inscricao_imobiliaria, b + "inscricao_imobiliaria")}
    ${campoHTML("Endereço", i.endereco, b + "endereco")}${campoHTML("Bairro", i.bairro, b + "bairro")}
    ${campoHTML("Lote", i.lote, b + "lote")}${campoHTML("Quadra", i.quadra, b + "quadra")}${campoHTML("Loteamento", i.loteamento, b + "loteamento")}
    ${campoHTML("Zona", i.zona, b + "zona")}${campoHTML("Cartório", i.cartorio, b + "cartorio")}${campoHTML("CNM", i.cnm, b + "cnm")}
  </div></div></section>`;
}

const ORIGEM_PCT = {
  declarado: "declarado no ato", calculado: "calculado a partir das frações declaradas", fracao_transmitida: "fração transmitida no ato",
  unico_titular: "único titular indicado", nao_declarado: "não declarado no documento", incerto: "incerto",
};
function secaoProprietarios(res) {
  const p = res.proprietarios;
  const soma = p.soma_percentual;
  const classe = soma === null || soma === undefined ? "alerta" : Math.abs(soma - 100) < 0.01 ? "ok" : "erro";
  const cards = p.atuais.map(t => {
    const ini = (t.nome || "?").trim().split(/\s+/).filter(w => w.length > 2 || /^[A-ZÀ-Ý]/.test(w)).map(w => w[0]).filter((_, i, a) => i === 0 || i === a.length - 1).join("").toUpperCase();
    const temPct = t.percentual !== null && t.percentual !== undefined;
    const linha = [t.nome, t.documento, temPct ? pctFmt(t.percentual) : ""].filter(Boolean).join(" — ");
    return `<article class="proprietario">
      <header class="topo">
        <span class="avatar">${esc(ini || "?")}</span>
        <div class="ident"><div class="nome">${esc(t.nome || "Nome não localizado")}</div>
          <div class="selos">${t.nua_propriedade ? '<span class="selo alerta">Nua-propriedade</span>' : ""}${t.editado_por ? '<span class="selo editado">Editado</span>' : ""}${t.ia_confirmou ? '<span class="selo ok" title="A leitura por IA identificou o mesmo proprietário">Confirmado pela IA</span>' : ""}</div></div>
        <div class="pct ${temPct ? "" : "nd"}">${temPct ? pctFmt(t.percentual) : "Percentual<br>não declarado"}</div>
        <button class="btn-ico" data-copiar="${esc(linha)}" title="Copiar nome, documento e percentual" aria-label="Copiar dados de ${esc(t.nome || "")}">${ICO.copiar}</button>
      </header>
      <dl>
        <div><dt>${esc(t.tipo_documento || "CPF/CNPJ")}</dt><dd>${t.documento ? `<span class="mono">${esc(t.documento)}</span>${t.documento_valido === false ? ' <span class="selo erro">DV inválido</span>' : ""}${t.documento_corrigido_ocr ? ' <span class="selo alerta" title="Um caractere ilegível foi corrigido pelo dígito verificador">Corrigido</span>' : ""}` : NL}</dd></div>
        <div><dt>Origem do percentual</dt><dd>${esc(ORIGEM_PCT[t.origem_percentual] || t.origem_percentual || "—")}${t.percentual_sugerido_ia != null ? ` · IA sugere ${pctFmt(t.percentual_sugerido_ia)}` : ""}</dd></div>
        <div><dt>Cônjuge</dt><dd>${t.conjuge ? esc(t.conjuge) + (t.conjuge_doc ? ` <span class="mono suave">${esc(t.conjuge_doc)}</span>` : "") : '<span class="suave">—</span>'}</dd></div>
        <div><dt>Regime de bens</dt><dd>${t.regime ? esc(t.regime) : '<span class="suave">—</span>'}</dd></div>
        <div class="largo"><dt>Aquisição</dt><dd>${esc(t.natureza_aquisicao || "")}${t.ato_aquisicao ? ` · ${esc(t.ato_aquisicao)}` : ""} · ${dataBr(t.data_aquisicao) || "data não localizada"} ${fonteBtn(t.fonte)}</dd></div>
      </dl>
      ${(t.obs || []).length ? `<ul class="obs">${t.obs.map(o => `<li>${esc(o)}</li>`).join("")}</ul>` : ""}
    </article>`;
  }).join("");
  const onus = (p.onus || []).length ? `<h3 style="margin-top:14px">Ônus e gravames</h3><table class="lista"><thead><tr><th>Ato</th><th>Tipo</th><th>Favorecido</th><th>Situação</th></tr></thead><tbody>
      ${p.onus.map(o => `<tr><td class="mono">${esc(o.ato)}</td><td>${esc(o.tipo)}</td><td>${esc(o.favorecido || "—")}</td>
        <td>${o.ativo ? '<span class="selo alerta">Ativo</span>' : `<span class="selo info">Cancelado (${esc(o.cancelado_por || "")})</span>`}</td></tr>`).join("")}</tbody></table>` : "";
  return `<section class="painel secao" id="s-prop"><header><h2>Proprietários atuais</h2>
      <div class="acoes"><button class="btn pequeno" id="editar-props">${ICO.editar}Editar proprietários</button></div></header>
    <div class="corpo" id="props-corpo">
      <p class="suave peq" style="margin-top:0">Determinados pela leitura cronológica da abertura, registros e averbações. Cônjuges, usufrutuários, credores e antigos titulares não são listados como proprietários.</p>
      ${cards || '<div class="aviso erro">Nenhum proprietário atual identificado automaticamente. Use “Editar proprietários”.</div>'}
      <div class="soma ${classe}"><span>Soma dos percentuais</span><span>${soma !== null && soma !== undefined ? pctFmt(soma) : "não verificável (há percentuais não declarados)"}</span></div>
      ${onus}</div></section>`;
}

function secaoTerreno(res) {
  const t = res.imovel.terreno, b = "imovel.terreno.";
  const lados = [["frente", "Frente"], ["fundos", "Fundos"], ["lateral_direita", "Lateral direita"], ["lateral_esquerda", "Lateral esquerda"]];
  return `<section class="painel secao" id="s-terreno"><header><h2>Características do terreno</h2></header><div class="corpo"><div class="campos">
    ${campoHTML("Área do terreno (m²)", t.area, b + "area")}
    ${lados.map(([k, n]) => campoHTML(n + " (m)", t.medidas[k].medida, `${b}medidas.${k}.medida`) + campoHTML("Confrontante — " + n.toLowerCase(), t.medidas[k].confrontante, `${b}medidas.${k}.confrontante`)).join("")}
    ${campoHTML("Descrição na matrícula", t.descricao, null, { editavel: false, largo: true })}
  </div></div></section>`;
}
function secaoEdif(res) {
  const e = res.imovel.edificacoes;
  return `<section class="painel secao" id="s-edif"><header><h2>Edificações</h2></header><div class="corpo"><div class="campos">
    ${campoHTML("Área construída (m²)", e.area_construida, "imovel.edificacoes.area_construida")}</div>
    ${e.itens.length ? `<table class="lista" style="margin-top:10px"><thead><tr><th>Ato</th><th>Tipo</th><th>Descrição</th><th class="num">Área (m²)</th><th></th></tr></thead><tbody>
      ${e.itens.map(i => `<tr><td class="mono">${esc(i.ato)}</td><td>${esc({ construcao: "Construção", ampliacao: "Ampliação", demolicao: "Demolição" }[i.tipo] || i.tipo)}</td><td>${esc(i.descricao || "—")}</td><td class="num">${i.area ? num(i.area) : "—"}</td><td>${fonteBtn(i.fonte)}</td></tr>`).join("")}
    </tbody></table>` : '<p class="suave">Nenhuma averbação de construção localizada.</p>'}</div></section>`;
}
function secaoCoord(res, id) {
  const c = res.croqui, s = c.sistema;
  let corpo;
  if (!c.possivel) corpo = `<div class="aviso info">${ic("info")}<span>Não foi possível gerar o croqui: ${esc(c.motivo)}</span></div>`;
  else corpo = `<div class="campos">
      <div class="campo"><div class="rot">Origem da geometria</div><div class="val"><div class="conteudo">${esc({ coordenadas_utm: "Coordenadas UTM", coordenadas_geograficas: "Coordenadas geográficas", memorial_azimutes: "Memorial com azimutes/rumos e distâncias", medidas_retangulo: "Medidas lineares (retângulo confirmado pela área)" }[c.metodo] || c.metodo)}</div></div></div>
      <div class="campo"><div class="rot"><span>Sistema de referência</span>${fonteBtn(s.fonte_datum)}</div><div class="val"><div class="conteudo">${s.datum ? esc(s.datum_nome) : NL}${s.fuso ? ` · fuso ${s.fuso}S` : ""}${s.epsg ? ` · EPSG:${s.epsg}` : ""}${s.origem === "informado_pelo_usuario" ? ' <span class="selo editado">Informado pelo usuário</span>' : ""}</div></div></div>
      <div class="campo"><div class="rot">Área calculada × registrada</div><div class="val"><div class="conteudo">${num(c.area_calculada)} m² × ${c.area_registrada ? num(c.area_registrada) + " m²" : NL}${c.diferenca_area_pct !== null && c.diferenca_area_pct !== undefined ? ` <span class="selo ${Math.abs(c.diferenca_area_pct) > 5 ? "erro" : Math.abs(c.diferenca_area_pct) > 1 ? "alerta" : "ok"}">${c.diferenca_area_pct > 0 ? "+" : ""}${num(c.diferenca_area_pct)}%</span>` : ""}</div></div></div>
    </div>
    <div class="tabela-wrap"><table class="lista" style="margin-top:10px"><thead><tr><th>Vértice</th><th class="num">E / x</th><th class="num">N / y</th><th class="num">Lado (m)</th><th>Azimute</th><th>Confrontante</th><th></th></tr></thead><tbody>
      ${c.vertices.map((v, i) => { const l = c.lados[i]; return `<tr><td class="mono">${esc(v.id)}${v.rotulo_documento && v.rotulo_documento !== v.id ? ` <span class="suave">(${esc(v.rotulo_documento)})</span>` : ""}</td>
        <td class="num mono">${num(v.x, 3)}</td><td class="num mono">${num(v.y, 3)}</td><td class="num">${num(l.distancia)}</td><td class="mono">${esc(l.azimute_dms || l.descricao || "—")}</td>
        <td>${l.confrontante ? esc(l.confrontante) : NL}</td><td>${fonteBtn(v.fonte)}</td></tr>`; }).join("")}</tbody></table></div>`;
  return `<section class="painel secao" id="s-coord"><header><h2>Coordenadas e confrontantes</h2><a class="btn pequeno" href="#/croqui/${id}">${ICO.mapa}Ver croqui e mapa</a></header><div class="corpo">${corpo}</div></section>`;
}
function secaoPend(res) {
  const ordem = { erro: 0, alerta: 1, info: 2 };
  const p = [...(res.pendencias || [])].sort((a, b) => ordem[a.nivel] - ordem[b.nivel]);
  const rot = { erro: "Crítica", alerta: "Alerta", info: "Info" };
  return `<section class="painel secao" id="s-pend"><header><h2>Pendências e observações</h2></header><div class="corpo">
    ${p.length ? p.map(x => `<div class="pendencia"><span class="selo ${x.nivel}">${rot[x.nivel]}</span><span>${esc(x.mensagem)}</span><span>${fonteBtn(x.fonte)}</span></div>`).join("") : '<p class="suave">Nenhuma pendência automática. A conferência humana continua obrigatória.</p>'}
    ${res.ia && res.ia.ok ? `<div class="aviso info" style="margin-top:10px">Segunda leitura por IA (${esc(res.ia.provedor)}${res.ia.uso?.modelo ? " · " + esc(res.ia.uso.modelo) : ""}) realizada${res.ia.mascarado ? ", com CPF/CNPJ mascarados" : ""}. ${res.ia.descartados ? res.ia.descartados + " valor(es) descartado(s) por falta de trecho comprovável." : ""}</div>` : ""}
  </div></section>`;
}
function secaoAtos(res) {
  return `<section class="painel secao" id="s-atos"><header><h2>Registros e averbações</h2><span class="suave peq">ordem de lançamento na matrícula</span></header><div class="corpo">
    ${res.atos.length ? `<ul class="linha-tempo">${res.atos.map(a => `<li><span class="id">${esc(a.id)}</span><span class="suave">${dataBr(a.data) || "s/ data"}</span>
      <div><b>${esc(a.natureza_rotulo)}</b> ${fonteBtn({ pagina: a.pagina, ato: a.id, trecho: a.resumo })}<div class="resumo">${esc(a.resumo.slice(0, 260))}${a.resumo.length > 260 ? "…" : ""}</div></div></li>`).join("")}</ul>`
      : '<p class="suave">Nenhum ato identificado.</p>'}</div></section>`;
}
// detalhe gravado em JSON vira texto legível (o mesmo critério do relatório em PDF)
const CHAVES_AUD = { observacao: "observação", itens: "itens conferidos", paginas: "páginas", ocr: "com OCR", ia: "IA", arquivo: "arquivo", bytes: "tamanho", usar_ia: "segunda leitura por IA", campo: "campo", de: "de", para: "para", matricula: "matrícula" };
function detalheAud(txt) {
  if (!txt) return "";
  let v;
  try { v = JSON.parse(txt); } catch (_) { return String(txt); }
  if (typeof v === "string") return v;
  if (v && typeof v === "object" && !Array.isArray(v)) return Object.entries(v).filter(([, x]) => x !== null && x !== "" && x !== false).map(([k, x]) =>
    `${CHAVES_AUD[k] || k}: ${k === "bytes" ? (x >= 1048576 ? (x / 1048576).toFixed(1).replace(".", ",") + " MB" : Math.max(1, Math.round(x / 1024)) + " KB") : x === true ? "sim" : typeof x === "object" ? JSON.stringify(x).slice(0, 90) : x}`).join(" · ");
  return JSON.stringify(v).slice(0, 160);
}
function secaoAudit(r) {
  return `<section class="painel secao" id="s-audit"><header><h2>Histórico de alterações</h2></header><div class="corpo">
    ${(r.auditoria || []).length ? `<table class="lista"><tbody>${r.auditoria.map(a => `<tr><td class="suave peq" style="white-space:nowrap">${dataHora(a.quando)}</td><td>${esc(a.usuario || "")}</td><td>${esc(a.acao)}</td><td class="peq suave">${esc(detalheAud(a.detalhe).slice(0, 220))}</td></tr>`).join("")}</tbody></table>` : '<p class="suave">Sem registros.</p>'}
  </div></section>`;
}

// o PDF só é carregado quando o servidor pede para vê-lo (botão ou origem de um campo)
function mostrarDocumento(abrir, rolar = true) {
  const vis = $("#visualizador"), b = $("#ver-doc");
  if (!vis) return;
  vis.hidden = !abrir;
  $(".resultado").classList.toggle("com-documento", abrir);
  b.setAttribute("aria-expanded", String(abrir));
  b.classList.toggle("ativo", abrir);
  $("span", b).textContent = abrir ? "Ocultar documento" : "Ver documento";
  const f = $("#pdf");
  if (abrir && !f.getAttribute("src")) f.src = `/api/analises/${ATUAL.id}/pdf#page=1&view=FitH`;
  if (abrir && rolar && window.matchMedia("(max-width: 1100px)").matches) vis.scrollIntoView({ block: "start" });
}
function irPagina(n, trecho, ato) {
  const f = $("#pdf");
  if (!f) return;
  const id = ATUAL.id;
  mostrarDocumento(true);
  f.src = "about:blank";
  setTimeout(() => (f.src = `/api/analises/${id}/pdf#page=${n}&view=FitH`), 30);
  const t = $("#trecho");
  if (!trecho) t.classList.add("oculto");
  else {
    t.innerHTML = `<span><b>Origem: ${esc(ato ? ato + ", " : "")}página ${n}</b> — “${esc(trecho)}”</span><button type="button" class="btn-ico" data-fechar title="Fechar" aria-label="Fechar trecho">${ic("fechar")}</button>`;
    t.classList.remove("oculto");
    $("[data-fechar]", t).onclick = () => t.classList.add("oculto");
  }
}

function ligarResultado(id, res) {
  const dados = $("#dados");
  dados.addEventListener("click", async e => {
    const f = e.target.closest(".fonte");
    if (f) { irPagina(f.dataset.pagina, f.dataset.trecho, f.dataset.ato); return; }
    const c = e.target.closest("[data-copiar]");
    if (c) { copiar(c.dataset.copiar); return; }
    const ed = e.target.closest("[data-editar]");
    if (ed) { editarInline(id, ed.closest(".val")); return; }
    const s = e.target.closest("[data-s]");
    if (s) { e.preventDefault(); irSecao(s.getAttribute("href")); }
  });
  // rola a seção para logo abaixo do cabeçalho fixo (altura medida, não suposta)
  const alturaTopo = () => $(".dados-topo", dados).offsetHeight;
  const irSecao = sel => {
    const alvo = $(sel);
    // em telas estreitas quem rola é a página inteira, não o painel de dados
    if (dados.scrollHeight <= dados.clientHeight) { alvo.scrollIntoView({ behavior: "smooth", block: "start" }); return; }
    const topo = alvo.getBoundingClientRect().top - dados.getBoundingClientRect().top + dados.scrollTop - alturaTopo() - 12;
    dados.scrollTo({ top: Math.max(0, topo), behavior: "smooth" });
  };
  $("#ver-doc").onclick = () => mostrarDocumento($("#visualizador").hidden);
  $("#fechar-doc").onclick = () => { mostrarDocumento(false); $("#ver-doc").focus(); };
  // menu "Mais ações"
  const bMais = $("#btn-mais"), pop = $("#menu-mais");
  const fecharMenu = () => { pop.classList.add("oculto"); bMais.setAttribute("aria-expanded", "false"); };
  bMais.onclick = e => { e.stopPropagation(); const abrir = pop.classList.contains("oculto"); pop.classList.toggle("oculto", !abrir); bMais.setAttribute("aria-expanded", String(abrir)); };
  pop.addEventListener("click", fecharMenu);
  // ouvintes globais: os da tela anterior são removidos para não acumularem
  if (window._sairResultado) window._sairResultado.abort();
  const ctl = window._sairResultado = new AbortController();
  document.addEventListener("click", e => { if (!e.target.closest(".menu-mais")) fecharMenu(); }, { signal: ctl.signal });
  document.addEventListener("keydown", e => { if (e.key === "Escape") fecharMenu(); }, { signal: ctl.signal });
  // aba ativa conforme a seção visível
  const abas = $$("#abas a");
  const secoes = $$(".secao[id]", dados);
  let quadro = 0;
  const marcarAba = () => {
    quadro = 0;
    const linha = dados.getBoundingClientRect().top + alturaTopo() + 24;
    let atual = secoes[0];
    for (const sec of secoes) if (sec.getBoundingClientRect().top <= linha) atual = sec;
    if (dados.scrollTop + dados.clientHeight >= dados.scrollHeight - 4) atual = secoes[secoes.length - 1];
    abas.forEach(a => a.classList.toggle("ativa", !!atual && a.getAttribute("href") === "#" + atual.id));
  };
  dados.addEventListener("scroll", () => { if (!quadro) quadro = requestAnimationFrame(marcarAba); }, { passive: true });
  marcarAba();
  $("#copiar-resumo").onclick = () => copiar(resumoTexto(res));
  $("#reproc").onclick = () => reprocessar(id);
  $("#excluir").onclick = async () => {
    const ok = await dialogo({ titulo: "Excluir análise", corpo: "<p>A análise e o PDF enviado serão removidos do servidor. Esta ação não pode ser desfeita.</p>", ok: "Excluir", perigo: true });
    if (!ok) return;
    try { await api(`/api/analises/${id}`, { method: "DELETE" }); }
    catch (e) { toast(e.message, true); return; }
    localStorage.removeItem("analiseAtual");
    toast("Análise excluída"); location.hash = "#/historico";
  };
  // conferência item a item, com a matrícula aberta ao lado; a confirmação final só libera com tudo marcado
  if ($("#conferir")) {
    const bConf = $("#conferir"), barra = $("#barra-conf"), chave = "conferencia:" + id;
    const estado = () => { try { return JSON.parse(localStorage.getItem(chave)) || null; } catch (_) { return null; } };
    const salvar = marcados => localStorage.setItem(chave, JSON.stringify({ marcados: [...marcados] }));
    let marcados = new Set(estado()?.marcados || []);
    // cada item é identificado pelo que está escrito nele: se o valor mudar (edição), volta a ficar pendente
    const itens = () => [
      ...$$(".secao .campo", dados).map(el => ({ el, alvo: $(".rot", el), nome: $(".rot span", el).textContent.trim(),
        chave: "c:" + ($(".val", el).dataset.caminho || $(".rot span", el).textContent.trim()) + ":" + hashTxt($(".val .conteudo", el)?.textContent || "") })),
      ...$$(".proprietario", dados).map(el => ({ el, alvo: $(".topo", el), nome: "proprietário " + ($(".nome", el).textContent.trim()),
        chave: "p:" + hashTxt($(".ident", el).textContent + $("dl", el).textContent + $(".pct", el).textContent) })),
      ...$$(".pendencia", dados).map(el => ({ el, alvo: el, nome: "pendência", chave: "e:" + hashTxt(el.textContent) })),
    ];
    let lista = [];
    const atualizar = () => {
      let n = 0;
      for (const it of lista) {
        const ok = marcados.has(it.chave);
        n += ok;
        it.el.classList.toggle("item-ok", ok);
        it.botao.setAttribute("aria-pressed", String(ok));
        it.botao.title = ok ? "Conferido — clique para desmarcar" : "Marcar como conferido";
      }
      const total = lista.length, falta = total - n;
      $("#bc-contagem").textContent = `${n} de ${total} ${total === 1 ? "item conferido" : "itens conferidos"}`;
      $("#bc-progresso").style.width = total ? (100 * n / total) + "%" : "0";
      const bFim = $("#concluir-conf");
      bFim.disabled = falta > 0;
      bFim.title = falta ? `Falta${falta > 1 ? "m" : ""} ${falta} ${falta > 1 ? "itens" : "item"} para conferir` : "";
      $("#proximo-conf").disabled = falta === 0;
      return { n, total };
    };
    const modoConferencia = (ligar, retomar = false) => {
      barra.hidden = !ligar;
      $(".resultado").classList.toggle("conferindo", ligar);
      bConf.hidden = ligar;
      $$(".chk-item", dados).forEach(b => b.remove());
      $$(".item-ok", dados).forEach(el => el.classList.remove("item-ok"));
      lista = [];
      if (!ligar) { localStorage.removeItem(chave); marcados = new Set(); return; }
      lista = itens();
      for (const it of lista) {
        it.botao = document.createElement("button");
        it.botao.type = "button";
        it.botao.className = "chk-item";
        it.botao.dataset.chave = it.chave;
        it.botao.setAttribute("aria-label", "Conferido: " + it.nome);
        it.botao.innerHTML = ic("ok");
        it.alvo.prepend(it.botao);
      }
      salvar(marcados);
      atualizar();
      mostrarDocumento(true, !retomar);
    };
    dados.addEventListener("click", e => {
      const b = e.target.closest(".chk-item");
      if (!b) return;
      e.stopPropagation();
      marcados.has(b.dataset.chave) ? marcados.delete(b.dataset.chave) : marcados.add(b.dataset.chave);
      salvar(marcados);
      atualizar();
    }, true);
    $("#proximo-conf").onclick = () => {
      const it = lista.find(x => !marcados.has(x.chave));
      if (!it) return;
      const sec = it.el.closest(".secao");
      if (sec) irSecao("#" + sec.id);
      setTimeout(() => {
        it.el.scrollIntoView({ block: "center" });
        it.botao.focus({ preventScroll: true });
        it.el.classList.add("item-foco");
        setTimeout(() => it.el.classList.remove("item-foco"), 1600);
      }, 0);
    };
    bConf.onclick = async () => { if (await exigirUsuario()) { modoConferencia(true); $("#proximo-conf").focus({ preventScroll: true }); } };
    $("#cancelar-conf").onclick = () => { modoConferencia(false); bConf.focus(); };
    $("#concluir-conf").onclick = async () => {
      const { n, total } = atualizar();
      if (n < total) return;
      if (await registrarConferencia(id, res, { conferidos: n, total })) localStorage.removeItem(chave);
    };
    // conferência em andamento (ex.: depois de editar um campo) continua de onde parou
    if (estado()) modoConferencia(true, true);
  } else localStorage.removeItem("conferencia:" + id);
  if ($("#reabrir")) $("#reabrir").onclick = async () => {
    if (!(await exigirUsuario())) return;
    const ok = await dialogo({ titulo: "Reabrir conferência", corpo: "<p>A análise volta para <b>Aguardando conferência</b> e não deve ser usada no cadastro até nova conferência.</p>", ok: "Reabrir" });
    if (!ok) return;
    try { await api(`/api/analises/${id}/conferencia`, { method: "POST", json: { status: "pendente", observacao: "Reaberta para revisão" } }); toast("Conferência reaberta"); navegar(); }
    catch (e) { toast(e.message, true); }
  };
  $("#editar-props").onclick = () => editarProprietarios(id, res);
}

async function editarInline(id, val) {
  if (!(await exigirUsuario())) return;
  const caminho = val.dataset.caminho;
  const atual = $(".conteudo", val).childNodes[0]?.textContent?.trim() || "";
  const antes = val.innerHTML;
  const v = $(".conteudo .nl", val) ? "" : atual;
  val.innerHTML = `<form class="edit-inline"><input value="${esc(v)}" aria-label="Novo valor"><button class="btn primario">Salvar</button><button type="button" class="btn" data-cancelar>Cancelar</button></form>`;
  const inp = $("input", val);
  inp.focus(); inp.select();
  $("[data-cancelar]", val).onclick = () => (val.innerHTML = antes);
  $("form", val).onsubmit = async ev => {
    ev.preventDefault();
    let valor = inp.value.trim();
    if (/^imovel\.(terreno\.(area|medidas\.\w+\.medida)|edificacoes\.area_construida)$/.test(caminho) && valor) {
      const n = Number(valor.replace(/\./g, "").replace(",", "."));
      if (Number.isNaN(n)) { toast("Informe um número (ex.: 360,00)", true); return; }
      valor = n;
    }
    try {
      await api(`/api/analises/${id}/campo`, { method: "PATCH", json: { caminho, valor: valor === "" ? null : valor } });
      toast("Campo atualizado"); navegar();
    } catch (e) { toast(e.message, true); }
  };
}

async function editarProprietarios(id, res) {
  if (!(await exigirUsuario())) return;
  const corpo = $("#props-corpo");
  const linhas = res.proprietarios.atuais.map(p => ({ ...p }));
  const regimes = ["", "Comunhão parcial de bens", "Comunhão universal de bens", "Separação total de bens", "Separação obrigatória de bens", "Participação final nos aquestos"];
  const render = () => {
    corpo.innerHTML = `<div class="aviso alerta" style="margin-bottom:12px">${ic("alerta")}<span>Edite somente com base no documento. As alterações ficam registradas com seu nome e anulam conferência anterior.</span></div>
      <div class="tabela-wrap"><table class="lista tabela-edicao"><thead><tr><th>Nome</th><th>CPF/CNPJ</th><th>%</th><th>Cônjuge</th><th>Regime</th><th>Ato</th><th>Data</th><th></th></tr></thead><tbody>
      ${linhas.map((p, i) => `<tr data-i="${i}">
        <td style="min-width:200px"><input data-k="nome" value="${esc(p.nome || "")}" aria-label="Nome"></td>
        <td style="min-width:150px"><input data-k="documento" value="${esc(p.documento || "")}" aria-label="CPF ou CNPJ"></td>
        <td style="width:80px"><input data-k="percentual" inputmode="decimal" value="${p.percentual != null ? String(p.percentual).replace(".", ",") : ""}" aria-label="Percentual"></td>
        <td style="min-width:150px"><input data-k="conjuge" value="${esc(p.conjuge || "")}" aria-label="Cônjuge"></td>
        <td style="min-width:170px"><select data-k="regime" aria-label="Regime de bens">${regimes.map(r => `<option value="${esc(r)}" ${r === (p.regime || "") ? "selected" : ""}>${esc(r || "—")}</option>`).join("")}</select></td>
        <td style="width:80px"><input data-k="ato_aquisicao" value="${esc(p.ato_aquisicao || "")}" aria-label="Ato de aquisição"></td>
        <td style="width:150px"><input data-k="data_aquisicao" type="date" value="${esc((p.data_aquisicao || "").slice(0, 10))}" aria-label="Data de aquisição"></td>
        <td style="width:40px"><button type="button" class="btn-ico perigo" data-rem="${i}" title="Remover" aria-label="Remover proprietário">${ICO.lixo}</button></td></tr>`).join("")}
      </tbody></table></div>
      <div class="rodape-edicao"><button type="button" class="btn pequeno" id="add">${ic("mais")}Adicionar proprietário</button><span id="soma-ed" class="suave"></span>
        <span class="espaco"></span><button type="button" class="btn" id="cancel">Cancelar</button><button type="button" class="btn primario" id="salvar">Salvar proprietários</button></div>`;
    const somar = () => {
      const v = linhas.map(p => p.percentual === "" || p.percentual == null ? null : Number(String(p.percentual).replace(",", ".")));
      $("#soma-ed").textContent = v.some(x => x === null || Number.isNaN(x)) ? "Soma: não verificável" : "Soma: " + pctFmt(v.reduce((a, b) => a + b, 0));
    };
    $$("tr[data-i] [data-k]", corpo).forEach(inp => (inp.oninput = () => {
      const i = +inp.closest("tr").dataset.i; linhas[i][inp.dataset.k] = inp.value; somar();
    }));
    $$("[data-rem]", corpo).forEach(b => (b.onclick = () => { linhas.splice(+b.dataset.rem, 1); render(); }));
    $("#add").onclick = () => { linhas.push({ nome: "", obs: ["Incluído manualmente."] }); render(); };
    $("#cancel").onclick = () => navegar();
    $("#salvar").onclick = async () => {
      if (linhas.some(p => !(p.nome || "").trim())) { toast("Preencha o nome de todos os proprietários ou remova a linha vazia.", true); return; }
      const envio = linhas.map(p => ({ ...p, percentual: p.percentual === "" || p.percentual == null ? null : String(p.percentual).replace(",", "."),
        regime: p.regime || null, data_aquisicao: p.data_aquisicao || null }));
      try { await api(`/api/analises/${id}/proprietarios`, { method: "PUT", json: { atuais: envio } }); toast("Proprietários atualizados"); navegar(); }
      catch (e) { toast(e.message, true); }
    };
    somar();
  };
  render();
}

async function registrarConferencia(id, res, itens) {
  if (!(await exigirUsuario())) return false;
  const soma = res.proprietarios.soma_percentual;
  const somaOk = soma !== null && soma !== undefined && Math.abs(soma - 100) < 0.01;
  const nErro = (res.pendencias || []).filter(p => p.nivel === "erro").length;
  const r = await dialogo({
    titulo: "Registrar conferência",
    corpo: `<div class="conf-resumo">${ic("ok")}<span><b>${itens.conferidos} de ${itens.total} itens</b> marcados como conferidos com a matrícula original por <b>${esc(usuario())}</b>.</span></div>
      ${nErro ? `<div class="aviso erro">${ic("alerta")}<span>Há ${nErro} pendência(s) crítica(s). Registre na observação como foram resolvidas.</span></div>` : ""}
      ${!somaOk ? `<div class="aviso alerta">${ic("alerta")}<span>A soma dos percentuais não é 100% ou não é verificável. Justifique na observação.</span></div>` : ""}
      <label class="chk"><input type="checkbox" name="c1" required> Confirmo que os dados conferem com a matrícula e podem ser usados no cadastro.</label>
      <label class="rotulo-campo" for="dlg-obs">Observação ${somaOk ? '<span class="suave" style="font-weight:400">(opcional)</span>' : "(obrigatória)"}</label><textarea id="dlg-obs" name="obs" rows="3" placeholder="Registre aqui o que foi ajustado ou a justificativa"></textarea>`,
    ok: "Registrar conferência",
    validar: d => (!d.c1 ? "Marque a confirmação para registrar a conferência."
      : !somaOk && !d.obs.trim() ? "Informe a justificativa na observação." : null),
  });
  if (!r) return false;
  try {
    await api(`/api/analises/${id}/conferencia`, { method: "POST", json: { status: "conferido", observacao: r.obs || null, itens_conferidos: itens.conferidos, itens_total: itens.total } });
    localStorage.removeItem("conferencia:" + id);
    toast("Conferência registrada"); navegar(); return true;
  } catch (e) { toast(e.message, true); return false; }
}

async function reprocessar(id) {
  const ok = await dialogo({ titulo: "Reprocessar documento", corpo: "<p>O PDF será lido novamente. Edições manuais e a conferência desta análise serão substituídas pela nova leitura (o histórico é mantido).</p>", ok: "Reprocessar" });
  if (!ok) return;
  try { await api(`/api/analises/${id}/reprocessar`, { method: "POST" }); navegar(); }
  catch (e) { toast(e.message, true); }
}

function resumoTexto(res) {
  const i = res.imovel.identificacao, t = res.imovel.terreno, e = res.imovel.edificacoes;
  const v = (c, s = "") => valorTxt(c, s) ?? "Não localizado";
  const linhas = [
    `Matrícula: ${v(i.matricula)}`, `Inscrição imobiliária: ${v(i.inscricao_imobiliaria)}`, `Endereço: ${v(i.endereco)}`, `Bairro: ${v(i.bairro)}`,
    `Lote/Quadra/Loteamento: ${v(i.lote)} / ${v(i.quadra)} / ${v(i.loteamento)}`, `Área do terreno: ${v(t.area, " m²")}`, `Área construída: ${v(e.area_construida, " m²")}`,
    `Proprietários atuais:`,
    ...res.proprietarios.atuais.map(p => `  - ${p.nome || "?"} (${p.documento || "doc. não localizado"}) — ${p.percentual != null ? pctFmt(p.percentual) : "percentual não declarado"}${p.conjuge ? ` — cônjuge: ${p.conjuge}${p.regime ? " (" + p.regime + ")" : ""}` : ""} — ${p.ato_aquisicao || ""} ${dataBr(p.data_aquisicao) || ""}`),
    `Conferência: ${res.conferencia.status === "conferido" ? "conferido por " + res.conferencia.por : "PENDENTE"}`,
  ];
  return linhas.join("\n");
}

/* ------------------------------------------------------------ CROQUI */
function croquiSVG(cr, mat) {
  const W = 1000, H = 680, m = 0.2;
  const pts = cr.vertices.map(v => [v.x, v.y]);
  const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
  const minx = Math.min(...xs), maxx = Math.max(...xs), miny = Math.min(...ys), maxy = Math.max(...ys);
  const dx = Math.max(maxx - minx, 0.01), dy = Math.max(maxy - miny, 0.01);
  const k = Math.min(W * (1 - 2 * m) / dx, (H - 60) * (1 - 2 * m) / dy);
  const cx = (minx + maxx) / 2, cy = (miny + maxy) / 2;
  const T = p => [W / 2 + (p[0] - cx) * k, (H - 40) / 2 - (p[1] - cy) * k];
  const tp = pts.map(T);
  const gx = tp.reduce((a, p) => a + p[0], 0) / tp.length, gy = tp.reduce((a, p) => a + p[1], 0) / tp.length;
  const f = n => Number(n).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  let s = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" class="croqui-svg" font-family="Inter, Segoe UI, Arial, sans-serif">
    <rect width="${W}" height="${H}" fill="#fff"/>
    <defs><pattern id="grade" width="20" height="20" patternUnits="userSpaceOnUse"><path d="M20 0H0V20" fill="none" stroke="#f0ede6" stroke-width="1"/></pattern></defs>
    <rect width="${W}" height="${H - 40}" fill="url(#grade)"/>
    <polygon points="${tp.map(p => p.join(",")).join(" ")}" fill="#e6f1f9" stroke="#0072bc" stroke-width="2.2" stroke-linejoin="round"/>`;
  cr.lados.forEach(l => {
    const a = tp[l.de], b = tp[l.para];
    const mx = (a[0] + b[0]) / 2, my = (a[1] + b[1]) / 2;
    let ex = b[0] - a[0], ey = b[1] - a[1];
    const n = Math.hypot(ex, ey) || 1;
    let nx = -ey / n, ny = ex / n;
    if ((mx + nx - gx) ** 2 + (my + ny - gy) ** 2 < (mx - nx - gx) ** 2 + (my - ny - gy) ** 2) { nx = -nx; ny = -ny; }
    let ang = Math.atan2(ey, ex) * 180 / Math.PI;
    if (ang > 90 || ang < -90) ang += 180;
    const lx = mx + nx * 20, ly = my + ny * 20, cx2 = mx + nx * 42, cy2 = my + ny * 42;
    s += `<text x="${lx}" y="${ly}" transform="rotate(${ang} ${lx} ${ly})" text-anchor="middle" dominant-baseline="middle" font-size="19" font-weight="600" fill="#1f2933">${f(l.distancia)} m</text>`;
    if (l.confrontante) {
      const txt = l.confrontante.length > 52 ? l.confrontante.slice(0, 50) + "…" : l.confrontante;
      s += `<text x="${cx2}" y="${cy2}" transform="rotate(${ang} ${cx2} ${cy2})" text-anchor="middle" dominant-baseline="middle" font-size="15" fill="#5a6470">${esc(txt)}</text>`;
    }
  });
  cr.vertices.forEach((v, i) => {
    const p = tp[i];
    const vx = p[0] - gx, vy = p[1] - gy, nv = Math.hypot(vx, vy) || 1;
    s += `<circle cx="${p[0]}" cy="${p[1]}" r="4.5" fill="#0072bc"/><text x="${p[0] + vx / nv * 18}" y="${p[1] + vy / nv * 18}" text-anchor="middle" dominant-baseline="middle" font-size="18" font-weight="700" fill="#c8441c">${esc(v.id)}</text>`;
  });
  if (cr.orientacao === "norte_quadricula" || cr.orientacao === "azimutes_do_memorial") {
    s += `<g transform="translate(${W - 50} 30)"><path d="M0 0 L-11 44 L0 34 L11 44 Z" fill="#1f2933"/><text x="0" y="-6" text-anchor="middle" font-size="16" font-weight="700">N</text>
      <text x="0" y="60" text-anchor="middle" font-size="10" fill="#5a6470">${cr.orientacao === "norte_quadricula" ? "quadrícula UTM" : "azimutes"}</text></g>`;
  } else {
    s += `<text x="${W - 16}" y="24" text-anchor="end" font-size="12" fill="#a14a00">Orientação ao norte não determinada</text>`;
  }
  // escala gráfica
  const largura = W / k, alvo = largura / 5, p10 = Math.pow(10, Math.floor(Math.log10(alvo)));
  const L = [1, 2, 5, 10].map(x => x * p10).find(x => x >= alvo) || 10 * p10;
  const lp = L * k, bx = 24, by = H - 66;
  for (let i = 0; i < 4; i++) s += `<rect x="${bx + i * lp / 4}" y="${by}" width="${lp / 4}" height="7" fill="${i % 2 ? "#fff" : "#1f2933"}" stroke="#1f2933"/>`;
  s += `<text x="${bx}" y="${by - 6}" font-size="11">0</text><text x="${bx + lp}" y="${by - 6}" font-size="11" text-anchor="middle">${L >= 1 ? L.toLocaleString("pt-BR") : f(L)} m</text>`;
  s += `<rect x="0" y="${H - 40}" width="${W}" height="40" fill="#0072bc"/>${["#ffcb04", "#f15a30", "#00a77e", "#00aeef"].map((c, i) => `<rect x="${i * W / 4}" y="${H - 44}" width="${W / 4}" height="4" fill="${c}"/>`).join("")}
    <text x="16" y="${H - 15}" font-size="14" font-weight="700" fill="#fff">Matrícula nº ${esc(mat || "—")}</text>
    <text x="${W - 16}" y="${H - 15}" font-size="12.5" fill="#fff0d9" text-anchor="end">Área calculada ${f(cr.area_calculada)} m² · registrada ${cr.area_registrada ? f(cr.area_registrada) + " m²" : "não localizada"}${cr.diferenca_area_pct != null ? ` · dif. ${cr.diferenca_area_pct > 0 ? "+" : ""}${f(cr.diferenca_area_pct)}%` : ""}${cr.sistema.datum_nome ? " · " + esc(cr.sistema.datum_nome) + (cr.sistema.fuso ? " UTM " + cr.sistema.fuso + "S" : "") : ""}</text>
    <text x="${W / 2}" y="${H - 52}" font-size="11" fill="#a14a00" text-anchor="middle">Representação para conferência cadastral — não substitui levantamento topográfico oficial.</text></svg>`;
  return s;
}

function baixar(blob, nome) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = nome; document.body.appendChild(a); a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
}
function exportarPNG(svg, nome) {
  const img = new Image();
  const url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml;charset=utf-8" }));
  img.onload = () => {
    const c = document.createElement("canvas"); c.width = 2000; c.height = 1360;
    const ctx = c.getContext("2d"); ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, c.width, c.height);
    ctx.drawImage(img, 0, 0, c.width, c.height); URL.revokeObjectURL(url);
    c.toBlob(b => baixar(b, nome), "image/png");
  };
  img.src = url;
}

async function paginaCroqui(id) {
  const r = await api(`/api/analises/${id}`);
  if (r.status !== "concluida") { location.hash = `#/analise/${id}`; return; }
  const res = r.resultado, cr = res.croqui, mat = res.imovel.identificacao.matricula.valor;
  const s = cr.sistema;
  const nomeBase = `croqui_matricula_${String(mat || id).replace(/\D/g, "")}`;
  const sel = (v, atual) => `<option value="${v[0]}" ${v[0] === atual ? "selected" : ""}>${v[1]}</option>`;
  const datums = [["", "— não identificado —"], ["SIRGAS2000", "SIRGAS 2000"], ["SAD69", "SAD 69"], ["WGS84", "WGS 84"], ["CORREGO_ALEGRE", "Córrego Alegre"]];
  app.innerHTML = `<div class="pagina">
    <a class="voltar" href="#/analise/${id}">${ic("voltar")}Resultado da análise nº ${id}</a>
    <div class="cabecalho"><div><h1>Croqui e mapa</h1>
      <div class="sub">Matrícula ${esc(mat || "não identificada")}${res.imovel.identificacao.endereco.valor ? " · " + esc(res.imovel.identificacao.endereco.valor) : ""}</div></div>
      <div class="acoes">${cr.possivel ? `<span class="suave peq">Exportar</span><div class="grupo-exportar">
        <a class="btn" href="/api/analises/${id}/croqui.pdf">${ic("baixar")}PDF</a><button class="btn" id="png">PNG</button><button class="btn" id="svg">SVG</button>
        ${cr.georreferenciado ? `<a class="btn" href="/api/analises/${id}/croqui.kml">KML</a><a class="btn" href="/api/analises/${id}/croqui.geojson">GeoJSON</a>` : ""}</div>` : ""}</div></div>
    ${!cr.possivel ? `<div class="aviso info espaco">${ic("info")}<span><b>Não foi possível gerar o croqui.</b> ${esc(cr.motivo || "")}<br><span class="peq">O sistema não completa coordenadas, medidas ou ângulos ausentes. Se a matrícula tiver medidas que não foram lidas corretamente, corrija-as na aba Terreno do resultado.</span></span></div>` : ""}
    ${cr.possivel ? `<div class="croqui-layout">
      <section class="painel"><div class="metricas">
          <div><div class="v">${num(cr.area_calculada)} m²</div><div class="r">Área calculada</div></div>
          <div><div class="v">${cr.area_registrada ? num(cr.area_registrada) + " m²" : "—"}</div><div class="r">Área registrada</div></div>
          <div><div class="v" style="color:${cr.diferenca_area_pct == null ? "inherit" : Math.abs(cr.diferenca_area_pct) > 5 ? "var(--cor-erro)" : Math.abs(cr.diferenca_area_pct) > 1 ? "var(--cor-alerta)" : "var(--cor-ok)"}">${cr.diferenca_area != null ? num(cr.diferenca_area) + " m²" : "—"}</div><div class="r">Diferença ${cr.diferenca_area_pct != null ? "(" + num(cr.diferenca_area_pct) + "%)" : ""}</div></div>
          <div><div class="v">${num(cr.perimetro)} m</div><div class="r">Perímetro${cr.fechamento ? ` · fechamento ${num(cr.fechamento.erro_linear, 3)} m (${esc(cr.fechamento.precisao)})` : ""}</div></div></div>
        <div id="svg-area">${croquiSVG(cr, mat)}</div>
        <div class="legenda-croqui">Representação para conferência cadastral, gerada a partir das informações da matrícula. Não substitui levantamento topográfico oficial.</div></section>
      <section class="painel"><header><h2>${ic("pin")}Localização</h2>
          <span class="peq suave">${cr.georreferenciado ? `${esc(s.datum_nome)} · fuso ${s.fuso}S · EPSG:${s.epsg}${s.precisao_datum ? " · conversão " + esc(s.precisao_datum) : ""}` : "Imóvel não posicionado"}</span></header>
        ${cr.georreferenciado && STATUS?.mapa?.habilitado ? '<div id="mapa"></div>' : `<div class="corpo"><div class="aviso ${cr.metodo === "medidas_retangulo" || (cr.metodo === "memorial_azimutes" && !cr.vertices.some(v => v.lat)) ? "info" : "alerta"}">
          ${cr.metodo === "medidas_retangulo" || cr.metodo === "memorial_azimutes" && !cr.coordenadas_encontradas ? "A matrícula não traz coordenadas: o imóvel não pode ser posicionado no mapa sem levantamento." : !STATUS?.mapa?.habilitado ? "Mapa desabilitado na configuração do servidor." : "Há coordenadas, mas o sistema de referência (datum/fuso) não foi identificado no documento. Informe-o abaixo, com base na matrícula ou no memorial, para posicionar o imóvel."}</div></div>`}
        <div class="corpo ${cr.coordenadas_encontradas ? "" : "oculto"}" style="border-top:1px solid var(--cor-linha)">
          <h3 style="margin-top:4px">Sistema de referência</h3>
          <div class="form-linha">
            <label>Datum<select id="datum">${datums.map(d => sel(d, s.datum || "")).join("")}</select></label>
            <label>Fuso UTM (S)<input id="fuso" type="number" min="18" max="25" value="${s.fuso || ""}" placeholder="22" style="width:90px"></label>
            <button class="btn" id="aplicar-sis">Aplicar</button>
            ${s.origem === "informado_pelo_usuario" ? '<button class="btn" id="limpar-sis">Usar o do documento</button>' : ""}
          </div>
          <p class="peq suave" style="margin-bottom:0">Origem: ${s.origem === "informado_pelo_usuario" ? "<b>informado pelo usuário</b> (registrado no histórico)" : "documento"}${s.fonte_datum ? ` · ${fonteTexto(s.fonte_datum)}` : ""}. Porto Belo está no fuso 22 (meridiano central 51° W).</p>
        </div></section></div>` : ""}
    ${(cr.alertas || []).length ? `<section class="painel" style="margin-top:16px"><header><h2>Validações da geometria</h2></header><div class="corpo">
      ${cr.alertas.map(a => `<div class="pendencia"><span class="selo ${a.nivel}">${{ erro: "Crítica", alerta: "Alerta", info: "Info" }[a.nivel]}</span><span>${esc(a.mensagem)}</span><span></span></div>`).join("")}</div></section>` : ""}
  </div>`;
  if (!cr.possivel) return;
  const svg = () => $("#svg-area").innerHTML;
  $("#png").onclick = () => exportarPNG(svg(), nomeBase + ".png");
  $("#svg").onclick = () => baixar(new Blob([svg()], { type: "image/svg+xml" }), nomeBase + ".svg");
  $("#aplicar-sis").onclick = async () => {
    if (!(await exigirUsuario())) return;
    const datum = $("#datum").value || null, fuso = $("#fuso").value ? +$("#fuso").value : null;
    if (datum && !fuso && cr.metodo !== "coordenadas_geograficas") { toast("Informe também o fuso UTM.", true); return; }
    try { await api(`/api/analises/${id}/croqui/sistema`, { method: "POST", json: { datum, fuso } }); toast("Sistema de referência aplicado"); navegar(); }
    catch (e) { toast(e.message, true); }
  };
  if ($("#limpar-sis")) $("#limpar-sis").onclick = async () => { await api(`/api/analises/${id}/croqui/sistema`, { method: "POST", json: {} }); navegar(); };
  if (cr.georreferenciado && $("#mapa")) montarMapa(cr);
}
function fonteTexto(f) { return `p. ${f.pagina}: “${esc((f.trecho || "").slice(0, 80))}”`; }

function montarMapa(cr) {
  const sat = L.tileLayer(STATUS.mapa.satelite, { maxZoom: 21, maxNativeZoom: 18, attribution: "Imagens: Esri, Maxar, Earthstar Geographics" });
  const ruas = L.tileLayer(STATUS.mapa.ruas, { maxZoom: 21, maxNativeZoom: 19, attribution: "© colaboradores do OpenStreetMap" });
  mapa = L.map("mapa", { layers: [sat], zoomControl: true });
  L.control.layers({ "Satélite": sat, "Ruas": ruas }, null, { position: "topright" }).addTo(mapa);
  L.control.scale({ imperial: false }).addTo(mapa);
  const ll = cr.vertices.map(v => [v.lat, v.lon]);
  const pol = L.polygon(ll, { color: "#ffcb04", weight: 3, fillColor: "#ffcb04", fillOpacity: 0.15 }).addTo(mapa);
  cr.vertices.forEach((v, i) => {
    L.circleMarker([v.lat, v.lon], { radius: 5, color: "#0072bc", fillColor: "#fff", fillOpacity: 1, weight: 2 })
      .bindTooltip(`${v.id}`, { permanent: true, direction: "top", className: "rot-vertice" })
      .bindPopup(`<b>${esc(v.id)}</b><br>E ${num(v.x, 3)} · N ${num(v.y, 3)}<br>${v.lat.toFixed(7)}, ${v.lon.toFixed(7)}<br>${esc(cr.lados[i].confrontante || "")}`)
      .addTo(mapa);
  });
  mapa.fitBounds(pol.getBounds(), { padding: [40, 40], maxZoom: 19 });
}

/* ------------------------------------------------------------ início */
mostrarUsuario();
iniciarNatal();
carregarStatus().then(navegar);
setInterval(carregarStatus, 30000);

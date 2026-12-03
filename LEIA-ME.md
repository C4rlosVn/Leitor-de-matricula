# Sistema de Análise de Matrículas — Cadastro Imobiliário de Porto Belo/SC

Sistema web interno que lê matrículas imobiliárias em PDF (com texto ou digitalizadas), interpreta a abertura, os
registros (R‑n) e as averbações (AV‑n) e apresenta, com a origem de cada informação, os dados para atualização cadastral:
identificação do imóvel, proprietários atuais e percentuais, terreno, edificações, coordenadas, confrontantes e croqui.

A proposta técnica e a estimativa de custos estão em [PROPOSTA_TECNICA.md](PROPOSTA_TECNICA.md).

## Instalação (servidor Windows)

1. Instale o **Python 3.12** (python.org) marcando "Add python.exe to PATH".
2. Instale o **Tesseract OCR** com o idioma português (necessário para matrículas digitalizadas):
   - Instalador da UB Mannheim (github.com/UB-Mannheim/tesseract/wiki), marcando *Portuguese* em "Additional language data";
   - ou, como administrador: `winget install UB-Mannheim.TesseractOCR` e depois copie `por.traineddata`
     (github.com/tesseract-ocr/tessdata_best) para `C:\Program Files\Tesseract-OCR\tessdata`;
   - sem acesso de administrador para copiar o idioma: coloque `por.traineddata` em `ocr\tessdata\` dentro da pasta do
     sistema (ou aponte outra pasta em `OCR_TESSDATA` no `config.env`).
   - O Painel indica se o OCR está pronto e, se não estiver, o motivo (programa ausente ou idioma faltando).
3. Copie esta pasta para o servidor (ex.: `D:\sistemas\matriculas`).
4. Copie `config.env.exemplo` para `config.env` e ajuste (para acesso pela rede: `HOST=0.0.0.0`).
5. Execute `iniciar.bat`. Na primeira vez ele cria o ambiente e instala as dependências.
6. Acesse `http://<servidor>:8040`.

Para rodar como serviço do Windows, use o NSSM (`nssm install Matriculas "D:\sistemas\matriculas\.venv\Scripts\python.exe" -m app`,
com diretório de início na pasta do sistema).

## Instalação (servidor Linux)

```
sudo apt install python3-venv tesseract-ocr tesseract-ocr-por fonts-dejavu
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m app
```

Crie uma unidade systemd para iniciar automaticamente. Publique atrás de um proxy (nginx/IIS) apenas na rede interna.

## Uso

1. **Nova análise**: envie um ou vários PDFs. Cada página com texto é lida diretamente; páginas digitalizadas passam por OCR.
2. **Resultado**: o PDF original fica ao lado dos dados. Cada valor tem um selo de origem (ex.: `R-4 · p.2`); clique para ir à página e ver o trecho.
   Campos podem ser copiados e editados (toda edição fica no histórico com o nome do servidor).
3. **Croqui e mapa**: polígono com vértices, medidas, confrontantes, norte e escala; mapa com satélite quando houver coordenadas
   com sistema de referência. Exporta PDF, PNG, SVG, KML e GeoJSON.
4. **Registrar conferência**: obrigatória antes de usar os dados no cadastro oficial. Qualquer edição posterior anula a conferência.

## Como o sistema decide (e quando não decide)

- **Nunca preenche lacunas.** O que não está no documento aparece como *Não localizado*.
- **Proprietários atuais**: aplica os atos em ordem de lançamento: compra e venda, doação, partilha/inventário, adjudicação,
  arrematação, frações ideais, usufruto (reserva, instituição, extinção), alienação fiduciária e consolidação, cancelamentos.
  Cônjuges, anuentes, usufrutuários, credores e antigos titulares não entram como proprietários.
- **Percentuais**: só são exibidos quando declarados no ato, quando resultam de conta direta sobre frações declaradas, ou quando há
  um único titular. Sem base documental, o percentual fica *não declarado* e a soma é marcada como não verificável.
- **Croqui**: gerado a partir de (1) coordenadas UTM, (2) coordenadas geográficas, (3) memorial com azimutes/rumos e distâncias, ou
  (4) medidas lineares **somente** quando formam um retângulo confirmado pela área registrada. Fora disso, informa que não é possível.
- **Sistema de referência**: SIRGAS 2000, SAD 69, Córrego Alegre e WGS 84, com fuso UTM. Sem datum identificado, o croqui é desenhado
  mas o imóvel só vai ao mapa se o servidor informar o sistema (fica registrado como *informado pelo usuário*).
- **Validações**: soma de percentuais, CPF/CNPJ com dígito verificador, fechamento do polígono, autointerseção,
  diferença entre área calculada e registrada (alerta acima de 1%, crítica acima de 5%), vértices fora do município.

## Matrículas digitalizadas (OCR)

- PDFs do **RI Digital** e similares trazem a folha escaneada com uma linha de texto sobreposta ("Visualização
  disponibilizada pelo RI Digital…"). Essa marca é descartada e a página vai para o OCR.
- Antes do OCR a imagem é binarizada (`OCR_LIMIAR=150`), o que remove fundo amarelado e manchas de carimbo; em teste
  com matrícula real datilografada, dobrou a leitura correta dos rótulos dos atos.
- O interpretador tolera defeitos típicos de OCR: rótulos truncados ("MOUIRENTE", "RANSMITENTSZS"), cabeçalho de ato sem o
  "R" (reconstruído pela numeração e sinalizado), "s/m" (sua mulher), CPF com um caractere trocado (aceito só se uma única
  correção passar no dígito verificador), nomes com pequenas diferenças entre atos e anuentes citados no texto.
- O número da matrícula lido na abertura é conferido com o CNM e com o sufixo dos atos; se divergir, o do CNM é adotado e o
  campo fica marcado como duvidoso.
- Tudo que foi reconstruído aparece como alerta para a conferência humana.

## IA opcional (segunda leitura)

Desativada por padrão. Com `IA_PROVEDOR=ollama` (local) ou `anthropic` (externo, com `PERMITIR_ENVIO_EXTERNO=1`, chave
`ANTHROPIC_API_KEY` e autorização na tela), a IA lê o texto de forma independente. Cada valor que ela devolve precisa trazer o trecho
literal do documento; o sistema confere se o trecho existe e descarta o que não existir. Divergências entre IA e regras viram pendências.
No envio externo, CPF/CNPJ são mascarados e só o texto é enviado (nunca o PDF).

## Integração

API documentada em `http://<servidor>:8040/docs`. Para os sistemas de logradouros e vistorias:

- `GET /api/integracao/matricula/{numero}`: resumo da análise mais recente (situação de conferência, endereço, áreas, proprietários, link do GeoJSON).
- `GET /api/analises/{id}/croqui.geojson`: polígono em WGS 84.

## Testes

```
python -m tests.gerar_matriculas_teste       # gera PDFs fictícios em tests/fixtures
python -m unittest discover -s tests -t .    # 22 testes do motor de interpretação
```

## Identidade visual

Aplicada conforme o manual "Identidade Visual" do Governo de Porto Belo:

| Cor | CMYK (manual) | Tela | Uso no sistema |
|---|---|---|---|
| Mar | C100 M50 Y0 K0 | `#0072BC` | menu lateral, botões, cabeçalho dos PDFs, polígono do croqui |
| Sol | C0 M20 Y100 K0 | `#FFCB04` | item ativo do menu, foco, polígono sobre o satélite |
| Cultura | C0 M80 Y90 K0 | `#F15A30` | faixa da marca; rótulos dos vértices (escurecido `#C8441C`) |
| Natureza | C100 M0 Y70 K0 | `#00A77E` | faixa da marca; estado "conferido" (escurecido `#00785B`) |
| Pesca | C70 M0 Y15 K0 | `#00BFD7` | faixa da marca no croqui |
| Areia | C0 M5 Y15 K0 | `#FFF0D9` | marca e textos sobre o azul; fundo da página (diluído) |

- Tokens em `web/app.css` (`--pb-*`, `--mar-*` e os papéis `--primaria`, `--perigo` etc.) e em `app/exports.py` (`PB_*`, `COR_*`, função `_cabecalho`).
- Artes em `web/marca/`: marca "Porto Belo" horizontal e empilhada (Areia e Mar, fundo transparente), selo
  "Governo de Porto Belo" (branco e Mar) e o ícone da aba. Foram recortadas do PDF do manual; se a Comunicação fornecer
  os arquivos vetoriais (SVG/PDF), basta substituir mantendo os nomes.
- Interface no mesmo padrão do **Portal de Logradouros** (github.com/C4rlosVn/logradourospb): menu azul Mar com ondas,
  cartões, botões, campos e diálogos com as mesmas medidas; ícones Lucide em `web/icones.svg`.
- Fonte: **Inter** (licença OFL, arquivos em `web/fontes/`), a mesma do Portal de Logradouros. Os PDFs usam Arial/DejaVu.
- **Clima de Natal**: de 1º de dezembro a 6 de janeiro aparecem luzes, neve, pinheiro e a contagem para o Natal, só com as
  cores institucionais. Cada pessoa pode desligar pelo botão no menu lateral (fica salvo no navegador).
- Cores de alerta e erro (âmbar e vermelho) não fazem parte da paleta e foram mantidas por serem sinalização de risco.

## Estrutura

```
app/
  pdfread.py        leitura do PDF (texto + OCR por página)
  parsing/atos.py   segmentação em abertura, R-n e AV-n; natureza de cada ato
  parsing/imovel.py identificação, áreas, medidas, confrontantes, edificações
  parsing/proprietarios.py  cadeia dominial e proprietários atuais
  parsing/geo.py    coordenadas, memorial, polígono e validações
  geodesy.py        UTM e conversão de datum (parâmetros IBGE)
  llm.py            segunda leitura por IA (opcional) com verificação de trechos
  analise.py        orquestração, pendências, edições
  exports.py        relatório PDF, croqui PDF, KML, GeoJSON
  db.py, main.py    banco SQLite e API
web/                interface (HTML/CSS/JS + Leaflet local)
dados/              PDFs e banco (fazer backup)
```

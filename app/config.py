"""Configuração do sistema. Valores lidos de variáveis de ambiente ou do arquivo config.env."""
import os
import shutil
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env_file():
    f = BASE_DIR / "config.env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


_load_env_file()


def _env(name, default=""):
    return os.environ.get(name, default)


DATA_DIR = Path(_env("DADOS_DIR", str(BASE_DIR / "dados")))
PDF_DIR = DATA_DIR / "pdfs"
DB_PATH = DATA_DIR / "matriculas.db"
DATA_DIR.mkdir(parents=True, exist_ok=True)
PDF_DIR.mkdir(parents=True, exist_ok=True)

HOST = _env("HOST", "127.0.0.1")
PORT = int(_env("PORT", "8040"))

# OCR
OCR_DPI = int(_env("OCR_DPI", "300"))
OCR_LANG = _env("OCR_IDIOMA", "por")
# Limiar de binarização (0-255) aplicado antes do OCR; 0 desativa
OCR_LIMIAR = int(_env("OCR_LIMIAR", "150"))
# Página com menos caracteres úteis que isto na camada de texto é tratada como digitalizada
MIN_TEXT_CHARS = int(_env("OCR_MIN_CARACTERES", "80"))
# Página com imagem ocupando mais da metade da folha e menos caracteres que isto é tratada como digitalizada
MIN_TEXT_CHARS_COM_IMAGEM = int(_env("OCR_MIN_CARACTERES_COM_IMAGEM", "400"))
# Pasta com os arquivos de idioma (*.traineddata). Vazio: usa ocr/tessdata do sistema, se houver o idioma lá,
# ou a pasta padrão do Tesseract. Permite instalar o português sem acesso de administrador.
OCR_TESSDATA = _env("OCR_TESSDATA", "")


def tessdata_dir():
    idiomas = [x for x in OCR_LANG.split("+") if x]
    for d in ([Path(OCR_TESSDATA)] if OCR_TESSDATA else []) + [BASE_DIR / "ocr" / "tessdata"]:
        if d.is_dir() and all((d / f"{i}.traineddata").exists() for i in idiomas):
            return str(d)
    return None


def find_tesseract():
    explicit = _env("TESSERACT_CMD")
    if explicit and Path(explicit).exists():
        return explicit
    found = shutil.which("tesseract")
    if found:
        return found
    for p in [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        str(Path.home() / "AppData/Local/Programs/Tesseract-OCR/tesseract.exe"),
        "/usr/bin/tesseract",
        "/usr/local/bin/tesseract",
    ]:
        if Path(p).exists():
            return p
    return None


# IA (segunda leitura) — "nenhum" | "ollama" | "anthropic"
IA_PROVEDOR = _env("IA_PROVEDOR", "nenhum").lower()
OLLAMA_URL = _env("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODELO = _env("OLLAMA_MODELO", "qwen2.5:14b")
ANTHROPIC_MODELO = _env("ANTHROPIC_MODELO", "claude-opus-5-5")
# Envio de texto a serviço externo só é possível se isto for 1 E o usuário autorizar na análise
PERMITIR_ENVIO_EXTERNO = _env("PERMITIR_ENVIO_EXTERNO", "0") == "1"

# Mapa (o navegador busca apenas imagens de mapa; pode apontar para servidor próprio)
MAPA_SATELITE_URL = _env(
    "MAPA_SATELITE_URL",
    "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
)
MAPA_RUAS_URL = _env("MAPA_RUAS_URL", "https://tile.openstreetmap.org/{z}/{x}/{y}.png")
MAPA_HABILITADO = _env("MAPA_HABILITADO", "1") == "1"

# Fuso UTM do município (Porto Belo/SC ≈ 48,55° W → fuso 22 S). Usado apenas como sugestão sinalizada.
FUSO_MUNICIPIO = int(_env("FUSO_MUNICIPIO", "22"))
MUNICIPIO = _env("MUNICIPIO", "Porto Belo/SC")
# Envelope aproximado do município (lat/lon) para validar coordenadas
MUNICIPIO_BBOX = (-27.25, -48.70, -27.05, -48.45)

VERSAO = "1.0.0"

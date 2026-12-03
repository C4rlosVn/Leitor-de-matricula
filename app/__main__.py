import uvicorn

from . import config

if __name__ == "__main__":
    print(f"Sistema de Análise de Matrículas v{config.VERSAO} em http://{config.HOST}:{config.PORT}")
    uvicorn.run("app.main:app", host=config.HOST, port=config.PORT, workers=1)

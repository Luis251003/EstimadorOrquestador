import os
import uvicorn
from dotenv import load_dotenv

load_dotenv()

if __name__ == "__main__":
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", 8002))
    print(f"🚀 Iniciando Orquestador y Agente 1 (TCS) en http://{host}:{port}")
    print(f"📖 Documentación Swagger: http://{host}:{port}/docs")
    uvicorn.run("app.api:app", host=host, port=port, reload=True)

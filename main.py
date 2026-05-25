from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import asyncio
import os

from app.routes import router
import app.queue as queue

app = FastAPI(title="Plataforma de Pagamentos", version="1.0.0")

# CORS liberado para o painel frontend funcionar localmente
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router, prefix="/api")

# Serve o painel administrativo
frontend_path = os.path.join(os.path.dirname(__file__), "frontend")
if os.path.exists(frontend_path):
    app.mount("/static", StaticFiles(directory=frontend_path), name="static")

    @app.get("/")
    def painel():
        return FileResponse(os.path.join(frontend_path, "index.html"))


@app.on_event("startup")
async def startup():
    # Inicia o worker da fila em background
    asyncio.create_task(queue.worker())
    print("✅ Servidor iniciado! Acesse: http://localhost:8000")
    print("📖 Documentação da API: http://localhost:8000/docs")

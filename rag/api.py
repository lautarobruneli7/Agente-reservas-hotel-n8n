"""API que responde preguntas del hotel usando sus documentos."""

from pathlib import Path

import ollama
import voyageai
from dotenv import load_dotenv
from fastapi import FastAPI
from pydantic import BaseModel, Field
from supabase import create_client

from cargar_documentos import MODELO, leer_variable

MODELO_LLM = "llama3.2:3b"  # poné el nombre que te muestra "ollama list"

INSTRUCCIONES = """Sos el asistente de un hotel. Respondé en español y solo con la
información de los fragmentos. Terminá con "Fuente: <nombre del documento>".
Si el dato no está en los fragmentos, decí que no lo tenés."""

load_dotenv(Path(__file__).parent / ".env")
clave = leer_variable("VOYAGE_API_KEY")
if clave.startswith("al-"):
    voyageai.api_base = "https://ai.mongodb.com/v1"
voyage = voyageai.Client(api_key=clave, max_retries=3)
supabase = create_client(
    leer_variable("SUPABASE_URL"), leer_variable("SUPABASE_SECRET_KEY")
)

app = FastAPI()


class Pedido(BaseModel):
    pregunta: str = Field(min_length=1)


@app.post("/preguntar")
def preguntar(pedido: Pedido):
    # 1. Pregunta -> vector
    vector = voyage.embed(
        [pedido.pregunta], model=MODELO, input_type="query"
    ).embeddings[0]

    # 2. Vector -> los 3 fragmentos más parecidos
    respuesta = supabase.rpc(
        "buscar_documentos", {"consulta": vector, "cantidad": 3}
    ).execute()

    # 3. Cada fragmento con el nombre de su documento
    contexto = "\n\n".join(
        f"Documento: {f['fuente']}\n{f['contenido']}" for f in respuesta.data
    )

    # 4. El modelo local responde con ese contexto
    mensaje = ollama.chat(
        model=MODELO_LLM,
        messages=[
            {"role": "system", "content": INSTRUCCIONES},
            {"role": "user", "content": f"{contexto}\n\nPregunta: {pedido.pregunta}"},
        ],
        options={"temperature": 0},  # menos inventiva, respuestas más estables
    )

    return {"respuesta": mensaje.message.content, "fragmentos": respuesta.data}
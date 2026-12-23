"""Busca los fragmentos más parecidos a una pregunta."""

import sys
from pathlib import Path

import voyageai
from dotenv import load_dotenv
from supabase import create_client

from cargar_documentos import MODELO, leer_variable

PREGUNTAS = [
    "¿Puedo ir con mi perro?",
    "¿Hasta qué hora me puedo quedar el último día?",
    "¿Hay algo para celíacos?",
]


def main():
    load_dotenv(Path(__file__).parent / ".env")
    clave = leer_variable("VOYAGE_API_KEY")
    if clave.startswith("al-"):
        voyageai.api_base = "https://ai.mongodb.com/v1"
    voyage = voyageai.Client(api_key=clave, max_retries=3)
    supabase = create_client(
        leer_variable("SUPABASE_URL"), leer_variable("SUPABASE_SECRET_KEY")
    )

    # Se puede pasar una pregunta propia: py buscar.py "tu pregunta"
    preguntas = [" ".join(sys.argv[1:])] if sys.argv[1:] else PREGUNTAS
    vectores = voyage.embed(preguntas, model=MODELO, input_type="query").embeddings

    for pregunta, vector in zip(preguntas, vectores):
        respuesta = supabase.rpc(
            "buscar_documentos", {"consulta": vector, "cantidad": 3}
        ).execute()
        print(f"\nPregunta: {pregunta}")
        for fila in respuesta.data:
            titulo = fila["contenido"].splitlines()[0].lstrip("# ")
            print(f"  {fila['similitud']:.3f}  {fila['fuente']} > {titulo}")


if __name__ == "__main__":
    main()

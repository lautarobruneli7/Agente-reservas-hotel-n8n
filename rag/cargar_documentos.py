"""Parte los documentos en fragmentos, genera sus embeddings y los guarda en Supabase."""

import os
import re
import sys
from pathlib import Path

import voyageai
from dotenv import load_dotenv
from supabase import create_client

CARPETA = Path(__file__).parent
MODELO = "voyage-4"
DIMENSIONES = 1024  # tiene que coincidir con vector(1024) de la tabla


def leer_variable(nombre):
    valor = os.getenv(nombre)
    if not valor:
        sys.exit(f"Falta {nombre} en el archivo .env")
    return valor


def partir_en_fragmentos(texto):
    """Devuelve un fragmento por cada título '## '."""
    partes = re.split(r"^(?=## )", texto, flags=re.MULTILINE)
    return [p.strip() for p in partes if p.startswith("## ")]


def leer_documentos():
    filas = []
    for archivo in sorted((CARPETA / "documentos").glob("*.md")):
        fragmentos = partir_en_fragmentos(archivo.read_text(encoding="utf-8-sig"))
        if not fragmentos:
            print(f"Aviso: {archivo.name} no tiene secciones '## ', se saltea")
        for fragmento in fragmentos:
            filas.append({"fuente": archivo.name, "contenido": fragmento})
    if not filas:
        sys.exit("No se encontraron fragmentos en la carpeta documentos")
    return filas


def main():
    load_dotenv(CARPETA / ".env")
    # Las claves creadas en MongoDB Atlas (al-) usan otra dirección
    if leer_variable("VOYAGE_API_KEY").startswith("al-"):
        voyageai.api_base = "https://ai.mongodb.com/v1"
    voyage = voyageai.Client(api_key=leer_variable("VOYAGE_API_KEY"), max_retries=3)
    supabase = create_client(
        leer_variable("SUPABASE_URL"), leer_variable("SUPABASE_SECRET_KEY")
    )

    filas = leer_documentos()
    print(f"Fragmentos encontrados: {len(filas)}")

    # Primero se generan todos los vectores: si esto falla, la tabla no se toca
    vectores = voyage.embed(
        [f["contenido"] for f in filas], model=MODELO, input_type="document"
    ).embeddings

    for fila, vector in zip(filas, vectores, strict=True):
        if len(vector) != DIMENSIONES:
            sys.exit(f"El vector tiene {len(vector)} dimensiones, no {DIMENSIONES}")
        fila["embedding"] = vector

    # Borra lo cargado antes de estos archivos, para no duplicar filas
    fuentes = sorted({f["fuente"] for f in filas})
    supabase.table("documentos").delete().in_("fuente", fuentes).execute()
    supabase.table("documentos").insert(filas).execute()

    print(f"Listo: {len(filas)} filas guardadas")


if __name__ == "__main__":
    main()

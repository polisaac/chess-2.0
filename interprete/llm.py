import json
import os
from pathlib import Path

import chess
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

_MODELO = "gemini-3.5-flash-lite"


def disponible() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY", "").strip())


def interpretar(board: chess.Board, frase: str) -> dict:
    if not disponible():
        return {"tipo": "rechazo", "motivo": "sin_api"}
    legales = sorted(mov.uci() for mov in board.legal_moves)
    turno = "blancas" if board.turn == chess.WHITE else "negras"
    prompt = f"""Eres un intérprete de órdenes de ajedrez dichas en español.
La frase puede traer errores de reconocimiento de voz.
Posición FEN: {board.fen()}
Turno: {turno}
Jugadas legales UCI: {", ".join(legales)}

Frase: {frase}

Responde solo un JSON, sin markdown, con una de estas formas:
{{"tipo":"jugada","uci":"e2e4"}}
{{"tipo":"ambigua","opciones":["b1c3","g1f3"]}}
{{"tipo":"rechazo","motivo":"ilegal"}}

Criterio:
- Si una sola jugada legal corresponde a la frase, responde jugada.
- Si varias piezas pueden cumplirla, responde ambigua con esas UCI.
- Si ninguna jugada legal corresponde, responde rechazo.
- Cada UCI tiene que estar en la lista legal.
- Enroque corto es hacia el lado del rey. Enroque largo es hacia la dama.
- Si no dicen la pieza de coronación, corona a dama.
"""
    try:
        from google import genai

        cliente = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
        respuesta = cliente.models.generate_content(model=_MODELO, contents=prompt)
        texto = respuesta.text or ""
        datos = _leer_json(texto)
    except Exception as exc:
        return {"tipo": "rechazo", "motivo": f"sin_conexion: {exc}"}
    return _validar(datos, set(legales))


def _leer_json(texto: str) -> dict:
    inicio = texto.find("{")
    fin = texto.rfind("}")
    if inicio < 0 or fin < inicio:
        raise ValueError("el modelo no devolvió JSON")
    return json.loads(texto[inicio : fin + 1])


def _validar(datos: dict, legales: set[str]) -> dict:
    tipo = datos.get("tipo")
    if tipo == "jugada":
        uci = str(datos.get("uci", "")).strip()
        if uci in legales:
            return {"tipo": "jugada", "uci": uci}
        return {"tipo": "rechazo", "motivo": "ilegal"}
    if tipo == "ambigua":
        opciones = [str(opcion).strip() for opcion in datos.get("opciones", [])]
        opciones = sorted({opcion for opcion in opciones if opcion in legales})
        if len(opciones) >= 2:
            return {"tipo": "ambigua", "opciones": opciones}
        if len(opciones) == 1:
            return {"tipo": "jugada", "uci": opciones[0]}
        return {"tipo": "rechazo", "motivo": "ilegal"}
    return {"tipo": "rechazo", "motivo": "ilegal"}

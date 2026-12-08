import csv
import json
import sys
from collections import Counter
from pathlib import Path

import chess

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from interprete.reglas import interpretar

CASOS = Path(__file__).with_name("casos.csv")
SALIDA = Path(__file__).with_name("resultados.json")
ETIQUETAS = (
    "acierto",
    "ambigua_ok",
    "rechazo_ok",
    "rechazo_de_mas",
    "jugada_equivocada",
)


def main() -> None:
    casos = list(csv.DictReader(CASOS.open(encoding="utf-8")))
    reglas = evaluar(casos, interpretar, "reglas")
    informe = {"reglas": reglas}
    SALIDA.write_text(json.dumps(informe, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"reglas_accuracy": reglas["accuracy"]}, ensure_ascii=False))


def evaluar(casos, interprete, nombre: str) -> dict:
    conteo = Counter()
    matriz = Counter()
    detalle = []
    for caso in casos:
        tablero = chess.Board(caso["fen"])
        resultado = interprete(tablero, caso["frase"])
        etiqueta = clasificar(caso["tipo"], caso["uci"], resultado)
        conteo[etiqueta] += 1
        matriz[f"{caso['tipo']}->{resultado['tipo']}"] += 1
        detalle.append(
            {
                "id": caso["id"],
                "frase": caso["frase"],
                "esperado": caso["tipo"],
                "uci_esperada": caso["uci"],
                "resultado": resultado,
                "etiqueta": etiqueta,
            }
        )
    utiles = sum(conteo[etiqueta] for etiqueta in ETIQUETAS)
    correctos = conteo["acierto"] + conteo["ambigua_ok"] + conteo["rechazo_ok"]
    return {
        "interprete": nombre,
        "total": len(casos),
        "accuracy": round(correctos / utiles, 4) if utiles else 0,
        "conteo": {etiqueta: conteo[etiqueta] for etiqueta in ETIQUETAS},
        "matriz": dict(sorted(matriz.items())),
        "detalle": detalle,
    }


def clasificar(tipo: str, uci: str, resultado: dict) -> str:
    esperadas = [parte for parte in uci.split("|") if parte]
    if tipo == "jugada":
        if resultado["tipo"] == "jugada" and resultado["uci"] == esperadas[0]:
            return "acierto"
        if resultado["tipo"] == "rechazo":
            return "rechazo_de_mas"
        return "jugada_equivocada"
    if tipo == "rechazo":
        if resultado["tipo"] == "rechazo":
            return "rechazo_ok"
        return "jugada_equivocada"
    if resultado["tipo"] == "ambigua" and set(resultado["opciones"]) == set(esperadas):
        return "ambigua_ok"
    return "jugada_equivocada"


if __name__ == "__main__":
    main()

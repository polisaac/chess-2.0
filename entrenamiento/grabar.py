"""Graba el guion del manifiesto, una toma por archivo.

Desde la carpeta ajedrez-voz:

    python entrenamiento/grabar.py entrenamiento
    python entrenamiento/grabar.py prueba

Enter empieza la toma, Enter la termina. Si el archivo ya existe y dura
al menos 0.4 s, se salta. Escribe s y Enter para dejar esa toma para después.
"""
import csv
import sys
import wave
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from voz.grabador import Grabador

MANIFIESTO = Path(__file__).with_name("manifiesto.csv")


def filas(conjunto: str) -> list[dict]:
    with MANIFIESTO.open(encoding="utf-8") as archivo:
        return [fila for fila in csv.DictReader(archivo) if fila["conjunto"] == conjunto]


def duracion(ruta: Path) -> float:
    with wave.open(str(ruta), "rb") as archivo:
        tasa = archivo.getframerate()
        return archivo.getnframes() / tasa if tasa else 0.0


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in {"entrenamiento", "prueba"}:
        print("Uso: python entrenamiento/grabar.py entrenamiento")
        print("     python entrenamiento/grabar.py prueba")
        sys.exit(1)
    conjunto = sys.argv[1]
    pendientes = filas(conjunto)
    if conjunto == "prueba":
        print("PRUEBA. Habla la mujer. Estas tomas no entran al entrenamiento.")
    else:
        print("ENTRENAMIENTO. Habla solo tú. La mujer no graba estas tomas.")
    print("Di exactamente las palabras de la pantalla, y después calla.")
    print("Enter empieza. Enter termina. s y Enter salta la toma.\n")
    for indice, fila in enumerate(pendientes, start=1):
        ruta = RAIZ / fila["archivo"]
        if ruta.exists() and duracion(ruta) >= 0.4:
            print(f"[{indice}/{len(pendientes)}] ya está {fila['archivo']}")
            continue
        print(f"[{indice}/{len(pendientes)}] {fila['archivo']}")
        print(f"    Di solo esto: {fila['frase']}")
        orden = input("Enter para grabar, s para saltar: ").strip().lower()
        if orden == "s":
            print()
            continue
        grabador = Grabador(ruta)
        grabador.iniciar()
        input("Grabando… Enter para terminar. ")
        grabador.detener()
        segundos = duracion(ruta)
        if segundos < 0.4:
            ruta.unlink(missing_ok=True)
            print("    Quedó vacía. No se guardó. Vuelve a correr el script para esa toma.\n")
            continue
        print(f"    Guardada ({segundos:.1f} s).\n")
    faltan = [fila["archivo"] for fila in pendientes if not (RAIZ / fila["archivo"]).exists()]
    print(f"Listas: {len(pendientes) - len(faltan)} de {len(pendientes)}.")
    if faltan:
        print("Faltan:")
        for archivo in faltan:
            print(" ", archivo)


if __name__ == "__main__":
    main()

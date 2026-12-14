"""Graba el guion de manifiesto.csv, una toma por archivo.

Cada hablante graba en su carpeta. Desde ajedrez-voz:

    python entrenamiento/grabar.py entrenamiento usuario
    python entrenamiento/grabar.py entrenamiento mujer
    python entrenamiento/grabar.py prueba tercero

El primer argumento es el conjunto (entrenamiento o prueba).
El segundo es el hablante del CSV: usuario, mujer o tercero.
Usuario y mujer entrenan. El tercero solo graba la prueba.

Enter empieza la toma, Enter la termina. Si el archivo ya existe y dura
al menos 0.4 s, se salta. Escribe s y Enter para dejar esa toma para después.

El guion del primer experimento está en evidencia_manifiesto_1.csv y no se usa aquí.
"""
import csv
import sys
import wave
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from voz.grabador import Grabador

MANIFIESTO = Path(__file__).with_name("manifiesto.csv")
CONJUNTOS = ("entrenamiento", "prueba")


def filas(conjunto: str, hablante: str) -> list[dict]:
    with MANIFIESTO.open(encoding="utf-8") as archivo:
        return [
            fila
            for fila in csv.DictReader(archivo)
            if fila["conjunto"] == conjunto and fila["hablante"] == hablante
        ]


def hablantes() -> list[str]:
    with MANIFIESTO.open(encoding="utf-8") as archivo:
        return sorted({fila["hablante"] for fila in csv.DictReader(archivo)})


def duracion(ruta: Path) -> float:
    with wave.open(str(ruta), "rb") as archivo:
        tasa = archivo.getframerate()
        return archivo.getnframes() / tasa if tasa else 0.0


def uso() -> None:
    nombres = ", ".join(hablantes()) if MANIFIESTO.exists() else "usuario, mujer, tercero"
    print("Uso: python entrenamiento/grabar.py <conjunto> <hablante>")
    print(f"  conjunto: {' | '.join(CONJUNTOS)}")
    print(f"  hablante: {nombres}")
    print("Ejemplo: python entrenamiento/grabar.py entrenamiento usuario")
    print("         python entrenamiento/grabar.py entrenamiento mujer")
    print("         python entrenamiento/grabar.py prueba tercero")


def main() -> None:
    if len(sys.argv) != 3 or sys.argv[1] not in CONJUNTOS:
        uso()
        sys.exit(1)
    conjunto = sys.argv[1]
    hablante = sys.argv[2]
    if hablante not in hablantes():
        print(f"No hay filas para el hablante {hablante}.")
        uso()
        sys.exit(1)
    pendientes = filas(conjunto, hablante)
    if not pendientes:
        print(f"No hay tomas de {hablante} en {conjunto}.")
        sys.exit(1)
    print(f"{conjunto.upper()}. Habla solo {hablante}.")
    print("Estas tomas van a su carpeta y no se mezclan con las de los otros hablantes.")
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

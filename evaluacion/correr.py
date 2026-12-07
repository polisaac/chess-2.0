import csv
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import chess

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from interprete.llm import disponible as llm_disponible
from interprete.llm import interpretar as interpretar_llm
from interprete.reglas import interpretar
from voz.normalizar import normalizar

CASOS = Path(__file__).with_name("casos.csv")
SALIDA = Path(__file__).with_name("resultados.json")
AUDIOS = Path(__file__).with_name("audios")
FRASES_AUDIO = [
    "peon e4",
    "caballo f3",
    "caballo c3",
    "alfil c4",
    "enroque corto",
    "enroque largo",
    "peon come d5",
    "dama h5",
    "caballo de b8 a c6",
    "reina d4",
]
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
    if llm_disponible():
        llm = evaluar(casos, interpretar_llm, "llm")
    else:
        llm = {"disponible": False, "motivo": "sin_api"}
    audio = evaluar_audio()
    informe = {"reglas": reglas, "llm": llm, "audio": audio}
    SALIDA.write_text(json.dumps(informe, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"reglas_accuracy": reglas["accuracy"], "audio_accuracy": audio.get("accuracy"), "llm": llm.get("accuracy", llm.get("motivo"))}, ensure_ascii=False))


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
    motivo = resultado.get("motivo", "")
    if motivo == "sin_api" or str(motivo).startswith("sin_conexion"):
        return "no_disponible"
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


def evaluar_audio() -> dict:
    AUDIOS.mkdir(parents=True, exist_ok=True)
    voz = generar_audios(FRASES_AUDIO, AUDIOS)
    from voz.transcriptor import transcribir

    detalle = []
    aciertos = 0
    for indice, frase in enumerate(FRASES_AUDIO, start=1):
        ruta = AUDIOS / f"{indice:02d}.wav"
        texto = transcribir(ruta)
        ok = normalizar(texto) == normalizar(frase)
        aciertos += int(ok)
        detalle.append({"frase": frase, "transcripcion": texto, "acierto": ok})
    return {
        "voz": voz,
        "total": len(FRASES_AUDIO),
        "aciertos": aciertos,
        "accuracy": round(aciertos / len(FRASES_AUDIO), 4),
        "detalle": detalle,
    }


def generar_audios(frases: list[str], carpeta: Path) -> str:
    voz = ""
    for indice, frase in enumerate(frases, start=1):
        ruta = carpeta / f"{indice:02d}.wav"
        voz = _hablar(frase, ruta)
    return voz


def _hablar(frase: str, ruta: Path) -> str:
    frase_ps = frase.replace("'", "''")
    ruta_ps = str(ruta).replace("'", "''")
    script = f"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$voces = @($s.GetInstalledVoices() | Where-Object {{ $_.VoiceInfo.Culture.Name -like 'es*' }})
if ($voces.Count -gt 0) {{ $s.SelectVoice($voces[0].VoiceInfo.Name) }}
$nombre = $s.Voice.Name
$s.SetOutputToWaveFile('{ruta_ps}')
$s.Speak('{frase_ps}')
$s.Dispose()
Write-Output $nombre
"""
    proceso = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        check=True,
        capture_output=True,
        text=True,
    )
    return proceso.stdout.strip().splitlines()[-1] if proceso.stdout.strip() else ""


if __name__ == "__main__":
    main()

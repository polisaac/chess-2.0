import wave
from pathlib import Path

import numpy as np


def _microfonos() -> list[int]:
    import sounddevice as sd

    preferidos = []
    resto = []
    for indice, info in enumerate(sd.query_devices()):
        if info["max_input_channels"] < 1:
            continue
        nombre = info["name"].lower()
        if "mic" in nombre or "micro" in nombre:
            preferidos.append(indice)
        else:
            resto.append(indice)
    return preferidos + resto


class Grabador:
    def __init__(self, ruta: Path):
        self.ruta = Path(ruta)
        self.rate = 16000
        self._trozos = []
        self._stream = None

    def iniciar(self) -> None:
        import sounddevice as sd

        self._trozos = []
        ultimo_error = None
        for indice in _microfonos():
            try:
                self._stream = sd.InputStream(
                    device=indice,
                    samplerate=self.rate,
                    channels=1,
                    dtype="int16",
                    callback=self._guardar,
                )
                self._stream.start()
                return
            except Exception as exc:
                ultimo_error = exc
                self._stream = None
        if ultimo_error is None:
            raise RuntimeError(
                "Windows no tiene un micrófono activo. Actívalo en Configuración, Sonido. Puedes escribir la jugada."
            )
        raise RuntimeError(
            "No pude abrir el micrófono. Actívalo en Configuración, Sonido. Puedes escribir la jugada."
        )

    def _guardar(self, indata, frames, tiempo, estado) -> None:
        self._trozos.append(indata.copy())

    def detener(self) -> Path:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        audio = (
            np.concatenate(self._trozos, axis=0)
            if self._trozos
            else np.zeros((0, 1), dtype=np.int16)
        )
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(self.ruta), "wb") as archivo:
            archivo.setnchannels(1)
            archivo.setsampwidth(2)
            archivo.setframerate(self.rate)
            archivo.writeframes(audio.tobytes())
        return self.ruta

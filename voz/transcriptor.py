import threading

_modelo = None
_candado = threading.Lock()


def _compatibilidad_av() -> None:
    import av

    original = av.open
    if getattr(original, "_ajedrez_voz", False):
        return

    def abrir(*args, **kwargs):
        kwargs.pop("metadata_errors", None)
        return original(*args, **kwargs)

    abrir._ajedrez_voz = True
    av.open = abrir


def cargar():
    global _modelo
    _compatibilidad_av()
    with _candado:
        if _modelo is None:
            from faster_whisper import WhisperModel

            _modelo = WhisperModel("base", device="cpu", compute_type="int8")
    return _modelo


def transcribir(ruta: str) -> str:
    modelo = cargar()
    segmentos, _info = modelo.transcribe(str(ruta), language="es", vad_filter=True)
    return " ".join(segmento.text.strip() for segmento in segmentos).strip()

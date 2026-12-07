import re
import unicodedata

_REEMPLAZOS = (
    ("cabello", "caballo"),
    ("cavallo", "caballo"),
    ("reina", "dama"),
)
_NUMEROS = {
    "uno": "1",
    "dos": "2",
    "tres": "3",
    "cuatro": "4",
    "cinco": "5",
    "seis": "6",
    "siete": "7",
    "ocho": "8",
}
_LETRAS = {
    "be": "b",
    "ce": "c",
    "de": "d",
    "efe": "f",
    "ge": "g",
    "hache": "h",
}


def normalizar(frase: str) -> str:
    texto = frase.strip().lower()
    texto = "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )
    for malo, bueno in _REEMPLAZOS:
        texto = re.sub(rf"\b{malo}\b", bueno, texto)
    texto = re.sub(r"[^a-z0-9\s]", " ", texto)
    texto = re.sub(r"\s+", " ", texto).strip()
    texto = _juntar_casillas(texto)
    return texto


def _juntar_casillas(texto: str) -> str:
    def letra_numero(coincidencia):
        letra = _LETRAS.get(coincidencia.group(1), coincidencia.group(1))
        numero = _NUMEROS.get(coincidencia.group(2), coincidencia.group(2))
        return f"{letra}{numero}"

    texto = re.sub(
        r"\b(a|be|ce|de|e|efe|ge|hache)\s+(uno|dos|tres|cuatro|cinco|seis|siete|ocho|[1-8])\b",
        letra_numero,
        texto,
    )
    texto = re.sub(r"\b([a-h])\s+([1-8])\b", r"\1\2", texto)
    return texto

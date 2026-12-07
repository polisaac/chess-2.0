import re

import chess

from voz.normalizar import normalizar

_PIEZAS = (
    ("caballo", chess.KNIGHT),
    ("alfil", chess.BISHOP),
    ("torre", chess.ROOK),
    ("peon", chess.PAWN),
    ("dama", chess.QUEEN),
    ("rey", chess.KING),
)


def jugada(uci: str) -> dict:
    return {"tipo": "jugada", "uci": uci}


def ambigua(opciones: list[str]) -> dict:
    return {"tipo": "ambigua", "opciones": sorted(opciones)}


def rechazo(motivo: str) -> dict:
    return {"tipo": "rechazo", "motivo": motivo}


def interpretar(board: chess.Board, frase: str) -> dict:
    texto = normalizar(frase)
    if not texto:
        return rechazo("vacia")
    if "enroque" in texto:
        return _enroque(board, texto)
    return _movimiento(board, texto)


def _movimiento(board: chess.Board, texto: str) -> dict:
    piezas = _piezas_mencionadas(texto)
    casillas = re.findall(r"\b([a-h][1-8])\b", texto)
    if not casillas:
        return rechazo("no_entendida")

    tipo = piezas[0][1] if piezas else None
    promocion = None
    if tipo == chess.PAWN and len(piezas) >= 2:
        promocion = piezas[1][1]
    elif tipo is None and len(piezas) == 1 and "come" not in texto and "captura" not in texto:
        tipo = piezas[0][1]

    origen = None
    if len(casillas) >= 2:
        origen = chess.parse_square(casillas[-2])
        destino = chess.parse_square(casillas[-1])
    else:
        destino = chess.parse_square(casillas[0])

    captura = "come" in texto or "captura" in texto
    halladas = _coincidencias(board, tipo, destino, origen, captura, promocion)
    return _cerrar(halladas)


def _enroque(board: chess.Board, texto: str) -> dict:
    if "corto" in texto and "largo" in texto:
        lado = None
    elif "corto" in texto:
        lado = "corto"
    elif "largo" in texto:
        lado = "largo"
    else:
        lado = None

    halladas = []
    for mov in board.legal_moves:
        if not board.is_castling(mov):
            continue
        es_corto = chess.square_file(mov.to_square) > chess.square_file(mov.from_square)
        if lado == "corto" and es_corto:
            halladas.append(mov)
        elif lado == "largo" and not es_corto:
            halladas.append(mov)
        elif lado is None:
            halladas.append(mov)
    if not halladas:
        return rechazo("ilegal")
    return _cerrar(halladas)


def _coincidencias(board, tipo, destino, origen, captura, promocion):
    halladas = []
    for mov in board.legal_moves:
        if mov.to_square != destino:
            continue
        if origen is not None and mov.from_square != origen:
            continue
        pieza = board.piece_at(mov.from_square)
        if pieza is None:
            continue
        if tipo is not None and pieza.piece_type != tipo:
            continue
        if captura and not board.is_capture(mov):
            continue
        if mov.promotion:
            esperada = chess.QUEEN if promocion is None else promocion
            if mov.promotion != esperada:
                continue
        elif promocion is not None:
            continue
        halladas.append(mov)
    return halladas


def _cerrar(halladas: list[chess.Move]) -> dict:
    if not halladas:
        return rechazo("ilegal")
    unicas = sorted({mov.uci() for mov in halladas})
    if len(unicas) == 1:
        return jugada(unicas[0])
    return ambigua(unicas)


def _piezas_mencionadas(texto: str):
    halladas = []
    for nombre, tipo in _PIEZAS:
        for coincidencia in re.finditer(rf"\b{nombre}\b", texto):
            halladas.append((coincidencia.start(), tipo, nombre))
    halladas.sort()
    return halladas

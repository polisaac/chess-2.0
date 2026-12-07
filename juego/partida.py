import chess


class Partida:
    def __init__(self, fen: str | None = None):
        self.board = chess.Board(fen) if fen else chess.Board()

    def fen(self) -> str:
        return self.board.fen()

    def turno_blanco(self) -> bool:
        return self.board.turn == chess.WHITE

    def pieza(self, casilla: int):
        return self.board.piece_at(casilla)

    def legales_desde(self, casilla: int) -> list[chess.Move]:
        return [mov for mov in self.board.legal_moves if mov.from_square == casilla]

    def es_legal(self, uci: str) -> bool:
        try:
            mov = chess.Move.from_uci(uci)
        except ValueError:
            return False
        return mov in self.board.legal_moves

    def mover(self, uci: str) -> chess.Move | None:
        if not self.es_legal(uci):
            return None
        mov = chess.Move.from_uci(uci)
        self.board.push(mov)
        return mov

    def terminada(self) -> bool:
        return self.board.is_game_over()

    def mensaje_estado(self) -> str:
        if self.board.is_checkmate():
            ganador = "negras" if self.board.turn == chess.WHITE else "blancas"
            return f"Jaque mate. Ganan las {ganador}."
        if self.board.is_stalemate():
            return "Tablas por ahogado."
        if self.board.is_insufficient_material():
            return "Tablas por material insuficiente."
        if self.board.can_claim_draw() or self.board.is_game_over():
            return "La partida terminó en tablas."
        turno = "blancas" if self.turno_blanco() else "negras"
        if self.board.is_check():
            return f"Jaque. Mueven las {turno}."
        return f"Mueven las {turno}."

    def reiniciar(self) -> None:
        self.board.reset()

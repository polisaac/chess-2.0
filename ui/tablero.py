import threading
import time
from pathlib import Path

import chess
import pygame

from interprete.llm import interpretar as interpretar_llm
from interprete.reglas import interpretar
from juego.partida import Partida

SQ = 80
ORIGEN = 20
ANCHO_PANEL = 320
ANCHO = ORIGEN + SQ * 8 + 20 + ANCHO_PANEL + 20
ALTO = ORIGEN + SQ * 8 + 20
DURACION = 0.35
RAIZ = Path(__file__).resolve().parents[1]

CLARO = (240, 217, 181)
OSCURO = (181, 136, 99)
PANEL = (42, 34, 28)
TEXTO = (245, 236, 220)
MARCA = (214, 168, 58)
FONDO = (28, 22, 18)

SIMBOLOS = {
    "P": "♙",
    "N": "♘",
    "B": "♗",
    "R": "♖",
    "Q": "♕",
    "K": "♔",
    "p": "♟",
    "n": "♞",
    "b": "♝",
    "r": "♜",
    "q": "♛",
    "k": "♚",
}
MOTIVOS = {
    "vacia": "No se oyó ninguna orden.",
    "no_entendida": "No entendí la pieza o la casilla.",
    "ilegal": "Esa jugada no es legal en esta posición.",
    "sin_api": "El modelo de lenguaje está apagado. Falta GEMINI_API_KEY.",
}


class Aplicacion:
    def __init__(self):
        pygame.init()
        pygame.display.set_caption("Ajedrez por voz")
        self.pantalla = pygame.display.set_mode((ANCHO, ALTO))
        self.reloj = pygame.time.Clock()
        self.fuente = pygame.font.SysFont("segoe ui", 18)
        self.fuente_chica = pygame.font.SysFont("segoe ui", 15)
        self.fuente_pieza = pygame.font.SysFont("segoe ui symbol", 46)
        self.partida = Partida()
        self.seleccion = None
        self.escribiendo = False
        self.buffer = ""
        self.mensaje = "Mantén espacio para hablar, o escribe la jugada."
        self.ultima_frase = ""
        self.fen_de_la_frase = self.partida.fen()
        self.opciones = []
        self.botones = []
        self.animando = False
        self.anim_inicio = 0.0
        self.sprites = []
        self.ocultas = set()
        self.grabando = False
        self.grabador = None
        self.voz_lista = False
        self.voz_error = ""
        self._hilo = threading.Thread(target=self._cargar_voz, daemon=True)
        self._hilo.start()

    def ejecutar(self) -> None:
        vivo = True
        while vivo:
            for evento in pygame.event.get():
                if evento.type == pygame.QUIT:
                    vivo = False
                elif evento.type == pygame.KEYDOWN:
                    self._tecla_abajo(evento)
                elif evento.type == pygame.KEYUP:
                    self._tecla_arriba(evento)
                elif evento.type == pygame.TEXTINPUT and self.escribiendo:
                    if evento.text != " ":
                        self.buffer += evento.text
                elif evento.type == pygame.MOUSEBUTTONDOWN and evento.button == 1:
                    self._clic(evento.pos)
            self._dibujar()
            pygame.display.flip()
            self.reloj.tick(60)
        if self.grabando and self.grabador is not None:
            self.grabador.detener()
        pygame.quit()

    def _cargar_voz(self) -> None:
        try:
            from voz.transcriptor import cargar

            cargar()
            self.voz_lista = True
        except Exception as exc:
            self.voz_error = str(exc)

    def _tecla_abajo(self, evento) -> None:
        if evento.key == pygame.K_ESCAPE:
            self.escribiendo = False
            pygame.key.stop_text_input()
            return
        if self.escribiendo:
            if evento.key == pygame.K_BACKSPACE:
                self.buffer = self.buffer[:-1]
            elif evento.key == pygame.K_RETURN:
                frase = self.buffer.strip()
                self.buffer = ""
                self.escribiendo = False
                pygame.key.stop_text_input()
                if frase:
                    self.aplicar_frase(frase)
            elif evento.key == pygame.K_SPACE:
                self.buffer += " "
            return
        if evento.key == pygame.K_SPACE and not self.grabando:
            self._empezar_grabacion()
        elif evento.key == pygame.K_r and not self.animando:
            self._nueva_partida()

    def _tecla_arriba(self, evento) -> None:
        if evento.key == pygame.K_SPACE and self.grabando and not self.escribiendo:
            self._terminar_grabacion()

    def _empezar_grabacion(self) -> None:
        if not self.voz_lista:
            if self.voz_error:
                self.mensaje = "No se pudo cargar el modelo de voz."
            else:
                self.mensaje = "El modelo de voz sigue cargando."
            return
        try:
            from voz.grabador import Grabador

            self.grabador = Grabador(RAIZ / "evaluacion" / "ultima.wav")
            self.grabador.iniciar()
            self.grabando = True
            self.mensaje = "Escuchando…"
        except Exception as exc:
            self.mensaje = str(exc)

    def _terminar_grabacion(self) -> None:
        self.grabando = False
        self.mensaje = "Transcribiendo…"
        self._dibujar()
        pygame.display.flip()
        try:
            ruta = self.grabador.detener()
            from voz.transcriptor import transcribir

            texto = transcribir(ruta)
        except Exception as exc:
            self.mensaje = f"No se pudo transcribir: {exc}"
            return
        self.ultima_frase = texto
        if not texto:
            self.mensaje = MOTIVOS["vacia"]
            return
        self.aplicar_frase(texto)

    def aplicar_frase(self, frase: str) -> None:
        if self.animando or self.partida.terminada():
            return
        self.ultima_frase = frase
        self.fen_de_la_frase = self.partida.fen()
        resultado = interpretar(self.partida.board, frase)
        self._aplicar_resultado(resultado)

    def _aplicar_resultado(self, resultado: dict) -> None:
        if resultado["tipo"] == "jugada":
            self._animar_uci(resultado["uci"])
        elif resultado["tipo"] == "ambigua":
            self.opciones = resultado["opciones"]
            self.mensaje = "Hay más de una pieza. Elige cuál."
        else:
            self.mensaje = MOTIVOS.get(resultado.get("motivo", ""), "No pude hacer esa jugada.")
            if resultado.get("motivo", "").startswith("sin_conexion"):
                self.mensaje = "El modelo no contestó. La partida sigue con las reglas."

    def _animar_uci(self, uci: str) -> None:
        try:
            mov = chess.Move.from_uci(uci)
        except ValueError:
            self.mensaje = MOTIVOS["ilegal"]
            return
        self._animar(mov)

    def _animar(self, mov: chess.Move) -> None:
        antes = self.partida.board.copy()
        if mov not in antes.legal_moves:
            self.mensaje = MOTIVOS["ilegal"]
            return
        self.sprites = []
        self.ocultas = set()
        for pieza, origen, destino in _trazos(antes, mov):
            x0, y0 = self._centro(origen)
            x1, y1 = self._centro(destino)
            self.sprites.append(
                {"simbolo": pieza.symbol(), "x0": x0, "y0": y0, "x1": x1, "y1": y1}
            )
            self.ocultas.add(destino)
        self.partida.board.push(mov)
        self.anim_inicio = time.perf_counter()
        self.animando = True
        self.seleccion = None
        self.opciones = []
        self.mensaje = self.partida.mensaje_estado()

    def _clic(self, pos) -> None:
        for boton in self.botones:
            if boton["rect"].collidepoint(pos):
                boton["accion"]()
                return
        casilla = self._casilla_en(pos)
        if casilla is None or self.animando or self.partida.terminada():
            self.escribiendo = False
            pygame.key.stop_text_input()
            return
        if self.seleccion is not None:
            candidatos = [
                mov
                for mov in self.partida.legales_desde(self.seleccion)
                if mov.to_square == casilla
            ]
            if candidatos:
                damas = [mov for mov in candidatos if mov.promotion in (None, chess.QUEEN)]
                self._animar(damas[0] if damas else candidatos[0])
                return
        pieza = self.partida.pieza(casilla)
        if pieza is not None and pieza.color == self.partida.board.turn:
            self.seleccion = casilla
            self.opciones = []
        else:
            self.seleccion = None

    def _nueva_partida(self) -> None:
        self.partida.reiniciar()
        self.seleccion = None
        self.opciones = []
        self.animando = False
        self.ocultas = set()
        self.sprites = []
        self.mensaje = "Partida nueva. Mantén espacio para hablar."

    def _comparar(self) -> None:
        if not self.ultima_frase:
            self.mensaje = "Primero di o escribe una jugada."
            return
        self.mensaje = "Consultando al modelo…"
        self._dibujar()
        pygame.display.flip()
        tablero = chess.Board(self.fen_de_la_frase)
        resultado = interpretar_llm(tablero, self.ultima_frase)
        if resultado["tipo"] == "jugada":
            self.mensaje = f"El modelo elige {resultado['uci']}."
        elif resultado["tipo"] == "ambigua":
            self.mensaje = "El modelo ve varias: " + ", ".join(resultado["opciones"])
        else:
            self._aplicar_resultado(resultado)

    def _dibujar(self) -> None:
        self.pantalla.fill(FONDO)
        self._dibujar_casillas()
        self._dibujar_piezas()
        self._dibujar_sprites()
        self._dibujar_panel()

    def _dibujar_casillas(self) -> None:
        legales = set()
        if self.seleccion is not None:
            legales = {mov.to_square for mov in self.partida.legales_desde(self.seleccion)}
        for fila in range(8):
            for columna in range(8):
                casilla = chess.square(columna, 7 - fila)
                rect = pygame.Rect(ORIGEN + columna * SQ, ORIGEN + fila * SQ, SQ, SQ)
                clara = (fila + columna) % 2 == 0
                pygame.draw.rect(self.pantalla, CLARO if clara else OSCURO, rect)
                if casilla == self.seleccion:
                    pygame.draw.rect(self.pantalla, MARCA, rect, 4)
                if casilla in legales:
                    pygame.draw.circle(self.pantalla, MARCA, rect.center, 10)

    def _dibujar_piezas(self) -> None:
        progreso = self._progreso()
        for fila in range(8):
            for columna in range(8):
                casilla = chess.square(columna, 7 - fila)
                if self.animando and progreso < 1 and casilla in self.ocultas:
                    continue
                pieza = self.partida.pieza(casilla)
                if pieza is None:
                    continue
                self._dibujar_pieza(pieza.symbol(), self._centro(casilla))

    def _dibujar_sprites(self) -> None:
        progreso = self._progreso()
        if not self.animando or progreso >= 1:
            return
        for sprite in self.sprites:
            x = sprite["x0"] + (sprite["x1"] - sprite["x0"]) * progreso
            y = sprite["y0"] + (sprite["y1"] - sprite["y0"]) * progreso
            self._dibujar_pieza(sprite["simbolo"], (int(x), int(y)))

    def _dibujar_pieza(self, simbolo: str, centro: tuple[int, int]) -> None:
        blanca = simbolo.isupper()
        fondo = (62, 48, 36) if blanca else (248, 240, 226)
        tinta = (255, 250, 240) if blanca else (28, 22, 18)
        pygame.draw.circle(self.pantalla, fondo, centro, 28)
        imagen = self.fuente_pieza.render(SIMBOLOS.get(simbolo, simbolo), True, tinta)
        self.pantalla.blit(imagen, imagen.get_rect(center=centro))

    def _dibujar_panel(self) -> None:
        panel = pygame.Rect(ORIGEN + SQ * 8 + 20, ORIGEN, ANCHO_PANEL, SQ * 8)
        pygame.draw.rect(self.pantalla, PANEL, panel, border_radius=8)
        self.botones = []
        y = panel.y + 16
        y = self._linea("Ajedrez por voz", self.fuente, y, panel)
        estado_voz = "voz lista" if self.voz_lista else "cargando voz"
        if self.voz_error:
            estado_voz = "voz no disponible"
        y = self._linea(estado_voz, self.fuente_chica, y, panel)
        y += 8
        y = self._parrafo(self.mensaje, y, panel)
        if self.ultima_frase:
            y += 6
            y = self._parrafo(f"Oí: {self.ultima_frase}", y, panel)
        y += 12
        self._boton(panel, y, "Nueva partida", self._nueva_partida)
        y += 46
        self._boton(panel, y, "Comparar con el modelo", self._comparar)
        y += 46
        for uci in self.opciones:
            self._boton(panel, y, _texto_opcion(uci), lambda elegido=uci: self._animar_uci(elegido))
            y += 46
        caja = pygame.Rect(panel.x + 16, panel.bottom - 52, panel.width - 32, 36)
        pygame.draw.rect(self.pantalla, (24, 18, 14), caja, border_radius=6)
        pygame.draw.rect(self.pantalla, MARCA if self.escribiendo else (120, 96, 70), caja, 2, border_radius=6)
        visible = self.buffer if self.escribiendo else "Escribe una jugada y Enter"
        color = TEXTO if self.escribiendo and self.buffer else (170, 150, 130)
        imagen = self.fuente_chica.render(visible[-32:], True, color)
        self.pantalla.blit(imagen, (caja.x + 8, caja.y + 8))
        self.botones.append({"rect": caja, "accion": self._enfocar})

    def _enfocar(self) -> None:
        self.escribiendo = True
        pygame.key.start_text_input()

    def _boton(self, panel, y, texto, accion) -> None:
        rect = pygame.Rect(panel.x + 16, y, panel.width - 32, 36)
        pygame.draw.rect(self.pantalla, (78, 58, 40), rect, border_radius=6)
        imagen = self.fuente_chica.render(texto, True, TEXTO)
        self.pantalla.blit(imagen, imagen.get_rect(center=rect.center))
        self.botones.append({"rect": rect, "accion": accion})

    def _linea(self, texto, fuente, y, panel) -> int:
        imagen = fuente.render(texto, True, TEXTO)
        self.pantalla.blit(imagen, (panel.x + 16, y))
        return y + imagen.get_height() + 4

    def _parrafo(self, texto, y, panel) -> int:
        palabras = texto.split()
        linea = ""
        for palabra in palabras:
            prueba = f"{linea} {palabra}".strip()
            if self.fuente_chica.size(prueba)[0] > panel.width - 32:
                imagen = self.fuente_chica.render(linea, True, TEXTO)
                self.pantalla.blit(imagen, (panel.x + 16, y))
                y += imagen.get_height() + 2
                linea = palabra
            else:
                linea = prueba
        if linea:
            imagen = self.fuente_chica.render(linea, True, TEXTO)
            self.pantalla.blit(imagen, (panel.x + 16, y))
            y += imagen.get_height() + 2
        return y

    def _progreso(self) -> float:
        if not self.animando:
            return 1
        t = (time.perf_counter() - self.anim_inicio) / DURACION
        if t >= 1:
            self.animando = False
            self.ocultas = set()
            self.sprites = []
            return 1
        return t * t * (3 - 2 * t)

    def _centro(self, casilla: int) -> tuple[int, int]:
        columna = chess.square_file(casilla)
        fila = 7 - chess.square_rank(casilla)
        return ORIGEN + columna * SQ + SQ // 2, ORIGEN + fila * SQ + SQ // 2

    def _casilla_en(self, pos) -> int | None:
        x, y = pos
        columna = (x - ORIGEN) // SQ
        fila = (y - ORIGEN) // SQ
        if not (0 <= columna < 8 and 0 <= fila < 8):
            return None
        if x - ORIGEN >= SQ * 8 or y - ORIGEN >= SQ * 8:
            return None
        return chess.square(columna, 7 - fila)


def _trazos(antes: chess.Board, mov: chess.Move):
    trazos = [(antes.piece_at(mov.from_square), mov.from_square, mov.to_square)]
    if antes.is_castling(mov):
        fila = chess.square_rank(mov.from_square)
        if chess.square_file(mov.to_square) > chess.square_file(mov.from_square):
            origen, destino = chess.square(7, fila), chess.square(5, fila)
        else:
            origen, destino = chess.square(0, fila), chess.square(3, fila)
        trazos.append((antes.piece_at(origen), origen, destino))
    return trazos


def _texto_opcion(uci: str) -> str:
    extra = f"={uci[4]}" if len(uci) > 4 else ""
    return f"{uci[0:2]} → {uci[2:4]}{extra}"

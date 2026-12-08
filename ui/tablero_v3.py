"""Animación en cola, una pieza a la vez, como la movería un electroimán.

La pieza capturada busca con Dijkstra el camino más barato hasta el panel.
Una casilla vacía cuesta 1; apartar una pieza, o una dama de reserva, cuesta 3.
El pasillo forma parte del mismo grafo, así que rodear solo gana cuando es más corto.

Para verla, en main.py cambia la importación a ui.tablero_v3.
"""
import heapq
import math
import threading
import time
from pathlib import Path

import chess
import pygame

from interprete.llm import interpretar as interpretar_llm
from interprete.reglas import interpretar
from juego.partida import Partida

ANCHO_PANEL = 320
MARGEN = 16
DESLIZAR = 1.05
APARTAR = 0.55
VUELO = 1.15
PASO_L = 0.2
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
        self.pantalla = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        self.ancho, self.alto = self.pantalla.get_size()
        self._calcular_layout()
        self.reloj = pygame.time.Clock()
        self.fuente = pygame.font.SysFont("segoe ui", 18)
        self.fuente_chica = pygame.font.SysFont("segoe ui", 15)
        self.fuente_pieza = pygame.font.SysFont("segoe ui symbol", self.tam_pieza)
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
        self.anim_duracion = 0.0
        self.mov_pendiente = None
        self.hueco = None
        self.dama_en_camino = None
        self.sprites = []
        self.ocultas = set()
        self.reservas_ocultas = set()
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
            if self.escribiendo:
                self.escribiendo = False
                pygame.key.stop_text_input()
            else:
                pygame.event.post(pygame.event.Event(pygame.QUIT))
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
        self.reservas_ocultas = set()
        self.hueco = None
        self.dama_en_camino = antes.turn if mov.promotion else None
        comida = _pieza_capturada(antes, mov)
        if comida is None:
            duracion = self._animar_desliz(antes, mov)
        else:
            duracion = self._animar_captura(antes, mov, comida)
        self.mov_pendiente = mov
        self.anim_duracion = duracion
        self.anim_inicio = time.perf_counter()
        self.animando = True
        self.seleccion = None
        self.opciones = []
        futuro = antes.copy()
        futuro.push(mov)
        self.mensaje = Partida(futuro.fen()).mensaje_estado()

    def _animar_desliz(self, antes: chess.Board, mov: chess.Move) -> float:
        if antes.is_castling(mov):
            return self._animar_enroque(antes, mov)
        pieza = antes.piece_at(mov.from_square)
        if pieza.piece_type == chess.KNIGHT:
            return self._animar_caballo(antes, mov, 0.0)
        return self._compilar(
            self._con_dama(
                [
                    {
                        "casilla": mov.from_square,
                        "simbolo": pieza.symbol(),
                        "puntos": self._puntos_de(_pasos_entre(mov.from_square, mov.to_square)),
                    }
                ],
                mov,
                pieza,
            ),
            0.0,
        )

    def _animar_caballo(self, antes: chess.Board, mov: chess.Move, t0: float) -> float:
        pieza = antes.piece_at(mov.from_square)
        return self._compilar(self._viajes_caballo(antes, mov, pieza), t0)

    def _viajes_caballo(self, antes: chess.Board, mov: chess.Move, pieza: chess.Piece) -> list[dict]:
        ruta = _elegir_ruta_caballo(antes, mov.from_square, mov.to_square)
        plan = _plan_huecos(antes, ruta)
        viajes = []
        for original, desde, hasta in plan:
            simbolo = antes.piece_at(original).symbol()
            viajes.append(self._viaje(original, simbolo, [desde, hasta]))
        viajes.append(self._viaje(mov.from_square, _simbolo_jugada(pieza, mov), ruta))
        for original, desde, hasta in reversed(plan):
            simbolo = antes.piece_at(original).symbol()
            viajes.append(self._viaje(original, simbolo, [hasta, desde]))
        return viajes

    def _animar_enroque(self, antes: chess.Board, mov: chess.Move) -> float:
        torre_desde, torre_hasta = _torre_enroque(mov)
        torre = antes.piece_at(torre_desde)
        rey = antes.piece_at(mov.from_square)
        return self._compilar(
            [
                self._viaje_puntos(torre_desde, torre.symbol(), [self._centro(torre_desde), self._fuera(torre_desde)]),
                self._viaje(mov.from_square, rey.symbol(), _pasos_entre(mov.from_square, mov.to_square)),
                self._viaje_puntos(torre_desde, torre.symbol(), self._puntos_por_pasillo(torre_desde, torre_hasta)),
            ],
            0.0,
        )

    def _fuera(self, casilla: int) -> tuple[int, int]:
        x, y = self._centro(casilla)
        if chess.square_rank(casilla) == 0:
            return x, y + self.pasillo
        return x, y - self.pasillo

    def _animar_captura(self, antes: chess.Board, mov: chess.Move, comida: tuple[int, chess.Piece]) -> float:
        casilla, pieza_comida = comida
        simbolo = pieza_comida.symbol()
        blancas, negras = _capturas(antes)
        lista = blancas if antes.turn == chess.WHITE else negras
        indice = _indice_insercion(lista, simbolo)
        lado = "blancas" if antes.turn == chess.WHITE else "negras"
        self.hueco = {"lado": lado, "indice": indice, "simbolo": simbolo}
        slot = self._pos_captura(lado, indice)
        puntos_comida, apartados = self._ruta_captura(antes, casilla, mov.from_square, slot)
        viajes = []
        for apartado in apartados:
            if apartado["tipo"] == "reserva":
                self.reservas_ocultas.add(apartado["marca"])
            viajes.append(self._viaje_apartado(apartado, False))
        viajes.append(self._viaje_puntos(casilla, simbolo, puntos_comida))
        for apartado in reversed(apartados):
            viajes.append(self._viaje_apartado(apartado, True))
        pieza = antes.piece_at(mov.from_square)
        if pieza.piece_type == chess.KNIGHT:
            virtual = antes.copy()
            virtual.remove_piece_at(casilla)
            viajes.extend(self._viajes_caballo(virtual, mov, pieza))
        else:
            viajes.append(
                self._viaje(
                    mov.from_square,
                    pieza.symbol(),
                    _pasos_entre(mov.from_square, mov.to_square),
                )
            )
        viajes = self._con_dama(viajes, mov, pieza)
        return self._compilar(viajes, 0.0)

    def _con_dama(self, viajes: list[dict], mov: chess.Move, pieza: chess.Piece) -> list[dict]:
        if not mov.promotion:
            return viajes
        simbolo = "Q" if pieza.color == chess.WHITE else "q"
        clave = -1 if pieza.color == chess.WHITE else -2
        dama, peon, entrada = self._rutas_coronacion(pieza.color, mov.to_square)
        viajes.append(self._viaje_puntos(clave, simbolo, dama))
        viajes.append(self._viaje_puntos(mov.from_square, pieza.symbol(), peon))
        viajes.append(self._viaje_puntos(clave, simbolo, entrada))
        return viajes

    def _viaje(self, casilla: int, simbolo: str, casillas: list[int]) -> dict:
        return self._viaje_puntos(casilla, simbolo, self._puntos_de(casillas))

    def _viaje_puntos(self, casilla: int, simbolo: str, puntos: list[tuple[int, int]]) -> dict:
        return {"casilla": casilla, "simbolo": simbolo, "puntos": puntos}

    def _viaje_apartado(self, apartado: dict, regreso: bool) -> dict:
        if apartado["tipo"] == "tablero":
            origen, destino = apartado["casilla"], apartado["hacia"]
            if regreso:
                origen, destino = destino, origen
            return self._viaje(apartado["casilla"], apartado["simbolo"], [origen, destino])
        puntos = list(reversed(apartado["puntos"])) if regreso else apartado["puntos"]
        return self._viaje_puntos(apartado["clave"], apartado["simbolo"], puntos)

    def _puntos_de(self, casillas: list[int]) -> list[tuple[int, int]]:
        return [self._centro(casilla) for casilla in casillas]

    def _compilar(self, viajes: list[dict], t0: float) -> float:
        por_casilla: dict[int, dict] = {}
        t = t0
        for viaje in viajes:
            info = por_casilla.get(viaje["casilla"])
            if info is None:
                info = {"simbolo": viaje["simbolo"], "tramos": [], "fin": t0, "pos": viaje["puntos"][0]}
                por_casilla[viaje["casilla"]] = info
            info["simbolo"] = viaje["simbolo"]
            if t > info["fin"]:
                info["tramos"].append(
                    {"t0": info["fin"], "t1": t, "a": info["pos"], "b": info["pos"], "arco": False}
                )
            rectos, t = _tramos_rectos(viaje["puntos"], t)
            info["tramos"].extend(rectos)
            info["fin"] = t
            info["pos"] = viaje["puntos"][-1]
        for casilla, info in por_casilla.items():
            if info["tramos"]:
                self._agregar_tramos(info["simbolo"], casilla, info["tramos"])
        return t

    def _puntos_por_pasillo(self, desde: int, hasta: int) -> list[tuple[int, int]]:
        fila = chess.square_rank(desde)
        f0, f1 = chess.square_file(desde), chess.square_file(hasta)
        paso = 1 if f1 > f0 else -1
        puntos = []
        archivo = f0
        while True:
            puntos.append(self._fuera(chess.square(archivo, fila)))
            if archivo == f1:
                break
            archivo += paso
        puntos.append(self._centro(hasta))
        return puntos

    def _pasillos(self) -> dict[str, int]:
        return {
            "izquierda": self.origen_x - self.pasillo // 2,
            "derecha": self.origen_x + self.sq * 8 + self.pasillo // 2,
            "arriba": self.origen_y - self.pasillo // 2,
            "abajo": self.origen_y + self.sq * 8 + self.pasillo // 2,
        }

    def _coords_pasillo(self) -> dict[tuple, tuple[int, int]]:
        pasillo = self._pasillos()
        coords = {}
        for fila in range(8):
            _, y = self._centro(chess.square(0, fila))
            coords[("L", fila)] = (pasillo["izquierda"], y)
            _, y = self._centro(chess.square(7, fila))
            coords[("R", fila)] = (pasillo["derecha"], y)
        for archivo in range(8):
            x, _ = self._centro(chess.square(archivo, 7))
            coords[("T", archivo)] = (x, pasillo["arriba"])
            x, _ = self._centro(chess.square(archivo, 0))
            coords[("B", archivo)] = (x, pasillo["abajo"])
        coords[("C", "TL")] = (pasillo["izquierda"], pasillo["arriba"])
        coords[("C", "TR")] = (pasillo["derecha"], pasillo["arriba"])
        coords[("C", "BL")] = (pasillo["izquierda"], pasillo["abajo"])
        coords[("C", "BR")] = (pasillo["derecha"], pasillo["abajo"])
        return coords

    def _coord(self, nodo: tuple, coords: dict[tuple, tuple[int, int]]) -> tuple[int, int]:
        if nodo[0] == "b":
            return self._centro(nodo[1])
        return coords[nodo]

    def _grafo_captura(self) -> tuple[dict[tuple, set[tuple]], dict[tuple, tuple[int, int]]]:
        coords = self._coords_pasillo()
        grafo: dict[tuple, set[tuple]] = {nodo: set() for nodo in coords}

        def unir(a: tuple, b: tuple) -> None:
            grafo.setdefault(a, set()).add(b)
            grafo.setdefault(b, set()).add(a)

        for casilla in chess.SQUARES:
            nodo = ("b", casilla)
            grafo.setdefault(nodo, set())
            for vecina in _adyacentes(casilla):
                if casilla < vecina:
                    unir(nodo, ("b", vecina))
            archivo, fila = chess.square_file(casilla), chess.square_rank(casilla)
            if archivo == 0:
                unir(nodo, ("L", fila))
            if archivo == 7:
                unir(nodo, ("R", fila))
            if fila == 7:
                unir(nodo, ("T", archivo))
            if fila == 0:
                unir(nodo, ("B", archivo))
        for fila in range(7):
            unir(("L", fila), ("L", fila + 1))
            unir(("R", fila), ("R", fila + 1))
        for archivo in range(7):
            unir(("T", archivo), ("T", archivo + 1))
            unir(("B", archivo), ("B", archivo + 1))
        unir(("L", 7), ("C", "TL"))
        unir(("T", 0), ("C", "TL"))
        unir(("R", 7), ("C", "TR"))
        unir(("T", 7), ("C", "TR"))
        unir(("L", 0), ("C", "BL"))
        unir(("B", 0), ("C", "BL"))
        unir(("R", 0), ("C", "BR"))
        unir(("B", 7), ("C", "BR"))
        return grafo, coords

    def _reservas_de_pasillo(self, tablero: chess.Board) -> list[dict]:
        reservas = []
        coords = self._coords_pasillo()
        holgura = self.radio_pieza * 2
        for color, dama, peon, base in (
            (chess.WHITE, "Q", "P", -10),
            (chess.BLACK, "q", "p", -30),
        ):
            if self.dama_en_camino == color:
                continue
            guardados = _hay_promovida(tablero, color)
            piezas = []
            if guardados == 0:
                clave = -1 if color == chess.WHITE else -2
                piezas.append((dama, self._reserva_dama(color), (color, "dama"), clave))
            else:
                x, y = self._reserva_dama(color)
                sentido = self._sentido_reserva(color)
                paso = self.radio_pieza * 2 + 6
                for indice in range(guardados):
                    centro = (x, y + sentido * indice * paso)
                    piezas.append((peon, centro, (color, indice), base - indice))
            for simbolo, centro, marca, clave in piezas:
                nodos = {
                    nodo
                    for nodo, pos in coords.items()
                    if math.hypot(pos[0] - centro[0], pos[1] - centro[1]) < holgura
                }
                if nodos:
                    reservas.append(
                        {
                            "simbolo": simbolo,
                            "centro": centro,
                            "marca": marca,
                            "clave": clave,
                            "nodos": nodos,
                        }
                    )
        return reservas

    def _puede_apartarse(self, antes: chess.Board, casilla: int, origen: int) -> bool:
        for vecina in _adyacentes(casilla):
            if vecina != origen and antes.piece_at(vecina) is None:
                return True
        return False

    def _peso_nodo(
        self,
        nodo: tuple,
        antes: chess.Board,
        origen: int,
        mover: int,
        reservas: list[dict],
        prohibidos: set[tuple],
    ) -> int | None:
        if nodo in prohibidos:
            return None
        for reserva in reservas:
            if nodo in reserva["nodos"]:
                return 3
        if nodo[0] != "b":
            return 1
        casilla = nodo[1]
        if casilla == origen:
            return None
        pieza = antes.piece_at(casilla)
        if pieza is None:
            return 1
        if casilla == mover or pieza.piece_type == chess.KING:
            return None
        if self._puede_apartarse(antes, casilla, origen):
            return 3
        return None

    def _pasos_recta(self, a: tuple[int, int], b: tuple[int, int]) -> int:
        dist = math.hypot(b[0] - a[0], b[1] - a[1])
        if dist < 1:
            return 0
        return max(1, int(round(dist / self.sq)))

    def _dijkstra(
        self,
        antes: chess.Board,
        origen: int,
        mover: int,
        slot: tuple[int, int],
        reservas: list[dict],
        prohibidos: set[tuple],
        grafo: dict[tuple, set[tuple]],
        coords: dict[tuple, tuple[int, int]],
    ) -> list[tuple] | None:
        inicio = ("b", origen)
        meta = ("G",)
        dist = {inicio: 0}
        previo = {inicio: None}
        vistos = set()
        seq = 0
        cola = [(0, seq, inicio)]
        while cola:
            costo, _, actual = heapq.heappop(cola)
            if actual in vistos or costo != dist[actual]:
                continue
            vistos.add(actual)
            if actual == meta:
                break
            for vecino in sorted(grafo.get(actual, ()), key=lambda nodo: (nodo[0], str(nodo[1]))):
                peso = self._peso_nodo(vecino, antes, origen, mover, reservas, prohibidos)
                if peso is None:
                    continue
                self._relajar(dist, previo, cola, seq, actual, vecino, costo + peso)
                seq += 1
            if actual[0] == "L":
                peso = self._peso_hasta_slot(coords[actual], slot)
                self._relajar(dist, previo, cola, seq, actual, meta, costo + peso)
                seq += 1
        if meta not in dist:
            return None
        camino = []
        cursor = meta
        while cursor is not None:
            camino.append(cursor)
            cursor = previo[cursor]
        camino.reverse()
        return camino

    def _relajar(self, dist, previo, cola, seq, actual, vecino, nuevo) -> None:
        if nuevo < dist.get(vecino, 10**9):
            dist[vecino] = nuevo
            previo[vecino] = actual
            heapq.heappush(cola, (nuevo, seq, vecino))

    def _peso_hasta_slot(self, origen: tuple[int, int], slot: tuple[int, int]) -> int:
        izquierda = self._pasillos()["izquierda"]
        alineado = (izquierda, slot[1])
        return self._pasos_recta(origen, alineado) + self._pasos_recta(alineado, slot) + 1

    def _puntos_de_nodos(
        self,
        nodos: list[tuple],
        coords: dict[tuple, tuple[int, int]],
        slot: tuple[int, int],
    ) -> list[tuple[int, int]]:
        puntos = [self._coord(nodo, coords) for nodo in nodos if nodo != ("G",)]
        puntos.append((self._pasillos()["izquierda"], slot[1]))
        puntos.append(slot)
        return self._escalonar(puntos)

    def _lejos_de_segmentos(self, punto: tuple[int, int], puntos: list[tuple[int, int]], extra: list[tuple[int, int]]) -> bool:
        holgura = self.radio_pieza * 2 + 6
        for otro in extra:
            if math.hypot(punto[0] - otro[0], punto[1] - otro[1]) < holgura:
                return False
        if len(puntos) < 2:
            return True
        for a, b in zip(puntos, puntos[1:]):
            if _distancia_segmento(punto, a, b) < holgura:
                return False
        return True

    def _hueco_tablero(
        self,
        casilla: int,
        antes: chess.Board,
        en_camino: set[int],
        usados: set[int],
        origen: int,
    ) -> int | None:
        for vecina in _adyacentes(casilla):
            if vecina in en_camino or vecina in usados or vecina == origen:
                continue
            if antes.piece_at(vecina) is not None:
                continue
            return vecina
        return None

    def _destino_reserva(
        self,
        reserva: dict,
        grafo: dict[tuple, set[tuple]],
        en_camino: set[tuple],
        puntos: list[tuple[int, int]],
        antes: chess.Board,
        origen: int,
        mover: int,
        coords: dict[tuple, tuple[int, int]],
        ocupados: list[tuple[int, int]],
    ) -> tuple[int, int] | None:
        candidatos = []
        for nodo in reserva["nodos"]:
            for vecino in grafo.get(nodo, ()):
                if vecino in en_camino:
                    continue
                if vecino[0] == "b":
                    casilla = vecino[1]
                    if casilla in (origen, mover) or antes.piece_at(casilla) is not None:
                        continue
                    punto = self._centro(casilla)
                else:
                    punto = coords[vecino]
                if self._lejos_de_segmentos(punto, puntos, ocupados):
                    candidatos.append(punto)
        if not candidatos:
            return None
        cx, cy = reserva["centro"]
        return min(candidatos, key=lambda punto: math.hypot(punto[0] - cx, punto[1] - cy))

    def _apartar_camino(
        self,
        antes: chess.Board,
        origen: int,
        mover: int,
        nodos: list[tuple],
        puntos: list[tuple[int, int]],
        reservas: list[dict],
        grafo: dict[tuple, set[tuple]],
        coords: dict[tuple, tuple[int, int]],
    ) -> tuple[list[dict], tuple | None]:
        en_camino = set(nodos)
        casillas = {nodo[1] for nodo in nodos if nodo[0] == "b"}
        usados: set[int] = set()
        ocupados: list[tuple[int, int]] = []
        apartados = []
        vistos = set()
        for nodo in nodos:
            if nodo[0] == "b" and nodo[1] != origen and antes.piece_at(nodo[1]) is not None:
                hueco = self._hueco_tablero(nodo[1], antes, casillas, usados, origen)
                if hueco is None:
                    return [], nodo
                usados.add(hueco)
                ocupados.append(self._centro(hueco))
                apartados.append(
                    {
                        "tipo": "tablero",
                        "casilla": nodo[1],
                        "hacia": hueco,
                        "simbolo": antes.piece_at(nodo[1]).symbol(),
                    }
                )
            for reserva in reservas:
                if nodo not in reserva["nodos"] or reserva["clave"] in vistos:
                    continue
                destino = self._destino_reserva(
                    reserva, grafo, en_camino, puntos, antes, origen, mover, coords, ocupados
                )
                if destino is None:
                    return [], nodo
                vistos.add(reserva["clave"])
                ocupados.append(destino)
                apartados.append(
                    {
                        "tipo": "reserva",
                        "clave": reserva["clave"],
                        "simbolo": reserva["simbolo"],
                        "marca": reserva["marca"],
                        "puntos": self._escalonar([reserva["centro"], destino]),
                    }
                )
        return apartados, None

    def _ruta_captura(
        self,
        antes: chess.Board,
        origen: int,
        mover: int,
        slot: tuple[int, int],
    ) -> tuple[list[tuple[int, int]], list[dict]]:
        reservas = self._reservas_de_pasillo(antes)
        grafo, coords = self._grafo_captura()
        prohibidos: set[tuple] = set()
        for _ in range(48):
            nodos = self._dijkstra(antes, origen, mover, slot, reservas, prohibidos, grafo, coords)
            if nodos is None:
                break
            puntos = self._puntos_de_nodos(nodos, coords, slot)
            apartados, fallo = self._apartar_camino(
                antes, origen, mover, nodos, puntos, reservas, grafo, coords
            )
            if fallo is None:
                return puntos, apartados
            prohibidos.add(fallo)
        return self._escalonar([self._centro(origen), slot]), []

    def _sprite(self, simbolo: str, casilla: int, tramos: list[dict]) -> None:
        self.sprites.append({"simbolo": simbolo, "casilla": casilla, "tramos": tramos})
        self.ocultas.add(casilla)

    def _agregar_tramos(self, simbolo: str, casilla: int, tramos: list[dict]) -> None:
        for sprite in self.sprites:
            if sprite["casilla"] == casilla:
                sprite["tramos"].extend(tramos)
                sprite["simbolo"] = simbolo
                return
        self._sprite(simbolo, casilla, tramos)

    def _obstaculos(self, antes: chess.Board, casilla_comida: int, inicio: tuple[int, int], fin: tuple[int, int]) -> list[dict]:
        holgura = self.radio_pieza * 2 + 6
        obstaculos = []
        for casilla, pieza in antes.piece_map().items():
            if casilla == casilla_comida:
                continue
            centro = self._centro(casilla)
            dist = _distancia_segmento(centro, inicio, fin)
            if dist >= holgura:
                continue
            px, py = _lado_salida(inicio, fin, centro)
            empuje = holgura - dist
            obstaculos.append(
                {
                    "casilla": casilla,
                    "simbolo": pieza.symbol(),
                    "centro": centro,
                    "aparte": (centro[0] + px * empuje, centro[1] + py * empuje),
                }
            )
        return obstaculos

    def _pos_captura(self, lado: str, indice: int) -> tuple[int, int]:
        x, y, ancho = self._zona_capturas(lado)
        return self._casilla_grupo(x, y, ancho, indice)

    def _zona_capturas(self, lado: str) -> tuple[int, int, int]:
        mitad = self.origen_y + (self.sq * 8) // 2
        x = MARGEN + 16
        ancho = self.ancho_capturas - 32
        y = self.origen_y + 44 if lado == "negras" else mitad + 44
        return x, y, ancho

    def _casilla_grupo(self, x: int, y: int, ancho: int, indice: int) -> tuple[int, int]:
        paso = self.radio_pieza * 2 + 8
        columnas = max(1, ancho // paso)
        return (
            x + paso // 2 + (indice % columnas) * paso,
            y + paso // 2 + (indice // columnas) * paso,
        )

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
        self.mov_pendiente = None
        self.hueco = None
        self.dama_en_camino = None
        self.ocultas = set()
        self.reservas_ocultas = set()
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

    def _calcular_layout(self) -> None:
        reserva = 240
        ancho_libre = self.ancho - ANCHO_PANEL - reserva - MARGEN * 4
        alto_libre = self.alto - MARGEN * 2
        self.sq = max(36, min(ancho_libre // 10, alto_libre // 10))
        tablero = self.sq * 8
        self.pasillo = self.sq
        self.origen_y = (self.alto - tablero) // 2
        sobra = self.ancho - tablero - 2 * self.pasillo - ANCHO_PANEL - MARGEN * 3
        self.ancho_capturas = max(reserva, sobra)
        self.origen_x = MARGEN + self.ancho_capturas + MARGEN + self.pasillo
        self.panel_x = self.origen_x + tablero + self.pasillo + MARGEN
        self.tam_pieza = max(28, int(self.sq * 0.55))
        self.radio_pieza = max(16, int(self.sq * 0.34))

    def _dibujar(self) -> None:
        self._actualizar_animacion()
        self.pantalla.fill(FONDO)
        self._dibujar_capturas()
        self._dibujar_casillas()
        self._dibujar_piezas()
        self._dibujar_reservas()
        self._dibujar_sprites()
        self._dibujar_panel()

    def _dibujar_reservas(self) -> None:
        for color, dama, peon in ((chess.WHITE, "Q", "P"), (chess.BLACK, "q", "p")):
            guardados = _hay_promovida(self.partida.board, color)
            if (
                self.dama_en_camino != color
                and guardados == 0
                and (color, "dama") not in self.reservas_ocultas
            ):
                self._dibujar_pieza(dama, self._reserva_dama(color))
            if self.dama_en_camino == color:
                continue
            x, y = self._reserva_dama(color)
            sentido = self._sentido_reserva(color)
            paso = self.radio_pieza * 2 + 6
            for indice in range(guardados):
                if (color, indice) in self.reservas_ocultas:
                    continue
                self._dibujar_pieza(peon, (x, y + sentido * indice * paso))

    def _reserva_dama(self, color: chess.Color) -> tuple[int, int]:
        x = self.origen_x + self.sq * 8 + self.pasillo // 2
        fila = 1 if color == chess.WHITE else 6
        return x, self.origen_y + fila * self.sq + self.sq // 2

    def _sentido_reserva(self, color: chess.Color) -> int:
        return -1 if color == chess.WHITE else 1

    def _rutas_coronacion(
        self, color: chess.Color, destino: int
    ) -> tuple[list[tuple[int, int]], list[tuple[int, int]], list[tuple[int, int]]]:
        puesto = self._reserva_dama(color)
        banco = self._asiento_peon(color)
        casilla = self._centro(destino)
        borde = self._borde_coronacion(color)
        derecho = self.origen_x + self.sq * 8 + self.pasillo // 2
        frente = (casilla[0], borde)
        espera = (casilla[0] - self.sq, borde)
        dama = self._escalonar([puesto, (derecho, borde), espera])
        peon = self._escalonar([casilla, frente, (derecho, borde), banco])
        entrada = self._escalonar([espera, frente, casilla])
        return dama, peon, entrada

    def _asiento_peon(self, color: chess.Color) -> tuple[int, int]:
        x, y = self._reserva_dama(color)
        indice = _hay_promovida(self.partida.board, color)
        return x, y + self._sentido_reserva(color) * indice * (self.radio_pieza * 2 + 6)

    def _borde_coronacion(self, color: chess.Color) -> int:
        if color == chess.WHITE:
            return self.origen_y - self.pasillo // 2
        return self.origen_y + self.sq * 8 + self.pasillo // 2

    def _escalonar(self, esquinas: list[tuple[int, int]]) -> list[tuple[int, int]]:
        puntos = [esquinas[0]]
        for destino in esquinas[1:]:
            origen = puntos[-1]
            dx, dy = destino[0] - origen[0], destino[1] - origen[1]
            dist = math.hypot(dx, dy)
            if dist < 1:
                continue
            pasos = max(1, int(round(dist / self.sq)))
            for indice in range(1, pasos + 1):
                avance = indice / pasos
                puntos.append((int(origen[0] + dx * avance), int(origen[1] + dy * avance)))
        return puntos

    def _dibujar_casillas(self) -> None:
        legales = set()
        if self.seleccion is not None:
            legales = {mov.to_square for mov in self.partida.legales_desde(self.seleccion)}
        for fila in range(8):
            for columna in range(8):
                casilla = chess.square(columna, 7 - fila)
                rect = pygame.Rect(
                    self.origen_x + columna * self.sq,
                    self.origen_y + fila * self.sq,
                    self.sq,
                    self.sq,
                )
                clara = (fila + columna) % 2 == 0
                pygame.draw.rect(self.pantalla, CLARO if clara else OSCURO, rect)
                color_coord = OSCURO if clara else CLARO
                if columna == 0:
                    numero = self.fuente_chica.render(str(8 - fila), True, color_coord)
                    self.pantalla.blit(numero, (rect.x + 4, rect.y + 2))
                if fila == 7:
                    letra = self.fuente_chica.render(chr(ord("a") + columna), True, color_coord)
                    self.pantalla.blit(
                        letra,
                        (rect.right - letra.get_width() - 4, rect.bottom - letra.get_height() - 2),
                    )
                if casilla == self.seleccion:
                    pygame.draw.rect(self.pantalla, MARCA, rect, 4)
                if casilla in legales:
                    pygame.draw.circle(self.pantalla, MARCA, rect.center, 10)

    def _dibujar_piezas(self) -> None:
        for fila in range(8):
            for columna in range(8):
                casilla = chess.square(columna, 7 - fila)
                if self.animando and casilla in self.ocultas:
                    continue
                pieza = self.partida.pieza(casilla)
                if pieza is None:
                    continue
                self._dibujar_pieza(pieza.symbol(), self._centro(casilla))

    def _dibujar_sprites(self) -> None:
        if not self.animando:
            return
        t = time.perf_counter() - self.anim_inicio
        for sprite in self.sprites:
            x, y = _punto_sprite(sprite, t)
            self._dibujar_pieza(sprite["simbolo"], (int(x), int(y)))

    def _dibujar_pieza(
        self,
        simbolo: str,
        centro: tuple[int, int],
        radio: int | None = None,
        fuente: pygame.font.Font | None = None,
    ) -> None:
        blanca = simbolo.isupper()
        fondo = (62, 48, 36) if blanca else (248, 240, 226)
        tinta = (255, 250, 240) if blanca else (28, 22, 18)
        pygame.draw.circle(self.pantalla, fondo, centro, self.radio_pieza if radio is None else radio)
        imagen = (self.fuente_pieza if fuente is None else fuente).render(
            SIMBOLOS.get(simbolo, simbolo), True, tinta
        )
        self.pantalla.blit(imagen, imagen.get_rect(center=centro))

    def _dibujar_capturas(self) -> None:
        panel = pygame.Rect(MARGEN, self.origen_y, self.ancho_capturas, self.sq * 8)
        pygame.draw.rect(self.pantalla, PANEL, panel, border_radius=8)
        mitad = panel.centery
        pygame.draw.line(
            self.pantalla,
            (78, 58, 40),
            (panel.x + 16, mitad),
            (panel.right - 16, mitad),
            1,
        )
        por_blancas, por_negras, hueco_blancas, hueco_negras = self._listas_captura()
        self._linea("Negras capturaron", self.fuente_chica, panel.y + 14, panel)
        self._grupo_capturas(por_negras, panel.x + 16, panel.y + 44, panel.width - 32, hueco_negras)
        self._linea("Blancas capturaron", self.fuente_chica, mitad + 14, panel)
        self._grupo_capturas(por_blancas, panel.x + 16, mitad + 44, panel.width - 32, hueco_blancas)

    def _listas_captura(self) -> tuple[list[str], list[str], int | None, int | None]:
        blancas, negras = _capturas(self.partida.board)
        blancas, negras = list(blancas), list(negras)
        hueco_blancas = hueco_negras = None
        if self.animando and self.hueco is not None:
            if self.hueco["lado"] == "blancas":
                blancas.insert(self.hueco["indice"], self.hueco["simbolo"])
                hueco_blancas = self.hueco["indice"]
            else:
                negras.insert(self.hueco["indice"], self.hueco["simbolo"])
                hueco_negras = self.hueco["indice"]
        return blancas, negras, hueco_blancas, hueco_negras

    def _grupo_capturas(self, simbolos: list[str], x: int, y: int, ancho: int, hueco: int | None = None) -> None:
        visibles = [simbolo for indice, simbolo in enumerate(simbolos) if indice != hueco]
        if not visibles:
            if hueco is None:
                imagen = self.fuente_chica.render("Ninguna", True, (170, 150, 130))
                self.pantalla.blit(imagen, (x, y))
            return
        for indice, simbolo in enumerate(simbolos):
            if indice == hueco:
                continue
            self._dibujar_pieza(simbolo, self._casilla_grupo(x, y, ancho, indice))

    def _dibujar_panel(self) -> None:
        panel = pygame.Rect(self.panel_x, self.origen_y, ANCHO_PANEL, self.sq * 8)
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

    def _actualizar_animacion(self) -> None:
        if not self.animando:
            return
        if time.perf_counter() - self.anim_inicio < self.anim_duracion:
            return
        if self.mov_pendiente is not None:
            self.partida.board.push(self.mov_pendiente)
        self.mov_pendiente = None
        self.hueco = None
        self.dama_en_camino = None
        self.animando = False
        self.ocultas = set()
        self.reservas_ocultas = set()
        self.sprites = []

    def _centro(self, casilla: int) -> tuple[int, int]:
        columna = chess.square_file(casilla)
        fila = 7 - chess.square_rank(casilla)
        return (
            self.origen_x + columna * self.sq + self.sq // 2,
            self.origen_y + fila * self.sq + self.sq // 2,
        )

    def _casilla_en(self, pos) -> int | None:
        x, y = pos
        columna = (x - self.origen_x) // self.sq
        fila = (y - self.origen_y) // self.sq
        if not (0 <= columna < 8 and 0 <= fila < 8):
            return None
        if x - self.origen_x >= self.sq * 8 or y - self.origen_y >= self.sq * 8:
            return None
        return chess.square(columna, 7 - fila)


PESO = {"p": 0, "n": 1, "b": 2, "r": 3, "q": 4}


def _capturas(tablero: chess.Board) -> tuple[list[str], list[str]]:
    por_blancas: list[str] = []
    por_negras: list[str] = []
    juego = chess.Board()
    for mov in tablero.move_stack:
        comida = _pieza_capturada(juego, mov)
        if comida is not None:
            (por_blancas if juego.turn == chess.WHITE else por_negras).append(comida[1].symbol())
        juego.push(mov)
    por_blancas.sort(key=lambda simbolo: PESO[simbolo.lower()])
    por_negras.sort(key=lambda simbolo: PESO[simbolo.lower()])
    return por_blancas, por_negras


def _pieza_capturada(antes: chess.Board, mov: chess.Move) -> tuple[int, chess.Piece] | None:
    if antes.is_en_passant(mov):
        casilla = mov.to_square + (-8 if antes.turn == chess.WHITE else 8)
        return casilla, antes.piece_at(casilla)
    pieza = antes.piece_at(mov.to_square)
    if pieza is None:
        return None
    return mov.to_square, pieza


def _indice_insercion(lista: list[str], simbolo: str) -> int:
    peso = PESO[simbolo.lower()]
    for indice, actual in enumerate(lista):
        if PESO[actual.lower()] > peso:
            return indice
    return len(lista)


def _hay_promovida(tablero: chess.Board, color: chess.Color) -> bool:
    juego = chess.Board()
    vivas: set[int] = set()
    for mov in tablero.move_stack:
        turno = juego.turn
        sigue = mov.from_square in vivas
        if sigue:
            vivas.remove(mov.from_square)
        comida = _pieza_capturada(juego, mov)
        if comida is not None and comida[0] in vivas:
            vivas.remove(comida[0])
        juego.push(mov)
        if turno == color and mov.promotion == chess.QUEEN:
            vivas.add(mov.to_square)
        elif sigue:
            vivas.add(mov.to_square)
    return len(vivas)


def _simbolo_jugada(pieza: chess.Piece, mov: chess.Move) -> str:
    if mov.promotion:
        return chess.Piece(mov.promotion, pieza.color).symbol()
    return pieza.symbol()


def _distancia_segmento(punto: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    largo2 = dx * dx + dy * dy
    if largo2 == 0:
        return math.hypot(punto[0] - a[0], punto[1] - a[1])
    t = ((punto[0] - a[0]) * dx + (punto[1] - a[1]) * dy) / largo2
    t = max(0.0, min(1.0, t))
    return math.hypot(punto[0] - (a[0] + t * dx), punto[1] - (a[1] + t * dy))


def _lado_salida(a: tuple[float, float], b: tuple[float, float], punto: tuple[float, float]) -> tuple[float, float]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    largo = math.hypot(dx, dy) or 1.0
    px, py = -dy / largo, dx / largo
    cruz = dx * (punto[1] - a[1]) - dy * (punto[0] - a[0])
    if cruz < -1:
        px, py = -px, -py
    elif abs(cruz) <= 1 and py > 0:
        px, py = -px, -py
    return px, py


def _arco(a: tuple[float, float], b: tuple[float, float], u: float) -> tuple[float, float]:
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    dx, dy = b[0] - a[0], b[1] - a[1]
    largo = math.hypot(dx, dy) or 1.0
    px, py = -dy / largo, dx / largo
    if py > 0:
        px, py = -px, -py
    altura = max(36.0, largo * 0.45)
    cx, cy = mx + px * altura, my + py * altura
    o = 1 - u
    return (
        o * o * a[0] + 2 * o * u * cx + u * u * b[0],
        o * o * a[1] + 2 * o * u * cy + u * u * b[1],
    )


def _sigue_recto(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> bool:
    dx1, dy1 = b[0] - a[0], b[1] - a[1]
    dx2, dy2 = c[0] - b[0], c[1] - b[1]
    if abs(dx1 * dy2 - dy1 * dx2) > 2:
        return False
    return dx1 * dx2 + dy1 * dy2 >= 0


def _tramos_rectos(puntos: list[tuple[int, int]], t: float) -> tuple[list[dict], float]:
    if len(puntos) < 2:
        return [], t
    tramos = []
    origen = puntos[0]
    previo = puntos[1]
    pasos = 1
    for punto in puntos[2:]:
        if _sigue_recto(origen, previo, punto):
            previo = punto
            pasos += 1
            continue
        tramos.append(
            {"t0": t, "t1": t + PASO_L * pasos, "a": origen, "b": previo, "arco": False}
        )
        t += PASO_L * pasos
        origen = previo
        previo = punto
        pasos = 1
    tramos.append({"t0": t, "t1": t + PASO_L * pasos, "a": origen, "b": previo, "arco": False})
    t += PASO_L * pasos
    return tramos, t


def _punto_sprite(sprite: dict, t: float) -> tuple[float, float]:
    tramos = sprite["tramos"]
    if t <= tramos[0]["t0"]:
        return tramos[0]["a"]
    for tramo in tramos:
        if t <= tramo["t1"]:
            duracion = tramo["t1"] - tramo["t0"]
            u = 0.0 if duracion <= 0 else (t - tramo["t0"]) / duracion
            if tramo["arco"]:
                return _arco(tramo["a"], tramo["b"], u)
            return (
                tramo["a"][0] + (tramo["b"][0] - tramo["a"][0]) * u,
                tramo["a"][1] + (tramo["b"][1] - tramo["a"][1]) * u,
            )
    return tramos[-1]["b"]


def _rutas_caballo(origen: int, destino: int) -> list[list[int]]:
    df = chess.square_file(destino) - chess.square_file(origen)
    dr = chess.square_rank(destino) - chess.square_rank(origen)
    sf = 1 if df > 0 else -1
    sr = 1 if dr > 0 else -1
    archivo, fila = chess.square_file(origen), chess.square_rank(origen)
    if abs(dr) == 2:
        largo = [(0, sr), (0, sr), (sf, 0)]
        corto = [(sf, 0), (0, sr), (0, sr)]
    else:
        largo = [(sf, 0), (sf, 0), (0, sr)]
        corto = [(0, sr), (sf, 0), (sf, 0)]

    def armar(pasos: list[tuple[int, int]]) -> list[int]:
        casillas = [origen]
        f, r = archivo, fila
        for dfp, drp in pasos:
            f += dfp
            r += drp
            casillas.append(chess.square(f, r))
        return casillas

    return [armar(largo), armar(corto)]


def _elegir_ruta_caballo(antes: chess.Board, origen: int, destino: int) -> list[int]:
    rutas = _rutas_caballo(origen, destino)

    def calidad(ruta: list[int]) -> tuple[int, int]:
        plan = _plan_huecos(antes, ruta)
        ocupacion = dict(antes.piece_map())
        for _original, desde, hasta in plan:
            ocupacion[hasta] = ocupacion.pop(desde)
        quedan = sum(casilla in ocupacion for casilla in ruta[1:-1])
        return quedan, len(plan)

    return min(rutas, key=calidad)


def _torre_enroque(mov: chess.Move) -> tuple[int, int]:
    fila = chess.square_rank(mov.from_square)
    if chess.square_file(mov.to_square) > chess.square_file(mov.from_square):
        return chess.square(7, fila), chess.square(5, fila)
    return chess.square(0, fila), chess.square(3, fila)


VECINOS = ((1, 0), (-1, 0), (0, 1), (0, -1))


def _vecinas(casilla: int) -> list[int]:
    archivo, fila = chess.square_file(casilla), chess.square_rank(casilla)
    casillas = []
    for df, dr in VECINOS:
        destino_a, destino_f = archivo + df, fila + dr
        if 0 <= destino_a < 8 and 0 <= destino_f < 8:
            casillas.append(chess.square(destino_a, destino_f))
    return casillas


def _plan_huecos(antes: chess.Board, ruta: list[int]) -> list[tuple[int, int, int]]:
    ocupacion = {casilla: casilla for casilla in antes.piece_map()}
    prohibidas = set(ruta)
    plan = []
    for casilla in ruta[1:-1]:
        if casilla not in ocupacion:
            continue
        cadena = _desplazamiento(casilla, ocupacion, prohibidas)
        if cadena is None:
            continue
        for actual, destino in cadena:
            original = ocupacion.pop(actual)
            ocupacion[destino] = original
            plan.append((original, actual, destino))
    return plan


def _desplazamiento(
    casilla: int,
    ocupacion: dict,
    prohibidas: set[int],
    limite: int = 6,
) -> list[tuple[int, int]] | None:
    cola = [(casilla, 0)]
    vino = {casilla: None}
    while cola:
        actual, profundidad = cola.pop(0)
        if profundidad >= limite:
            continue
        for vecina in _vecinas(actual):
            if vecina in vino or vecina in prohibidas:
                continue
            if vecina not in ocupacion:
                camino = [vecina, actual]
                cursor = vino[actual]
                while cursor is not None:
                    camino.append(cursor)
                    cursor = vino[cursor]
                camino.reverse()
                return [(camino[i], camino[i + 1]) for i in range(len(camino) - 2, -1, -1)]
            vino[vecina] = actual
            cola.append((vecina, profundidad + 1))
    return None


def _pasos_entre(origen: int, destino: int) -> list[int]:
    df = chess.square_file(destino) - chess.square_file(origen)
    dr = chess.square_rank(destino) - chess.square_rank(origen)
    pasos = max(abs(df), abs(dr))
    if pasos == 0:
        return [origen]
    sf = 0 if df == 0 else (1 if df > 0 else -1)
    sr = 0 if dr == 0 else (1 if dr > 0 else -1)
    archivo, fila = chess.square_file(origen), chess.square_rank(origen)
    casillas = [origen]
    for _ in range(pasos):
        archivo += sf
        fila += sr
        casillas.append(chess.square(archivo, fila))
    return casillas


def _adyacentes(casilla: int) -> list[int]:
    archivo, fila = chess.square_file(casilla), chess.square_rank(casilla)
    casillas = []
    for df, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        destino_a, destino_f = archivo + df, fila + dr
        if 0 <= destino_a < 8 and 0 <= destino_f < 8:
            casillas.append(chess.square(destino_a, destino_f))
    return casillas


def _texto_opcion(uci: str) -> str:
    extra = f"={uci[4]}" if len(uci) > 4 else ""
    return f"{uci[0:2]} → {uci[2:4]}{extra}"

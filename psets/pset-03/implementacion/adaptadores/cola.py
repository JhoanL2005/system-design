"""Cola de mensajes en memoria con reintentos y cola de mensajes muertos (D-9)."""
from __future__ import annotations

import copy
import threading
from collections import deque

from casos_de_uso.puertos import Bitacora, ColaDeMensajes, MensajeDeCola


class ColaEnMemoria(ColaDeMensajes):
    def __init__(self, bitacora: Bitacora):
        self._bitacora = bitacora
        self._candado = threading.Lock()
        self._colas: dict[str, deque[MensajeDeCola]] = {}
        self._en_vuelo: dict[int, MensajeDeCola] = {}
        self._muertos: dict[str, list[MensajeDeCola]] = {}
        self._siguiente = 0

    def publicar(self, cola: str, cuerpo: dict) -> None:
        with self._candado:
            self._siguiente += 1
            self._colas.setdefault(cola, deque()).append(
                MensajeDeCola(self._siguiente, cola, copy.deepcopy(cuerpo), 0))

    def recibir(self, cola: str) -> MensajeDeCola | None:
        with self._candado:
            pendientes = self._colas.get(cola)
            if not pendientes:
                return None
            m = pendientes.popleft()
            self._en_vuelo[m.id] = m
            return m

    def confirmar(self, m: MensajeDeCola) -> None:
        with self._candado:
            self._en_vuelo.pop(m.id, None)

    def devolver(self, m: MensajeDeCola) -> None:
        with self._candado:
            self._en_vuelo.pop(m.id, None)
            self._colas.setdefault(m.cola, deque()).append(MensajeDeCola(m.id, m.cola, m.cuerpo, m.intentos + 1))
        self._bitacora.registrar(f"  [cola {m.cola}] mensaje {m.id} devuelto para reintentar "
                                 f"(intento {m.intentos + 1} fallido)")

    def mover_a_muertos(self, m: MensajeDeCola) -> None:
        with self._candado:
            self._en_vuelo.pop(m.id, None)
            self._muertos.setdefault(m.cola, []).append(m)
        self._bitacora.registrar(f"  [cola {m.cola}] mensaje {m.id} movido a la cola de mensajes muertos")

    def muertos(self, cola: str) -> list[MensajeDeCola]:
        with self._candado:
            return list(self._muertos.get(cola, []))

    def pendientes(self, cola: str) -> int:
        with self._candado:
            return len(self._colas.get(cola, ())) + sum(1 for m in self._en_vuelo.values() if m.cola == cola)

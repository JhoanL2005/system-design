"""Relojes: el simulado se controla desde la simulación y las pruebas; el del sistema lee la hora real."""
from __future__ import annotations

import threading
from datetime import datetime, timedelta

from casos_de_uso.puertos import Reloj


class RelojSimulado(Reloj):
    def __init__(self, inicio: datetime):
        self._candado = threading.Lock()
        self._ahora = inicio

    def ahora(self) -> datetime:
        with self._candado:
            return self._ahora

    def avanzar(self, delta: timedelta) -> None:
        with self._candado:
            self._ahora += delta

    def ajustar(self, momento: datetime) -> None:
        with self._candado:
            self._ahora = momento


class RelojDelSistema(Reloj):
    def ahora(self) -> datetime:
        return datetime.now().replace(microsecond=0)

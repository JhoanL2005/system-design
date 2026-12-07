"""Caché de disponibilidad (cache-aside) con TTL de 30 s e invalidación por eventos del calendario (D-8)."""
from __future__ import annotations

import threading
from datetime import date, timedelta

from casos_de_uso.puertos import Bitacora, CacheDeDisponibilidad, Reloj, clave_cache
from dominio.comun import IdRecurso
from dominio.reservas import FranjaLiberada, FranjaOcupada, ObservadorDeCalendario

__all__ = ["CacheEnMemoriaConTTL", "clave_cache"]


class CacheEnMemoriaConTTL(CacheDeDisponibilidad, ObservadorDeCalendario):
    def __init__(self, reloj: Reloj, ttl: timedelta, bitacora: Bitacora):
        self._reloj = reloj
        self._ttl = ttl
        self._bitacora = bitacora
        self._candado = threading.Lock()
        self._entradas: dict[str, tuple[object, object]] = {}
        self.aciertos = 0
        self.fallos = 0
        self.invalidaciones = 0

    def obtener(self, clave: str) -> object | None:
        with self._candado:
            entrada = self._entradas.get(clave)
            if entrada is not None and self._reloj.ahora() - entrada[1] < self._ttl:
                self.aciertos += 1
                return entrada[0]
            self._entradas.pop(clave, None)
            self.fallos += 1
            return None

    def guardar(self, clave: str, valor: object) -> None:
        with self._candado:
            self._entradas[clave] = (valor, self._reloj.ahora())

    def invalidar(self, clave: str) -> None:
        with self._candado:
            self._entradas.pop(clave, None)
            self.invalidaciones += 1

    def _por_evento(self, recurso: IdRecurso, fecha: date) -> None:
        clave = clave_cache(recurso, fecha)
        self.invalidar(clave)
        self._bitacora.registrar(f"  [caché] invalidada {clave}")

    def al_ocuparse(self, e: FranjaOcupada) -> None:
        self._por_evento(e.recurso, e.franja.fecha)

    def al_liberarse(self, e: FranjaLiberada) -> None:
        self._por_evento(e.recurso, e.franja.fecha)

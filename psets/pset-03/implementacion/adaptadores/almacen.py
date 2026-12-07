"""Almacén compartido por las 3 instancias: registros de idempotencia y candados con dueño (D-14)."""
from __future__ import annotations

import threading

from casos_de_uso.puertos import AlmacenDeIdempotencia, RegistroIdempotente


class AlmacenCompartido(AlmacenDeIdempotencia):
    def __init__(self):
        self._candado = threading.Lock()
        self._registros: dict[tuple[str, str], RegistroIdempotente] = {}
        self._duenos: dict[str, str] = {}

    def obtener(self, alcance: str, clave: str) -> RegistroIdempotente | None:
        with self._candado:
            return self._registros.get((alcance, clave))

    def guardar(self, alcance: str, clave: str, registro: RegistroIdempotente) -> None:
        with self._candado:
            self._registros[(alcance, clave)] = registro

    def tomar_candado(self, nombre: str, dueno: str) -> bool:
        """El primero que lo pide se queda con el candado; los demás lo ven ocupado."""
        with self._candado:
            return self._duenos.setdefault(nombre, dueno) == dueno

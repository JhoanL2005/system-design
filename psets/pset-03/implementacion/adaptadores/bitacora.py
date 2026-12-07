"""Bitácoras: en consola para la simulación, en memoria para las pruebas y doble para comparar salidas."""
from __future__ import annotations

from casos_de_uso.puertos import Bitacora


class BitacoraEnConsola(Bitacora):
    def registrar(self, texto: str) -> None:
        print(texto)


class BitacoraEnMemoria(Bitacora):
    def __init__(self):
        self.lineas: list[str] = []

    def registrar(self, texto: str) -> None:
        self.lineas.append(texto)

    def indice(self, texto: str) -> int:
        """Índice de la primera línea que contiene el texto; ValueError si ninguna lo contiene."""
        for i, linea in enumerate(self.lineas):
            if texto in linea:
                return i
        raise ValueError(f"ninguna línea contiene {texto!r}")


class BitacoraDoble(Bitacora):
    def __init__(self, a: Bitacora, b: Bitacora):
        self._a = a
        self._b = b

    def registrar(self, texto: str) -> None:
        self._a.registrar(texto)
        self._b.registrar(texto)

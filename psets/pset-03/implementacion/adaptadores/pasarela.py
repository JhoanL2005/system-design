"""Pasarela de pagos simulada: la misma clave de idempotencia nunca produce un segundo cargo."""
from __future__ import annotations

import threading

from casos_de_uso.puertos import CobroRechazado, PasarelaDePagos, RespuestaPerdida
from dominio.comun import Dinero


class PasarelaSimulada(PasarelaDePagos):
    def __init__(self):
        self._candado = threading.Lock()
        self._por_clave: dict[str, str] = {}
        self._cargos: list[tuple[str, str, Dinero]] = []             # (token, referencia, monto)
        self._reembolsos: list[tuple[str, str, Dinero]] = []         # (referencia del cargo, referencia, monto)
        self._perder = 0
        self._rechazados: set[str] = set()

    def perder_respuestas(self, n: int) -> None:
        with self._candado:
            self._perder = n

    def rechazar_token(self, token: str) -> None:
        with self._candado:
            self._rechazados.add(token)

    def _responder(self, referencia: str) -> str:
        if self._perder > 0:
            self._perder -= 1
            raise RespuestaPerdida("la pasarela no respondió")
        return referencia

    def cobrar(self, token: str, monto: Dinero, clave: str) -> str:
        with self._candado:
            if token in self._rechazados:
                raise CobroRechazado("tarjeta rechazada")
            if clave not in self._por_clave:
                referencia = f"ch_{len(self._cargos) + 1}"
                self._cargos.append((token, referencia, monto))
                self._por_clave[clave] = referencia
            return self._responder(self._por_clave[clave])

    def reembolsar(self, referencia_cargo: str, monto: Dinero, clave: str) -> str:
        with self._candado:
            if not any(ref == referencia_cargo for _, ref, _ in self._cargos):
                raise CobroRechazado("cargo inexistente")
            if clave not in self._por_clave:
                referencia = f"re_{len(self._reembolsos) + 1}"
                self._reembolsos.append((referencia_cargo, referencia, monto))
                self._por_clave[clave] = referencia
            return self._responder(self._por_clave[clave])

    def cargos_de(self, token: str) -> list[tuple[str, Dinero]]:
        with self._candado:
            return [(ref, monto) for t, ref, monto in self._cargos if t == token]

    def reembolsos_de(self, token: str) -> list[tuple[str, Dinero]]:
        with self._candado:
            suyos = {ref for t, ref, _ in self._cargos if t == token}
            return [(ref, monto) for cargo, ref, monto in self._reembolsos if cargo in suyos]

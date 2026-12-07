"""Balanceador simulado: round robin entre instancias sanas y health checks (D-13)."""
from __future__ import annotations

import threading

from adaptadores.http import InstanciaCaida, RespuestaHttp, SolicitudHttp
from casos_de_uso.puertos import Bitacora

FALLAS_PARA_RETIRAR = 2


class BalanceadorSimulado:
    def __init__(self, instancias: list, bitacora: Bitacora):
        self._instancias = list(instancias)
        self._bitacora = bitacora
        self._candado = threading.Lock()
        self._siguiente = 0
        self._fallas = {i.nombre: 0 for i in self._instancias}
        self._retiradas: set[str] = set()

    def sanas(self) -> list[str]:
        return [i.nombre for i in self._instancias if i.nombre not in self._retiradas]

    def _turno(self, probadas: set[str]):
        with self._candado:
            for _ in range(len(self._instancias)):
                instancia = self._instancias[self._siguiente % len(self._instancias)]
                self._siguiente += 1
                if instancia.nombre not in self._retiradas and instancia.nombre not in probadas:
                    return instancia
        return None

    def enviar(self, sol: SolicitudHttp) -> RespuestaHttp:
        """Un GET o una solicitud con Idempotency-Key se puede repetir en otra instancia sin efectos dobles."""
        reintentable = sol.metodo == "GET" or "Idempotency-Key" in sol.cabeceras
        probadas: set[str] = set()
        while (instancia := self._turno(probadas)) is not None:
            try:
                return instancia.atender(sol)
            except InstanciaCaida:
                probadas.add(instancia.nombre)
                if not reintentable:
                    self._bitacora.registrar(f"  [balanceador] {instancia.nombre} no respondió; un {sol.metodo} sin "
                                             f"Idempotency-Key no se reintenta → 503")
                    return RespuestaHttp(503, {"error": "la instancia no respondió; reintenta con una "
                                                        "Idempotency-Key"})
                self._bitacora.registrar(f"  [balanceador] {instancia.nombre} no respondió; reenvía la misma "
                                         f"solicitud a otra instancia")
        self._bitacora.registrar("  [balanceador] ninguna instancia sana respondió → 503")
        return RespuestaHttp(503, {"error": "ninguna instancia disponible"})

    def revisar_salud(self) -> None:
        """GET /salud a cada instancia: 2 fallas seguidas la retiran; la primera respuesta la reincorpora."""
        for instancia in self._instancias:
            nombre = instancia.nombre
            try:
                instancia.atender(SolicitudHttp("GET", "/salud"))
            except InstanciaCaida:
                self._fallas[nombre] += 1
                self._bitacora.registrar(f"  [salud] {nombre} no responde ({self._fallas[nombre]} falla(s) seguida(s))")
                if self._fallas[nombre] >= FALLAS_PARA_RETIRAR and nombre not in self._retiradas:
                    self._retiradas.add(nombre)
                    self._bitacora.registrar(f"  [salud] {nombre} retirada del balanceo; quedan "
                                             f"{', '.join(self.sanas())}")
                continue
            self._fallas[nombre] = 0
            if nombre in self._retiradas:
                self._retiradas.discard(nombre)
                self._bitacora.registrar(f"  [salud] {nombre} responde otra vez: vuelve al balanceo")

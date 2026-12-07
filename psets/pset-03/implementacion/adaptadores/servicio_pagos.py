"""Adaptadores del puerto ServicioDePagos: cómo llega Reservas al servicio abierto de Pagos (M-3, C-7).

PagosPorHttp es el de ReservaU: envía POST /v2/pagos al balanceador con el id de la reserva como Idempotency-Key, así
que el cobro pasa por la misma idempotencia que cualquier otro cliente y puede atenderlo cualquier instancia.
PagosEnProceso llama directamente al caso de uso CobrarGarantia; lo usan las pruebas de los casos de uso de Reservas.
"""
from __future__ import annotations

import json

from adaptadores.http import SolicitudHttp
from casos_de_uso.pagos import CobrarGarantia
from casos_de_uso.puertos import Bitacora, RespuestaPerdida, ServicioDePagos
from dominio.comun import Dinero, IdReserva, IdTitular, PagoRechazado


class PagosEnProceso(ServicioDePagos):
    def __init__(self, cobrar: CobrarGarantia):
        self._cobrar = cobrar

    def cobrar_garantia(self, reserva: IdReserva, titular: IdTitular, monto: Dinero) -> None:
        self._cobrar.ejecutar(reserva, titular, monto)


class PagosPorHttp(ServicioDePagos):
    def __init__(self, bitacora: Bitacora):
        self._bitacora = bitacora
        self._balanceador = None

    def conectar(self, balanceador) -> None:
        """El balanceador se arma después de los casos de uso, así que se conecta al final."""
        self._balanceador = balanceador

    def cobrar_garantia(self, reserva: IdReserva, titular: IdTitular, monto: Dinero) -> None:
        cuerpo = {"reserva": str(reserva), "titular": str(titular), "monto": monto.texto()}
        self._bitacora.registrar(f"      → POST /v2/pagos {json.dumps(cuerpo, ensure_ascii=False)}  "
                                 f"[Reservas → Pagos, Idempotency-Key {reserva}]")
        respuesta = self._balanceador.enviar(SolicitudHttp(
            "POST", "/v2/pagos", cuerpo, {"Autorizacion": str(titular), "Idempotency-Key": str(reserva)}))
        self._bitacora.registrar(f"      ← {respuesta.estado} {json.dumps(respuesta.cuerpo, ensure_ascii=False)}")
        if respuesta.estado == 201:
            return
        if respuesta.estado == 402:
            raise PagoRechazado(respuesta.cuerpo["error"])
        raise RespuestaPerdida(respuesta.cuerpo.get("error", f"Pagos respondió {respuesta.estado}"))

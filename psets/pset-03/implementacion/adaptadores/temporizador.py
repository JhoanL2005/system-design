"""Temporizador simulado: cada minuto expira ofertas (CU-15) y completa reservas (CU-16).

Corre en una sola instancia a la vez: la que tiene el candado "temporizador" del almacén compartido (D-14).
"""
from __future__ import annotations

from datetime import timedelta

from adaptadores.almacen import AlmacenCompartido
from casos_de_uso.administracion import CompletarReservasFinalizadas
from casos_de_uso.lista_de_espera import ExpirarOfertasVencidas
from casos_de_uso.puertos import Bitacora
from dominio.configuracion import Configuracion


class TemporizadorSimulado:
    DUENO = "temporizador-activo"

    def __init__(self, reloj, expirar: ExpirarOfertasVencidas, completar: CompletarReservasFinalizadas,
                 almacen: AlmacenCompartido, bitacora: Bitacora):
        self._reloj = reloj
        self._expirar = expirar
        self._completar = completar
        self._almacen = almacen
        self._bitacora = bitacora

    def avanzar(self, minutos: int) -> None:
        paso = Configuracion().revision_ofertas
        self._bitacora.registrar(f"⏱ el temporizador avanza {minutos} min")
        for _ in range(int(timedelta(minutes=minutos) / paso)):
            self._reloj.avanzar(paso)
            if not self._almacen.tomar_candado("temporizador", self.DUENO):
                continue
            vencidas = self._expirar.ejecutar()
            completadas = self._completar.ejecutar()
            if vencidas or completadas:
                self._bitacora.registrar(f"  [temporizador {self._reloj.ahora():%H:%M}] {vencidas} oferta(s) "
                                         f"vencida(s), {completadas} reserva(s) completada(s)")
        self._bitacora.registrar(f"⏱ ahora es {self._reloj.ahora():%Y-%m-%d %H:%M}")

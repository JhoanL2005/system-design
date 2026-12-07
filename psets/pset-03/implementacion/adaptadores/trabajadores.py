"""Trabajadores de las colas: procesan lo pendiente una vez (lo devuelto a la cola espera la siguiente pasada)."""
from __future__ import annotations

from casos_de_uso.notificaciones import EntregarAviso
from casos_de_uso.pagos import ReembolsarORetenerGarantia
from casos_de_uso.puertos import ColaDeMensajes


class _Trabajador:
    COLA = ""

    def __init__(self, cola: ColaDeMensajes, caso_de_uso):
        self._cola = cola
        self._caso_de_uso = caso_de_uso

    def procesar(self) -> int:
        procesados = 0
        for _ in range(self._cola.pendientes(self.COLA)):
            mensaje = self._cola.recibir(self.COLA)
            if mensaje is None:
                break
            self._caso_de_uso.ejecutar(mensaje)
            procesados += 1
        return procesados


class TrabajadorDeAvisos(_Trabajador):
    COLA = "avisos"

    def __init__(self, cola: ColaDeMensajes, entregar: EntregarAviso):
        super().__init__(cola, entregar)


class TrabajadorDePagos(_Trabajador):
    COLA = "desenlaces"

    def __init__(self, cola: ColaDeMensajes, procesar: ReembolsarORetenerGarantia):
        super().__init__(cola, procesar)

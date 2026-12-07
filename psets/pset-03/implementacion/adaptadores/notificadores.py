"""Proveedores de aviso simulados: correo para Norte y SMS para Sur (RF-26); cada uno puede caerse."""
from __future__ import annotations

import threading

from casos_de_uso.puertos import Notificador, ProveedorNoDisponible
from dominio.notificaciones import Destinatario


class ProveedorSimulado:
    def __init__(self, nombre: str):
        self.nombre = nombre
        self.disponible = True
        self.entregados: list[tuple[Destinatario, str]] = []
        self._candado = threading.Lock()

    def caer(self) -> None:
        self.disponible = False

    def levantar(self) -> None:
        self.disponible = True

    def entregar(self, destinatario: Destinatario, mensaje: str) -> None:
        with self._candado:
            if not self.disponible:
                raise ProveedorNoDisponible(f"{self.nombre} no disponible")
            self.entregados.append((destinatario, mensaje))


class NotificadorPorCorreo(Notificador):
    def __init__(self, proveedor: ProveedorSimulado):
        self._proveedor = proveedor

    def enviar(self, destinatario: Destinatario, mensaje: str) -> None:
        self._proveedor.entregar(destinatario, mensaje)


class NotificadorPorSMS(Notificador):
    def __init__(self, proveedor: ProveedorSimulado):
        self._proveedor = proveedor

    def enviar(self, destinatario: Destinatario, mensaje: str) -> None:
        self._proveedor.entregar(destinatario, mensaje)

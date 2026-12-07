"""Caso de uso del contexto Notificaciones: entregar un aviso con reintentos y cola de mensajes muertos (CU-21)."""
from __future__ import annotations

from casos_de_uso.puertos import Bitacora, ColaDeMensajes, MensajeDeCola, Notificador, ProveedorNoDisponible
from dominio.configuracion import Configuracion
from dominio.notificaciones import Aviso, Canal, Destinatario, EstadoAviso
from dominio.reservas import AvisoSolicitado


class EntregarAviso:
    def __init__(self, cola: ColaDeMensajes, notificadores: dict[Canal, Notificador], bitacora: Bitacora):
        self._cola = cola
        self._notificadores = notificadores
        self._bitacora = bitacora

    def ejecutar(self, m: MensajeDeCola) -> EstadoAviso:
        pedido = AvisoSolicitado.desde_mensaje(m.cuerpo)
        aviso = Aviso(str(m.id), Destinatario.para(pedido.id_destinatario, pedido.sede), pedido.mensaje,
                      intentos=m.intentos)
        canal = aviso.destinatario.canal
        try:
            self._notificadores[canal].enviar(aviso.destinatario, aviso.mensaje)
        except ProveedorNoDisponible:
            agotado = aviso.registrar_fallo()
            self._bitacora.registrar(f"  [aviso a {aviso.destinatario.id} por {canal.value}] proveedor no "
                                     f"disponible (fallo {aviso.intentos} de {Configuracion().intentos_aviso})")
            if agotado:
                aviso.mover_a_cola_muerta()
                self._cola.mover_a_muertos(m)
            else:
                self._cola.devolver(m)
            return aviso.estado
        aviso.marcar_entregado()
        self._cola.confirmar(m)
        self._bitacora.registrar(f"  [aviso a {aviso.destinatario.id} por {canal.value}] {aviso.mensaje}")
        return aviso.estado

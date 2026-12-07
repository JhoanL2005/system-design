"""Casos de uso del contexto Pagos: cobrar (CU-17), resolver (CU-18) y consultar (CU-19) la garantía."""
from __future__ import annotations

from casos_de_uso.puertos import (Bitacora, CobroRechazado, ColaDeMensajes, MensajeDeCola, PasarelaDePagos,
                                  RepositorioDeGarantias, RepositorioDeTitulares, RespuestaPerdida)
from dominio.configuracion import Configuracion
from dominio.comun import Dinero, IdGarantia, IdReserva, IdTitular, NoEncontrado, PagoRechazado
from dominio.pagos import EstadoGarantia, Garantia
from dominio.reservas import DesenlaceDeReserva


class CobrarGarantia:
    def __init__(self, garantias: RepositorioDeGarantias, titulares: RepositorioDeTitulares,
                 pasarela: PasarelaDePagos, bitacora: Bitacora):
        self._garantias = garantias
        self._titulares = titulares
        self._pasarela = pasarela
        self._bitacora = bitacora

    def ejecutar(self, reserva: IdReserva, titular: IdTitular, monto: Dinero) -> Garantia:
        existente = self._garantias.por_reserva(reserva)
        if existente is not None:
            return existente
        dueno = self._titulares.obtener(titular)
        if dueno is None or not dueno.puede_pagar():
            raise PagoRechazado("sin medio de pago")
        clave = f"G-{reserva}"
        referencia = self._cobrar(dueno.tarjeta.token, monto, clave)
        garantia = Garantia.cobrada(IdGarantia(clave), reserva, titular, monto, referencia)
        self._garantias.guardar(garantia)
        self._bitacora.registrar(f"  [pagos] {clave}: cargo de {monto} a la tarjeta •••• {dueno.tarjeta.ultimos4} "
                                 f"({referencia})")
        return garantia

    def _cobrar(self, token: str, monto: Dinero, clave: str) -> str:
        """Alterno 6a: sin respuesta se reintenta con la misma clave, así la pasarela no cobra dos veces."""
        intentos = Configuracion().intentos_cobro
        for intento in range(1, intentos + 1):
            try:
                return self._pasarela.cobrar(token, monto, clave)
            except CobroRechazado:
                raise PagoRechazado("cobro rechazado") from None
            except RespuestaPerdida:
                self._bitacora.registrar(f"  [pagos] {clave}: la pasarela no respondió (intento {intento}); "
                                         f"se reintenta con la misma clave")
                if intento == intentos:
                    raise
        raise AssertionError("inalcanzable")


class ConsultarGarantia:
    def __init__(self, garantias: RepositorioDeGarantias):
        self._garantias = garantias

    def de_reserva(self, reserva: IdReserva) -> Garantia:
        garantia = self._garantias.por_reserva(reserva)
        if garantia is None:
            raise NoEncontrado("garantía inexistente")
        return garantia

    def cargos_de(self, titular: IdTitular) -> list[tuple[IdReserva, Dinero]]:
        return [(g.reserva, g.monto) for g in self._garantias.de_titular(titular)]


class ReembolsarORetenerGarantia:
    def __init__(self, garantias: RepositorioDeGarantias, titulares: RepositorioDeTitulares,
                 pasarela: PasarelaDePagos, cola: ColaDeMensajes, bitacora: Bitacora):
        self._garantias = garantias
        self._titulares = titulares
        self._pasarela = pasarela
        self._cola = cola
        self._bitacora = bitacora

    def ejecutar(self, m: MensajeDeCola) -> None:
        desenlace = DesenlaceDeReserva.desde_mensaje(m.cuerpo)
        garantia = self._garantias.por_reserva(desenlace.id_reserva)
        if garantia is None or garantia.estado is not EstadoGarantia.COBRADA:
            self._cola.confirmar(m)
            return
        if garantia.debe_reembolsar(desenlace):
            cargo = garantia.movimientos[0].referencia_pasarela
            try:
                referencia = self._pasarela.reembolsar(cargo, garantia.monto, f"{garantia.id}-R")
            except RespuestaPerdida:
                self._bitacora.registrar(f"  [pagos] {garantia.id}: la pasarela no respondió al reembolso; "
                                         f"el mensaje vuelve a la cola")
                self._cola.devolver(m)
                return
            garantia.resolver(desenlace, referencia)
            detalle = f"reembolso de {garantia.monto} ({referencia})"
        else:
            garantia.resolver(desenlace)
            detalle = f"retenida por {desenlace.desenlace.name}"
        self._garantias.guardar(garantia)
        self._cola.confirmar(m)
        self._bitacora.registrar(f"  [pagos] {garantia.id}: {detalle}")

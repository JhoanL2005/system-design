"""Casos de uso de la lista de espera: unirse (CU-12), aceptar la oferta (CU-13) y expirar las vencidas (CU-15)."""
from __future__ import annotations

from casos_de_uso.puertos import Reloj, RepositorioDeListasDeEspera
from casos_de_uso.reservas import (Dependencias, RegistroDeReserva, cargar_calendario, exigir_futura,
                                   publicar_aviso)
from dominio.comun import DatosInvalidos, Franja, IdRecurso, IdSolicitante, PagoRechazado, Rechazado
from dominio.configuracion import Configuracion
from dominio.espacios import TipoRecurso
from dominio.lista_de_espera import ListaDeEspera, ListaDeEsperaConPlazo
from dominio.reservas import CreadorReservaRegular, VistaReserva

CANCHAS = (TipoRecurso.CANCHA, TipoRecurso.MEDIA_CANCHA)


class UnirseAListaDeEspera:
    """CU-12: la fila es de una franja exacta en una configuración exacta (completa, una mitad, sala…) (A-14)."""

    def __init__(self, deps: Dependencias, listas: RepositorioDeListasDeEspera):
        self._deps = deps
        self._listas = listas

    def ejecutar(self, solicitante: IdSolicitante, recurso: IdRecurso, franja: Franja) -> int:
        deps = self._deps
        quien = deps.solicitantes.obtener(solicitante)
        exigir_futura(deps, franja)
        nodo = deps.espacios.arbol().recurso(recurso)
        if not Configuracion().horario_de(nodo.sede).contiene(franja):
            raise DatosInvalidos("fuera del horario de la sede")
        if not nodo.regla_de_bloques().permite(franja):
            raise DatosInvalidos("bloque no permitido")
        ubicacion = nodo.ubicacion()
        libre = cargar_calendario(deps, nodo, franja.fecha).esta_libre(franja, ubicacion.unidades)
        lista = (self._listas.obtener(ubicacion.calendario, ubicacion.unidades, franja)
                 or ListaDeEspera(ubicacion.calendario, ubicacion.unidades, franja, recurso))
        posicion = lista.anotar(quien.id, libre)
        self._listas.guardar(lista)
        deps.bitacora.registrar(f"    CU-12 {solicitante} queda en la posición {posicion} de la fila de "
                                f"{recurso} {franja.texto()}")
        return posicion


class AceptarOferta:
    """CU-13: el titular acepta dentro del plazo; la verificación del plazo es perezosa (RF-31)."""

    def __init__(self, deps: Dependencias, listas: RepositorioDeListasDeEspera,
                 lista_con_plazo: ListaDeEsperaConPlazo, registro: RegistroDeReserva):
        self._deps = deps
        self._listas = listas
        self._lista_con_plazo = lista_con_plazo
        self._registro = registro

    def _cerrar_y_ofrecer(self, lista: ListaDeEspera, ahora, motivo: str) -> None:
        lista.perder(motivo)
        self._listas.guardar(lista)
        self._lista_con_plazo.ofrecer_franja(lista, ahora)

    def ejecutar(self, solicitante: IdSolicitante, recurso: IdRecurso, franja: Franja) -> VistaReserva:
        deps = self._deps
        ahora = deps.reloj.ahora()
        nodo = deps.espacios.arbol().recurso(recurso)
        ubicacion = nodo.ubicacion()
        lista = self._listas.obtener(ubicacion.calendario, ubicacion.unidades, franja)
        oferta = lista.oferta_abierta if lista else None
        if oferta is None or oferta.titular != solicitante:
            raise Rechazado("no tienes una oferta")
        if lista.expirar_si_vencio(ahora):
            self._listas.guardar(lista)
            deps.bitacora.registrar(f"    (3a) CU-13 la oferta de {solicitante} venció a las {oferta.vence_en:%H:%M}")
            publicar_aviso(deps, solicitante, recurso, f"Venció tu oferta de {recurso} el {franja.texto()}.")
            self._lista_con_plazo.ofrecer_franja(lista, ahora)
            raise Rechazado("oferta vencida")
        quien = deps.solicitantes.obtener(solicitante)
        if quien.esta_suspendido(ahora):
            self._cerrar_y_ofrecer(lista, ahora, "solicitante suspendido")
            raise Rechazado("solicitante suspendido")
        if not cargar_calendario(deps, nodo, franja.fecha).cupo_disponible(quien.id, ubicacion.unidades):
            self._cerrar_y_ofrecer(lista, ahora, "límite diario alcanzado")
            raise Rechazado("límite diario alcanzado")
        creador = quien.creador_de_reservas() if nodo.tipo in CANCHAS else CreadorReservaRegular(False)
        deps.bitacora.registrar(f"    (2-3) CU-13 {solicitante} tiene la oferta abierta hasta las "
                                f"{oferta.vence_en:%H:%M}: acepta")
        try:
            return self._registro.registrar(quien, nodo, franja, creador, "CU-13")
        except (Rechazado, PagoRechazado) as rechazo:
            # 4a, 5a y 6a de CU-13: la oferta queda Perdida y la franja pasa al siguiente.
            actual = self._listas.obtener(ubicacion.calendario, ubicacion.unidades, franja)
            if actual is not None and actual.oferta_abierta is not None and actual.oferta_abierta.titular == solicitante:
                self._cerrar_y_ofrecer(actual, ahora, str(rechazo))
            raise


class ExpirarOfertasVencidas:
    """CU-15: lo dispara el temporizador cada minuto."""

    def __init__(self, lista_con_plazo: ListaDeEsperaConPlazo, reloj: Reloj):
        self._lista_con_plazo = lista_con_plazo
        self._reloj = reloj

    def ejecutar(self) -> int:
        return self._lista_con_plazo.revisar_vencidas(self._reloj.ahora())

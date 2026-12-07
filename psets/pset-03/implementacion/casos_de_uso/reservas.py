"""Casos de uso del contexto Reservas: reservar (CU-01, CU-11), cancelar (CU-02), anular (CU-09) e historial (CU-05).

Los números entre paréntesis de la bitácora son los pasos del flujo principal de cada caso de uso (PDF 3) y, en
CU-02, los mensajes del diagrama de secuencia (PDF 6). Todo evento del calendario se entrega con avisar_pendientes()
después de guardar, así que una operación rechazada o en conflicto no avisa a nadie (RNF-24).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from casos_de_uso.puertos import (Bitacora, ColaDeMensajes, ConflictoDeVersion, Reloj, RepositorioDeEspacios,
                                  RepositorioDeReservas, RepositorioDeSolicitantes, ServicioDePagos)
from dominio.comun import (DatosInvalidos, Franja, IdRecurso, IdReserva, IdSolicitante, IdTitular, NoEncontrado,
                           Rechazado)
from dominio.configuracion import Configuracion
from dominio.espacios import EstadoOperativo, RecursoReservable, TipoRecurso
from dominio.reservas import (AvisoSolicitado, CalendarioDelRecurso, CreadorDeReservas, CreadorReservaRegular,
                              Desenlace, DesenlaceDeReserva, EstadoReserva, VistaReserva)
from dominio.solicitantes import Solicitante


@dataclass
class Dependencias:
    reservas: RepositorioDeReservas
    espacios: RepositorioDeEspacios
    solicitantes: RepositorioDeSolicitantes
    cola: ColaDeMensajes
    reloj: Reloj
    bitacora: Bitacora


def publicar_aviso(deps: Dependencias, destinatario: IdSolicitante, recurso: IdRecurso, mensaje: str) -> None:
    sede = deps.espacios.arbol().sede_de(recurso)
    deps.cola.publicar("avisos", AvisoSolicitado(destinatario, sede, mensaje).a_mensaje())


def publicar_desenlace(deps: Dependencias, id_reserva: IdReserva, desenlace: Desenlace) -> None:
    deps.cola.publicar("desenlaces", DesenlaceDeReserva(id_reserva, desenlace).a_mensaje())


def cargar_calendario(deps: Dependencias, recurso: RecursoReservable, fecha: date) -> CalendarioDelRecurso:
    """Lee de la primaria (nunca de la caché, RNF-18); si el día no tiene calendario todavía, crea uno vacío."""
    ubicacion = recurso.ubicacion()
    cal = deps.reservas.obtener(ubicacion.calendario, fecha)
    if cal is not None:
        return cal
    dueno = recurso
    while dueno.codigo != ubicacion.calendario:
        dueno = dueno.padre
    return deps.reservas.preparar(CalendarioDelRecurso(
        ubicacion.calendario, fecha, dueno.ubicacion().unidades, dueno.regla_de_bloques(),
        Configuracion().horario_de(dueno.sede)))


def exigir_futura(deps: Dependencias, franja: Franja) -> None:
    """No se reserva, ni se hace fila, por una franja que ya empezó."""
    if franja.inicio_dt() <= deps.reloj.ahora():
        raise DatosInvalidos("la franja ya empezó")


def describir(v: VistaReserva) -> str:
    return f"{v.id} de {v.recurso} el {v.franja.texto()}"


# Pasos del flujo principal que hace RegistroDeReserva, por caso de uso (CU-11 no cobra garantía).
NUMERACION = {
    "CU-01": {"carga": 4, "limite": 5, "cobro": 6, "guardar": 7, "eventos": 8, "aviso": 9},
    "CU-11": {"carga": 4, "limite": 5, "cobro": None, "guardar": 6, "eventos": 7, "aviso": 8},
    "CU-13": {"carga": 4, "limite": 4, "cobro": 5, "guardar": 6, "eventos": 7, "aviso": 8},
}


class RegistroDeReserva:
    """Pasos 4 a 9 de CU-01 (y sus equivalentes de CU-11): verificar, cobrar, guardar, avisar."""

    def __init__(self, deps: Dependencias, pagos: ServicioDePagos):
        self._deps = deps
        self._pagos = pagos

    def registrar(self, solicitante: Solicitante, recurso: RecursoReservable, franja: Franja,
                  creador: CreadorDeReservas, caso: str = "CU-01") -> VistaReserva:
        deps, n = self._deps, NUMERACION[caso]
        log = deps.bitacora.registrar
        exigir_futura(deps, franja)
        if recurso.estado is not EstadoOperativo.DISPONIBLE:
            raise Rechazado("no disponible")
        unidades = recurso.ubicacion().unidades
        id = deps.reservas.nuevo_id()
        cal = cargar_calendario(deps, recurso, franja.fecha)
        log(f"    ({n['carga']}) {caso} carga {cal.recurso} {cal.fecha} desde la primaria (versión {cal.version}) "
            f"y verifica las unidades {'+'.join(unidades)} de {franja.texto()}")
        cal.reservar(id, recurso.codigo, solicitante.id, franja, unidades, creador)
        log(f"    ({n['limite']}) {caso} límite diario verificado para {solicitante.id}")
        cobrado = False
        if creador.requiere_garantia:
            monto = Configuracion().monto_garantia
            log(f"    ({n['cobro']}) {caso} {id} requiere garantía: pide a Pagos el cobro de {monto} con "
                f"POST /v2/pagos e Idempotency-Key {id} (CU-17)")
            self._pagos.cobrar_garantia(id, IdTitular(solicitante.id.valor), monto)
            cobrado = True
        elif n["cobro"] is not None:
            log(f"    ({n['cobro']}) {caso} {id} no requiere garantía")
        while True:
            try:
                version = deps.reservas.guardar(cal)
                break
            except ConflictoDeVersion:
                log(f"    ({n['guardar']}a) {caso} otra operación guardó antes {cal.recurso} {cal.fecha}: "
                    f"recarga y repite la verificación")
                cal = cargar_calendario(deps, recurso, franja.fecha)
                try:
                    cal.reservar(id, recurso.codigo, solicitante.id, franja, unidades, creador)
                except Rechazado as rechazo:
                    if cobrado:
                        log(f"    ({n['guardar']}a3) {caso} {rechazo}: publica ANULACION de {id} para reembolsar")
                        publicar_desenlace(deps, id, Desenlace.ANULACION)
                    raise
        log(f"    ({n['guardar']}) {caso} guarda {cal.recurso} {cal.fecha} con versión {version}")
        log(f"    ({n['eventos']}) {caso} avisar_pendientes(): «ocupada»")
        cal.avisar_pendientes()
        vista = cal.reserva(id)
        log(f"    ({n['aviso']}) {caso} encola el aviso de confirmación para {solicitante.id}")
        publicar_aviso(deps, solicitante.id, recurso.codigo, f"Tu reserva {describir(vista)} está confirmada.")
        return vista

    def registrar_conflicto(self, solicitante: Solicitante, recurso: RecursoReservable,
                            franja: Franja) -> VistaReserva:
        """Alterno 4a2 de CU-01: el capitán con prioridad deja su solicitud en conflicto para el administrador."""
        deps = self._deps
        unidades = recurso.ubicacion().unidades
        id = deps.reservas.nuevo_id()
        while True:
            cal = cargar_calendario(deps, recurso, franja.fecha)
            vista = cal.registrar_conflicto(id, recurso.codigo, solicitante.id, franja, unidades,
                                            solicitante.creador_de_reservas())
            try:
                deps.reservas.guardar(cal)
                break
            except ConflictoDeVersion:
                continue
        deps.bitacora.registrar(f"    (4a2) CU-01 {id} queda en conflicto: {solicitante.id} tiene prioridad "
                                f"antes de las {Configuracion().hora_limite_prioridad:%H:%M} (CU-07)")
        publicar_aviso(deps, solicitante.id, recurso.codigo,
                       f"Tu solicitud {describir(vista)} quedó en conflicto; la resolverá la administración.")
        return vista


class _Reservar:
    TIPOS: tuple[TipoRecurso, ...] = ()
    CASO = ""

    def __init__(self, deps: Dependencias, registro: RegistroDeReserva):
        self._deps = deps
        self._registro = registro

    def _preparar(self, solicitante: IdSolicitante, recurso: IdRecurso) -> tuple[Solicitante, RecursoReservable]:
        quien = self._deps.solicitantes.obtener(solicitante)
        if quien.esta_suspendido(self._deps.reloj.ahora()):
            raise Rechazado("solicitante suspendido")
        nodo = self._deps.espacios.arbol().recurso(recurso)
        if nodo.tipo not in self.TIPOS:
            raise DatosInvalidos(f"{recurso} no se reserva con {self.CASO}")
        return quien, nodo


class ReservarCancha(_Reservar):
    """CU-01: cancha completa o media cancha; el estudiante paga garantía y el capitán puede tener prioridad."""
    TIPOS = (TipoRecurso.CANCHA, TipoRecurso.MEDIA_CANCHA)
    CASO = "CU-01"

    def ejecutar(self, solicitante: IdSolicitante, recurso: IdRecurso, franja: Franja) -> VistaReserva:
        quien, nodo = self._preparar(solicitante, recurso)
        try:
            return self._registro.registrar(quien, nodo, franja, quien.creador_de_reservas(), "CU-01")
        except Rechazado as rechazo:
            if str(rechazo) == "no disponible" and quien.tiene_prioridad(franja.inicio_dt()) \
                    and nodo.estado is EstadoOperativo.DISPONIBLE:
                return self._registro.registrar_conflicto(quien, nodo, franja)
            raise


class ReservarRecurso(_Reservar):
    """CU-11: sala, proyector o equipo, sin garantía."""
    TIPOS = (TipoRecurso.SALA, TipoRecurso.PROYECTOR, TipoRecurso.EQUIPO)
    CASO = "CU-11"

    def ejecutar(self, solicitante: IdSolicitante, recurso: IdRecurso, franja: Franja) -> VistaReserva:
        quien, nodo = self._preparar(solicitante, recurso)
        return self._registro.registrar(quien, nodo, franja, CreadorReservaRegular(False), "CU-11")


class CancelarReserva:
    """CU-02 en el orden del diagrama de secuencia (PDF 6)."""

    def __init__(self, deps: Dependencias):
        self._deps = deps

    def ejecutar(self, id_reserva: IdReserva, solicitante: IdSolicitante) -> Desenlace:
        deps = self._deps
        log = deps.bitacora.registrar
        ahora = deps.reloj.ahora()
        log(f"    (1) CU-02 ejecutar({id_reserva}, {solicitante}) a las {ahora:%H:%M} del {ahora:%Y-%m-%d}")
        while True:
            cal = deps.reservas.calendario_de_reserva(id_reserva)
            if cal is None:
                raise NoEncontrado("reserva inexistente o ajena")
            log(f"    (2) CU-02 calendario_de_reserva({id_reserva}) → {cal.recurso} {cal.fecha} versión {cal.version}; "
                f"cancelar({id_reserva}, {solicitante}, ahora)")
            desenlace = cal.cancelar(id_reserva, solicitante, ahora)
            log(f"    (3) CU-02 evaluar_penalidad → {desenlace.name}")
            try:
                version = deps.reservas.guardar(cal)
                break
            except ConflictoDeVersion:
                log("    (4a) CU-02 otra operación guardó antes ese calendario: descarta el cambio y repite desde (2)")
        vista = cal.reserva(id_reserva)
        log(f"    (4) CU-02 reserva {vista.estado.name}; guarda el calendario con versión {version}")
        log("    (5) CU-02 avisar_pendientes(): «liberada» a la caché y a la lista de espera")
        cal.avisar_pendientes()
        suspendido = False
        if desenlace is Desenlace.NO_SHOW:
            quien = deps.solicitantes.obtener(solicitante)
            suspendido = quien.registrar_no_show(ahora)
            deps.solicitantes.guardar(quien)
            log(f"    (6) CU-02 registrar_no_show: {quien.no_shows_del_mes(ahora)} en el mes"
                + (f"; suspendido hasta {quien.suspendido_hasta:%Y-%m-%d %H:%M}" if suspendido else ""))
        else:
            log("    (6) CU-02 cancelación a tiempo: no se registra falta")
        log(f"    (7) CU-02 publica DesenlaceDeReserva({id_reserva}, {desenlace.name}) en la cola de Pagos")
        publicar_desenlace(deps, id_reserva, desenlace)
        log(f"    (8) CU-02 encola el aviso del resultado para {solicitante}")
        publicar_aviso(deps, solicitante, vista.recurso, self._mensaje(vista, desenlace))
        if suspendido:
            publicar_aviso(deps, solicitante, vista.recurso,
                           f"Acumulaste {Configuracion().limite_no_shows} No-Shows este mes: quedas suspendido hasta "
                           f"el {quien.suspendido_hasta:%Y-%m-%d %H:%M}.")
        return desenlace

    @staticmethod
    def _mensaje(vista: VistaReserva, desenlace: Desenlace) -> str:
        if desenlace is Desenlace.CANCELACION_A_TIEMPO:
            garantia = " Se reembolsará la garantía." if vista.requiere_garantia else ""
            return f"Cancelaste la reserva {describir(vista)} a tiempo.{garantia}"
        garantia = " La garantía se retiene." if vista.requiere_garantia else ""
        return f"Cancelaste la reserva {describir(vista)} fuera de plazo: cuenta como No-Show.{garantia}"


class AnularReserva:
    """CU-09: anulación administrativa, sin No-Show ni penalidad (RF-14)."""

    def __init__(self, deps: Dependencias):
        self._deps = deps

    def ejecutar(self, id_reserva: IdReserva, motivo: str) -> Desenlace:
        deps = self._deps
        while True:
            cal = deps.reservas.calendario_de_reserva(id_reserva)
            if cal is None:
                raise NoEncontrado("reserva inexistente o ajena")
            desenlace = cal.anular(id_reserva, motivo)
            try:
                deps.reservas.guardar(cal)
                break
            except ConflictoDeVersion:
                continue
        deps.bitacora.registrar(f"    CU-09 anula {id_reserva} por {motivo}; avisar_pendientes(): «liberada»")
        cal.avisar_pendientes()
        self.registrar_anulacion(cal.reserva(id_reserva), motivo)
        return desenlace

    def registrar_anulacion(self, vista: VistaReserva, motivo: str) -> None:
        """Pasos 6 y 7 de CU-09; CU-08 los reutiliza para cada reserva que anula un bloqueo («include»)."""
        publicar_desenlace(self._deps, vista.id, Desenlace.ANULACION)
        publicar_aviso(self._deps, vista.solicitante, vista.recurso,
                       f"Tu reserva {describir(vista)} fue anulada por {motivo}.")


class ConsultarHistorial:
    """CU-05: las reservas del solicitante agrupadas por estado."""
    CLAVES = {EstadoReserva.PENDIENTE: "pendientes", EstadoReserva.COMPLETADA: "completadas",
              EstadoReserva.NO_SHOW: "no_show", EstadoReserva.ANULADA: "anuladas",
              EstadoReserva.CANCELADA: "canceladas", EstadoReserva.EN_CONFLICTO: "en_conflicto"}

    def __init__(self, deps: Dependencias):
        self._deps = deps

    def ejecutar(self, solicitante: IdSolicitante) -> dict[str, list[VistaReserva]]:
        historial: dict[str, list[VistaReserva]] = {clave: [] for clave in self.CLAVES.values()}
        for vista in self._deps.reservas.reservas_de(solicitante):
            historial[self.CLAVES[vista.estado]].append(vista)
        return historial

    def reserva(self, id_reserva: IdReserva, solicitante: IdSolicitante | None = None) -> VistaReserva:
        """Una reserva por su código; con solicitante, solo si es suya (sin solicitante: administración)."""
        cal = self._deps.reservas.calendario_de_reserva(id_reserva)
        vista = cal.reserva(id_reserva) if cal else None
        if vista is None or (solicitante is not None and vista.solicitante != solicitante):
            raise NoEncontrado("reserva inexistente o ajena")
        return vista

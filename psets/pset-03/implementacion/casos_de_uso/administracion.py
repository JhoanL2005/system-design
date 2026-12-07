"""Casos de uso de administración y procesos periódicos: CU-03, CU-07, CU-08, CU-16 y CU-20."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from casos_de_uso.puertos import ConflictoDeVersion
from casos_de_uso.reservas import (AnularReserva, Dependencias, cargar_calendario, describir, exigir_futura,
                                   publicar_aviso, publicar_desenlace)
from dominio.comun import DatosInvalidos, IdRecurso, IdReserva, IdSolicitante, NoEncontrado, Rechazado, Sede, SinPermiso
from dominio.configuracion import Configuracion
from dominio.espacios import TipoRecurso
from dominio.recurrente import ReservaRecurrente
from dominio.reservas import Desenlace, EstadoReserva, PlantillaDeBloqueo, VistaReserva

CANCHAS = (TipoRecurso.CANCHA, TipoRecurso.MEDIA_CANCHA)
# Un No-Show viene de una cancelación tardía, que libera la franja: contarlo duplicaría la hora si otro la toma.
CUENTAN_EN_REPORTE = (EstadoReserva.PENDIENTE, EstadoReserva.COMPLETADA)


class ReservarDeFormaRecurrente:
    """CU-03: las N semanas (y el equipo) se confirman juntas o no se confirma ninguna (RNF-08)."""

    def __init__(self, deps: Dependencias):
        self._deps = deps

    def ejecutar(self, solicitante: IdSolicitante, plan: ReservaRecurrente) -> list[VistaReserva]:
        deps = self._deps
        quien = deps.solicitantes.obtener(solicitante)
        if not quien.puede_reservar_recurrente():
            raise SinPermiso("solo un capitán puede reservar de forma recurrente")
        if quien.esta_suspendido(deps.reloj.ahora()):
            raise Rechazado("solicitante suspendido")
        exigir_futura(deps, plan.franjas()[0])
        arbol = deps.espacios.arbol()
        cancha = arbol.recurso(plan.recurso)
        if cancha.tipo not in CANCHAS:
            raise DatosInvalidos(f"{plan.recurso} no es una cancha")
        recursos = [cancha]
        if plan.equipo is not None:
            equipo = arbol.recurso(plan.equipo)
            if equipo.tipo is not TipoRecurso.EQUIPO:
                raise DatosInvalidos(f"{plan.equipo} no es un equipo")
            recursos.append(equipo)
        while True:
            calendarios, vistas = [], []
            for k, franja in enumerate(plan.franjas(), start=1):
                for recurso in recursos:
                    cal = cargar_calendario(deps, recurso, franja.fecha)
                    try:
                        vistas.append(cal.reservar(deps.reservas.nuevo_id(), recurso.codigo, quien.id, franja,
                                                   recurso.ubicacion().unidades, quien.creador_de_reservas()))
                    except Rechazado as rechazo:
                        raise Rechazado(f"semana {k}: {rechazo}") from None
                    calendarios.append(cal)
            try:
                deps.reservas.guardar_todos(calendarios)
                break
            except ConflictoDeVersion:
                deps.bitacora.registrar("    CU-03 otra operación guardó antes uno de los calendarios: repite todo")
        for cal in calendarios:
            cal.avisar_pendientes()
        fechas = ", ".join(f.fecha.isoformat() for f in plan.franjas())
        deps.bitacora.registrar(f"    CU-03 {solicitante} reserva {plan.recurso} {plan.semanas} semanas ({fechas})"
                                + (f" con {plan.equipo}" if plan.equipo else ""))
        publicar_aviso(deps, quien.id, plan.recurso,
                       f"Tu reserva recurrente de {plan.recurso} a las {plan.inicio:%H:%M} quedó confirmada: {fechas}.")
        return vistas


class BloquearRecursos:
    """CU-08: cada (recurso, fecha) recibe un clon de la plantilla; lo que ya estaba reservado se anula (CU-09)."""

    def __init__(self, deps: Dependencias, anular: AnularReserva):
        self._deps = deps
        self._anular = anular

    def ejecutar(self, plantilla: PlantillaDeBloqueo, recursos: list[IdRecurso],
                 fechas: list[date]) -> list[VistaReserva]:
        deps = self._deps
        arbol = deps.espacios.arbol()
        nodos = [arbol.recurso(r) for r in recursos]
        anuladas: list[VistaReserva] = []
        for nodo in nodos:
            for fecha in fechas:
                bloqueo = plantilla.clonar(fecha, nodo.ubicacion().unidades)
                while True:
                    cal = cargar_calendario(deps, nodo, fecha)
                    afectadas = cal.aplicar_bloqueo(bloqueo)
                    try:
                        deps.reservas.guardar(cal)
                        break
                    except ConflictoDeVersion:
                        continue
                deps.bitacora.registrar(f"    CU-08 bloquea {nodo.codigo} {bloqueo.franja.texto()} por "
                                        f"{plantilla.motivo}; anula {len(afectadas)} reserva(s)")
                cal.avisar_pendientes()
                for vista in afectadas:
                    self._anular.registrar_anulacion(vista, plantilla.motivo)
                anuladas.extend(afectadas)
        return anuladas


class GestionarConflictos:
    """CU-07: el administrador ve las solicitudes en conflicto y las resuelve a favor del equipo oficial."""

    def __init__(self, deps: Dependencias):
        self._deps = deps

    def pendientes(self, desde: date, hasta: date) -> list[VistaReserva]:
        return [v for cal in self._deps.reservas.calendarios_entre(desde, hasta) for v in cal.reservas
                if v.estado is EstadoReserva.EN_CONFLICTO]

    def resolver(self, id_conflicto: IdReserva) -> list[VistaReserva]:
        deps = self._deps
        while True:
            cal = deps.reservas.calendario_de_reserva(id_conflicto)
            if cal is None:
                raise NoEncontrado("conflicto inexistente")
            anuladas = cal.resolver_conflicto(id_conflicto)
            try:
                deps.reservas.guardar(cal)
                break
            except ConflictoDeVersion:
                continue
        cal.avisar_pendientes()
        confirmada = cal.reserva(id_conflicto)
        deps.bitacora.registrar(f"    CU-07 resuelve {id_conflicto} a favor de {confirmada.solicitante}; anula "
                                f"{', '.join(str(v.id) for v in anuladas) or 'nada'}")
        for vista in anuladas:
            publicar_desenlace(deps, vista.id, Desenlace.ANULACION)
            publicar_aviso(deps, vista.solicitante, vista.recurso,
                           f"Tu reserva {describir(vista)} fue anulada por prioridad de un equipo oficial; "
                           f"no cuenta como No-Show.")
        publicar_aviso(deps, confirmada.solicitante, confirmada.recurso,
                       f"Tu solicitud {describir(confirmada)} fue aprobada.")
        return anuladas


class GenerarReporteSemanal:
    """CU-20: porcentaje de ocupación por tipo de recurso de una sede en 7 días."""

    def __init__(self, deps: Dependencias):
        self._deps = deps

    def ejecutar(self, sede: Sede, desde: date) -> dict:
        deps = self._deps
        hasta = desde + timedelta(days=6)
        arbol = deps.espacios.arbol()
        horario = Configuracion().horario_de(sede)
        horas_al_dia = (datetime.combine(desde, horario.cierre) - datetime.combine(desde, horario.apertura)) \
            / timedelta(hours=1)
        tipos: dict[TipoRecurso, dict] = {}
        for recurso in arbol.recursos_de_sede(sede):
            fila = tipos.setdefault(recurso.tipo, {"horas_ocupadas": 0.0, "horas_disponibles": 0})
            fila["horas_disponibles"] += int(horas_al_dia * 7)
        for cal in deps.reservas.calendarios_entre(desde, hasta):
            for v in cal.reservas:
                if v.estado not in CUENTAN_EN_REPORTE:
                    continue
                try:
                    recurso = arbol.recurso(v.recurso)
                except NoEncontrado:
                    continue
                if recurso.sede == sede:
                    tipos[recurso.tipo]["horas_ocupadas"] += v.franja.duracion_min / 60
        por_tipo = {}
        for tipo, fila in tipos.items():
            porcentaje = fila["horas_ocupadas"] / fila["horas_disponibles"] * 100 if fila["horas_disponibles"] else 0
            por_tipo[tipo.value] = {"horas_ocupadas": round(fila["horas_ocupadas"], 2),
                                    "horas_disponibles": fila["horas_disponibles"],
                                    "porcentaje": round(porcentaje, 1)}
        return {"sede": sede.nombre, "desde": desde.isoformat(), "hasta": hasta.isoformat(), "por_tipo": por_tipo}


class CompletarReservasFinalizadas:
    """CU-16: las reservas cuya franja terminó pasan a Completada; no se libera nada ni se genera oferta."""

    def __init__(self, deps: Dependencias):
        self._deps = deps

    def ejecutar(self) -> int:
        deps = self._deps
        ahora = deps.reloj.ahora()
        total = 0
        for cal in deps.reservas.calendarios_entre(date.min, ahora.date()):
            while True:
                completadas = cal.completar_finalizadas(ahora)
                if not completadas:
                    break
                try:
                    deps.reservas.guardar(cal)
                    break
                except ConflictoDeVersion:
                    cal = deps.reservas.obtener(cal.recurso, cal.fecha)
            for vista in completadas:
                publicar_desenlace(deps, vista.id, Desenlace.COMPLETADA)
                deps.bitacora.registrar(f"    CU-16 {vista.id} completada")
            total += len(completadas)
        return total

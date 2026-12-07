"""Contexto Reservas: el calendario de cada recurso y día es la raíz de un agregado.

El calendario garantiza que dos reservas o bloqueos que comparten una unidad no se solapen y que un solicitante no tenga
más del límite diario de reservas por unidad. Toda validación ocurre antes de cambiar el estado, así que una operación
rechazada no deja nada modificado. Los eventos «ocupada» y «liberada» quedan pendientes y solo se entregan con
avisar_pendientes(), después de que el repositorio guardó el cambio (RNF-24).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date, datetime, time
from enum import Enum

from dominio.comun import (DatosInvalidos, Franja, HorarioDeSede, IdRecurso, IdReserva, IdSolicitante, NoEncontrado,
                           Rechazado, ReglaDeBloques, Sede)
from dominio.configuracion import Configuracion
from dominio.politicas import (CancelacionCapitan, CancelacionEstudiante, PoliticaCancelacion, ResultadoCancelacion)


class EstadoReserva(Enum):
    PENDIENTE = "pendiente"
    COMPLETADA = "completada"
    CANCELADA = "cancelada"
    NO_SHOW = "no_show"
    ANULADA = "anulada"
    EN_CONFLICTO = "en_conflicto"


class Desenlace(Enum):
    CANCELACION_A_TIEMPO = "cancelacion_a_tiempo"
    ANULACION = "anulacion"
    NO_SHOW = "no_show"
    COMPLETADA = "completada"


NO_CANCELABLE = "reserva ya cancelada, completada o iniciada"
INEXISTENTE = "reserva inexistente o ajena"


@dataclass(frozen=True)
class VistaReserva:
    """Copia inmutable de una reserva: lo único que el calendario entrega hacia afuera."""
    id: IdReserva
    recurso: IdRecurso
    calendario: IdRecurso
    unidades: tuple[str, ...]
    solicitante: IdSolicitante
    franja: Franja
    estado: EstadoReserva
    tipo: str
    requiere_garantia: bool


# ---------------------------------------------------------------- entidades internas
class Reserva(ABC):
    tipo: str
    politica: PoliticaCancelacion
    _RESULTADO = {ResultadoCancelacion.ESTANDAR: (EstadoReserva.CANCELADA, Desenlace.CANCELACION_A_TIEMPO),
                  ResultadoCancelacion.NO_SHOW: (EstadoReserva.NO_SHOW, Desenlace.NO_SHOW)}

    def __init__(self, id: IdReserva, recurso: IdRecurso, calendario: IdRecurso, unidades: tuple[str, ...],
                 solicitante: IdSolicitante, franja: Franja, requiere_garantia: bool,
                 estado: EstadoReserva = EstadoReserva.PENDIENTE):
        self.id = id
        self.recurso = recurso
        self.calendario = calendario
        self.unidades = tuple(unidades)
        self.solicitante = solicitante
        self.franja = franja
        self.requiere_garantia = requiere_garantia
        self.estado = estado

    def ocupa(self) -> bool:
        return self.estado in (EstadoReserva.PENDIENTE, EstadoReserva.COMPLETADA)

    def cuenta_para_limite(self) -> bool:
        return self.estado in (EstadoReserva.PENDIENTE, EstadoReserva.COMPLETADA, EstadoReserva.NO_SHOW)

    def comparte_unidad(self, unidades: tuple[str, ...]) -> bool:
        return bool(set(self.unidades) & set(unidades))

    def verificar_cancelable(self, ahora: datetime) -> None:
        if self.estado is not EstadoReserva.PENDIENTE or ahora >= self.franja.inicio_dt():
            raise Rechazado(NO_CANCELABLE)

    def cancelar(self, ahora: datetime) -> Desenlace:
        self.verificar_cancelable(ahora)
        estado, desenlace = self._RESULTADO[self.politica.evaluar_penalidad(ahora, self.franja.inicio_dt())]
        self.estado = estado
        return desenlace

    def anular(self) -> None:
        if self.estado not in (EstadoReserva.PENDIENTE, EstadoReserva.EN_CONFLICTO):
            raise Rechazado(NO_CANCELABLE)
        self.estado = EstadoReserva.ANULADA

    def completar(self) -> None:
        self.estado = EstadoReserva.COMPLETADA

    def confirmar(self) -> None:
        self.estado = EstadoReserva.PENDIENTE

    def vista(self) -> VistaReserva:
        return VistaReserva(self.id, self.recurso, self.calendario, self.unidades, self.solicitante, self.franja,
                            self.estado, self.tipo, self.requiere_garantia)


class ReservaRegular(Reserva):
    tipo = "regular"
    politica = CancelacionEstudiante()


class ReservaEquipoOficial(Reserva):
    tipo = "equipo oficial"
    politica = CancelacionCapitan()


TIPOS_DE_RESERVA = {"regular": ReservaRegular, "equipo oficial": ReservaEquipoOficial}


# ---------------------------------------------------------------- Factory Method
class CreadorDeReservas(ABC):
    requiere_garantia: bool = False

    @abstractmethod
    def crear(self, id: IdReserva, recurso: IdRecurso, calendario: IdRecurso, unidades: tuple[str, ...],
              solicitante: IdSolicitante, franja: Franja) -> Reserva: ...


class CreadorReservaRegular(CreadorDeReservas):
    def __init__(self, requiere_garantia: bool):
        self.requiere_garantia = requiere_garantia

    def crear(self, id, recurso, calendario, unidades, solicitante, franja) -> Reserva:
        return ReservaRegular(id, recurso, calendario, unidades, solicitante, franja, self.requiere_garantia)


class CreadorReservaEquipoOficial(CreadorDeReservas):
    requiere_garantia = False

    def crear(self, id, recurso, calendario, unidades, solicitante, franja) -> Reserva:
        return ReservaEquipoOficial(id, recurso, calendario, unidades, solicitante, franja, False)


# ---------------------------------------------------------------- bloqueos (Prototype)
@dataclass(frozen=True)
class BloqueoAplicado:
    motivo: str
    franja: Franja
    unidades: tuple[str, ...]
    equipo: tuple[str, ...]


@dataclass(frozen=True)
class PlantillaDeBloqueo:
    """Se define una vez y se clona por recurso y fecha; modificar un clon no altera la plantilla (RF-18)."""
    motivo: str
    inicio: time
    duracion_min: int
    equipo: tuple[str, ...]

    def clonar(self, fecha: date, unidades: tuple[str, ...]) -> BloqueoAplicado:
        return BloqueoAplicado(self.motivo, Franja(fecha, self.inicio, self.duracion_min), tuple(unidades),
                               tuple(self.equipo))


# ---------------------------------------------------------------- eventos y lenguaje publicado
@dataclass(frozen=True)
class FranjaOcupada:
    recurso: IdRecurso
    unidades: tuple[str, ...]
    franja: Franja
    solicitante: IdSolicitante | None


@dataclass(frozen=True)
class FranjaLiberada:
    recurso: IdRecurso
    unidades: tuple[str, ...]
    franja: Franja


class ObservadorDeCalendario(ABC):
    @abstractmethod
    def al_ocuparse(self, e: FranjaOcupada) -> None: ...

    @abstractmethod
    def al_liberarse(self, e: FranjaLiberada) -> None: ...


EVENTOS = {FranjaOcupada: ("ocupada", "al_ocuparse"), FranjaLiberada: ("liberada", "al_liberarse")}


@dataclass(frozen=True)
class DesenlaceDeReserva:
    """Lo único que Reservas le comunica a Pagos (RF-34)."""
    id_reserva: IdReserva
    desenlace: Desenlace

    def a_mensaje(self) -> dict:
        return {"id_reserva": str(self.id_reserva), "desenlace": self.desenlace.name}

    @classmethod
    def desde_mensaje(cls, d: dict) -> "DesenlaceDeReserva":
        return cls(IdReserva(d["id_reserva"]), Desenlace[d["desenlace"]])


@dataclass(frozen=True)
class AvisoSolicitado:
    """Pedido de aviso que Reservas deja en la cola de Notificaciones."""
    id_destinatario: IdSolicitante
    sede: Sede
    mensaje: str

    def a_mensaje(self) -> dict:
        return {"id_destinatario": str(self.id_destinatario), "sede": self.sede.nombre, "mensaje": self.mensaje}

    @classmethod
    def desde_mensaje(cls, d: dict) -> "AvisoSolicitado":
        return cls(IdSolicitante(d["id_destinatario"]), Sede(d["sede"]), d["mensaje"])


# ---------------------------------------------------------------- raíz del agregado
class CalendarioDelRecurso:
    def __init__(self, recurso: IdRecurso, fecha: date, unidades: tuple[str, ...], bloques: ReglaDeBloques,
                 horario: HorarioDeSede, version: int = 0):
        self._recurso = recurso
        self._fecha = fecha
        self._unidades = tuple(unidades)
        self._bloques = bloques
        self._horario = horario
        self._version = version
        self._reservas: list[Reserva] = []
        self._bloqueos: list[BloqueoAplicado] = []
        self._pendientes: list[FranjaOcupada | FranjaLiberada] = []
        self._observadores: dict[str, list[ObservadorDeCalendario]] = {"ocupada": [], "liberada": []}

    # ---- propiedades de solo lectura
    @property
    def recurso(self) -> IdRecurso:
        return self._recurso

    @property
    def fecha(self) -> date:
        return self._fecha

    @property
    def unidades(self) -> tuple[str, ...]:
        return self._unidades

    @property
    def version(self) -> int:
        return self._version

    @property
    def reservas(self) -> tuple[VistaReserva, ...]:
        return tuple(r.vista() for r in self._reservas)

    @property
    def bloqueos(self) -> tuple[BloqueoAplicado, ...]:
        return tuple(self._bloqueos)

    # ---- validaciones
    def _validar_franja(self, franja: Franja, unidades: tuple[str, ...]) -> None:
        if franja.fecha != self._fecha or not unidades or not set(unidades) <= set(self._unidades):
            raise DatosInvalidos("franja o unidades que no pertenecen a este calendario")
        if not self._horario.contiene(franja):
            raise DatosInvalidos("fuera del horario de la sede")
        if not self._bloques.permite(franja):
            raise DatosInvalidos("bloque no permitido")

    def _ocupantes(self, franja: Franja, unidades: tuple[str, ...]) -> list[Reserva]:
        return [r for r in self._reservas if r.ocupa() and r.comparte_unidad(unidades) and r.franja.se_solapa_con(franja)]

    def _bloqueado(self, franja: Franja, unidades: tuple[str, ...]) -> bool:
        return any(set(b.unidades) & set(unidades) and b.franja.se_solapa_con(franja) for b in self._bloqueos)

    def _buscar(self, id: IdReserva) -> Reserva | None:
        return next((r for r in self._reservas if r.id == id), None)

    # ---- consultas
    def esta_libre(self, franja: Franja, unidades: tuple[str, ...]) -> bool:
        return not self._ocupantes(franja, unidades) and not self._bloqueado(franja, unidades)

    def cupo_disponible(self, solicitante: IdSolicitante, unidades: tuple[str, ...]) -> bool:
        limite = Configuracion().limite_diario
        return all(sum(1 for r in self._reservas if r.solicitante == solicitante and r.cuenta_para_limite()
                       and unidad in r.unidades) < limite
                   for unidad in unidades)

    def reservas_de(self, solicitante: IdSolicitante) -> list[VistaReserva]:
        return [r.vista() for r in self._reservas if r.solicitante == solicitante]

    def reserva(self, id: IdReserva) -> VistaReserva | None:
        r = self._buscar(id)
        return r.vista() if r else None

    # ---- operaciones que ocupan
    def reservar(self, id: IdReserva, recurso: IdRecurso, solicitante: IdSolicitante, franja: Franja,
                 unidades: tuple[str, ...], creador: CreadorDeReservas) -> VistaReserva:
        unidades = tuple(unidades)
        self._validar_franja(franja, unidades)
        if not self.esta_libre(franja, unidades):
            raise Rechazado("no disponible")
        if not self.cupo_disponible(solicitante, unidades):
            raise Rechazado("límite diario alcanzado")
        reserva = creador.crear(id, recurso, self._recurso, unidades, solicitante, franja)
        self._reservas.append(reserva)
        self._pendientes.append(FranjaOcupada(self._recurso, unidades, franja, solicitante))
        return reserva.vista()

    def registrar_conflicto(self, id: IdReserva, recurso: IdRecurso, solicitante: IdSolicitante, franja: Franja,
                            unidades: tuple[str, ...], creador: CreadorDeReservas) -> VistaReserva:
        unidades = tuple(unidades)
        self._validar_franja(franja, unidades)
        if self._bloqueado(franja, unidades) or not self._ocupantes(franja, unidades):
            raise Rechazado("no disponible")
        reserva = creador.crear(id, recurso, self._recurso, unidades, solicitante, franja)
        reserva.estado = EstadoReserva.EN_CONFLICTO
        self._reservas.append(reserva)
        return reserva.vista()

    def resolver_conflicto(self, id: IdReserva) -> list[VistaReserva]:
        conflicto = self._buscar(id)
        if conflicto is None or conflicto.estado is not EstadoReserva.EN_CONFLICTO:
            raise NoEncontrado("conflicto inexistente")
        if self._bloqueado(conflicto.franja, conflicto.unidades):
            raise Rechazado("no disponible")
        anuladas = self._ocupantes(conflicto.franja, conflicto.unidades)
        for r in anuladas:
            r.anular()
        conflicto.confirmar()
        self._pendientes.append(FranjaOcupada(self._recurso, conflicto.unidades, conflicto.franja, conflicto.solicitante))
        return [r.vista() for r in anuladas]

    def aplicar_bloqueo(self, bloqueo: BloqueoAplicado) -> list[VistaReserva]:
        if bloqueo.franja.fecha != self._fecha or not set(bloqueo.unidades) <= set(self._unidades):
            raise DatosInvalidos("franja o unidades que no pertenecen a este calendario")
        afectadas = [r for r in self._reservas
                     if r.estado in (EstadoReserva.PENDIENTE, EstadoReserva.EN_CONFLICTO)
                     and r.comparte_unidad(bloqueo.unidades) and r.franja.se_solapa_con(bloqueo.franja)]
        for r in afectadas:
            r.anular()
        self._bloqueos.append(bloqueo)
        self._pendientes.append(FranjaOcupada(self._recurso, bloqueo.unidades, bloqueo.franja, None))
        return [r.vista() for r in afectadas]

    # ---- operaciones que liberan o cierran
    def cancelar(self, id: IdReserva, solicitante: IdSolicitante, ahora: datetime) -> Desenlace:
        reserva = self._buscar(id)
        if reserva is None or reserva.solicitante != solicitante or reserva.estado is EstadoReserva.EN_CONFLICTO:
            raise NoEncontrado(INEXISTENTE)
        desenlace = reserva.cancelar(ahora)
        self._pendientes.append(FranjaLiberada(self._recurso, reserva.unidades, reserva.franja))
        return desenlace

    def anular(self, id: IdReserva, motivo: str) -> Desenlace:
        reserva = self._buscar(id)
        if reserva is None:
            raise NoEncontrado(INEXISTENTE)
        ocupaba = reserva.ocupa()
        reserva.anular()
        if ocupaba:
            self._pendientes.append(FranjaLiberada(self._recurso, reserva.unidades, reserva.franja))
        return Desenlace.ANULACION

    def completar_finalizadas(self, ahora: datetime) -> list[VistaReserva]:
        finalizadas = [r for r in self._reservas if r.estado is EstadoReserva.PENDIENTE and r.franja.fin_dt() <= ahora]
        for r in finalizadas:
            r.completar()
        return [r.vista() for r in finalizadas]

    # ---- eventos
    def suscribir(self, evento: str, observador: ObservadorDeCalendario) -> None:
        if evento not in self._observadores:
            raise DatosInvalidos(f"evento desconocido: {evento}")
        self._observadores[evento].append(observador)

    def avisar_pendientes(self) -> None:
        pendientes, self._pendientes = self._pendientes, []
        for evento in pendientes:
            nombre, metodo = EVENTOS[type(evento)]
            for observador in self._observadores[nombre]:
                getattr(observador, metodo)(evento)

    # ---- persistencia (memento)
    def instantanea(self) -> dict:
        return {
            "recurso": str(self._recurso), "fecha": self._fecha.isoformat(), "unidades": list(self._unidades),
            "bloques": {"duraciones": list(self._bloques.duraciones_permitidas),
                        "inicios": list(self._bloques.minutos_de_inicio)},
            "horario": {"apertura": self._horario.apertura.isoformat(), "cierre": self._horario.cierre.isoformat()},
            "version": self._version,
            "reservas": [{"id": str(r.id), "recurso": str(r.recurso), "unidades": list(r.unidades),
                          "solicitante": str(r.solicitante), "inicio": r.franja.inicio.isoformat(),
                          "duracion_min": r.franja.duracion_min, "estado": r.estado.name, "tipo": r.tipo,
                          "requiere_garantia": r.requiere_garantia} for r in self._reservas],
            "bloqueos": [{"motivo": b.motivo, "inicio": b.franja.inicio.isoformat(),
                          "duracion_min": b.franja.duracion_min, "unidades": list(b.unidades),
                          "equipo": list(b.equipo)} for b in self._bloqueos],
        }

    @classmethod
    def restaurar(cls, datos: dict) -> "CalendarioDelRecurso":
        fecha = date.fromisoformat(datos["fecha"])
        cal = cls(IdRecurso(datos["recurso"]), fecha, tuple(datos["unidades"]),
                  ReglaDeBloques(tuple(datos["bloques"]["duraciones"]), tuple(datos["bloques"]["inicios"])),
                  HorarioDeSede(time.fromisoformat(datos["horario"]["apertura"]),
                                time.fromisoformat(datos["horario"]["cierre"])),
                  datos["version"])
        for r in datos["reservas"]:
            franja = Franja(fecha, time.fromisoformat(r["inicio"]), r["duracion_min"])
            cal._reservas.append(TIPOS_DE_RESERVA[r["tipo"]](
                IdReserva(r["id"]), IdRecurso(r["recurso"]), cal._recurso, tuple(r["unidades"]),
                IdSolicitante(r["solicitante"]), franja, r["requiere_garantia"], EstadoReserva[r["estado"]]))
        for b in datos["bloqueos"]:
            cal._bloqueos.append(BloqueoAplicado(b["motivo"], Franja(fecha, time.fromisoformat(b["inicio"]),
                                                                     b["duracion_min"]),
                                                 tuple(b["unidades"]), tuple(b["equipo"])))
        return cal

"""Contexto Espacios: campus, edificios, pisos, salas, canchas, proyectores y equipos forman un único árbol (Composite).

Todo nodo responde a buscar_libres(franja, consulta) sin preguntar de qué clase es otro nodo. El árbol no conoce los
calendarios: recibe una ConsultaDeDisponibilidad que implementa el contexto Reservas.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum

from dominio.comun import DatosInvalidos, Franja, IdRecurso, NoEncontrado, ReglaDeBloques, Sede
from dominio.configuracion import Configuracion


class NivelEspacial(Enum):
    CAMPUS = "campus"
    EDIFICIO = "edificio"
    PISO = "piso"
    ALA = "ala"


class TipoRecurso(Enum):
    CANCHA = "cancha"
    MEDIA_CANCHA = "media cancha"
    SALA = "sala"
    PROYECTOR = "proyector"
    EQUIPO = "equipo"


class EstadoOperativo(Enum):
    DISPONIBLE = "disponible"
    MANTENIMIENTO = "mantenimiento"


@dataclass(frozen=True)
class ImagenesDelEspacio:
    foto_url: str
    mapa_url: str


@dataclass(frozen=True)
class UbicacionEnCalendario:
    """Calendario y unidades donde vive un recurso. Las mitades de la cancha principal son unidades de su calendario (D-8)."""
    calendario: IdRecurso
    unidades: tuple[str, ...]


class ConsultaDeDisponibilidad(ABC):
    """Interfaz que el árbol usa para saber si un recurso está libre; la implementa el contexto Reservas."""

    @abstractmethod
    def esta_libre(self, recurso: IdRecurso, franja: Franja) -> bool: ...


# ---------------------------------------------------------------- Composite
class NodoEspacial(ABC):
    def __init__(self, codigo: IdRecurso, nombre: str):
        self.codigo = codigo
        self.nombre = nombre
        self.padre: NodoEspacial | None = None
        self._hijos: list[NodoEspacial] = []

    def hijos(self) -> tuple["NodoEspacial", ...]:
        return tuple(self._hijos)

    def nodos(self) -> list["NodoEspacial"]:
        return [self] + [n for h in self._hijos for n in h.nodos()]

    @abstractmethod
    def buscar_libres(self, franja: Franja, consulta: ConsultaDeDisponibilidad) -> list[IdRecurso]: ...

    @abstractmethod
    def recursos(self) -> list["RecursoReservable"]: ...

    @abstractmethod
    def _admite(self, hijo: "NodoEspacial") -> bool: ...

    def agregar(self, hijo: "NodoEspacial") -> None:
        if hijo.padre is not None:
            raise DatosInvalidos(f"{hijo.codigo} ya tiene padre")
        if not self._admite(hijo):
            raise DatosInvalidos(f"{self.codigo} no admite ese tipo de hijo")
        self._unir(hijo)

    def quitar(self, hijo: "NodoEspacial") -> None:
        if not self._admite(hijo):
            raise DatosInvalidos(f"{hijo.codigo} no se puede retirar de {self.codigo}")
        self._hijos.remove(hijo)
        hijo.padre = None

    def _unir(self, hijo: "NodoEspacial") -> None:
        hijo.padre = self
        self._hijos.append(hijo)


class Agrupacion(NodoEspacial):
    """Campus, edificio, piso o ala: el nivel es un valor, no una clase (RNF-11)."""

    def __init__(self, codigo: IdRecurso, nombre: str, nivel: NivelEspacial, sede: Sede):
        super().__init__(codigo, nombre)
        self.nivel = nivel
        self.sede = sede

    def buscar_libres(self, franja: Franja, consulta: ConsultaDeDisponibilidad) -> list[IdRecurso]:
        return [codigo for hijo in self._hijos for codigo in hijo.buscar_libres(franja, consulta)]

    def recursos(self) -> list["RecursoReservable"]:
        return [r for hijo in self._hijos for r in hijo.recursos()]

    def _admite(self, hijo: NodoEspacial) -> bool:
        return True


class RecursoReservable(NodoEspacial):
    tipo: TipoRecurso
    REGLA = "bloques_horas"
    HIJOS_PERMITIDOS: tuple[type, ...] = ()

    def __init__(self, codigo: IdRecurso, nombre: str, sede: Sede, imagenes: ImagenesDelEspacio | None = None):
        super().__init__(codigo, nombre)
        self.sede = sede
        self.imagenes = imagenes
        self.estado = EstadoOperativo.DISPONIBLE

    def ubicacion(self) -> UbicacionEnCalendario:
        return UbicacionEnCalendario(self.codigo, ("U",))

    def regla_de_bloques(self) -> ReglaDeBloques:
        return getattr(Configuracion(), self.REGLA)

    def cambiar_estado(self, estado: EstadoOperativo) -> None:
        self.estado = estado

    def buscar_libres(self, franja: Franja, consulta: ConsultaDeDisponibilidad) -> list[IdRecurso]:
        propios = ([self.codigo] if self.estado is EstadoOperativo.DISPONIBLE and consulta.esta_libre(self.codigo, franja)
                   else [])
        return propios + [codigo for hijo in self._hijos for codigo in hijo.buscar_libres(franja, consulta)]

    def recursos(self) -> list["RecursoReservable"]:
        return [self] + [r for hijo in self._hijos for r in hijo.recursos()]

    def _admite(self, hijo: NodoEspacial) -> bool:
        return any(isinstance(hijo, permitido) for permitido in self.HIJOS_PERMITIDOS)


class Cancha(RecursoReservable):
    tipo = TipoRecurso.CANCHA


class MediaCancha(RecursoReservable):
    tipo = TipoRecurso.MEDIA_CANCHA

    def __init__(self, codigo: IdRecurso, nombre: str, sede: Sede, letra: str):
        super().__init__(codigo, nombre, sede)
        self.letra = letra

    def ubicacion(self) -> UbicacionEnCalendario:
        return UbicacionEnCalendario(self.padre.codigo, (self.letra,))


class CanchaDivisible(RecursoReservable):
    """Cancha principal: completa o por mitades; la completa está libre solo si sus dos mitades lo están (RF-24)."""
    tipo = TipoRecurso.CANCHA

    def __init__(self, codigo: IdRecurso, nombre: str, sede: Sede, imagenes: ImagenesDelEspacio | None = None):
        super().__init__(codigo, nombre, sede, imagenes)
        for letra in ("A", "B"):
            self._unir(MediaCancha(IdRecurso(f"{codigo}-{letra.lower()}"), f"{nombre} (mitad {letra})", sede, letra))

    def ubicacion(self) -> UbicacionEnCalendario:
        return UbicacionEnCalendario(self.codigo, tuple(h.letra for h in self._hijos))


class Proyector(RecursoReservable):
    tipo = TipoRecurso.PROYECTOR
    REGLA = "bloques_sala"


class SalaDeEstudio(RecursoReservable):
    tipo = TipoRecurso.SALA
    REGLA = "bloques_sala"
    HIJOS_PERMITIDOS = (Proyector,)


class Equipo(RecursoReservable):
    tipo = TipoRecurso.EQUIPO


# ---------------------------------------------------------------- agregado ArbolDeEspacios
class ArbolDeEspacios:
    """Raíz del agregado de Espacios: cada nodo tiene un solo padre y un código único."""

    def __init__(self, raices: list[Agrupacion]):
        self._raices = list(raices)
        self._nodos: dict[str, NodoEspacial] = {}
        self._recursos: dict[str, RecursoReservable] = {}
        for raiz in self._raices:
            self._indexar(raiz)

    def _indexar(self, nodo: NodoEspacial) -> None:
        nuevos = nodo.nodos()
        if any(str(n.codigo) in self._nodos for n in nuevos):
            raise DatosInvalidos("código repetido")
        self._nodos.update({str(n.codigo): n for n in nuevos})
        self._recursos.update({str(r.codigo): r for r in nodo.recursos()})

    def raices(self) -> tuple[Agrupacion, ...]:
        return tuple(self._raices)

    def nodo(self, codigo: IdRecurso) -> NodoEspacial:
        try:
            return self._nodos[str(codigo)]
        except KeyError:
            raise NoEncontrado(f"espacio inexistente: {codigo}") from None

    def recurso(self, codigo: IdRecurso) -> RecursoReservable:
        try:
            return self._recursos[str(codigo)]
        except KeyError:
            raise NoEncontrado(f"recurso inexistente: {codigo}") from None

    def agregar(self, padre: IdRecurso, hijo: NodoEspacial) -> None:
        if any(str(n.codigo) in self._nodos for n in hijo.nodos()):
            raise DatosInvalidos("código repetido")
        self.nodo(padre).agregar(hijo)
        self._indexar(hijo)

    def retirar(self, codigo: IdRecurso) -> None:
        nodo = self.nodo(codigo)
        if nodo.padre is None:
            raise DatosInvalidos("no se puede retirar un campus")
        nodo.padre.quitar(nodo)
        for n in nodo.nodos():
            self._nodos.pop(str(n.codigo), None)
            self._recursos.pop(str(n.codigo), None)

    def buscar_libres(self, nodo: IdRecurso, franja: Franja, consulta: ConsultaDeDisponibilidad) -> list[IdRecurso]:
        return sorted(self.nodo(nodo).buscar_libres(franja, consulta), key=str)

    def recursos_de_sede(self, sede: Sede) -> list[RecursoReservable]:
        return [r for r in self._recursos.values() if r.sede == sede]

    def todos_los_recursos(self) -> list[RecursoReservable]:
        return list(self._recursos.values())

    def sede_de(self, codigo: IdRecurso) -> Sede:
        return self.nodo(codigo).sede

"""Puertos de salida: lo que los casos de uso necesitan del mundo exterior, sin saber cómo se implementa."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date, datetime

from dominio.comun import Dinero, Franja, IdRecurso, IdReserva, IdSolicitante, IdTitular
from dominio.espacios import ArbolDeEspacios
from dominio.lista_de_espera import ListaDeEspera
from dominio.notificaciones import Destinatario
from dominio.pagos import Garantia, Titular
from dominio.reservas import CalendarioDelRecurso, ObservadorDeCalendario, VistaReserva
from dominio.solicitantes import Solicitante


# ---------------------------------------------------------------- errores de infraestructura
class ConflictoDeVersion(Exception):
    """Otro proceso guardó el mismo calendario primero (control optimista, C-5)."""


class CobroRechazado(Exception):
    """La pasarela rechazó el cargo."""


class RespuestaPerdida(Exception):
    """La pasarela no respondió; no se sabe si el cargo se hizo."""


class ProveedorNoDisponible(Exception):
    """El proveedor de correo o SMS no aceptó el mensaje."""


# ---------------------------------------------------------------- repositorios
class RepositorioDeReservas(ABC):
    """Un calendario (recurso + día) por registro, con versión para el control optimista."""

    def __init__(self):
        self.lecturas = 0
        self._observadores: list[tuple[str, ObservadorDeCalendario]] = []

    def suscribir(self, evento: str, observador: ObservadorDeCalendario) -> None:
        self._observadores.append((evento, observador))

    def _preparar(self, cal: CalendarioDelRecurso) -> CalendarioDelRecurso:
        for evento, observador in self._observadores:
            cal.suscribir(evento, observador)
        return cal

    def preparar(self, cal: CalendarioDelRecurso) -> CalendarioDelRecurso:
        """Para un calendario nuevo que todavía no viene del repositorio (primera reserva del día)."""
        return self._preparar(cal)

    @abstractmethod
    def obtener(self, recurso: IdRecurso, fecha: date) -> CalendarioDelRecurso | None: ...

    @abstractmethod
    def calendario_de_reserva(self, id: IdReserva) -> CalendarioDelRecurso | None: ...

    @abstractmethod
    def guardar(self, cal: CalendarioDelRecurso) -> int: ...

    @abstractmethod
    def guardar_todos(self, cals: list[CalendarioDelRecurso]) -> None: ...

    @abstractmethod
    def nuevo_id(self) -> IdReserva: ...

    @abstractmethod
    def reservas_de(self, solicitante: IdSolicitante) -> list[VistaReserva]: ...

    @abstractmethod
    def calendarios_entre(self, desde: date, hasta: date) -> list[CalendarioDelRecurso]: ...


class RepositorioDeEspacios(ABC):
    @abstractmethod
    def arbol(self) -> ArbolDeEspacios: ...

    @abstractmethod
    def guardar(self, arbol: ArbolDeEspacios) -> None: ...


class RepositorioDeListasDeEspera(ABC):
    @abstractmethod
    def obtener(self, recurso: IdRecurso, unidades: tuple[str, ...], franja: Franja) -> ListaDeEspera | None: ...

    @abstractmethod
    def de_calendario(self, recurso: IdRecurso, fecha: date) -> list[ListaDeEspera]: ...

    @abstractmethod
    def con_oferta_abierta(self) -> list[ListaDeEspera]: ...

    @abstractmethod
    def guardar(self, lista: ListaDeEspera) -> None: ...


class RepositorioDeSolicitantes(ABC):
    @abstractmethod
    def obtener(self, id: IdSolicitante) -> Solicitante: ...

    @abstractmethod
    def guardar(self, s: Solicitante) -> None: ...


class RepositorioDeGarantias(ABC):
    @abstractmethod
    def por_reserva(self, id: IdReserva) -> Garantia | None: ...

    @abstractmethod
    def de_titular(self, id: IdTitular) -> list[Garantia]: ...

    @abstractmethod
    def guardar(self, g: Garantia) -> None: ...


class RepositorioDeTitulares(ABC):
    @abstractmethod
    def obtener(self, id: IdTitular) -> Titular | None: ...


# ---------------------------------------------------------------- idempotencia y caché
@dataclass(frozen=True)
class RegistroIdempotente:
    huella: str
    estado: int
    cuerpo: dict


class AlmacenDeIdempotencia(ABC):
    @abstractmethod
    def obtener(self, alcance: str, clave: str) -> RegistroIdempotente | None: ...

    @abstractmethod
    def guardar(self, alcance: str, clave: str, registro: RegistroIdempotente) -> None: ...


def clave_cache(recurso: IdRecurso, fecha: date) -> str:
    """Clave de la ocupación de un calendario en la caché; la comparten la búsqueda y la invalidación."""
    return f"{recurso}|{fecha.isoformat()}"


class CacheDeDisponibilidad(ABC):
    @abstractmethod
    def obtener(self, clave: str) -> object | None: ...

    @abstractmethod
    def guardar(self, clave: str, valor: object) -> None: ...

    @abstractmethod
    def invalidar(self, clave: str) -> None: ...


# ---------------------------------------------------------------- cola de mensajes
@dataclass(frozen=True)
class MensajeDeCola:
    id: int
    cola: str
    cuerpo: dict
    intentos: int


class ColaDeMensajes(ABC):
    @abstractmethod
    def publicar(self, cola: str, cuerpo: dict) -> None: ...

    @abstractmethod
    def recibir(self, cola: str) -> MensajeDeCola | None: ...

    @abstractmethod
    def confirmar(self, m: MensajeDeCola) -> None: ...

    @abstractmethod
    def devolver(self, m: MensajeDeCola) -> None:
        """Vuelve al final de la cola con intentos + 1."""

    @abstractmethod
    def mover_a_muertos(self, m: MensajeDeCola) -> None: ...

    @abstractmethod
    def muertos(self, cola: str) -> list[MensajeDeCola]: ...

    @abstractmethod
    def pendientes(self, cola: str) -> int: ...


# ---------------------------------------------------------------- reloj, pagos, avisos y bitácora
class Reloj(ABC):
    @abstractmethod
    def ahora(self) -> datetime: ...


class PasarelaDePagos(ABC):
    @abstractmethod
    def cobrar(self, token: str, monto: Dinero, clave: str) -> str:
        """Devuelve la referencia del cargo; puede lanzar CobroRechazado o RespuestaPerdida."""

    @abstractmethod
    def reembolsar(self, referencia_cargo: str, monto: Dinero, clave: str) -> str: ...


class ServicioDePagos(ABC):
    """El servicio abierto de Pagos visto desde Reservas (M-3, C-7): pide el cobro y nunca ve una Garantia."""

    @abstractmethod
    def cobrar_garantia(self, reserva: IdReserva, titular: IdTitular, monto: Dinero) -> None:
        """Cobra la garantía con el id de la reserva como Idempotency-Key (CU-17).
        Lanza PagoRechazado («sin medio de pago», «cobro rechazado») o RespuestaPerdida si Pagos no respondió."""


class Notificador(ABC):
    @abstractmethod
    def enviar(self, destinatario: Destinatario, mensaje: str) -> None:
        """Puede lanzar ProveedorNoDisponible."""


class Bitacora(ABC):
    @abstractmethod
    def registrar(self, texto: str) -> None: ...

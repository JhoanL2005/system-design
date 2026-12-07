"""Repositorios en memoria: guardan copias y devuelven copias, protegidos con un candado (varias instancias en hilos)."""
from __future__ import annotations

import copy
import threading
from datetime import date

from casos_de_uso.puertos import (ConflictoDeVersion, RepositorioDeEspacios, RepositorioDeGarantias,
                                  RepositorioDeListasDeEspera, RepositorioDeReservas, RepositorioDeSolicitantes,
                                  RepositorioDeTitulares)
from dominio.comun import Franja, IdRecurso, IdReserva, IdSolicitante, IdTitular, NoEncontrado
from dominio.espacios import ArbolDeEspacios
from dominio.lista_de_espera import ListaDeEspera
from dominio.pagos import Garantia, Titular
from dominio.reservas import CalendarioDelRecurso, VistaReserva
from dominio.solicitantes import Solicitante


def _orden(v: VistaReserva):
    return (v.franja.fecha, v.franja.inicio, str(v.id))


class RepositorioEnMemoria(RepositorioDeReservas):
    def __init__(self):
        super().__init__()
        self._candado = threading.Lock()
        self._calendarios: dict[tuple[str, str], dict] = {}
        self._indice: dict[str, tuple[str, str]] = {}          # id de reserva -> clave del calendario
        self._por_solicitante: dict[str, set[tuple[str, str]]] = {}
        self._secuencia = 0

    @staticmethod
    def _clave(recurso: IdRecurso, fecha: date) -> tuple[str, str]:
        return (str(recurso), fecha.isoformat())

    def _restaurar(self, datos: dict) -> CalendarioDelRecurso:
        return self._preparar(CalendarioDelRecurso.restaurar(copy.deepcopy(datos)))

    def obtener(self, recurso, fecha):
        with self._candado:
            self.lecturas += 1
            datos = self._calendarios.get(self._clave(recurso, fecha))
            return self._restaurar(datos) if datos else None

    def calendario_de_reserva(self, id):
        with self._candado:
            self.lecturas += 1
            clave = self._indice.get(str(id))
            return self._restaurar(self._calendarios[clave]) if clave else None

    def _verificar(self, cal: CalendarioDelRecurso) -> None:
        guardado = self._calendarios.get(self._clave(cal.recurso, cal.fecha))
        if (guardado["version"] if guardado else 0) != cal.version:
            raise ConflictoDeVersion(f"{cal.recurso} {cal.fecha}: versión {cal.version} desactualizada")

    def _escribir(self, cal: CalendarioDelRecurso) -> int:
        clave = self._clave(cal.recurso, cal.fecha)
        datos = copy.deepcopy(cal.instantanea())
        datos["version"] = cal.version + 1
        self._calendarios[clave] = datos
        for r in datos["reservas"]:
            self._indice[r["id"]] = clave
            self._por_solicitante.setdefault(r["solicitante"], set()).add(clave)
        return datos["version"]

    def guardar(self, cal):
        with self._candado:
            self._verificar(cal)
            return self._escribir(cal)

    def guardar_todos(self, cals):
        with self._candado:
            for cal in cals:
                self._verificar(cal)
            for cal in cals:
                self._escribir(cal)

    def nuevo_id(self):
        with self._candado:
            self._secuencia += 1
            return IdReserva(f"R-{self._secuencia:04d}")

    def reservas_de(self, solicitante):
        with self._candado:
            claves = sorted(self._por_solicitante.get(str(solicitante), ()))
            cals = [CalendarioDelRecurso.restaurar(copy.deepcopy(self._calendarios[c])) for c in claves]
        return sorted((v for cal in cals for v in cal.reservas_de(solicitante)), key=_orden)

    def calendarios_entre(self, desde, hasta):
        with self._candado:
            elegidos = [d for (recurso, fecha), d in sorted(self._calendarios.items(), key=lambda x: (x[0][1], x[0][0]))
                        if desde.isoformat() <= fecha <= hasta.isoformat()]
            return [self._restaurar(d) for d in elegidos]


class EspaciosEnMemoria(RepositorioDeEspacios):
    def __init__(self, arbol: ArbolDeEspacios):
        self._candado = threading.Lock()
        self._arbol = copy.deepcopy(arbol)

    def arbol(self) -> ArbolDeEspacios:
        with self._candado:
            return copy.deepcopy(self._arbol)

    def guardar(self, arbol: ArbolDeEspacios) -> None:
        with self._candado:
            self._arbol = copy.deepcopy(arbol)


class ListasDeEsperaEnMemoria(RepositorioDeListasDeEspera):
    def __init__(self):
        self._candado = threading.Lock()
        self._listas: dict[str, dict] = {}

    def _todas(self) -> list[ListaDeEspera]:
        with self._candado:
            return [ListaDeEspera.restaurar(copy.deepcopy(d)) for _, d in sorted(self._listas.items())]

    def obtener(self, recurso: IdRecurso, unidades: tuple[str, ...], franja: Franja) -> ListaDeEspera | None:
        clave = ListaDeEspera(recurso, unidades, franja, recurso).clave
        with self._candado:
            datos = self._listas.get(clave)
            return ListaDeEspera.restaurar(copy.deepcopy(datos)) if datos else None

    def de_calendario(self, recurso: IdRecurso, fecha: date) -> list[ListaDeEspera]:
        return [l for l in self._todas() if l.recurso == recurso and l.franja.fecha == fecha]

    def con_oferta_abierta(self) -> list[ListaDeEspera]:
        return [l for l in self._todas() if l.oferta_abierta is not None]

    def guardar(self, lista: ListaDeEspera) -> None:
        with self._candado:
            self._listas[lista.clave] = copy.deepcopy(lista.instantanea())


class SolicitantesEnMemoria(RepositorioDeSolicitantes):
    def __init__(self, solicitantes=()):
        self._candado = threading.Lock()
        self._datos = {str(s.id): s.instantanea() for s in solicitantes}

    def obtener(self, id: IdSolicitante) -> Solicitante:
        with self._candado:
            datos = self._datos.get(str(id))
            if datos is None:
                raise NoEncontrado("solicitante inexistente")
            return Solicitante.restaurar(copy.deepcopy(datos))

    def guardar(self, s: Solicitante) -> None:
        with self._candado:
            self._datos[str(s.id)] = copy.deepcopy(s.instantanea())


class GarantiasEnMemoria(RepositorioDeGarantias):
    def __init__(self):
        self._candado = threading.Lock()
        self._datos: dict[str, dict] = {}       # id de reserva -> instantánea

    def por_reserva(self, id: IdReserva) -> Garantia | None:
        with self._candado:
            datos = self._datos.get(str(id))
            return Garantia.restaurar(copy.deepcopy(datos)) if datos else None

    def de_titular(self, id: IdTitular) -> list[Garantia]:
        with self._candado:
            return [Garantia.restaurar(copy.deepcopy(d)) for _, d in sorted(self._datos.items())
                    if d["titular"] == str(id)]

    def guardar(self, g: Garantia) -> None:
        with self._candado:
            self._datos[str(g.reserva)] = copy.deepcopy(g.instantanea())


class TitularesEnMemoria(RepositorioDeTitulares):
    def __init__(self, titulares=()):
        self._datos = {str(t.id): copy.deepcopy(t) for t in titulares}

    def obtener(self, id: IdTitular) -> Titular | None:
        t = self._datos.get(str(id))
        return copy.deepcopy(t) if t else None

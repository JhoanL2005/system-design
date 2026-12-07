"""Sistema de prueba de los casos de uso: adaptadores en memoria, datos iniciales y bitácora en memoria."""
from datetime import date, datetime, time
from types import SimpleNamespace

from adaptadores.bitacora import BitacoraEnMemoria
from adaptadores.cache import CacheEnMemoriaConTTL
from adaptadores.cola import ColaEnMemoria
from adaptadores.datos_iniciales import crear_arbol_inicial, crear_solicitantes, crear_titulares
from adaptadores.pasarela import PasarelaSimulada
from adaptadores.reloj import RelojSimulado
from adaptadores.servicio_pagos import PagosEnProceso
from adaptadores.repositorio_memoria import (EspaciosEnMemoria, GarantiasEnMemoria, ListasDeEsperaEnMemoria,
                                             RepositorioEnMemoria, SolicitantesEnMemoria, TitularesEnMemoria)
from casos_de_uso.pagos import CobrarGarantia
from casos_de_uso.reservas import (AnularReserva, CancelarReserva, ConsultarHistorial, Dependencias,
                                   RegistroDeReserva, ReservarCancha, ReservarRecurso)
from dominio.comun import Franja, IdRecurso, IdSolicitante
from dominio.configuracion import Configuracion
from dominio.lista_de_espera import ListaDeEsperaConPlazo

LUNES_8 = datetime(2026, 12, 7, 8)
MARTES = date(2026, 12, 8)
F17 = Franja(MARTES, time(17), 60)
F18 = Franja(MARTES, time(18), 60)
ANA, BETO, CAMI, DANI, EMA = (IdSolicitante(x) for x in ("E-ANA", "E-BETO", "E-CAMI", "E-DANI", "E-EMA"))
LUIS = IdSolicitante("C-LUIS")
CAL_PRINCIPAL = IdRecurso("cancha-principal")
MITAD_A, MITAD_B = IdRecurso("cancha-principal-a"), IdRecurso("cancha-principal-b")
CANCHA_2 = IdRecurso("cancha-2")
SALA = IdRecurso("sala-201")


def sistema_nuevo(repo=None):
    s = SimpleNamespace()
    s.bitacora = BitacoraEnMemoria()
    s.reloj = RelojSimulado(LUNES_8)
    s.repo = repo or RepositorioEnMemoria()
    s.espacios = EspaciosEnMemoria(crear_arbol_inicial())
    s.solicitantes = SolicitantesEnMemoria(crear_solicitantes())
    s.cola = ColaEnMemoria(s.bitacora)
    s.garantias = GarantiasEnMemoria()
    s.titulares = TitularesEnMemoria(crear_titulares())
    s.pasarela = PasarelaSimulada()
    s.cache = CacheEnMemoriaConTTL(s.reloj, Configuracion().ttl_cache, s.bitacora)
    s.listas = ListasDeEsperaEnMemoria()
    s.deps = Dependencias(s.repo, s.espacios, s.solicitantes, s.cola, s.reloj, s.bitacora)
    s.lista_con_plazo = ListaDeEsperaConPlazo(s.listas, s.repo, s.solicitantes, s.cola,
                                              lambda r: s.espacios.arbol().sede_de(r),
                                              s.reloj, s.bitacora)
    for evento in ("ocupada", "liberada"):
        s.repo.suscribir(evento, s.cache)
        s.repo.suscribir(evento, s.lista_con_plazo)
    s.cobrar = CobrarGarantia(s.garantias, s.titulares, s.pasarela, s.bitacora)
    s.registro = RegistroDeReserva(s.deps, PagosEnProceso(s.cobrar))
    s.cancha = ReservarCancha(s.deps, s.registro)
    s.recurso = ReservarRecurso(s.deps, s.registro)
    s.cancelar = CancelarReserva(s.deps)
    s.anular = AnularReserva(s.deps)
    s.historial = ConsultarHistorial(s.deps)
    return s


def mensajes(s, cola):
    """Saca todos los mensajes pendientes de una cola y devuelve sus cuerpos."""
    cuerpos = []
    while (m := s.cola.recibir(cola)) is not None:
        s.cola.confirmar(m)
        cuerpos.append(m.cuerpo)
    return cuerpos

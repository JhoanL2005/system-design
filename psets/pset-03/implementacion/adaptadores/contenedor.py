"""Raíz de composición: arma ReservaU v3 con 3 instancias, el balanceador y la infraestructura simulada."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from adaptadores.almacen import AlmacenCompartido
from adaptadores.api import ApiReservaU, CasosDeUso
from adaptadores.balanceador import BalanceadorSimulado
from adaptadores.bitacora import BitacoraEnConsola
from adaptadores.cache import CacheEnMemoriaConTTL
from adaptadores.cola import ColaEnMemoria
from adaptadores.datos_iniciales import DIRECTORIO, crear_arbol_inicial, crear_solicitantes, crear_titulares
from adaptadores.notificadores import NotificadorPorCorreo, NotificadorPorSMS, ProveedorSimulado
from adaptadores.pasarela import PasarelaSimulada
from adaptadores.red import ClienteHttp, RedSimulada
from adaptadores.reloj import RelojSimulado
from adaptadores.repositorio_memoria import (EspaciosEnMemoria, GarantiasEnMemoria, ListasDeEsperaEnMemoria,
                                             RepositorioEnMemoria, SolicitantesEnMemoria, TitularesEnMemoria)
from adaptadores.repositorio_sqlite import RepositorioSQLite
from adaptadores.servicio_pagos import PagosPorHttp
from adaptadores.temporizador import TemporizadorSimulado
from adaptadores.trabajadores import TrabajadorDeAvisos, TrabajadorDePagos
from casos_de_uso.administracion import (BloquearRecursos, CompletarReservasFinalizadas, GenerarReporteSemanal,
                                         GestionarConflictos, ReservarDeFormaRecurrente)
from casos_de_uso.espacios import BuscarEspaciosDisponibles, DisponibilidadEnCache, GestionarEspacios
from casos_de_uso.idempotencia import ProcesadorIdempotente
from casos_de_uso.lista_de_espera import AceptarOferta, ExpirarOfertasVencidas, UnirseAListaDeEspera
from casos_de_uso.notificaciones import EntregarAviso
from casos_de_uso.pagos import CobrarGarantia, ConsultarGarantia, ReembolsarORetenerGarantia
from casos_de_uso.puertos import Bitacora, RepositorioDeReservas
from casos_de_uso.reservas import (AnularReserva, CancelarReserva, ConsultarHistorial, Dependencias,
                                   RegistroDeReserva, ReservarCancha, ReservarRecurso)
from dominio.configuracion import Configuracion
from dominio.lista_de_espera import ListaDeEsperaConPlazo
from dominio.notificaciones import Canal

INICIO_DE_LA_SIMULACION = datetime(2026, 12, 7, 8)
INSTANCIAS = 3


@dataclass
class SistemaReservaU:
    cliente: ClienteHttp
    balanceador: BalanceadorSimulado
    instancias: list[ApiReservaU]
    reloj: RelojSimulado
    cola: ColaEnMemoria
    pasarela: PasarelaSimulada
    proveedor_norte: ProveedorSimulado
    proveedor_sur: ProveedorSimulado
    trabajador_avisos: TrabajadorDeAvisos
    trabajador_pagos: TrabajadorDePagos
    temporizador: TemporizadorSimulado
    repo: RepositorioDeReservas
    cache: CacheEnMemoriaConTTL
    red: RedSimulada
    bitacora: Bitacora


def armar_reservau(repositorio: str = "memoria", bitacora: Bitacora | None = None) -> SistemaReservaU:
    bitacora = bitacora or BitacoraEnConsola()
    repos = {"memoria": RepositorioEnMemoria, "sqlite": RepositorioSQLite}
    if repositorio not in repos:
        raise ValueError(f"repositorio desconocido: {repositorio}")
    repo = repos[repositorio]()
    reloj = RelojSimulado(INICIO_DE_LA_SIMULACION)
    espacios = EspaciosEnMemoria(crear_arbol_inicial())
    solicitantes = SolicitantesEnMemoria(crear_solicitantes())
    listas = ListasDeEsperaEnMemoria()
    garantias = GarantiasEnMemoria()
    titulares = TitularesEnMemoria(crear_titulares())
    cola = ColaEnMemoria(bitacora)
    pasarela = PasarelaSimulada()
    proveedor_norte, proveedor_sur = ProveedorSimulado("correo Norte"), ProveedorSimulado("SMS Sur")
    almacen = AlmacenCompartido()
    cache = CacheEnMemoriaConTTL(reloj, Configuracion().ttl_cache, bitacora)

    deps = Dependencias(repo, espacios, solicitantes, cola, reloj, bitacora)
    lista_con_plazo = ListaDeEsperaConPlazo(listas, repo, solicitantes, cola, lambda r: espacios.arbol().sede_de(r),
                                            reloj, bitacora)
    for evento in ("ocupada", "liberada"):
        repo.suscribir(evento, cache)
        repo.suscribir(evento, lista_con_plazo)

    cobrar = CobrarGarantia(garantias, titulares, pasarela, bitacora)
    pagos = PagosPorHttp(bitacora)                     # Reservas solo le habla a Pagos por POST /v2/pagos (C-7)
    registro = RegistroDeReserva(deps, pagos)
    anular = AnularReserva(deps)
    expirar = ExpirarOfertasVencidas(lista_con_plazo, reloj)
    completar = CompletarReservasFinalizadas(deps)
    reembolsar = ReembolsarORetenerGarantia(garantias, titulares, pasarela, cola, bitacora)
    entregar = EntregarAviso(cola, {Canal.CORREO: NotificadorPorCorreo(proveedor_norte),
                                    Canal.SMS: NotificadorPorSMS(proveedor_sur)}, bitacora)
    casos = CasosDeUso(
        buscar=BuscarEspaciosDisponibles(espacios, DisponibilidadEnCache(espacios, repo, cache, bitacora)),
        gestionar=GestionarEspacios(espacios, repo, reloj, bitacora),
        reservar_cancha=ReservarCancha(deps, registro),
        reservar_recurso=ReservarRecurso(deps, registro),
        cancelar=CancelarReserva(deps),
        anular=anular,
        historial=ConsultarHistorial(deps),
        recurrente=ReservarDeFormaRecurrente(deps),
        unirse=UnirseAListaDeEspera(deps, listas),
        aceptar=AceptarOferta(deps, listas, lista_con_plazo, registro),
        expirar=expirar,
        bloquear=BloquearRecursos(deps, anular),
        conflictos=GestionarConflictos(deps),
        reporte=GenerarReporteSemanal(deps),
        completar=completar,
        cobrar=cobrar,
        consultar_garantia=ConsultarGarantia(garantias),
        reembolsar=reembolsar,
        entregar=entregar,
    )
    idempotencia = ProcesadorIdempotente(almacen, bitacora)
    instancias = [ApiReservaU(f"instancia-{i}", casos, idempotencia, DIRECTORIO, bitacora)
                  for i in range(1, INSTANCIAS + 1)]
    balanceador = BalanceadorSimulado(instancias, bitacora)
    pagos.conectar(balanceador)
    red = RedSimulada()
    return SistemaReservaU(
        cliente=ClienteHttp(balanceador, red, bitacora), balanceador=balanceador, instancias=instancias, reloj=reloj,
        cola=cola, pasarela=pasarela, proveedor_norte=proveedor_norte, proveedor_sur=proveedor_sur,
        trabajador_avisos=TrabajadorDeAvisos(cola, entregar), trabajador_pagos=TrabajadorDePagos(cola, reembolsar),
        temporizador=TemporizadorSimulado(reloj, expirar, completar, almacen, bitacora), repo=repo, cache=cache,
        red=red, bitacora=bitacora)

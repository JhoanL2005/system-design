"""Configuración centralizada (Singleton del PSet 2, RNF-05): los valores de las reglas viven solo aquí."""
from __future__ import annotations

from datetime import time, timedelta

from dominio.comun import Dinero, HorarioDeSede, ReglaDeBloques, Sede


class Configuracion:
    _instancia: "Configuracion | None" = None

    def __new__(cls) -> "Configuracion":
        if cls._instancia is None:
            instancia = super().__new__(cls)
            instancia._cargar()
            cls._instancia = instancia
        return cls._instancia

    def _cargar(self) -> None:
        self.hora_limite_prioridad = time(18, 0)                         # RF-03
        self.ventana_estudiante = timedelta(hours=2)                     # RF-05
        self.ventana_capitan = timedelta(hours=24)                       # RF-05
        self.limite_no_shows = 3                                         # RF-16
        self.dias_suspension = 7                                         # RF-16
        self.monto_garantia = Dinero(500, "USD")                         # RF-32
        self.plazo_oferta = timedelta(minutes=15)                        # RF-29
        self.revision_ofertas = timedelta(minutes=1)                     # RF-31
        self.limite_diario = 2                                           # RF-27
        self.bloques_sala = ReglaDeBloques((30, 60, 90), (0, 30))        # RF-25
        self.bloques_horas = ReglaDeBloques((60, 120, 180), (0,))        # RF-02, A-11
        self.intentos_aviso = 3                                          # RNF-16
        self.intentos_cobro = 3                                          # CU-17 alterno 6a
        self.ttl_cache = timedelta(seconds=30)                           # RNF-17
        self.semanas_min = 2                                             # RF-10
        self.semanas_max = 8                                             # RF-10
        self.horarios = {"Norte": HorarioDeSede(time(6, 0), time(22, 0)),   # RF-21
                         "Sur": HorarioDeSede(time(7, 0), time(23, 0))}

    def horario_de(self, sede: Sede) -> HorarioDeSede:
        return self.horarios[sede.nombre]

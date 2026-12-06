"""Simulación de ReservaU (PSet 2).

La simulación solo habla con ReservaFacade (punto de entrada único): nunca lee sus
atributos internos. Para que el resultado no dependa del día en que se ejecute,
toda operación recibe la hora simulada en el parámetro `ahora`.
"""
import contextlib
import io
import threading
from datetime import date, datetime, time, timedelta

from modelos import Administrador, Bloqueo, Cancha, Capitan, Estudiante, ReservaFacade

# Reloj simulado: momento en que se hacen las solicitudes de reserva.
AHORA = datetime(2026, 10, 1, 8, 0)


def encabezado(texto: str):
    print(f"\n{texto}")


def ejecutar_simulacion():
    print("=======================================")
    print(" INICIANDO SIMULACIÓN RESERVAU PSET 2")
    print("=======================================")

    facade = ReservaFacade()
    norte = Cancha("CN-01", "Norte")
    sur = Cancha("CS-01", "Sur")

    carlos = Estudiante("E1", "Carlos (Estudiante)")
    laura = Capitan("C1", "Laura (Capitana)")
    admin = Administrador("A1", "Admin Central")

    hora_base = datetime(2026, 10, 10, 15, 0)

    encabezado("ESCENARIO 1: Reserva por sede (Abstract Factory + Factory Method)")
    facade.reservar_cancha("R1-Norte", norte, carlos, hora_base, ahora=AHORA)
    facade.reservar_cancha("R2-Sur", sur, laura, hora_base, ahora=AHORA)

    encabezado("ESCENARIO 2: Validación de la franja 22:00-23:00 por sede")
    franja_nocturna = datetime(2026, 10, 10, 22, 0)
    print(">> Sede Norte (06:00-22:00):")
    facade.reservar_cancha("R3-Norte-22h", norte, carlos, franja_nocturna, ahora=AHORA)
    print(">> Sede Sur (07:00-23:00):")
    facade.reservar_cancha("R4-Sur-22h", sur, laura, franja_nocturna, ahora=AHORA)

    encabezado("ESCENARIO 3: Reservas recurrentes (Builder) y atomicidad")
    print(">> Capitana, 3 semanas, con equipo prestado y notas para el conserje:")
    facade.reservar_recurrente("REC-SUR", laura, sur, datetime(2026, 11, 1, 10, 0), semanas=3,
                               equipo_prestado="Balones y chalecos",
                               notas_conserje="Abrir la bodega 15 min antes", ahora=AHORA)
    for i in (1, 2, 3):
        semana = facade.buscar_reserva(f"REC-SUR-S{i}")
        print(f"   {semana.codigo}: {semana.fecha_hora:%Y-%m-%d %H:%M} | equipo: {semana.equipo_prestado}"
              f" | notas: {semana.notas_conserje}")
    print(">> Número de semanas fuera de rango (10):")
    facade.reservar_recurrente("REC-10", laura, sur, datetime(2026, 11, 2, 10, 0), semanas=10, ahora=AHORA)
    print(">> Solicitante que no es capitán:")
    facade.reservar_recurrente("REC-EST", carlos, sur, datetime(2026, 11, 2, 10, 0), semanas=3, ahora=AHORA)
    print(">> Choque en la semana 2 (todo o nada):")
    facade.reservar_cancha("R-Obstaculo", norte, carlos, datetime(2026, 12, 8, 10, 0), ahora=AHORA)
    facade.reservar_recurrente("REC-NORTE", laura, norte, datetime(2026, 12, 1, 10, 0), semanas=4, ahora=AHORA)
    registradas = sum(facade.buscar_reserva(f"REC-NORTE-S{i}") is not None for i in range(1, 5))
    print(f"   Semanas registradas de REC-NORTE: {registradas}")

    encabezado("ESCENARIO 4: Tres resoluciones de cancelación (Strategy)")
    facade.cancelar_reserva(carlos, "R1-Norte", ahora=hora_base - timedelta(hours=4))
    facade.cancelar_reserva(laura, "R2-Sur", ahora=hora_base - timedelta(hours=4))
    facade.anular_reserva(admin, "R4-Sur-22h", "mantenimiento de luminarias",
                          ahora=franja_nocturna - timedelta(minutes=10))

    encabezado("ESCENARIO 5: Tres No-Shows en el mes y suspensión (Singleton)")
    pedro = Estudiante("E2", "Pedro")
    primera = datetime(2026, 10, 20, 12, 0)
    for i in range(3):
        facade.reservar_cancha(f"R-Pedro-{i + 1}", norte, pedro, primera + timedelta(days=i), ahora=AHORA)
    print(">> Pedro cancela cada reserva 1 h antes del inicio:")
    for i in range(3):
        inicio = primera + timedelta(days=i)
        facade.cancelar_reserva(pedro, f"R-Pedro-{i + 1}", ahora=inicio - timedelta(hours=1))
    print(">> Pedro intenta reservar el 2026-10-23 (dentro de la suspensión):")
    facade.reservar_cancha("R-Pedro-4", norte, pedro, datetime(2026, 10, 25, 12, 0),
                           ahora=datetime(2026, 10, 23, 9, 0))
    print(">> Pedro intenta reservar el 2026-10-29 11:00 (vencidos los 7 días):")
    facade.reservar_cancha("R-Pedro-5", norte, pedro, datetime(2026, 10, 30, 12, 0),
                           ahora=datetime(2026, 10, 29, 11, 0))

    encabezado("ESCENARIO 6: Plantilla de bloqueo y clonación en dos canchas (Prototype)")
    facade.reservar_cancha("R-Victima", norte, carlos, datetime(2026, 11, 20, 14, 0), ahora=AHORA)
    plantilla = Bloqueo("Torneo Regional", time(14, 0), ["Red oficial", "Marcador electrónico"])
    bloqueos = facade.aplicar_bloqueo(admin, plantilla, [norte, sur], [date(2026, 11, 20)], ahora=AHORA)
    print(">> Se agrega 'Carpa de jueces' solo al bloqueo de CN-01:")
    bloqueos[0].equipo_montaje.append("Carpa de jueces")
    print(f"   Plantilla: {plantilla.equipo_montaje}")
    print(f"   Bloqueo CN-01: {bloqueos[0].equipo_montaje}")
    print(f"   Bloqueo CS-01: {bloqueos[1].equipo_montaje}")

    encabezado("ESCENARIO 7: Concurrencia con dos hilos sobre la misma cancha y franja (RLock)")
    hora_pico = datetime(2026, 12, 31, 20, 0)  # después de las 18:00: la capitana no tiene prioridad
    resultados = {}

    def intento(nombre_hilo: str, usuario):
        resultados[nombre_hilo] = facade.reservar_cancha(nombre_hilo, norte, usuario, hora_pico, ahora=AHORA)

    hilos = [threading.Thread(target=intento, args=("Hilo-A", carlos)),
             threading.Thread(target=intento, args=("Hilo-B", laura))]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    ganadores = [nombre for nombre, ok in sorted(resultados.items()) if ok]
    print(f"   Confirmaciones: {len(ganadores)} ({', '.join(ganadores)})")

    print(">> Repetición: 100 rondas de dos hilos sobre la misma cancha y franja:")
    rondas_correctas = 0
    inicio_rondas = datetime(2027, 1, 4, 8, 0)
    with contextlib.redirect_stdout(io.StringIO()):
        for ronda in range(100):
            franja = inicio_rondas + timedelta(days=ronda // 12, hours=ronda % 12)
            confirmaciones = []
            competidores = [Estudiante(f"T{ronda}A", "A"), Estudiante(f"T{ronda}B", "B")]
            hilos = [threading.Thread(
                target=lambda u=u, k=k: confirmaciones.append(
                    facade.reservar_cancha(f"T{ronda}-{k}", norte, u, franja, ahora=AHORA)))
                for k, u in enumerate(competidores)]
            for h in hilos:
                h.start()
            for h in hilos:
                h.join()
            rondas_correctas += confirmaciones.count(True) == 1
    print(f"   Rondas con exactamente 1 confirmación: {rondas_correctas}/100 "
          f"(dobles reservas: {100 - rondas_correctas})")

    encabezado("COMPLEMENTO (heredado del PSet 1): prioridad por rol y resolución de conflictos")
    hora_prioridad = datetime(2026, 10, 15, 16, 0)
    facade.reservar_cancha("R-Est", norte, carlos, hora_prioridad, ahora=AHORA)
    facade.reservar_cancha("R-Cap", norte, laura, hora_prioridad, ahora=AHORA)
    facade.resolver_conflictos(admin, ahora=AHORA)

    print()
    facade.consultar_historial(carlos)


if __name__ == "__main__":
    ejecutar_simulacion()

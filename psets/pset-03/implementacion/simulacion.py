"""Simulación de ReservaU v3: los 11 escenarios del PSet 3 y lo que ya hacía en el PSet 2, todo por HTTP.

Cada escenario arma su propio sistema (3 instancias detrás de un balanceador) y habla con él solo a través del
cliente HTTP simulado. Las líneas que empiezan con «#» narran; «→» y «←» son solicitudes y respuestas; las líneas
con sangría vienen de los casos de uso, la caché, las colas, el balanceador y los trabajadores.

Uso:  python simulacion.py          (Docker: docker build -t reservau-v3 .  y  docker run --rm reservau-v3)
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # también con python -I (que no agrega esta carpeta)

from adaptadores.bitacora import BitacoraDoble, BitacoraEnConsola, BitacoraEnMemoria  # noqa: E402
from adaptadores.contenedor import SistemaReservaU, armar_reservau  # noqa: E402
from adaptadores.red import ClienteHttp  # noqa: E402

MARTES = "2026-12-08"
_EN_SEGUNDO_PLANO: list[SistemaReservaU] = []   # sistemas cuyo trabajador de avisos corre después de cada paso


# ---------------------------------------------------------------- ayudas
def nota(s: SistemaReservaU, texto: str) -> None:
    s.bitacora.registrar(f"# {texto}")


def pedir(s: SistemaReservaU, metodo: str, ruta: str, cuerpo: dict | None = None, usuario: str = "E-ANA",
          clave: str | None = None, cliente: ClienteHttp | None = None):
    cabeceras = {"Autorizacion": usuario}
    if clave:
        cabeceras["Idempotency-Key"] = clave
    respuesta = (cliente or s.cliente).enviar(metodo, ruta, cuerpo, cabeceras)
    _entregar_si_corre(s)
    return respuesta


def reserva(recurso: str, inicio: str, duracion_min: int = 60, fecha: str = MARTES) -> dict:
    return {"recurso": recurso, "fecha": fecha, "inicio": inicio, "duracion_min": duracion_min}


def disponibilidad(nodo: str, inicio: str = "18:00", duracion_min: int = 60, fecha: str = MARTES) -> str:
    return f"/v2/disponibilidad?nodo={nodo}&fecha={fecha}&inicio={inicio}&duracion_min={duracion_min}"


def avisos_en_segundo_plano(s: SistemaReservaU) -> None:
    nota(s, "el trabajador de avisos corre en segundo plano: entrega cada aviso justo después del paso que lo encola")
    _EN_SEGUNDO_PLANO.append(s)


def _entregar_si_corre(s: SistemaReservaU) -> None:
    if any(x is s for x in _EN_SEGUNDO_PLANO):
        s.trabajador_avisos.procesar()


def avanzar(s: SistemaReservaU, minutos: int) -> None:
    s.temporizador.avanzar(minutos)
    _entregar_si_corre(s)


def procesar_avisos(s: SistemaReservaU) -> None:
    nota(s, "el trabajador de avisos procesa la cola")
    s.trabajador_avisos.procesar()


def procesar_pagos(s: SistemaReservaU) -> None:
    nota(s, "el trabajador de Pagos procesa la cola de desenlaces")
    s.trabajador_pagos.procesar()


def cargos(s: SistemaReservaU, token: str) -> None:
    nota(s, f"cargos en la tarjeta: {len(s.pasarela.cargos_de(token))}")


# ---------------------------------------------------------------- escenarios
def escenario_1(s: SistemaReservaU) -> None:
    nota(s, "se reservan proyector-201 y cancha-2 para el martes 18:00–19:00")
    pedir(s, "POST", "/v2/reservas", reserva("proyector-201", "18:00"), "E-BETO", "e1-a")
    pedir(s, "POST", "/v2/reservas", reserva("cancha-2", "18:00"), "E-ANA", "e1-b")
    nota(s, "la misma búsqueda en cuatro niveles del árbol (Composite): campus, edificio, piso y sala")
    for nodo in ("campus-norte", "biblioteca", "piso-2", "sala-201"):
        pedir(s, "GET", disponibilidad(nodo))


def escenario_2(s: SistemaReservaU) -> None:
    pedir(s, "POST", "/v2/reservas", reserva("cancha-principal-a", "18:00"), "E-ANA", "e2-a")
    nota(s, "disponibilidad del complejo antes de pedir la cancha completa")
    antes = pedir(s, "GET", disponibilidad("complejo-norte")).cuerpo["libres"]
    nota(s, "E-BETO pide la cancha principal completa: exige las dos mitades")
    pedir(s, "POST", "/v2/reservas", reserva("cancha-principal", "18:00"), "E-BETO", "e2-b")
    despues = pedir(s, "GET", disponibilidad("complejo-norte")).cuerpo["libres"]
    nota(s, f"las mitades quedaron igual antes y después del rechazo: {'sí' if antes == despues else 'no'}")


def escenario_3(s: SistemaReservaU) -> None:
    for k, hora in enumerate(("09:00", "11:00", "15:00"), start=1):
        nota(s, f"reserva {k} de E-ANA en sala-201 a las {hora}")
        pedir(s, "POST", "/v2/reservas", reserva("sala-201", hora), "E-ANA", f"e3-{k}")


def escenario_4(s: SistemaReservaU) -> None:
    avisos_en_segundo_plano(s)
    cancha_a = reserva("cancha-principal-a", "18:00")
    rid = pedir(s, "POST", "/v2/reservas", cancha_a, "E-ANA", "e4-a").cuerpo["id"]
    nota(s, "E-BETO y E-CAMI se anotan en la fila de esa franja exacta")
    pedir(s, "POST", "/v2/lista-de-espera", cancha_a, "E-BETO")
    pedir(s, "POST", "/v2/lista-de-espera", cancha_a, "E-CAMI")
    nota(s, "E-ANA cancela: la franja se libera y la lista de espera se la ofrece a E-BETO")
    pedir(s, "POST", f"/v2/reservas/{rid}/cancelacion", usuario="E-ANA")
    nota(s, "E-BETO no responde; pasan 15 minutos")
    avanzar(s, 15)
    nota(s, "E-CAMI acepta la oferta dentro de su plazo")
    pedir(s, "POST", "/v2/lista-de-espera/aceptacion", cancha_a, "E-CAMI", "e4-b")
    nota(s, "avisos entregados, por destinatario:")
    por_destinatario: dict[str, list[str]] = {}
    for destinatario, mensaje in s.proveedor_norte.entregados:
        por_destinatario.setdefault(destinatario.id, []).append(mensaje)
    for quien in sorted(por_destinatario):
        s.bitacora.registrar(f"#   {quien}: " + " | ".join(por_destinatario[quien]))


def escenario_5(s: SistemaReservaU) -> None:
    silencioso = ClienteHttp(s.balanceador, s.red, BitacoraEnMemoria())
    antes, aciertos = s.repo.lecturas, s.cache.aciertos
    nota(s, "50 consultas de disponibilidad de sala-201 (se muestran la primera y la última)")
    pedir(s, "GET", disponibilidad("sala-201"))
    for _ in range(48):
        pedir(s, "GET", disponibilidad("sala-201"), cliente=silencioso)
    pedir(s, "GET", disponibilidad("sala-201"))
    nota(s, f"lecturas del repositorio en 50 consultas: {s.repo.lecturas - antes} (sala-201 y proyector-201); "
            f"aciertos de caché: {s.cache.aciertos - aciertos}")
    nota(s, "E-BETO reserva sala-201: el evento «ocupada» invalida la caché de ese calendario")
    pedir(s, "POST", "/v2/reservas", reserva("sala-201", "18:00"), "E-BETO", "e5-a")
    nota(s, "la consulta siguiente ya no la muestra")
    pedir(s, "GET", disponibilidad("sala-201"))


def escenario_6(s: SistemaReservaU) -> None:
    nota(s, "infraestructura: se cae el proveedor de SMS de la sede Sur")
    s.proveedor_sur.caer()
    pedir(s, "POST", "/v2/reservas", reserva("cancha-sur-1", "16:00"), "E-DANI", "e6-a")
    nota(s, "la reserva respondió 201 sin esperar al proveedor; el aviso quedó en la cola")
    procesar_avisos(s)
    procesar_avisos(s)
    nota(s, "infraestructura: el proveedor de Sur vuelve")
    s.proveedor_sur.levantar()
    procesar_avisos(s)
    nota(s, "infraestructura: el proveedor de Sur se cae otra vez")
    s.proveedor_sur.caer()
    pedir(s, "POST", "/v2/reservas", reserva("cancha-sur-1", "18:00"), "E-DANI", "e6-b")
    for _ in range(3):
        procesar_avisos(s)
    muertos = s.cola.muertos("avisos")
    nota(s, f"cola de mensajes muertos (avisos): {len(muertos)} mensaje(s), contenido intacto: "
            + " | ".join(f"{m.cuerpo['id_destinatario']}: {m.cuerpo['mensaje']}" for m in muertos))


def escenario_7(s: SistemaReservaU) -> None:
    pago = {"reserva": "R-0001", "titular": "E-ANA", "monto": "5.00"}
    nota(s, "infraestructura: la red perderá las 2 próximas respuestas hacia el cliente")
    s.red.perder_respuestas(2)
    nota(s, "el cliente reenvía la misma solicitud con la misma clave: el cobro se hace una vez y los reenvíos "
            "reciben la respuesta guardada")
    pedir(s, "POST", "/v2/pagos", pago, "E-ANA", "pago-e7")
    cargos(s, "tok-E-ANA")
    nota(s, "la misma clave con otro cuerpo (monto 6.00)")
    pedir(s, "POST", "/v2/pagos", {**pago, "monto": "6.00"}, "E-ANA", "pago-e7")
    cargos(s, "tok-E-ANA")


def escenario_8(s: SistemaReservaU) -> None:
    a = pedir(s, "POST", "/v2/reservas", reserva("cancha-principal-a", "18:00"), "E-ANA", "e8-a").cuerpo["id"]
    b = pedir(s, "POST", "/v2/reservas", reserva("cancha-2", "18:00"), "E-BETO", "e8-b").cuerpo["id"]
    nota(s, "lunes 08:00: E-ANA cancela con más de 2 h de anticipación")
    pedir(s, "POST", f"/v2/reservas/{a}/cancelacion", usuario="E-ANA")
    nota(s, "infraestructura: el reloj pasa al martes 17:00 (falta 1 h)")
    s.reloj.ajustar(datetime(2026, 12, 8, 17))
    pedir(s, "POST", f"/v2/reservas/{b}/cancelacion", usuario="E-BETO")
    procesar_pagos(s)
    pedir(s, "GET", f"/v2/garantias/{a}", usuario="E-ANA")
    pedir(s, "GET", f"/v2/garantias/{b}", usuario="E-BETO")


def escenario_9(s: SistemaReservaU) -> None:
    v1 = pedir(s, "POST", "/v1/reservas", {"recurso": "cancha-2", "fecha": MARTES, "hora": 16}, "E-BETO").cuerpo["id"]
    v2 = pedir(s, "POST", "/v2/reservas", reserva("sala-201", "18:30", 90), "E-BETO", "e9-a").cuerpo["id"]
    nota(s, "/v2 lee la reserva hecha por /v1")
    pedir(s, "GET", f"/v2/reservas/{v1}", usuario="E-BETO")
    nota(s, "/v1 lee la reserva de 90 min hecha por /v2: «hora» es el entero truncado y los campos nuevos se agregan")
    pedir(s, "GET", f"/v1/reservas/{v2}", usuario="E-BETO")


def escenario_10(s: SistemaReservaU) -> None:
    nota(s, "infraestructura: instancia-1 procesará la próxima solicitud y se caerá antes de responder")
    s.instancias[0].caer_tras_procesar()
    pedir(s, "POST", "/v2/pagos", {"reserva": "R-0001", "titular": "E-ANA", "monto": "5.00"}, "E-ANA", "pago-e10")
    cargos(s, "tok-E-ANA")
    nota(s, "health checks cada 5 s: dos fallas seguidas retiran la instancia")
    s.balanceador.revisar_salud()
    s.balanceador.revisar_salud()
    nota(s, f"instancias sanas: {', '.join(s.balanceador.sanas())}")
    pedir(s, "GET", "/salud")
    pedir(s, "GET", "/salud")


def escenario_11() -> None:
    consola = BitacoraEnConsola()
    memoria, sqlite = BitacoraEnMemoria(), BitacoraEnMemoria()
    consola.registrar("# el escenario 3 con el repositorio en memoria:")
    escenario_3(armar_reservau("memoria", bitacora=BitacoraDoble(consola, memoria)))
    consola.registrar("# el mismo escenario con el repositorio SQLite (\":memory:\", sin archivos):")
    escenario_3(armar_reservau("sqlite", bitacora=BitacoraDoble(consola, sqlite)))
    iguales = memoria.lineas == sqlite.lineas
    consola.registrar(f"# Salidas idénticas: {'sí' if iguales else 'no'} ({len(memoria.lineas)} líneas)")


def seccion_pset2(s: SistemaReservaU) -> None:
    avisos_en_segundo_plano(s)
    nota(s, "CU-03: C-LUIS reserva cancha-2 tres martes seguidos a las 16:00 con balon-1")
    pedir(s, "POST", "/v2/reservas-recurrentes",
          {"recurso": "cancha-2", "fecha_inicio": MARTES, "inicio": "16:00", "duracion_min": 60, "semanas": 3,
           "equipo": "balon-1", "notas": "entrenamiento del equipo"}, "C-LUIS")

    nota(s, "CU-08: E-ANA tiene sala-202 a las 10:00; un bloqueo la anula y le avisa (CU-08 «include» CU-09)")
    pedir(s, "POST", "/v2/reservas", reserva("sala-202", "10:00"), "E-ANA", "p2-a")
    pedir(s, "POST", "/v2/admin/bloqueos",
          {"motivo": "Mantenimiento de proyectores", "inicio": "10:00", "duracion_min": 60, "equipo": [],
           "recursos": ["sala-202"], "fechas": [MARTES]}, "A-ROSA")

    nota(s, "CU-07: E-ANA reserva la cancha principal a las 17:00; C-LUIS la pide con prioridad")
    pedir(s, "POST", "/v2/reservas", reserva("cancha-principal", "17:00"), "E-ANA", "p2-b")
    conflicto = pedir(s, "POST", "/v2/reservas", reserva("cancha-principal", "17:00"), "C-LUIS", "p2-c").cuerpo["id"]
    pedir(s, "GET", f"/v2/admin/conflictos?desde={MARTES}&hasta={MARTES}", usuario="A-ROSA")
    pedir(s, "POST", f"/v2/admin/conflictos/{conflicto}/resolucion", usuario="A-ROSA")

    nota(s, "CU-05: historial de E-ANA")
    pedir(s, "GET", "/v2/mis-reservas", usuario="E-ANA")

    nota(s, "CU-09: anulación administrativa de una reserva de E-BETO")
    rid = pedir(s, "POST", "/v2/reservas", reserva("sala-201", "12:00"), "E-BETO", "p2-d").cuerpo["id"]
    pedir(s, "POST", f"/v2/admin/reservas/{rid}/anulacion", {"motivo": "limpieza profunda"}, "A-ROSA")

    nota(s, "Horario por sede: Sur abre hasta las 23:00 y Norte hasta las 22:00")
    pedir(s, "POST", "/v2/reservas", reserva("cancha-sur-1", "22:00"), "E-DANI", "p2-e")
    pedir(s, "POST", "/v2/reservas", reserva("cancha-2", "22:00"), "E-DANI", "p2-f")

    nota(s, "CU-06: se agrega un ala con una sala y la búsqueda la encuentra sin cambiar el código")
    pedir(s, "POST", "/v2/admin/espacios",
          {"padre": "piso-1", "codigo": "ala-oeste", "nombre": "Ala oeste", "nivel": "ALA"}, "A-ROSA")
    pedir(s, "POST", "/v2/admin/espacios",
          {"padre": "ala-oeste", "codigo": "sala-105", "nombre": "Sala 105", "tipo": "SALA"}, "A-ROSA")
    pedir(s, "GET", disponibilidad("piso-1"))

    nota(s, "Tres No-Show en el mes suspenden a E-EMA por 7 días")
    ids = [pedir(s, "POST", "/v2/reservas", reserva(sala, "09:00"), "E-EMA", f"p2-g{k}").cuerpo["id"]
           for k, sala in enumerate(("sala-101", "sala-201", "sala-105"))]
    pedir(s, "POST", "/v2/reservas", reserva("sala-101", "10:00"), "E-CAMI", "p2-h")
    nota(s, "infraestructura: el reloj pasa al martes 08:00 (falta 1 h para las reservas de E-EMA)")
    s.reloj.ajustar(datetime(2026, 12, 8, 8))
    for rid in ids:
        pedir(s, "POST", f"/v2/reservas/{rid}/cancelacion", usuario="E-EMA")
    pedir(s, "POST", "/v2/reservas", reserva("sala-202", "15:00"), "E-EMA", "p2-i")

    nota(s, "CU-16: el temporizador completa las reservas cuya franja terminó (sin liberar ni ofrecer)")
    s.reloj.ajustar(datetime(2026, 12, 8, 10, 59))
    avanzar(s, 2)
    procesar_pagos(s)

    nota(s, "CU-19: garantía y cargos de E-ANA; CU-20: reporte semanal de la sede Norte")
    garantias = pedir(s, "GET", "/v2/cargos?titular=E-ANA", usuario="E-ANA").cuerpo["cargos"]
    for cargo in garantias:
        pedir(s, "GET", f"/v2/garantias/{cargo['reserva']}", usuario="E-ANA")
    pedir(s, "GET", "/v2/admin/reporte-semanal?sede=Norte&desde=2026-12-07", usuario="K-MARIO")


ESCENARIOS = (
    (1, "búsqueda por niveles del árbol de espacios", escenario_1),
    (2, "cancha completa contra media cancha ocupada", escenario_2),
    (3, "límite diario de 2 reservas", escenario_3),
    (4, "lista de espera con oferta de 15 minutos", escenario_4),
    (5, "caché de disponibilidad con invalidación por evento", escenario_5),
    (6, "aviso con proveedor caído, reintentos y cola de mensajes muertos", escenario_6),
    (7, "pago con respuestas perdidas e Idempotency-Key", escenario_7),
    (8, "cancelación a tiempo contra No-Show y la garantía", escenario_8),
    (9, "API /v1 y /v2 sobre las mismas reservas", escenario_9),
    (10, "instancia caída durante un pago y health checks", escenario_10),
)


def main() -> int:
    for numero, titulo, escenario in ESCENARIOS:
        s = armar_reservau()
        s.bitacora.registrar(f"\n=== Escenario {numero}: {titulo} ===")
        escenario(s)
    BitacoraEnConsola().registrar("\n=== Escenario 11: el mismo escenario con el repositorio en memoria y en SQLite ===")
    escenario_11()
    s = armar_reservau()
    s.bitacora.registrar("\n=== PSet 2: lo que ya hacía ReservaU, ahora por HTTP ===")
    seccion_pset2(s)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

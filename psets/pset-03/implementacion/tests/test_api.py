"""API REST v1/v2, balanceador con health checks, red, trabajadores, temporizador y contenedor (Tarea 12)."""
import threading
import unittest

from adaptadores.bitacora import BitacoraEnMemoria
from adaptadores.contenedor import armar_reservau
from adaptadores.http import InstanciaCaida, SolicitudHttp

CUERPO = {"recurso": "cancha-principal-a", "fecha": "2026-12-08", "inicio": "18:00", "duracion_min": 60}


def sistema(repositorio="memoria"):
    return armar_reservau(repositorio, bitacora=BitacoraEnMemoria())


def cabeceras(usuario, clave):
    c = {"Autorizacion": usuario} if usuario else {}
    if clave:
        c["Idempotency-Key"] = clave
    return c


def post(s, ruta, cuerpo=None, clave=None, usuario="E-ANA"):
    return s.cliente.enviar("POST", ruta, cuerpo, cabeceras(usuario, clave))


def get(s, ruta, usuario="E-ANA"):
    return s.cliente.enviar("GET", ruta, None, cabeceras(usuario, None))


class PruebasContrato(unittest.TestCase):
    def setUp(self):
        self.s = sistema()

    def test_v2_exige_clave_y_es_idempotente(self):
        s = self.s
        r0 = post(s, "/v2/reservas", CUERPO, clave=None)
        self.assertEqual((r0.estado, r0.cuerpo), (400, {"error": "falta la cabecera Idempotency-Key"}))
        r1 = post(s, "/v2/reservas", CUERPO, clave="k1")
        r2 = post(s, "/v2/reservas", CUERPO, clave="k1")
        self.assertEqual(r1.estado, 201)
        self.assertEqual((r1.estado, r1.cuerpo), (r2.estado, r2.cuerpo))
        self.assertEqual(len(s.pasarela.cargos_de("tok-E-ANA")), 1)
        r3 = post(s, "/v2/reservas", {**CUERPO, "duracion_min": 120}, clave="k1")
        self.assertEqual((r3.estado, r3.cuerpo), (422, {"error": "Idempotency-Key reutilizada con otro cuerpo"}))
        self.assertEqual(r1.cuerpo, {"id": "R-0001", "recurso": "cancha-principal-a", "fecha": "2026-12-08",
                                     "inicio": "18:00", "duracion_min": 60, "fin": "19:00", "estado": "pendiente",
                                     "tipo": "regular", "requiere_garantia": True})

    def test_v1_y_v2_leen_la_misma_reserva(self):
        s = self.s
        r = post(s, "/v1/reservas", {"recurso": "cancha-2", "fecha": "2026-12-08", "hora": 16}, usuario="E-BETO")
        self.assertEqual(r.estado, 201)
        self.assertEqual(r.cuerpo["hora"], 16)
        v2 = get(s, f"/v2/reservas/{r.cuerpo['id']}", usuario="E-BETO").cuerpo
        self.assertEqual((v2["inicio"], v2["fin"]), ("16:00", "17:00"))
        s2 = post(s, "/v2/reservas", {"recurso": "sala-201", "fecha": "2026-12-08", "inicio": "18:30",
                                      "duracion_min": 90}, clave="k2", usuario="E-BETO").cuerpo["id"]
        v1 = get(s, f"/v1/reservas/{s2}", usuario="E-BETO").cuerpo
        self.assertEqual(v1, {"id": s2, "recurso": "sala-201", "fecha": "2026-12-08", "hora": 18, "inicio": "18:30",
                              "duracion_min": 90, "estado": "pendiente"})
        self.assertEqual(get(s, f"/v2/reservas/{s2}", usuario="E-ANA").estado, 404)    # ajena
        self.assertEqual(get(s, f"/v2/reservas/{s2}", usuario="A-ROSA").estado, 200)   # administración

    def test_disponibilidad_v1_igual_a_v2(self):
        s = self.s
        post(s, "/v2/reservas", {"recurso": "proyector-201", "fecha": "2026-12-08", "inicio": "18:00",
                                 "duracion_min": 60}, clave="k3")
        v1 = get(s, "/v1/disponibilidad?nodo=campus-norte&fecha=2026-12-08&hora=18")
        v2 = get(s, "/v2/disponibilidad?nodo=campus-norte&fecha=2026-12-08&inicio=18:00&duracion_min=60")
        self.assertEqual((v1.estado, v2.estado), (200, 200))
        self.assertEqual(v1.cuerpo["libres"], v2.cuerpo["libres"])
        self.assertNotIn("proyector-201", v1.cuerpo["libres"])
        self.assertEqual(v1.cuerpo["libres"], sorted(v1.cuerpo["libres"]))
        self.assertEqual(get(s, "/v2/disponibilidad?nodo=campus-norte&fecha=2026-12-08").estado, 400)
        self.assertEqual(get(s, "/v1/disponibilidad?nodo=piso-9&fecha=2026-12-08&hora=18").estado, 404)

    def test_autenticacion_y_roles(self):
        s = self.s
        self.assertEqual(get(s, "/v2/mis-reservas", usuario=None).estado, 401)
        self.assertEqual(get(s, "/v2/mis-reservas", usuario="X-NADIE").estado, 401)
        self.assertEqual(get(s, "/salud", usuario=None).estado, 200)
        bloqueo = {"motivo": "Torneo", "inicio": "18:00", "duracion_min": 60, "equipo": [],
                   "recursos": ["cancha-2"], "fechas": ["2026-12-08"]}
        self.assertEqual(post(s, "/v2/admin/bloqueos", bloqueo, usuario="E-ANA").estado, 403)
        self.assertEqual(post(s, "/v2/admin/bloqueos", bloqueo, usuario="A-ROSA").estado, 201)
        reporte = "/v2/admin/reporte-semanal?sede=Norte&desde=2026-12-07"
        self.assertEqual(get(s, reporte, usuario="K-MARIO").estado, 200)
        self.assertEqual(get(s, reporte, usuario="E-ANA").estado, 403)
        self.assertEqual(post(s, "/v2/pagos", {"reserva": "R-9", "titular": "E-BETO", "monto": "5.00"},
                              clave="p0").estado, 403)                        # paga solo por sí mismo
        self.assertEqual(get(s, "/v2/no-existe").estado, 404)

    def test_errores_de_dominio_a_http(self):
        s = self.s
        malo = {**CUERPO, "inicio": "18:15"}
        self.assertEqual(post(s, "/v2/reservas", malo, clave="m1").cuerpo, {"error": "bloque no permitido"})
        self.assertEqual(post(s, "/v2/reservas", {"recurso": "cancha-2"}, clave="m2").estado, 400)
        self.assertEqual(post(s, "/v1/reservas", {"recurso": "cancha-2", "fecha": "2026-12-08", "hora": "x"}).estado, 400)
        self.assertEqual(post(s, "/v2/reservas", {**CUERPO, "recurso": "sala-999"}, clave="m3").estado, 404)
        s.pasarela.rechazar_token("tok-E-EMA")
        r = post(s, "/v2/reservas", CUERPO, clave="m4", usuario="E-EMA")
        self.assertEqual((r.estado, r.cuerpo), (402, {"error": "cobro rechazado"}))
        post(s, "/v2/reservas", CUERPO, clave="m5", usuario="E-BETO")
        r = post(s, "/v2/reservas", CUERPO, clave="m6", usuario="E-CAMI")
        self.assertEqual((r.estado, r.cuerpo), (409, {"error": "no disponible"}))
        self.assertEqual(post(s, "/v2/reservas", CUERPO, clave="m6", usuario="E-CAMI").estado, 409)  # guardada

    def test_flujo_completo_por_http(self):
        s = self.s
        rid = post(s, "/v2/reservas", CUERPO, clave="a1").cuerpo["id"]
        self.assertEqual(post(s, "/v2/lista-de-espera", CUERPO, usuario="E-BETO").cuerpo, {"posicion": 1})
        self.assertEqual(post(s, f"/v2/reservas/{rid}/cancelacion").cuerpo, {"resultado": "cancelacion_a_tiempo"})
        self.assertEqual(post(s, f"/v1/reservas/{rid}/cancelacion").estado, 409)
        self.assertEqual(post(s, "/v2/lista-de-espera/aceptacion", CUERPO, usuario="E-BETO").estado, 400)
        r = post(s, "/v2/lista-de-espera/aceptacion", CUERPO, clave="b1", usuario="E-BETO")
        self.assertEqual((r.estado, r.cuerpo["estado"]), (201, "pendiente"))
        h = get(s, "/v2/mis-reservas").cuerpo
        self.assertEqual([x["id"] for x in h["canceladas"]], [rid])
        self.assertEqual(set(h), {"pendientes", "completadas", "no_show", "anuladas", "canceladas", "en_conflicto"})
        self.assertEqual(s.trabajador_pagos.procesar(), 1)
        g = get(s, f"/v2/garantias/{rid}").cuerpo
        self.assertEqual((g["estado"], [m["tipo"] for m in g["movimientos"]]), ("reembolsada", ["cargo", "reembolso"]))
        self.assertEqual(get(s, f"/v2/garantias/{rid}", usuario="E-BETO").estado, 404)
        self.assertEqual(get(s, "/v2/cargos?titular=E-ANA").cuerpo,
                         {"titular": "E-ANA", "cargos": [{"reserva": rid, "monto": "5.00"}]})
        self.assertGreaterEqual(s.trabajador_avisos.procesar(), 3)

    def test_reserva_cobra_por_post_v2_pagos(self):  # CU-01 paso 6 y CU-17 paso 1 (C-7, M-3)
        s = self.s
        rid = post(s, "/v2/reservas", CUERPO, clave="k1").cuerpo["id"]
        lineas = s.bitacora.lineas
        cobro = next(l for l in lineas if "→ POST /v2/pagos" in l)
        self.assertIn(f"Idempotency-Key {rid}", cobro)
        self.assertLess(lineas.index(cobro), next(i for i, l in enumerate(lineas) if "(7) CU-01" in l))
        pago = {"reserva": rid, "titular": "E-ANA", "monto": "5.00"}
        r = post(s, "/v2/pagos", pago, clave=rid)                       # la misma solicitud que envió Reservas
        self.assertEqual((r.estado, r.cuerpo["garantia"]), (201, f"G-{rid}"))
        self.assertEqual(post(s, "/v2/pagos", {**pago, "monto": "6.00"}, clave=rid).estado, 422)
        self.assertEqual(len(s.pasarela.cargos_de("tok-E-ANA")), 1)

    def test_cobro_rechazado_al_reservar_por_http(self):
        s = self.s
        s.pasarela.rechazar_token("tok-E-ANA")
        r = post(s, "/v2/reservas", CUERPO, clave="k2")
        self.assertEqual((r.estado, r.cuerpo), (402, {"error": "cobro rechazado"}))
        self.assertEqual(get(s, "/v2/mis-reservas").cuerpo["pendientes"], [])

    def test_administracion_por_http(self):
        s = self.s
        a = post(s, "/v2/reservas", {"recurso": "cancha-2", "fecha": "2026-12-08", "inicio": "17:00",
                                     "duracion_min": 60}, clave="c1").cuerpo["id"]
        c = post(s, "/v2/reservas", {"recurso": "cancha-2", "fecha": "2026-12-08", "inicio": "17:00",
                                     "duracion_min": 60}, clave="c2", usuario="C-LUIS")
        self.assertEqual((c.estado, c.cuerpo["estado"]), (202, "en_conflicto"))
        conflictos = get(s, "/v2/admin/conflictos?desde=2026-12-08&hasta=2026-12-08", usuario="A-ROSA").cuerpo
        self.assertEqual([x["id"] for x in conflictos["conflictos"]], [c.cuerpo["id"]])
        r = post(s, f"/v2/admin/conflictos/{c.cuerpo['id']}/resolucion", usuario="A-ROSA")
        self.assertEqual((r.estado, r.cuerpo), (200, {"anuladas": [a]}))
        otra = post(s, "/v2/reservas", {"recurso": "sala-201", "fecha": "2026-12-08", "inicio": "09:00",
                                        "duracion_min": 60}, clave="c3").cuerpo["id"]
        r = post(s, f"/v2/admin/reservas/{otra}/anulacion", {"motivo": "limpieza"}, usuario="A-ROSA")
        self.assertEqual((r.estado, r.cuerpo), (200, {"resultado": "anulacion"}))
        r = post(s, "/v2/admin/espacios", {"padre": "piso-2", "codigo": "ala-este", "nombre": "Ala este",
                                           "nivel": "ALA"}, usuario="A-ROSA")
        self.assertEqual((r.estado, r.cuerpo), (201, {"codigo": "ala-este"}))
        r = post(s, "/v2/admin/espacios", {"padre": "ala-este", "codigo": "sala-210", "nombre": "Sala 210",
                                           "tipo": "SALA"}, usuario="A-ROSA")
        self.assertEqual(r.estado, 201)
        libres = get(s, "/v2/disponibilidad?nodo=ala-este&fecha=2026-12-08&inicio=18:00&duracion_min=60").cuerpo
        self.assertEqual(libres["libres"], ["sala-210"])
        r = post(s, "/v2/admin/espacios/sala-210/estado", {"estado": "MANTENIMIENTO"}, usuario="A-ROSA")
        self.assertEqual(r.estado, 200)
        self.assertEqual(post(s, "/v2/admin/espacios/piso-2/baja", usuario="A-ROSA").estado, 200)
        rec = {"recurso": "cancha-2", "fecha_inicio": "2026-12-08", "inicio": "19:00", "duracion_min": 60,
               "semanas": 3, "equipo": "balon-1", "notas": "entrenamiento"}
        r = post(s, "/v2/reservas-recurrentes", rec, usuario="C-LUIS")
        self.assertEqual((r.estado, len(r.cuerpo["reservas"])), (201, 6))
        self.assertEqual(post(s, "/v2/reservas-recurrentes", {**rec, "semanas": 9}, usuario="C-LUIS").estado, 400)
        self.assertEqual(post(s, "/v2/reservas-recurrentes", {**rec, "inicio": "20:00"}, usuario="E-ANA").estado, 403)


class PruebasBalanceador(unittest.TestCase):
    def test_round_robin_y_salud(self):
        s = sistema()
        nombres = [get(s, "/salud").cuerpo["instancia"] for _ in range(3)]
        self.assertEqual(nombres, ["instancia-1", "instancia-2", "instancia-3"])
        s.instancias[1].caer()
        s.balanceador.revisar_salud()
        self.assertEqual(s.balanceador.sanas(), ["instancia-1", "instancia-2", "instancia-3"])
        s.balanceador.revisar_salud()
        self.assertEqual(s.balanceador.sanas(), ["instancia-1", "instancia-3"])
        self.assertEqual([get(s, "/salud").cuerpo["instancia"] for _ in range(4)],
                         ["instancia-1", "instancia-3", "instancia-1", "instancia-3"])
        s.instancias[1].levantar()
        s.balanceador.revisar_salud()
        self.assertEqual(s.balanceador.sanas(), ["instancia-1", "instancia-2", "instancia-3"])

    def test_caida_durante_cobro_no_duplica(self):  # escenario 10
        s = sistema()
        s.instancias[0].caer_tras_procesar()
        r = post(s, "/v2/pagos", {"reserva": "R-9", "titular": "E-ANA", "monto": "5.00"}, clave="p1")
        self.assertEqual(r.estado, 201)
        self.assertEqual(r.cuerpo, {"garantia": "G-R-9", "reserva": "R-9", "estado": "cobrada", "monto": "5.00"})
        self.assertEqual(len(s.pasarela.cargos_de("tok-E-ANA")), 1)
        self.assertFalse(s.instancias[0].viva)

    def test_post_sin_clave_en_instancia_caida_da_503(self):
        s = sistema()
        s.instancias[0].caer_tras_procesar()
        r = post(s, "/v1/reservas", {"recurso": "cancha-2", "fecha": "2026-12-08", "hora": 16})
        self.assertEqual(r.estado, 503)
        self.assertEqual(get(s, "/v2/mis-reservas").cuerpo["pendientes"][0]["recurso"], "cancha-2")  # sí se hizo

    def test_get_en_instancia_caida_se_reintenta(self):
        s = sistema()
        s.instancias[0].caer()
        self.assertEqual(get(s, "/salud").cuerpo["instancia"], "instancia-2")
        for i in s.instancias:
            i.caer()
        self.assertEqual(get(s, "/salud").estado, 503)
        with self.assertRaises(InstanciaCaida):
            s.instancias[0].atender(SolicitudHttp("GET", "/salud"))

    def test_respuesta_perdida_en_la_red_se_reenvia(self):
        s = sistema()
        s.red.perder_respuestas(1)
        r = post(s, "/v2/reservas", CUERPO, clave="r1")
        self.assertEqual(r.estado, 201)
        self.assertEqual(len(s.pasarela.cargos_de("tok-E-ANA")), 1)
        self.assertEqual(len(get(s, "/v2/mis-reservas").cuerpo["pendientes"]), 1)

    def test_dos_telefonos_a_la_vez_por_http(self):  # RNF-03 y RNF-10 con el cobro por POST /v2/pagos
        for _ in range(30):
            s = sistema()
            resultados = []

            def reservar(usuario, clave):
                resultados.append(post(s, "/v2/reservas", {**CUERPO, "recurso": "cancha-2"}, clave, usuario).estado)

            hilos = [threading.Thread(target=reservar, args=(u, f"t-{u}")) for u in ("E-ANA", "E-BETO")]
            for h in hilos:
                h.start()
            for h in hilos:
                h.join()
            self.assertEqual(sorted(resultados), [201, 409])
            cargos = len(s.pasarela.cargos_de("tok-E-ANA")) + len(s.pasarela.cargos_de("tok-E-BETO"))
            compensados = sum(1 for _ in iter(lambda: s.cola.recibir("desenlaces"), None))
            self.assertEqual(cargos - compensados, 1)

    def test_instancias_sin_estado(self):
        s = sistema()
        post(s, "/v2/reservas", CUERPO, clave="k9")
        permitidos = {"_nombre", "_casos", "_idempotencia", "_directorio", "_bitacora", "_viva", "_caer_tras_procesar",
                      "_rutas"}
        for i in s.instancias:
            self.assertLessEqual(set(vars(i)), permitidos)


class PruebasProcesosDeFondo(unittest.TestCase):
    def test_temporizador_expira_ofertas(self):
        s = sistema()
        rid = post(s, "/v2/reservas", CUERPO, clave="t1").cuerpo["id"]
        post(s, "/v2/lista-de-espera", CUERPO, usuario="E-BETO")
        post(s, f"/v2/reservas/{rid}/cancelacion")
        s.temporizador.avanzar(14)
        r = post(s, "/v2/lista-de-espera/aceptacion", CUERPO, clave="t2", usuario="E-BETO")
        self.assertEqual(r.estado, 201)
        post(s, "/v2/reservas", {**CUERPO, "recurso": "cancha-principal-b"}, clave="t3", usuario="E-CAMI")
        post(s, "/v2/lista-de-espera", {**CUERPO, "recurso": "cancha-principal-b"}, usuario="E-DANI")
        cami = get(s, "/v2/mis-reservas", usuario="E-CAMI").cuerpo["pendientes"][0]["id"]
        post(s, f"/v2/reservas/{cami}/cancelacion", usuario="E-CAMI")
        s.temporizador.avanzar(15)
        r = post(s, "/v2/lista-de-espera/aceptacion", {**CUERPO, "recurso": "cancha-principal-b"}, clave="t4",
                 usuario="E-DANI")
        self.assertEqual((r.estado, r.cuerpo), (409, {"error": "no tienes una oferta"}))
        s.trabajador_avisos.procesar()
        dani = [m for d, m in s.proveedor_norte.entregados if d.id == "E-DANI"]
        self.assertTrue(any("Venció tu oferta" in m for m in dani))

    def test_temporizador_completa_y_trabajador_de_pagos(self):
        s = sistema()
        post(s, "/v2/reservas", {**CUERPO, "inicio": "08:00"}, clave="u1")
        s.reloj.ajustar(s.reloj.ahora().replace(day=8, hour=8, minute=59))
        s.temporizador.avanzar(1)
        self.assertEqual(get(s, "/v2/mis-reservas").cuerpo["completadas"][0]["estado"], "completada")
        self.assertEqual(s.trabajador_pagos.procesar(), 1)
        self.assertEqual(get(s, "/v2/garantias/R-0001").cuerpo["estado"], "reembolsada")

    def test_sqlite_igual_que_memoria(self):
        salidas = []
        for repo in ("memoria", "sqlite"):
            s = sistema(repo)
            post(s, "/v2/reservas", CUERPO, clave="q1")
            post(s, "/v2/reservas", CUERPO, clave="q2", usuario="E-BETO")
            salidas.append(s.bitacora.lineas)
        self.assertEqual(salidas[0], salidas[1])


if __name__ == "__main__":
    unittest.main()

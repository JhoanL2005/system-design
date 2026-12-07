"""Red y cliente HTTP simulados: el cliente imprime lo que envía y recibe, y reenvía si se pierde la respuesta."""
from __future__ import annotations

import json

from adaptadores.http import RespuestaHttp, SolicitudHttp
from casos_de_uso.puertos import Bitacora


class RedSimulada:
    def __init__(self):
        self._perder = 0

    def perder_respuestas(self, n: int) -> None:
        self._perder = n

    def entrega(self) -> bool:
        if self._perder > 0:
            self._perder -= 1
            return False
        return True


def _json(datos) -> str:
    return json.dumps(datos, ensure_ascii=False)


class ClienteHttp:
    def __init__(self, balanceador, red: RedSimulada, bitacora: Bitacora):
        self._balanceador = balanceador
        self._red = red
        self._bitacora = bitacora

    def enviar(self, metodo: str, ruta: str, cuerpo: dict | None = None, cabeceras: dict | None = None,
               reintentos: int = 3) -> RespuestaHttp:
        cabeceras = dict(cabeceras or {})
        quien = cabeceras.get("Autorizacion", "sin usuario")
        clave = cabeceras.get("Idempotency-Key")
        self._bitacora.registrar(f"→ {metodo} {ruta}" + (f" {_json(cuerpo)}" if cuerpo is not None else "")
                                 + f"  [{quien}" + (f", Idempotency-Key {clave}" if clave else "") + "]")
        solicitud = SolicitudHttp(metodo, ruta, cuerpo, cabeceras)
        for _ in range(reintentos):
            respuesta = self._balanceador.enviar(solicitud)
            if self._red.entrega():
                self._bitacora.registrar(f"← {respuesta.estado} {_json(respuesta.cuerpo)}")
                return respuesta
            self._bitacora.registrar("  [red] la respuesta se perdió; el cliente reenvía la misma solicitud")
        self._bitacora.registrar("← sin respuesta")
        return RespuestaHttp(504, {"error": "sin respuesta de la red"})

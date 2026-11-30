"""Cuerpos JSON estrictos (RFC 8259) para el orquestador.

``json.loads``, que es lo que usa Starlette para leer el cuerpo, acepta dos cosas que
luego no se pueden reenviar ni responder: las constantes ``NaN``/``Infinity`` (no son
JSON: httpx las rechaza al serializar la llamada a la tool) y los escapes ``\\ud800``
sin su pareja, que dan una ``str`` con un surrogate suelto que no se puede codificar en
UTF-8. Con ``input`` así la llamada a la tool fallaba antes de salir y ``/tasks``
respondía 500 "Error interno del orquestador" (y lo contaba como error en métricas y
trazas); con un ``tenant`` así, el 422 de validación repetía el valor y la respuesta
acababa en un 500 sin manejar. Aquí se rechazan como JSON inválido (422
``json_invalid``), igual que un JSON mal formado.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import Request, Response
from fastapi.routing import APIRoute

_SURROGATE = re.compile("[\ud800-\udfff]")


def strict_loads(body: bytes) -> Any:
    doc = body.decode(json.detect_encoding(body), "surrogatepass")

    def reject_constant(name: str) -> Any:
        raise json.JSONDecodeError(f"{name} is not valid JSON", doc, 0)

    def finite_float(literal: str) -> float:
        # "1e999" no es una constante: desborda el float y json.loads lo convierte en
        # inf sin pasar por parse_constant.
        number = float(literal)
        if not math.isfinite(number):
            raise json.JSONDecodeError(f"{literal} is out of range", doc, 0)
        return number

    value = json.loads(doc, parse_constant=reject_constant, parse_float=finite_float)
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, str):
            if _SURROGATE.search(item):
                raise json.JSONDecodeError("Unpaired surrogate escape: not valid Unicode", doc, 0)
        elif isinstance(item, dict):
            pending.extend(item)
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
    return value


class StrictJSONRequest(Request):
    async def json(self) -> Any:
        if not hasattr(self, "_json"):
            self._json = strict_loads(await self.body())
        return self._json


class StrictJSONRoute(APIRoute):
    """Ruta cuyo cuerpo JSON se lee con :func:`strict_loads` (patrón de FastAPI para
    un ``Request`` propio). FastAPI convierte el ``JSONDecodeError`` en un 422."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def strict_handler(request: Request) -> Response:
            return await handler(StrictJSONRequest(request.scope, request.receive))

        return strict_handler

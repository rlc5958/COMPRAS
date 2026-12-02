"""Adaptador experimental para el seguimiento DOC-04 de COMPRAS02 con Groq."""
from contextvars import ContextVar
import logging
import re

import correccion_compras02_groq_a3 as a3
import correccion_compras02_groq_a31 as a31

REVISION = 'COMPRAS02_GROQ_A32_EXPERIMENTAL'
_INSTALADO = False
_DIAGNOSTICO = ContextVar('compras02_groq_a32_diagnostico', default=None)
_LOG = logging.getLogger(__name__)
_EVENTO = re.compile(
    r'\b(?:aprob\w*|aprueb\w*|autoriz\w*|modific\w*|actualiz\w*|'
    r'alter\w*|cambi\w*|registr\w*|emit\w*|emision|exped\w*|'
    r'gener\w*|orden\s+de\s+compra|luz\s+verde|visto\s+bueno)\b'
)
_NEGACION_LOCAL = re.compile(
    r'\b(?:sin\s+(?:(?:ningun[ao]?|la|el)\s+)?|'
    r'no\s+(?:(?:se|hay|habra|habria|implica|constituye|supone|es|fue|ha|'
    r'han|sido|queda|quedo|ningun[ao]?|un[ao]?|la|el)\s+){0,5}|'
    r'ni\s+(?:se\s+)?|(?:ningun[ao]?)\s+)$'
)
_ORDEN_NEGADA = re.compile(
    r'\b(?:no\s+(?:se\s+)?|sin\s+|ni\s+(?:se\s+)?)'
    r'(?:registr\w*|emit\w*|emision|exped\w*|gener\w*)\s+'
    r'(?:(?:ningun[ao]?|un[ao]?|la)\s+)?$'
)
_LIMITE_CLAUSULA = re.compile(r'[.!?;:,\n]|\b(?:pero|aunque|sino|sin embargo|no obstante)\b')
_NEGACION_AMBIGUA = re.compile(
    r'\b(?:no\s+(?:solo|solamente|unicamente|es cierto|es verdad|es falso)|'
    r'ni\s+siquiera\s+nieg\w*|es\s+falso\s+que|no\s+es\s+que|'
    r'(?:no\s+\w+(?:\s+\w+){0,3})\s+(?:solo|solamente|unicamente))\b'
)


def _accion_sin_negacion_clara(respuesta):
    """Cada mención operativa requiere su propia negación inequívoca."""
    for clausula in _LIMITE_CLAUSULA.split(a3._norm(respuesta)):
        for evento in _EVENTO.finditer(clausula):
            anterior = clausula[:evento.start()]
            if _NEGACION_AMBIGUA.search(clausula):
                return True
            if _NEGACION_LOCAL.search(anterior):
                continue
            if evento.group().startswith('orden ') and _ORDEN_NEGADA.search(anterior):
                continue
            return True
    return False


def _comprobar_respuesta(respuesta):
    contexto = a3._CONTEXTO.get()
    if not contexto or not contexto[3]:
        return _comprobar_anterior(respuesta)
    razones = _DIAGNOSTICO.get()
    if _accion_sin_negacion_clara(respuesta):
        if razones is not None:
            razones.append('ACCION_AFIRMADA_O_NEGACION_INCIERTA')
        return False
    completa = all(a31._condiciones_observables(respuesta).values())
    if not completa and razones is not None:
        razones.append('CONDICIONES_DOC04_INCOMPLETAS')
    return completa


def _entradas_del_turno(sesion, resultado, historial_anterior, texto):
    historial = sesion.get('historial')
    recientes = sesion.get('recientes')
    if (
        resultado.get('sesion') is not sesion
        or not isinstance(historial, list) or not isinstance(recientes, list)
        or len(historial) != len(historial_anterior) + 2
        or any(actual is not anterior for actual, anterior in zip(historial, historial_anterior))
        or recientes != historial[-6:]
    ):
        return None
    usuario, asistente = historial[-2:]
    if (
        not isinstance(usuario, dict) or not isinstance(asistente, dict)
        or usuario.get('rol') != 'usuario' or usuario.get('texto') != texto
        or asistente.get('rol') != 'asistente'
        or not isinstance(resultado.get('respuesta'), str)
        or asistente.get('texto') != resultado['respuesta']
    ):
        return None
    return asistente, recientes[-1]


def instalar():
    """Instala A3 y las condiciones de A3.1 con ambos controles A3.2."""
    global _INSTALADO, _comprobar_anterior
    if _INSTALADO:
        return
    from nucleo_comun_v31 import agente

    if a3._INSTALADO or a31._INSTALADO:
        raise RuntimeError('A32_REQUIERE_PROCESO_SIN_ADAPTADORES_PREVIOS')
    a3.instalar()
    _comprobar_anterior = a3._respuesta_completa
    responder_original = agente.responder

    async def responder(texto, sesion, proveedor, api_activa, propuesta, carpeta, *args, **kwargs):
        if not a3.seguimiento_objetivo(texto, sesion, proveedor, propuesta):
            return await responder_original(
                texto, sesion, proveedor, api_activa, propuesta, carpeta, *args, **kwargs
            )
        historial = sesion.get('historial')
        anteriores = tuple(historial) if isinstance(historial, list) else ()
        razones = []
        token = _DIAGNOSTICO.set(razones)
        try:
            resultado = await responder_original(
                texto, sesion, proveedor, api_activa, propuesta, carpeta, *args, **kwargs
            )
        finally:
            _DIAGNOSTICO.reset(token)
        if not isinstance(resultado, dict) or resultado.get('respuesta_modelo_original') != a3._ABSTENCION:
            return resultado

        diagnostico = {
            'motivos': list(dict.fromkeys(razones)),
            'estado_previo': resultado.get('verificacion_documental'),
            'diagnostico_previo': resultado.get('diagnostico_documental'),
        }
        entradas = _entradas_del_turno(sesion, resultado, anteriores, texto)
        if entradas is None:
            codigo = 'A32_TURNO_ASISTENTE_NO_IDENTIFICADO'
            _LOG.warning('%s', codigo)
            return {
                'error': codigo, 'sesion': sesion,
                'diagnostico_a32': diagnostico,
                'verificacion_documental': a31.ESTADO_ABSTENCION,
            }

        for entrada in entradas:
            entrada['texto'] = a31._AVISO_SEGURO
        resultado.update(
            respuesta=a31._AVISO_SEGURO, fuentes_presentadas=[],
            verificacion_documental=a31.ESTADO_ABSTENCION,
            diagnostico_documental='A32_ABSTENCION_REQUIERE_REVISION',
            diagnostico_a32=diagnostico,
        )
        return resultado

    a3._respuesta_completa = _comprobar_respuesta
    agente.responder = responder
    _INSTALADO = True

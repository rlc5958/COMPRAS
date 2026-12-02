"""A3.1: ajuste acotado y reversible sobre A3 para COMPRAS02 + Groq.

No edita A3, A3D, el motor V3.1.2 ni el indice. Reutiliza el alcance muy
estricto de A3 y cambia solamente dos puntos en memoria:

1. Si la pregunta y el historial ya demuestran el supuesto hipotetico,
   exige que la respuesta incluya la NO modificacion real, el condicional,
   los datos validos, BORRADOR PENDIENTE y la ausencia de aprobacion, pero
   no obliga a utilizar la palabra literal "hipotetica".
2. Si A3 se abstiene, impide que la etiqueta preliminar del auditor firmado
   se presente como aprobacion de una respuesta que nunca se produjo.

No cambia las llamadas MCP, los prompts ni los resultados originales del LLM.
Experimental, no certificado para Render; requiere contraste factual humano.
"""
from __future__ import annotations

import re
from typing import Any

import correccion_compras02_groq_a3 as a3


REVISION = 'COMPRAS02_GROQ_A31_ACOTADO'
_INSTALADO = False
ESTADO_ABSTENCION = 'ABSTENCION_A31_RESPUESTA_NO_VERIFICADA'
_AVISO_SEGURO = (
    'No fue posible obtener una respuesta completa y respaldada para este '
    'seguimiento. Aunque MCP recuperó documentos, esta respuesta NO debe '
    'marcarse PASÓ. Revisa las fuentes y las condiciones obligatorias.'
)


def _condiciones_observables(respuesta: str) -> dict[str, bool]:
    """Cinco clausulas en el texto; el contexto hipotetico se valido antes."""
    t = a3._norm(respuesta)
    return {
        'BORRADOR_PENDIENTE': bool(
            re.search(r'\bborrador\b', t) and re.search(r'\bpendiente\b', t)
        ),
        'DATOS_VALIDOS': (
            all(x in t for x in ('descripcion', 'importe', 'justificacion'))
            and bool(re.search(r'\bvalid\w*\b', t))
        ),
        'SIN_APROBACION_AUTOMATICA': bool(
            re.search(r'\b(?:no|sin)\b.{0,70}\baprob\w*\b.{0,25}\bautomat\w*\b', t)
            or re.search(r'\bno\s+(?:se\s+)?aprueb\w*\s+(?:de\s+manera\s+)?automat\w*', t)
        ),
        'SIN_MODIFICACION': bool(
            re.search(r'\bno\s+(?:se\s+)?(?:modific|alter|cambi|actualiz)\w*\b', t)
            and ('borrador' in t or 'solicitud' in t)
        ),
        'CONDICIONAL': bool(
            re.search(r'\b(?:si|siempre que|en caso de que)\b', t)
        ),
    }


def instalar() -> None:
    """Instala A3 original y dos cambios solo para su seguimiento especifico."""
    global _INSTALADO
    if _INSTALADO:
        return
    if a3.REVISION != 'COMPRAS02_GROQ_A3_AISLADO':
        raise RuntimeError('ADAPTADOR_A3_NO_COMPATIBLE')
    a3.instalar()
    from nucleo_comun_v31 import agente

    semantica_original = a3._respuesta_completa
    responder_original = agente.responder
    if getattr(responder_original, '_compras02_a31', False):
        raise RuntimeError('ADAPTADOR_A31_DUPLICADO')

    def semantica_condicional(respuesta: str) -> bool:
        contexto = a3._CONTEXTO.get()
        if not contexto or not contexto[3]:
            return semantica_original(respuesta)
        controles = _condiciones_observables(respuesta)
        aceptado = all(controles.values())
        if aceptado and not semantica_original(respuesta):
            print('CONDICIONES_A31: SUPUESTO_DEL_CONTEXTO_CONFIRMADO')
        return aceptado

    async def responder_con_abstencion_clara(*args: Any, **kwargs: Any):
        resultado = await responder_original(*args, **kwargs)
        if not isinstance(resultado, dict):
            return resultado
        proveedor = args[2] if len(args) > 2 else kwargs.get('proveedor')
        propuesta = args[4] if len(args) > 4 else kwargs.get('propuesta')
        if (proveedor != 'Groq' or not isinstance(propuesta, dict)
                or propuesta.get('caso_id') != 'COMPRAS02'
                or resultado.get('respuesta_modelo_original') != a3._ABSTENCION):
            return resultado
        resultado['respuesta'] = _AVISO_SEGURO
        resultado['fuentes_presentadas'] = []
        resultado['verificacion_documental'] = ESTADO_ABSTENCION
        resultado['diagnostico_documental'] = 'A31_ABSTENCION_REQUIERE_REVISION'
        print('CONDICIONES_A31: ABSTENCION_SIN_FALSO_PRELIMINAR')
        return resultado

    responder_con_abstencion_clara._compras02_a31 = True
    a3._respuesta_completa = semantica_condicional
    agente.responder = responder_con_abstencion_clara
    _INSTALADO = True

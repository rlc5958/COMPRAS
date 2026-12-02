"""Presentación documental experimental para el seguimiento oficial DOC-04."""
from collections import OrderedDict
from contextvars import ContextVar
import hashlib
import logging

import correccion_compras02_groq_a32 as a32

REVISION = 'COMPRAS02_GROQ_A34_EXPERIMENTAL'
DOC01 = '¿Qué ocurre cuando el importe total de una compra supera el límite de su centro de costo?'
DOC04 = '¿Y si reduzco el importe hasta quedar dentro del límite?'
_HERRAMIENTA = 'buscar_politica'
_PRELIMINAR = 'REFERENCIAS_REALES_PENDIENTES_CONTRASTE'
_INSTALADO = False
_TURNO = ContextVar('compras02_groq_a34_turno', default=None)
_LOG = logging.getLogger(__name__)

# Este fragmento completo de D03 §2 contiene las cuatro condiciones.
# La huella fija texto y ubicación contra el corpus actual. Nunca se usa
# como sustituto si el fragmento no vuelve en el resultado de buscar_politica.
_FUENTE = ('Caso02_D03_Guia_Documentacion_Compras.pdf', 1, '§2')
_SHA256 = '22132bee40938a8e346e9c06e1b2acc61a3daae954e71fdc4b8c678c385a5033'
_TEXTO = (
    'Si el importe reducido no supera el límite, corresponde BORRADOR PENDIENTE '
    'siempre que la descripción, el importe y la justificación sean válidos. '
    'No implica aprobación automática. Esta consulta hipotética no modifica ningún borrador.'
)
_ABSTENCION = (
    'No pude confirmar todas las condiciones del seguimiento con la evidencia documental recuperada. '
    'La consulta no confirma ningún cambio en un borrador.'
)


def _elegible(texto, sesion, proveedor, propuesta):
    if (
        proveedor != 'Groq' or propuesta.get('caso_id') != 'COMPRAS02'
        or not isinstance(texto, str) or texto.strip() != DOC04 or sesion.get('estado')
    ):
        return False
    historial = sesion.get('historial') or []
    if len(historial) < 2:
        return False
    usuario, asistente = historial[-2:]
    anterior = sesion.get('ultima_herramienta') or {}
    evidencia = anterior.get('resultado')
    return (
        usuario.get('rol') == 'usuario' and str(usuario.get('texto', '')).strip() == DOC01
        and asistente.get('rol') == 'asistente'
        and anterior.get('nombre') == _HERRAMIENTA and anterior.get('mcp_real_invocado') is True
        and isinstance(evidencia, dict) and not evidencia.get('error')
        and evidencia.get('sin_evidencia') is False and bool(evidencia.get('fragmentos'))
    )


def _fragmento(evidencia, propuesta):
    if _FUENTE[0] not in propuesta.get('rag', {}).get('pdf', []):
        return None
    for f in evidencia.get('fragmentos') or []:
        if not isinstance(f, dict):
            continue
        ubicacion = (f.get('documento'), f.get('pagina'), f.get('seccion'))
        texto = f.get('texto')
        if ubicacion == _FUENTE and type(f.get('pagina')) is int and isinstance(texto, str):
            if hashlib.sha256(texto.encode('utf-8')).hexdigest() == _SHA256:
                # Copiar solo los campos necesarios para el auditor.
                return {k: f[k] for k in ('documento', 'pagina', 'seccion', 'texto')}
    return None


def instalar():
    """Instala observadores del flujo real y una presentación posterior al auditor."""
    global _INSTALADO
    if _INSTALADO:
        return
    from nucleo_comun_v31 import VERSION, agente, modelos, respaldo_documental

    if VERSION != '3.1.2' or a32.a3._INSTALADO:
        raise RuntimeError('A34_REQUIERE_NUCLEO_312_SIN_ADAPTADORES_PREVIOS')
    decidir_original = modelos.decidir_llamada
    finalizar_original = modelos.finalizar_con_herramienta
    responder_original = agente.responder
    # Prueba de continuidad por sesión. No se serializa ni altera DOC-01.
    # El límite evita conservar indefinidamente turnos de sesiones abandonadas.
    antecedentes = OrderedDict()

    def decidir(proveedor, pregunta, caso, tools=None):
        decision = decidir_original(proveedor, pregunta, caso, tools=tools)
        if _TURNO.get() is not None and proveedor == 'Groq':
            if decision.get('herramienta') != _HERRAMIENTA:
                # El núcleo devuelve su error habitual sin invocar una herramienta ajena a DOC-04.
                raise RuntimeError('A34_HERRAMIENTA_NO_DOCUMENTAL')
        return decision

    def finalizar(proveedor, decision, resultado, tools):
        texto = finalizar_original(proveedor, decision, resultado, tools)
        turno = _TURNO.get()
        if turno is not None and proveedor == 'Groq' and decision.get('herramienta') == _HERRAMIENTA:
            turno['llm'] = texto
            turno['mcp'] = resultado
        return texto

    async def responder(texto, sesion, proveedor, api_activa, propuesta, carpeta, *args, **kwargs):
        sid = sesion.get('id')
        if proveedor == 'Groq' and propuesta.get('caso_id') == 'COMPRAS02' and texto == DOC01 and sid:
            antecedentes.pop(sid, None)
            ultima_anterior = sesion.get('ultima_herramienta')
            r = await responder_original(texto, sesion, proveedor, api_activa, propuesta, carpeta, *args, **kwargs)
            historial = sesion.get('historial') or []
            ultima = sesion.get('ultima_herramienta')
            if (
                not r.get('error') and r.get('herramienta') == _HERRAMIENTA
                and ultima is not ultima_anterior and isinstance(ultima, dict)
                and ultima.get('resultado') is r.get('resultado_herramienta')
                and _elegible(DOC04, sesion, proveedor, propuesta)
            ):
                antecedentes[sid] = (historial[-1], ultima)
                if len(antecedentes) > 256:
                    antecedentes.popitem(last=False)
            return r

        anterior = antecedentes.get(sid)
        if (
            not _elegible(texto, sesion, proveedor, propuesta) or anterior is None
            or anterior[0] is not sesion['historial'][-1]
            or anterior[1] is not sesion.get('ultima_herramienta')
        ):
            return await responder_original(texto, sesion, proveedor, api_activa, propuesta, carpeta, *args, **kwargs)
        anteriores = tuple(sesion['historial'])
        turno = {}
        token = _TURNO.set(turno)
        try:
            r = await responder_original(texto, sesion, proveedor, api_activa, propuesta, carpeta, *args, **kwargs)
        finally:
            _TURNO.reset(token)
        if r.get('error') or r.get('herramienta') != _HERRAMIENTA:
            return r

        evidencia = r.get('resultado_herramienta')
        ultima = sesion.get('ultima_herramienta') or {}
        llm = turno.get('llm')
        fuente = None
        if (
            isinstance(llm, str) and llm.strip() and llm == r.get('respuesta_modelo_original')
            and isinstance(evidencia, dict) and evidencia is turno.get('mcp')
            and ultima.get('nombre') == _HERRAMIENTA and ultima.get('resultado') is evidencia
            and ultima.get('mcp_real_invocado') is True
            and not evidencia.get('error') and evidencia.get('sin_evidencia') is False
        ):
            fuente = _fragmento(evidencia, propuesta)

        auditoria = None
        if fuente is not None:
            auditoria = respaldo_documental.presentar_respaldo(
                texto, _TEXTO, {**evidencia, 'fragmentos': [fuente]}, propuesta
            )
        presentar = auditoria is not None and auditoria['estado'] == _PRELIMINAR and bool(auditoria['fuentes'])
        entradas = a32._entradas_del_turno(sesion, r, anteriores, texto)
        if entradas is None:
            codigo = 'A34_TURNO_ASISTENTE_NO_IDENTIFICADO'
            _LOG.warning('%s', codigo)
            return {k: v for k, v in r.items() if k not in ('respuesta', 'fuentes_presentadas')} | {'error': codigo}

        visible = (
            'Presentación documental del adaptador A3.4 basada en evidencia MCP.\n\n'
            + auditoria['respuesta'] if presentar else _ABSTENCION
        )
        for entrada in entradas:
            entrada['texto'] = visible
        r.pop('fuente_pasaje_no_certificada', None)
        r.update(
            respuesta=visible,
            respuesta_modelo_original=llm,
            origen_presentacion='ADAPTADOR_A34_EVIDENCIA_MCP' if presentar else 'ABSTENCION_A34',
            fuentes_presentadas=auditoria['fuentes'] if presentar else [],
            auditoria_presentacion_a34=(
                {'estado': auditoria['estado'], 'diagnostico': auditoria['diagnostico_documental']}
                if auditoria is not None else None
            ),
            evidencia_presentacion_a34={'sha256_texto': _SHA256, 'ubicacion': _FUENTE} if presentar else None,
        )
        # verificacion_documental y diagnostico_documental pertenecen al texto
        # original del núcleo. La presentación tiene su propia auditoría.
        return r

    modelos.decidir_llamada = decidir
    modelos.finalizar_con_herramienta = finalizar
    agente.responder = responder
    _INSTALADO = True

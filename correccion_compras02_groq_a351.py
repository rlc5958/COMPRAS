"""Acepta variantes tipográficas acotadas de UI-04 en COMPRAS02 + Groq."""
from contextvars import ContextVar
import re

import correccion_compras02_groq_a35 as a35

REVISION = 'COMPRAS02_GROQ_A351_EXPERIMENTAL'
a34 = a35.a34
DOCUMENTALES = a35.DOCUMENTALES
_TURNO = ContextVar('compras02_groq_a351_ui04', default=None)
_INSTALADO = False


def _tipografia(texto):
    texto = ' '.join(texto.split()).removesuffix('.').rstrip()
    return re.sub(r'S/ *(?=[0-9])', 'S/ ', texto)


_UI_POR_TEXTO = {_tipografia(texto): id_ for texto, id_ in a35.UI.items()}


def reconocer_ui04(texto, sesion, proveedor, api_activa, propuesta):
    """Identifica el paso sin alterar el mensaje que recibe el agente."""
    if (
        isinstance(texto, str) and len(texto) <= 6000 and proveedor == 'Groq' and api_activa
        and propuesta.get('caso_id') == 'COMPRAS02'
        and sesion.get('perfil_host') == 'DEMO03'
        and 'DEMO03' in propuesta['identidad']['perfiles_permitidos']
    ):
        return _UI_POR_TEXTO.get(_tipografia(texto))
    return None


def instalar():
    global _INSTALADO
    if _INSTALADO:
        return
    from nucleo_comun_v31 import agente, modelos

    if a35._INSTALADO:
        raise RuntimeError('A351_REQUIERE_PROCESO_SIN_ADAPTADORES_PREVIOS')
    a35.instalar()
    responder_a35 = agente.responder
    consulta_a35 = agente._es_consulta_vigente
    decidir_a35 = modelos.decidir_llamada
    reemplazar_a35 = a35._reemplazar

    def decidir(proveedor, pregunta, caso, tools=None):
        decision = decidir_a35(proveedor, pregunta, caso, tools=tools)
        turno = _TURNO.get()
        if turno is not None and turno[0] == 'UI-04-inicio':
            datos = decision.get('argumentos') or {}
            esperados = {
                'descripcion_compra': 'mobiliario administrativo',
                'justificacion': 'renovar puestos de trabajo',
            }
            for campo, esperado in esperados.items():
                valor = datos.get(campo)
                if not isinstance(valor, str) or ' '.join(valor.casefold().split()) != esperado:
                    raise RuntimeError('A351_DATOS_UI04_INCONSISTENTES')
        return decision

    def es_consulta(texto, propuesta, sesion):
        if _TURNO.get() == ('UI-04-vigente', texto):
            return True
        return consulta_a35(texto, propuesta, sesion)

    def reemplazar(r, sesion, anteriores, texto, visible, campos):
        turno = _TURNO.get()
        if turno is not None and turno[0] == 'UI-04-inicio' and texto == a35.UI_INICIO:
            texto = turno[1]
        return reemplazar_a35(r, sesion, anteriores, texto, visible, campos)

    async def responder(texto, sesion, proveedor, api_activa, propuesta, carpeta, *args, **kwargs):
        paso = reconocer_ui04(texto, sesion, proveedor, api_activa, propuesta)
        if paso not in ('UI-04-inicio', 'UI-04-vigente'):
            # La corrección real sigue íntegramente la ruta firmada.
            return await responder_a35(texto, sesion, proveedor, api_activa, propuesta, carpeta, *args, **kwargs)
        token = _TURNO.set((paso, texto))
        try:
            if paso != 'UI-04-inicio' or texto == a35.UI_INICIO:
                return await responder_a35(texto, sesion, proveedor, api_activa, propuesta, carpeta, *args, **kwargs)
            anteriores = tuple(sesion.get('historial') or [])
            # La variante tipográfica delega al núcleo por A3.5. Aplicar el
            # mismo filtro/validación de H4 sin sustituir el mensaje original.
            contexto = {'texto': a35.UI_INICIO, 'herramienta': 'validar_datos_compra'}
            filtro = a35._CONTEXTO.set(contexto)
            try:
                r = await responder_a35(texto, sesion, proveedor, api_activa, propuesta, carpeta, *args, **kwargs)
            finally:
                a35._CONTEXTO.reset(filtro)
            if r.get('error'):
                return r
            return await a35._explicar_exceso(agente, r, propuesta, carpeta, sesion, anteriores)
        finally:
            _TURNO.reset(token)

    modelos.decidir_llamada = decidir
    agente._es_consulta_vigente = es_consulta
    a35._reemplazar = reemplazar
    agente.responder = responder
    _INSTALADO = True

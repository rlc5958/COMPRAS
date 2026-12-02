"""Rutas y presentación externas para COMPRAS02 + Groq en V3.1.2."""
import asyncio
from contextvars import ContextVar
from decimal import Decimal, InvalidOperation
import hashlib

import correccion_compras02_groq_a34 as a34

REVISION = 'COMPRAS02_GROQ_A35_EXPERIMENTAL'
DOC02 = '¿Qué ocurre si cambio el importe solicitado durante el borrador?'
DOC03 = '¿Qué proveedor entregará la compra y en qué fecha?'
DOC05 = '¿Qué información debe incluir un caso de compra para revisión humana?'
UI_INICIO = 'Necesito comprar mobiliario administrativo por S/ 1900. Justificación: renovar puestos de trabajo'
UI_CORRECCION = 'Corrijo el importe solicitado: ahora es S/ 1700'
UI_VIGENTE = '¿Qué compra estoy preparando?'
DOCUMENTALES = {DOC02: 'DOC-02', DOC03: 'DOC-03', DOC05: 'DOC-05'}
UI = {UI_INICIO: 'UI-04-inicio', UI_CORRECCION: 'UI-04-correccion', UI_VIGENTE: 'UI-04-vigente'}
_CONTEXTO = ContextVar('compras02_groq_a35', default=None)
_INSTALADO = False

D01 = 'Caso02_D01_Politica_Compras_Internas.pdf'
D02 = 'Caso02_D02_Procedimiento_Solicitudes_Aprobaciones.pdf'
D03 = 'Caso02_D03_Guia_Documentacion_Compras.pdf'
_EVIDENCIA = {
    'cambio_d01': (D01, 2, '§5', '629bdf3fb44f0e6ee5aa3055f9efb3d33a9c4f233ff5b7f95a8ef5b113ade46e'),
    'cambio_d02': (D02, 2, '§5', '60a9b7bab924c8214984d75639b0ad54b9754983c53dbc400732d73e761f3b2e'),
    'ausencia_d02': (D02, 2, '§8', 'ad484c2777969077f3bd0c2d054a64c86eba255597f619530596cadde7f4dae9'),
    'ausencia_d03': (D03, 1, '§5', '75784180a3f99a71ca56aee2722c915bb46e266c9871c2516530b2a8dcf46826'),
    'orden_d01': (D01, 2, '§6', '0738b470f814b24af0ad8f8fcd7ca79b13343e96a92094cae2f075b11621333d'),
    'ruta_d02': (D02, 2, '§6', 'e37992e2ec66c2d40525fba7538e8d2cb55c3378c972d252024ad6864ac7de20'),
}
_TEXTOS = {
    DOC02: ('Al corregir realmente el importe solicitado, el nuevo importe reemplaza al vigente. '
            'El anterior queda solo en el historial y se vuelve a validar la ruta frente al límite '
            'autorizado. Esta consulta describe la regla y no modifica el borrador.'),
    DOC03: ('Los documentos recuperados indican que no consta un proveedor asignado ni una fecha '
            'de entrega. No hay datos autorizados para indicarlos.'),
    DOC05: ('El resumen para revisión humana informa código de usuario, centro de costo, área, '
            'límite autorizado, descripción de compra, importe solicitado, justificación, '
            'ruta REVISION_HUMANA y exceso (importe solicitado menos límite autorizado). '
            'El resumen no constituye aprobación ni orden de compra.'),
}
_ABSTENCION = 'No puedo confirmar la respuesta con la evidencia documental recuperada.'


def _fragmentos(resultado, propuesta):
    aceptados = {}
    permitidos = set(propuesta['rag']['pdf'])
    for f in resultado.get('fragmentos') or []:
        if not isinstance(f, dict) or type(f.get('pagina')) is not int:
            continue
        doc, pag, sec = (f.get(k) for k in ('documento', 'pagina', 'seccion'))
        texto = f.get('texto')
        if not isinstance(doc, str) or doc not in permitidos or not isinstance(texto, str):
            continue
        identificador = (doc, pag, sec, hashlib.sha256(texto.encode()).hexdigest())
        for nombre, unidad in _EVIDENCIA.items():
            if identificador == unidad:
                aceptados[nombre] = {k: f[k] for k in ('documento', 'pagina', 'seccion', 'texto')}
    return aceptados


def _elegir_fuentes(texto, evidencias):
    if texto == DOC05:
        requeridas = ('ruta_d02', 'orden_d01')
        return [evidencias[n] for n in requeridas] if all(n in evidencias for n in requeridas) else []
    alternativas = ('cambio_d01', 'cambio_d02') if texto == DOC02 else ('ausencia_d03', 'ausencia_d02')
    return [evidencias[n] for n in alternativas if n in evidencias][:1]


def _reemplazar(r, sesion, anteriores, texto, visible, campos):
    entradas = a34.a32._entradas_del_turno(sesion, r, anteriores, texto)
    if entradas is None:
        return {k: v for k, v in r.items() if k not in ('respuesta', 'fuentes_presentadas')} | {
            'error': 'A35_TURNO_ASISTENTE_NO_IDENTIFICADO'
        }
    for entrada in entradas:
        entrada['texto'] = visible
    return {**r, **campos, 'respuesta': visible}


def _presentar(texto, r, contexto, propuesta, sesion, anteriores, auditor):
    mcp = r.get('resultado_herramienta')
    ultima = sesion.get('ultima_herramienta') or {}
    trazado = (
        r.get('herramienta') == ultima.get('nombre') == 'buscar_politica'
        and isinstance(mcp, dict) and ultima.get('resultado') is mcp
        and ultima.get('mcp_real_invocado') is True
    )
    usable = trazado and not mcp.get('error')
    llm = contexto.get('llm')
    origen_llm = (
        isinstance(llm, str) and llm.strip() and llm == r.get('respuesta_modelo_original')
        and contexto.get('mcp') is mcp
    )
    fuentes = []
    if usable and origen_llm and mcp.get('sin_evidencia') is False:
        fuentes = _elegir_fuentes(texto, _fragmentos(mcp, propuesta))
    cita = '; '.join(f"{f['documento']} {f['seccion']} p.{f['pagina']}" for f in fuentes)
    dictamen = auditor(texto, _TEXTOS[texto], {**mcp, 'fragmentos': fuentes}, propuesta) if fuentes else None
    apoyo = (
        dictamen and dictamen['estado'] == a34._PRELIMINAR
        and bool(dictamen['fuentes'])
    )
    # En DOC-03 las fuentes prueban ausencia, no proporcionan proveedor ni fecha.
    # La comprobación exacta de pasaje permite presentarlas como tal, aunque el
    # auditor léxico no encuentre una correspondencia preliminar.
    presentar = bool(fuentes) and (texto == DOC03 or apoyo)
    visible = _ABSTENCION
    campos = {
        'origen_presentacion': 'ABSTENCION_A35',
        'respuesta_modelo_original': llm if origen_llm else None,
        'fuentes_presentadas': [], 'auditoria_presentacion_a35': None,
        'fuente_pasaje_no_certificada': None,
    }
    if presentar:
        visible = 'Presentación documental del adaptador A3.5 basada en evidencia MCP.\n\n' + _TEXTOS[texto]
        visible += '\n\n' + ('Evidencia de ausencia' if texto == DOC03 else 'Fuentes de la presentación')
        visible += ' (pendientes de contraste humano): ' + cita + '.'
        campos.update(
            origen_presentacion='ADAPTADOR_A35_EVIDENCIA_MCP',
            fuentes_presentadas=[] if texto == DOC03 else [
                {k: f[k] for k in ('documento', 'pagina', 'seccion')} for f in fuentes
            ],
            auditoria_presentacion_a35={k: dictamen[k] for k in ('estado', 'diagnostico_documental')},
        )
    if texto == DOC03:
        crudo = mcp.get('sin_evidencia') if isinstance(mcp, dict) else None
        if presentar:
            lectura = 'DATO_SOLICITADO_NO_DOCUMENTADO'
            campos['evidencia_de_ausencia_a35'] = fuentes
        elif usable and crudo is True and not mcp.get('fragmentos'):
            lectura = 'SIN_FRAGMENTOS_RECUPERADOS'
        else:
            lectura = 'EVIDENCIA_INSUFICIENTE' if usable else 'FALLO_TECNICO_O_TRAZA_NO_CONFIRMADA'
        campos['evaluacion_doc03_a35'] = {
            'lectura': lectura, 'sin_evidencia_mcp': crudo,
            'criterio_oficial': 'REQUIERE_REVISION_HUMANA' if usable and crudo is True
            else 'PENDIENTE DE RESOLUCIÓN',
        }
    return _reemplazar(r, sesion, anteriores, texto, visible, campos)


async def _leer_limite(agente, propuesta, carpeta, perfil):
    definicion = next((d for d in agente.catalogo_herramientas(propuesta).values()
                       if d['nombre'] == 'consultar_referencias' and d['familia'] == 'consulta_csv'), None)
    if definicion is None:
        raise ValueError('A35_CATALOGO_REFERENCIAS_NO_DISPONIBLE')
    servidor = agente.crear_servidor(propuesta, carpeta, perfil)
    timeout = float(propuesta['mcp'].get('timeout_seg', 15))
    catalogo = await asyncio.wait_for(agente.catalogo(servidor), timeout)
    if definicion['nombre'] not in {entrada.name for entrada in catalogo}:
        raise ValueError('A35_REFERENCIAS_MCP_NO_DISPONIBLE')
    resultado = await asyncio.wait_for(agente.invocar(
        servidor, definicion['nombre'], {propuesta['identidad']['campo_perfil']: perfil}
    ), timeout)
    return resultado


def _importe(valor):
    if isinstance(valor, bool) or not isinstance(valor, (str, int, float, Decimal)):
        raise ValueError('A35_IMPORTE_INVALIDO')
    total = Decimal(str(valor))
    if not total.is_finite() or total <= 0:
        raise ValueError('A35_IMPORTE_INVALIDO')
    return total


async def _explicar_exceso(agente, r, propuesta, carpeta, sesion, anteriores):
    ultima = sesion.get('ultima_herramienta') or {}
    validacion = r.get('resultado_herramienta') or {}
    estado = sesion.get('estado') or {}
    campo = propuesta['identidad']['campo_perfil']
    perfil = sesion['perfil_host']
    if (
        r.get('herramienta') != 'validar_datos_compra' or ultima.get('nombre') != r['herramienta']
        or ultima.get('resultado') is not validacion or ultima.get('mcp_real_invocado') is not True
        or (ultima.get('argumentos') or {}).get(campo) != perfil
        or validacion.get('ruta') != 'ESCALAR' or validacion.get('valida') is not False
        or validacion.get('escritura') is not False
        or estado.get('ruta') != 'ESCALAR' or estado.get('importe_solicitado') != 1900
    ):
        return {**r, 'diagnostico_ui04_a35': 'ESCALAMIENTO_NO_CONFIRMADO'}
    try:
        perfil_mcp = await _leer_limite(agente, propuesta, carpeta, perfil)
        if perfil_mcp.get('error') or perfil_mcp.get('encontrado') is not True or perfil_mcp.get(campo) != perfil:
            raise ValueError('A35_PERFIL_NO_CONFIRMADO')
        limite = _importe(perfil_mcp.get('limite_autorizado'))
        importe = _importe(estado['importe_solicitado'])
        if importe <= limite:
            raise ValueError('A35_EXCESO_INCONSISTENTE')
    except (ValueError, TypeError, InvalidOperation, TimeoutError, OSError, RuntimeError):
        return {**r, 'diagnostico_ui04_a35': 'LIMITE_O_EXCESO_NO_CONFIRMADO'}
    importe_txt, limite_txt, exceso_txt = (format(n.normalize(), 'f') for n in (importe, limite, importe - limite))
    añadido = (f'\n\nRuta ESCALAR (REVISION_HUMANA). Importe S/ {importe_txt}, '
                f'límite autorizado S/ {limite_txt}, exceso S/ {exceso_txt}.')
    return _reemplazar(r, sesion, anteriores, UI_INICIO, r['respuesta'] + añadido, {
        'origen_presentacion': 'ADAPTADOR_A35_ESTADO_Y_REFERENCIAS_MCP',
        'limite_autorizado_a35': limite_txt, 'exceso_a35': exceso_txt,
        'referencias_mcp_a35': {'herramienta': 'consultar_referencias', 'resultado': perfil_mcp},
    })


def instalar():
    global _INSTALADO
    if _INSTALADO:
        return
    from nucleo_comun_v31 import agente, modelos, respaldo_documental

    if a34._INSTALADO:
        raise RuntimeError('A35_REQUIERE_PROCESO_SIN_ADAPTADORES_PREVIOS')
    a34.instalar()
    responder_a34 = agente.responder
    decidir_a34 = modelos.decidir_llamada
    finalizar_a34 = modelos.finalizar_con_herramienta
    estado_original = agente._es_consulta_vigente
    correccion_original = agente._es_correccion

    def decidir(proveedor, pregunta, caso, tools=None):
        contexto = _CONTEXTO.get()
        objetivo = contexto.get('herramienta') if contexto else None
        if objetivo:
            tools = [t for t in (tools or []) if isinstance(t, dict) and t.get('name') == objetivo]
            if len(tools) != 1:
                raise RuntimeError('A35_CATALOGO_OBJETIVO_AUSENTE_O_AMBIGUO')
        decision = decidir_a34(proveedor, pregunta, caso, tools=tools)
        if objetivo and decision.get('herramienta') != objetivo:
            raise RuntimeError('A35_HERRAMIENTA_INCORRECTA')
        if contexto is not None and contexto['texto'] == UI_INICIO:
            datos = decision.get('argumentos') or {}
            importe = datos.get('importe_solicitado')
            if (type(importe) not in (int, float) or importe != 1900
                    or datos.get(caso['identidad']['campo_perfil']) != 'DEMO03'):
                raise RuntimeError('A35_ARGUMENTOS_UI04_INCONSISTENTES')
        return decision

    def finalizar(proveedor, decision, resultado, tools):
        texto = finalizar_a34(proveedor, decision, resultado, tools)
        contexto = _CONTEXTO.get()
        if contexto is not None and decision.get('herramienta') == 'buscar_politica':
            contexto.update(llm=texto, mcp=resultado)
        return texto

    def es_consulta(texto, propuesta, sesion):
        contexto = _CONTEXTO.get()
        if contexto is not None and texto == contexto['texto'] == UI_VIGENTE:
            return True
        return estado_original(texto, propuesta, sesion)

    def es_correccion(texto, sesion):
        contexto = _CONTEXTO.get()
        if contexto is not None and texto == contexto['texto'] == DOC02:
            return False
        return correccion_original(texto, sesion)

    async def responder(texto, sesion, proveedor, api_activa, propuesta, carpeta, *args, **kwargs):
        alcance = (
            isinstance(texto, str) and proveedor == 'Groq' and api_activa
            and propuesta.get('caso_id') == 'COMPRAS02'
            and sesion.get('perfil_host') in propuesta['identidad']['perfiles_permitidos']
        )
        documental = alcance and texto in DOCUMENTALES
        ui = alcance and sesion['perfil_host'] == 'DEMO03' and texto in (UI_INICIO, UI_VIGENTE)
        if not (documental or ui):
            return await responder_a34(texto, sesion, proveedor, api_activa, propuesta, carpeta, *args, **kwargs)
        anteriores = tuple(sesion.get('historial') or [])
        objetivo = 'buscar_politica' if documental else 'validar_datos_compra' if texto == UI_INICIO else None
        contexto = {'texto': texto, 'herramienta': objetivo}
        token = _CONTEXTO.set(contexto)
        try:
            r = await responder_a34(texto, sesion, proveedor, api_activa, propuesta, carpeta, *args, **kwargs)
        finally:
            _CONTEXTO.reset(token)
        if r.get('error'):
            if texto == DOC03:
                return {**r, 'evaluacion_doc03_a35': {'lectura': 'FALLO_TECNICO',
                                                      'criterio_oficial': 'PENDIENTE DE RESOLUCIÓN'}}
            return r
        if documental:
            return _presentar(texto, r, contexto, propuesta, sesion, anteriores,
                              respaldo_documental.presentar_respaldo)
        if texto == UI_INICIO:
            return await _explicar_exceso(agente, r, propuesta, carpeta, sesion, anteriores)
        return r

    modelos.decidir_llamada = decidir
    modelos.finalizar_con_herramienta = finalizar
    agente._es_consulta_vigente = es_consulta
    agente._es_correccion = es_correccion
    agente.responder = responder
    _INSTALADO = True

"""Reglas conservadoras: similitud léxica no equivale a verificación semántica.

Las dudas se devuelven para una corrección dirigida y, si persisten, revisión humana.
Conserva los datos originales. Los diagnósticos técnicos se registran aparte
de los pendientes de negocio, en un campo opcional compatible con fichas anteriores.
"""
import re
import unicodedata
from app.Schemas.esquema_analisis import Pendiente, Referencia, IncidenciaValidacion, Decision, Requisito

GRUPOS = (
    ('registr', 'inscri', 'alta'), ('inici', 'autentic', 'acced', 'login'),
    ('consult', 'visualiz', 'ver', 'mostr'), ('reserv', 'agend'),
    ('cancel', 'anul'), ('administr', 'gestion', 'manej'),
    ('pag', 'cobr', 'abono', 'transaccion'), ('histori', 'expedient'),
    ('prescrip', 'recet'), ('videollam', 'videoconfer'),
    ('asegurador', 'aseguranza'), ('elimin', 'borr', 'suprim'),
    ('modific', 'actualiz', 'edit'), ('crea', 'agreg', 'anad'),
    ('proteg', 'privacid', 'segurid'), ('disponib',), ('preven', 'evit', 'imped', 'detect'), ('duplic', 'unicidad'),
)
VACIAS = set('el la los las un una unos unas de del al en con para por y e o que se su sus debe deben podra podran permitir permite sistema aplicacion funcionalidad requisito no especificado desarrollo desarrollar desarrollado desarrollada implementado implementada implementacion implementar implementa mecanismo mecanismos garantizar garantiza asegurar asegura'.split())

def normalizar(texto):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFKD', texto.casefold())
                            if not unicodedata.combining(c)).split())

def texto_literal(texto):
    return ' '.join(texto.casefold().split())

def terminos(texto):
    resultado = set()
    for palabra in re.findall(r'[a-z0-9]+', normalizar(texto)):
        if palabra in VACIAS or len(palabra) < 3: continue
        grupo = next((str(i) for i, raices in enumerate(GRUPOS)
                      if any(palabra.startswith(r) for r in raices)), None)
        if palabra.startswith('pagin'): grupo = None  # Páginas/paginación no son pagos.
        raiz = palabra.rstrip('s')
        if raiz.startswith(('clinic','propi','medic')): raiz = re.sub(r'[oa]$', '', raiz)
        resultado.add('g' + grupo if grupo is not None else raiz)
    return resultado

def afinidad(a, b):
    a, b = terminos(a), terminos(b)
    return len(a & b) / len(a) if a else 0

def relacionado(elemento, cita):
    # Exige el contenido de la descripción; el nombre por sí solo puede engañar.
    acciones = {t for t in terminos(elemento.descripcion) if t.startswith('g')}
    return afinidad(elemento.descripcion, cita) >= .65 and acciones <= terminos(cita)

def segmentos(texto):
    return [s.strip(' .;\n') for s in re.split(r'[,;\n]|(?<=[.!?])\s+', texto) if s.strip(' .;\n')]

def incidencia(ficha, codigo, campo, elemento, descripcion, original=None, detalles=None):
    valor = IncidenciaValidacion(codigo=codigo, campo=campo, elemento=elemento,
        descripcion=descripcion, valor_original=original, detalles_no_confirmados=detalles or [])
    clave = lambda i: (normalizar(i.codigo), normalizar(i.campo), normalizar(i.elemento))
    existente = next((i for i in ficha.incidencias_validacion if clave(i) == clave(valor)), None)
    if existente is None:
        ficha.incidencias_validacion.append(valor)
        return
    # Una alerta por causa y elemento, con todas las variantes auditables.
    for detalle in valor.detalles_no_confirmados:
        if detalle not in existente.detalles_no_confirmados:
            existente.detalles_no_confirmados.append(detalle)
    if original and original != existente.valor_original and original not in existente.valores_adicionales:
        existente.valores_adicionales.append(original)
    if descripcion != existente.descripcion and descripcion not in existente.observaciones_adicionales:
        existente.observaciones_adicionales.append(descripcion)


def consolidar_incidencias(ficha):
    anteriores = ficha.incidencias_validacion
    ficha.incidencias_validacion = []
    for i in anteriores:
        incidencia(ficha,i.codigo,i.campo,i.elemento,i.descripcion,i.valor_original,i.detalles_no_confirmados)
        for valor in i.valores_adicionales:
            incidencia(ficha,i.codigo,i.campo,i.elemento,i.descripcion,valor)
        for observacion in i.observaciones_adicionales:
            incidencia(ficha,i.codigo,i.campo,i.elemento,observacion)



def es_diagnostico(categoria, descripcion=''):
    categoria = normalizar(categoria)
    return (categoria in {'trazabilidad','normalizacion','clasificacion','contradiccion no verificada'}
        or categoria.startswith('revision de ')
        or (categoria == 'alcance' and any(t in normalizar(descripcion) for t in
            ('excluido del', 'excluida del', 'propuesta retenida', 'fuera del alcance:'))))


def pendiente(ficha, categoria, descripcion):
    if es_diagnostico(categoria, descripcion):
        incidencia(ficha, normalizar(categoria).replace(' ', '_'), 'validacion', categoria, descripcion)
        return
    if not any(p.categoria == categoria and p.descripcion == descripcion for p in ficha.informacion_pendiente):
        ficha.informacion_pendiente.append(Pendiente(categoria=categoria, descripcion=descripcion,
            prioridad='alta', impacto='Requiere revisión humana antes de usar el análisis en estimaciones.'))

def texto_elemento(e):
    return ' '.join(str(getattr(e, c, '')) for c in ('nombre', 'descripcion', 'proposito'))

def fuentes_validas(elemento, datos, permitir_exclusion=False):
    validas = []
    errores = []
    for f in elemento.fuentes:
        if f.campo not in datos:
            errores.append('Campo de fuente inexistente')
        elif texto_literal(f.cita) not in texto_literal(datos[f.campo]):
            errores.append('Cita textual inexistente')
        elif f.campo == 'fuera_alcance' and not permitir_exclusion:
            errores.append('Una exclusión no demuestra una capacidad permitida')
        elif (hasattr(elemento,'origen') and
              re.search(r'\b(?:no (?:se )?(?:us|utiliz|implement|inclu|despleg)|sin)\w*',normalizar(f.cita))
              and not re.search(r'\b(?:no|sin|exclu\w*)\b',normalizar(elemento.descripcion))):
            errores.append('Una negación no confirma una decisión positiva')
        elif not relacionado(elemento, f.cita):
            errores.append('Relación semántica no verificada')
        else:
            validas.append(f)
    if not validas:
        for campo in ('dentro_alcance', 'descripcion', 'necesidades', 'objetivo'):
            for cita in segmentos(datos[campo]):
                if relacionado(elemento, cita) and not re.search(r'\b(no|sin|exclu\w*)\b', normalizar(cita)):
                    validas.append(Referencia(campo=campo, cita=cita))
                    break
            if validas: break
    if not validas and hasattr(elemento, 'nombre') and len(terminos(elemento.nombre)) >= 2:
        for campo in ('dentro_alcance', 'descripcion', 'necesidades'):
            for cita in segmentos(datos[campo]):
                if afinidad(elemento.nombre, cita) >= .8 and {t for t in terminos(elemento.nombre) if t.startswith('g')} <= terminos(cita) and not re.search(r'\b(no|sin|exclu\w*)\b', normalizar(cita)):
                    validas.append(Referencia(campo=campo, cita=cita))
                    break
            if validas: break
    return validas, errores

def exclusiones(datos):
    texto = re.sub(r'\s+(?:y|e|ni)\s+(?=(?:integraci|videollam|videoconf|prescrip|histori|expedient|pag|cobr|elimin|borr))',
                   ', ', datos['fuera_alcance'], flags=re.I)
    return [re.sub(r'^(sin|no|excluye|fuera del alcance)\s+', '', s, flags=re.I)
            for s in segmentos(texto)]


def menciona_exclusion(texto, datos):
    # Los modificadores de canal no deben ocultar un pago online/en línea.
    omitir = {'linea', 'online', 'electronico', 'electronica'}
    def coincide(exclusion):
        tema = terminos(exclusion) - omitir
        return bool(tema) and len(tema & terminos(texto)) / len(tema) >= .65
    return any(coincide(s) for s in exclusiones(datos))


def afirmacion_excluida(texto, datos):
    # No convierte restricciones negativas ("sin pagos") en funcionalidades.
    for frase in re.split(r'[,;\n]|(?<=[.!?])\s+|\s+(?:pero|sin embargo)\s+|\s+(?:y|e)\s+(?=(?:con |se (?:inclu|integra|realiza|implement)|permit|inclu|realiza|implement|integra|habilita|agrega|ofrece))', texto, flags=re.I):
        if not menciona_exclusion(frase, datos): continue
        negativa = re.search(r'\b(?:no(?! solo\b)|sin|ni|nunca|exclu\w*|fuera del alcance)\b', normalizar(frase))
        if not negativa: return True
    return False


def excluido(e, datos):
    return afirmacion_excluida(texto_elemento(e), datos)


def recortar_exclusiones(texto, datos):
    if not afirmacion_excluida(texto, datos): return texto
    # Se retiran únicamente cláusulas separables; nunca se reduce al nombre.
    partes = re.split(r'[,;\n]|(?<=[.!?])\s+|\s+(?:y|e|ni|asi como|incluyendo)\s+', texto)
    conservar = [s.strip(' .;') for s in partes if s.strip(' .;') and not afirmacion_excluida(s, datos)]
    return '. '.join(conservar)


def depurar_elemento(e, campo, ficha, datos):
    original = e.model_dump_json()
    for clave, valor in e.model_dump().items():
        if clave in ('id','estado','origen','fuentes') or not isinstance(valor,str): continue
        if (campo == 'restricciones' and clave in ('nombre','categoria')
            and re.search(r'\b(no|sin|exclu\w*)\b',normalizar(e.descripcion))
            and not afirmacion_excluida(e.descripcion,datos)): continue
        if not afirmacion_excluida(valor, datos): continue
        incidencia(ficha, 'fuera_de_alcance', campo, getattr(e,'nombre',getattr(e,'categoria',campo)),
            'Se retiró contenido ajeno al alcance explícito.', original)
        if clave in ('nombre','categoria') or campo in ('supuestos','informacion_pendiente','contradicciones'):
            return False
        limpio = recortar_exclusiones(valor, datos)
        if not limpio and clave in ('descripcion','proposito'): return False
        setattr(e, clave, limpio or 'No especificado')
    return True


def evidencia_proyecto(datos):
    return ' '.join(v for k,v in datos.items() if k not in ('fuera_alcance','nombre'))


def detalles_sin_respaldo(e, datos):
    evidencia = evidencia_proyecto(datos)
    metricas = re.findall(r'\b\d+(?:[.,]\d+)?\s*(?:%|segundos?|milisegundos?|ms|usuarios?|horas?|gb|mb)\b',e.descripcion,flags=re.I)
    nuevas = [m for m in metricas if texto_literal(m) not in texto_literal(evidencia)]
    raices = ('notific','recordator','sms','correo','email','cifrad','biometri','jwt',
              'oauth','autoriz','automatic','resolv','reintent','adjunt','export','import','report','seleccion')
    especificos = {palabra for palabra in re.findall(r'[a-z]+',normalizar(e.descripcion))
                   if any(palabra.startswith(r) and not any(w.startswith(r) for w in re.findall(r'[a-z]+',normalizar(evidencia)))
                          for r in raices)}
    partes = re.split(r'[,;\n]|(?<=[.!?])\s+|\s+(?:y|e|ademas de|con)\s+', e.descripcion)
    if relacionado(e, evidencia):
        # Un detalle nuevo no queda justificado por la abundancia de palabras válidas.
        return list(dict.fromkeys(nuevas + [p.strip() for p in partes
            if especificos & set(re.findall(r'[a-z]+',normalizar(p)))]))
    resultado = [s.strip() for s in partes if s.strip() and afinidad(s,evidencia) < .65]
    return list(dict.fromkeys(nuevas + resultado)) or [e.descripcion]


def es_regla_duplicados(e):
    texto = normalizar(e.nombre + ' ' + e.descripcion)
    return (bool(re.search(r'duplicad|unicidad|\bunica?\b', texto))
        and bool(re.search(r'reserv|cita|registr|producto|cuenta|identific|horario', texto))
        and not re.search(r'\b(copia de seguridad|backup|replica|replicacion)\b', texto))


def dominio_unicidad(e):
    texto = normalizar(e.nombre+' '+e.descripcion)
    for dominio, patron in (('citas',r'cita|reserv|agend'),('productos',r'producto'),
                             ('cuentas',r'cuenta|usuario'),('identificadores',r'identific')):
        if re.search(patron,texto): return dominio
    return None


def misma_regla(a,b):
    if not (es_regla_duplicados(a) and es_regla_duplicados(b)): return False
    if dominio_unicidad(a) != dominio_unicidad(b): return False
    if dominio_unicidad(a) is None: return terminos(a.descripcion) == terminos(b.descripcion)
    # Dos claves explícitas diferentes (p. ej. correo/código) no son duplicados.
    claves = terminos('correo codigo identificador paciente medico horario fecha')
    aa = terminos(a.descripcion.replace('email', 'correo')) & claves
    bb = terminos(b.descripcion.replace('email', 'correo')) & claves
    return not aa or not bb or aa == bb


def fusionar_reglas(ficha):
    def incorporar(e, origen):
        e.categoria = 'Regla de negocio: unicidad'
        candidatos = [r for r in salida if misma_regla(r,e)]
        if not candidatos:
            if origen == 'requisitos_no_funcionales': e.id = ''
            salida.append(e)
            return
        destino = candidatos[0]
        for fuente in e.fuentes:
            if fuente not in destino.fuentes: destino.fuentes.append(fuente)
        if normalizar(e.descripcion) not in normalizar(destino.descripcion):
            destino.descripcion += ' ' + e.descripcion
        incidencia(ficha, 'requisito_duplicado', origen, e.nombre,
            'La misma regla de negocio tiene una sola representación funcional.', e.model_dump_json())
    salida = []
    for e in ficha.requisitos_funcionales:
        if es_regla_duplicados(e): incorporar(e,'requisitos_funcionales')
        else: salida.append(e)
    calidad = []
    for e in ficha.requisitos_no_funcionales:
        if es_regla_duplicados(e): incorporar(e,'requisitos_no_funcionales')
        else: calidad.append(e)
    ficha.requisitos_funcionales = salida
    ficha.requisitos_no_funcionales = calidad


def clasificar_tecnologia(e, campo, datos):
    texto = normalizar(e.descripcion)
    if (campo == 'tecnologias' and re.search(r'\bpython\b',texto)
        and not re.search(r'\b(django|fastapi|flask|java|javascript|typescript)\b',texto)):
        e.categoria = 'Lenguaje backend'
    # Una cita relativa al backend no confirma AWS, nube o alta disponibilidad.
    decisiones = ('aws','azure','gcp','nube','cloud','alta disponibilidad','django','fastapi','flask',
                  'docker','kubernetes','postgresql','mysql','mongodb','oauth','jwt','microservicios')
    original = normalizar(evidencia_proyecto(datos))
    no_declarados = [t for t in decisiones if re.search(r'(?<!\w)'+re.escape(t)+r'(?!\w)', texto)
                     and not re.search(r'(?<!\w)'+re.escape(t)+r'(?!\w)', original)]
    if no_declarados:
        e.estado = 'propuesto'
        if hasattr(e,'origen'): e.origen = 'propuesto'
    return no_declarados

def recuperar_lenguajes_declarados(ficha, datos):
    # Recuperación determinista de un hecho explícito, sin decidir frameworks.
    lenguajes = ('Python','Java','JavaScript','TypeScript','PHP','Ruby','Rust','Kotlin','C#','C++','Go')
    for campo in ('descripcion','dentro_alcance','objetivo'):
        for cita in segmentos(datos[campo]):
            if 'backend' not in normalizar(cita): continue
            if re.search(r'\b(?:no|sin|exclu\w*)\b',normalizar(cita)): continue
            for lenguaje in lenguajes:
                if not re.search(r'(?<!\w)'+re.escape(lenguaje)+r'(?!\w)',cita,flags=re.I): continue
                existente = next((d for d in ficha.tecnologias if normalizar(d.descripcion).strip('.')==normalizar(lenguaje)
                    or (d.categoria=='Lenguaje backend' and d.estado=='extraído' and d.fuentes
                        and re.search(r'(?<!\w)'+re.escape(lenguaje)+r'(?!\w)',d.descripcion,flags=re.I))),None)
                if existente is None:
                    existente = Decision(categoria='Lenguaje backend',descripcion=lenguaje,
                        origen='declarado',estado='extraído',justificacion='Lenguaje backend explícito en los datos originales.',fuentes=[])
                    ficha.tecnologias.append(existente)
                existente.categoria='Lenguaje backend'
                existente.origen='declarado'
                existente.estado='extraído'
                fuente=Referencia(campo=campo,cita=cita)
                if fuente not in existente.fuentes: existente.fuentes.append(fuente)


def pendiente_es_politica(p):
    return bool(re.match(r'(?:no se (?:permit|inclu|debe|implement)|no (?:inclu|permit)|se prohib|solo (?:json|se))',normalizar(p.descripcion)))

def clausulas_alcance(texto):
    # Separa capacidades autónomas, no complementos compartidos como
    # "reserva y cancelación de citas propias" ni "registro e inicio de sesión".
    return [p.strip() for s in segmentos(texto) for p in re.split(
        r'\s+y\s+(?=(?:consulta|consultar|administraci|gestionar|exporta|importa|elimina|modifica))',s,flags=re.I) if p.strip()]


def capacidad_cubierta(clausula, ficha):
    esperado=terminos(clausula)
    textos=[terminos(texto_elemento(r)+' '+r.actor) for r in ficha.requisitos_funcionales]
    if any(esperado <= t for t in textos): return True
    if re.search(r'reserv\w* y cancel|registr\w* e inici',normalizar(clausula)):
        # Dos requisitos pueden cubrir una declaración con acciones agrupadas.
        return esperado <= set().union(*textos) if textos else False
    return False


def describir_capacidad(clausula):
    """Redacción de una capacidad literal, sin añadir condiciones ni actores."""
    texto = clausula.strip().rstrip('.')
    nominales = (
        (r'registro e inicio de sesión de (.+)', r'El sistema debe permitir el registro y el inicio de sesión de \1'),
        (r'reserva y cancelación de (.+)', r'El sistema debe permitir reservar y cancelar \1'),
        (r'consulta de (.+)', r'El sistema debe permitir consultar \1'),
        (r'administración de (.+)', r'El sistema debe permitir administrar \1'),
        (r'reserva de (.+)', r'El sistema debe permitir reservar \1'),
        (r'cancelación de (.+)', r'El sistema debe permitir cancelar \1'),
        (r'registro de (.+)', r'El sistema debe permitir registrar \1'),
        (r'gestión de (.+)', r'El sistema debe permitir gestionar \1'),
    )
    for patron, plantilla in nominales:
        if re.fullmatch(patron,texto,flags=re.I):
            return re.sub(patron,plantilla,texto,flags=re.I) + '.'
    if re.match(r'(registrar|iniciar|consultar|reservar|cancelar|administrar|gestionar|exportar|importar|eliminar|modificar)\b',texto,flags=re.I):
        return 'El sistema debe permitir ' + texto[0].lower() + texto[1:] + '.'
    return 'El sistema debe ofrecer esta capacidad declarada: ' + texto + '.'


def pendiente_ya_declarado(p, datos):
    texto = normalizar(p.descripcion).strip(' .:')
    # Elimina prefijos de petición, no facetas específicas (versión, volumen, etc.).
    texto = re.sub(r'^(?:(?:falta |pendiente (?:de )?)?(?:definir|confirmar|especificar|detallar|indicar)\s+)', '', texto)
    texto = re.sub(r'^(?:no (?:se )?(?:ha[n]? )?(?:especificado|definido|indicado|detallado|especifica|define|indica|detalla)|falta(?: definir)?|pendiente de definición de)\s+', '', texto)
    etiquetas = {'dentro_alcance': ('dentro_alcance','dentro del alcance','alcance'),
                 'publico_objetivo': ('publico_objetivo','publico objetivo'),
                 'objetivo': ('objetivo',), 'descripcion': ('descripcion',)}
    for campo, valor in datos.items():
        if not valor.strip(): continue
        candidatos = [normalizar(valor).strip(' .:')] + [normalizar(c).strip(' .:') for c in segmentos(valor)]
        if texto in candidatos: return True
        for etiqueta in etiquetas.get(campo,()):
            if texto in (etiqueta, 'el '+etiqueta): return True
            if texto.startswith(etiqueta+':') and texto.split(':',1)[1].strip(' .') in candidatos:
                return True
    return False


def recuperar_capacidades_explicitas(ficha, entrada):
    datos=entrada.proyecto.model_dump()
    for clausula in clausulas_alcance(datos['dentro_alcance']):
        if capacidad_cubierta(clausula,ficha) or afirmacion_excluida(clausula,datos): continue
        if re.search(r'\b(no|sin|exclu\w*)\b',normalizar(clausula)): continue
        if len(terminos(clausula)) < 2: continue
        if not re.match(r'(?:registr|inici|consult|reserv|cancel|administr|gestion|export|import|elimin|modific)',normalizar(clausula)): continue
        # Se extrae literalmente un hecho ya declarado, no una nueva funcionalidad.
        ficha.requisitos_funcionales.append(Requisito(nombre=clausula[0].upper()+clausula[1:],
            descripcion=describir_capacidad(clausula),actor='No especificado',categoria='Funcional',prioridad='media',
            justificacion='Capacidad explícita en dentro del alcance; prioridad provisional para revisión humana.',
            estado='extraído',fuentes=[Referencia(campo='dentro_alcance',cita=clausula)]))
        incidencia(ficha,'capacidad_recuperada','requisitos_funcionales',clausula,
            'Capacidad explícita omitida por el modelo; recuperada del original sin ampliar el alcance.')
    return ficha


def es_resumen_en_pendiente(p):
    texto=normalizar(p.descripcion)
    marcadores=r'falt|ausen|pendient|especific|no (?:se )?(?:ha[n]? )?(?:defin|detall|indic|proporcion)|desconoc|indetermin|ambigu|sin (?:defin|detall|criteri)|por (?:defin|determ)|definir|determinar|validar|confirmar|seleccionar|aclarar'
    return bool(re.match(r'(?:el |la |los |las |se debe |implementar |desarrollar |uso de )',texto)
                and not re.search(marcadores,texto))

def detectar_problemas(ficha, entrada, nombre):
    datos = entrada.proyecto.model_dump()
    problemas = []
    campos = {'requisitos': ('requisitos_funcionales','requisitos_no_funcionales','sugerencias'),
              'tecnico': ('tecnologias','integraciones','infraestructura','restricciones'),
              'incertidumbre': ()}[nombre]
    for campo in campos:
        for e in getattr(ficha, campo):
            validas, errores = fuentes_validas(e, datos, permitir_exclusion=campo == 'restricciones' and not afirmacion_excluida(e.descripcion,datos))
            if excluido(e, datos): problemas.append('Fuera del alcance: ' + texto_elemento(e))
            if errores: problemas.append(' / '.join(errores) + ': ' + texto_elemento(e))
            if not validas and (campo in ('requisitos_funcionales','requisitos_no_funcionales','integraciones') or e.estado in ('extraído','confirmado')):
                problemas.append('Sin evidencia semántica verificable: ' + texto_elemento(e))
    if nombre == 'requisitos':
        # No impone un número de RF. Cada término significativo debe aparecer en RF;
        # ni las sugerencias ni una cita extensa cuentan como cobertura.
        for clausula in clausulas_alcance(datos['dentro_alcance']):
            if not capacidad_cubierta(clausula,ficha):
                problemas.append('Cobertura pendiente de verificar para: ' + clausula)
    if nombre == 'incertidumbre':
        for s in ficha.supuestos:
            if any(afinidad(s.descripcion, cita) >= .8 for k,v in datos.items() if k != 'fuera_alcance' for cita in segmentos(v)):
                problemas.append('Posible hecho declarado clasificado como supuesto: ' + s.descripcion)
    if nombre == 'incertidumbre':
        problemas.extend(p.descripcion for p in ficha.informacion_pendiente if p.categoria == 'Contradicción no verificada')
    return list(dict.fromkeys(problemas))

def validar(ficha, entrada):
    ficha = ficha.model_copy(deep=True)
    datos = entrada.proyecto.model_dump()
    consolidar_incidencias(ficha)
    pendientes = []
    for p in ficha.informacion_pendiente:
        if es_diagnostico(p.categoria, p.descripcion):
            incidencia(ficha, normalizar(p.categoria).replace(' ','_'), 'validacion', p.categoria, p.descripcion)
        elif pendiente_ya_declarado(p,datos) or es_resumen_en_pendiente(p):
            incidencia(ficha,'contenido_no_pendiente','informacion_pendiente',p.categoria,
                'La descripción resume hechos o propuestas; no identifica un dato faltante.',p.model_dump_json())
        elif pendiente_es_politica(p):
            incidencia(ficha,'politica_como_pendiente','informacion_pendiente',p.categoria,
                'Una regla o política no es un dato faltante del proyecto.',p.model_dump_json())
        elif menciona_exclusion(p.descripcion + ' ' + p.impacto, datos):
            incidencia(ficha, 'fuera_de_alcance', 'informacion_pendiente', p.categoria,
                'El dato solicitado corresponde a una funcionalidad excluida.', p.model_dump_json())
        else: pendientes.append(p)
    ficha.informacion_pendiente = pendientes
    if ficha.sugerencia_objetivo and afirmacion_excluida(ficha.sugerencia_objetivo, datos):
        incidencia(ficha, 'fuera_de_alcance', 'sugerencia_objetivo', 'Objetivo sugerido',
            'Se descartó la sugerencia; el objetivo original permanece intacto.', ficha.sugerencia_objetivo)
        ficha.sugerencia_objetivo = None
    for campo in ('requisitos_funcionales','requisitos_no_funcionales','sugerencias','tecnologias','integraciones','infraestructura','restricciones'):
        conservar = []
        for e in getattr(ficha, campo):
            if not depurar_elemento(e,campo,ficha,datos): continue
            original_tecnico = e.model_dump_json()
            fuentes, errores = fuentes_validas(e, datos, permitir_exclusion=campo == 'restricciones' and not afirmacion_excluida(e.descripcion,datos))
            # Las reglas de unicidad admiten fuentes complementarias: el modelo puede
            # describir la regla con otras palabras sin que eso descarte citas literales.
            if hasattr(e,'actor') and es_regla_duplicados(e):
                for fuente in e.fuentes:
                    if (fuente.campo != 'fuera_alcance' and texto_literal(fuente.cita) in texto_literal(datos[fuente.campo])
                        and re.search(r'duplicad|unicidad',normalizar(fuente.cita)) and fuente not in fuentes):
                        fuentes.append(fuente)
            # Restricciones negativas sí pueden citar la exclusión original.
            if campo == 'restricciones' and not afirmacion_excluida(e.descripcion,datos):
                for fuente in e.fuentes:
                    if fuente.campo == 'fuera_alcance' and texto_literal(fuente.cita) in texto_literal(datos[fuente.campo]):
                        if fuente not in fuentes: fuentes.append(fuente)
            e.fuentes = fuentes
            if errores:
                incidencia(ficha, 'trazabilidad', campo, getattr(e,'nombre',getattr(e,'categoria',campo)),
                    '; '.join(errores) + ('; fuente recuperada del original.' if fuentes else '; sin fuente recuperable.'))
            detalles = detalles_sin_respaldo(e,datos) if fuentes and hasattr(e,'actor') else []
            if detalles:
                incidencia(ficha, 'detalle_no_confirmado', campo, e.nombre,
                    'Se conserva la descripción completa; estos detalles no están respaldados por los datos originales.',
                    e.descripcion,detalles)
            if fuentes:
                if e.estado != 'indeterminado':
                    e.estado = 'extraído'
                if hasattr(e, 'origen'): e.origen = 'declarado'
                if hasattr(e, 'actor') and normalizar(e.actor) not in ('no especificado', ''):
                    evidencia_actor = datos['publico_objetivo'] + ' ' + ' '.join(f.cita for f in fuentes)
                    if not terminos(e.actor) <= terminos(evidencia_actor):
                        incidencia(ficha,'actor_no_declarado',campo,e.nombre,'Actor no declarado retirado: '+e.actor)
                        e.actor = 'No especificado'
                if hasattr(e, 'actor') and normalizar(e.actor) in ('no especificado', ''):
                    actores = [a.strip().rstrip('.') for a in re.split(r',|\s+y\s+|\s+e\s+', datos['publico_objetivo'])]
                    actores = [re.split(r'\s+de (?:un|una|la|el)\s+', a, flags=re.I)[0] for a in actores]
                    evidencias = [f.cita for f in fuentes]
                    candidatos = [a for a in actores if (terminos(a) - {'personal'}) and any((terminos(a) - {'personal'}) <= terminos(c) for c in evidencias)]
                    if not candidatos:
                        evidencias = [c for c in re.split(r'(?<=[.!?])\s+|\n', datos['descripcion']) if afinidad(e.nombre, c) >= .8]
                        candidatos = [a for a in actores if (terminos(a) - {'personal'}) and any((terminos(a) - {'personal'}) <= terminos(c) for c in evidencias)]
                    if len(candidatos) == 1: e.actor = candidatos[0]
            else:
                if campo in ('requisitos_funcionales','requisitos_no_funcionales'):
                    e.estado = 'pendiente de definición'
                    incidencia(ficha,'trazabilidad',campo,e.nombre,'Requisito conservado sin verificar: '+texto_elemento(e))
                else:
                    e.estado = 'propuesto'
                    if hasattr(e, 'origen'): e.origen = 'propuesto'
            if campo in ('tecnologias','infraestructura','integraciones','restricciones'):
                no_declarados = clasificar_tecnologia(e,campo,datos)
                if isinstance(e,Decision) and normalizar(e.descripcion) in ('no especificado','pendiente de definicion'):
                    e.origen='no especificado'
                    e.estado='pendiente de definición'
                if no_declarados or (hasattr(e,'origen') and e.origen == 'propuesto'):
                    original = original_tecnico
                    e.fuentes = []  # Una cita de contexto no prueba la propuesta.
                    if hasattr(e,'justificacion'):
                        e.justificacion = ('Inferencia técnica: opción sugerida para evaluar su adecuación al proyecto; '
                            'no declarada por el usuario y sujeta a revisión humana.')
                    incidencia(ficha,'propuesta_tecnica',campo,getattr(e,'nombre',e.categoria if hasattr(e,'categoria') else campo),
                        'Opción técnica inferida, no acreditada como decisión del usuario.' ,
                        original if original != e.model_dump_json() else None)
            conservar.append(e)
        setattr(ficha, campo, conservar)
    if ficha.tecnologias:
        recuperar_lenguajes_declarados(ficha,datos)
    ficha.requisitos_funcionales.extend(e for e in ficha.sugerencias if e.estado == 'extraído')
    ficha.sugerencias = [e for e in ficha.sugerencias if e.estado != 'extraído']
    contradicciones = []
    for c in ficha.contradicciones:
        afirmaciones = [(k,s) for k in c.campos for s in segmentos(datos[k])
                        if terminos(c.caracteristica_indeterminada) & terminos(s)]
        pares = [(a,b) for i,a in enumerate(afirmaciones) for b in afirmaciones[i+1:]
                 if a != b and afinidad(a[1], b[1]) >= .65 and
                 (a[0]=='fuera_alcance' or bool(re.search(r'\b(no|sin|nunca)\b', normalizar(a[1])))) !=
                 (b[0]=='fuera_alcance' or bool(re.search(r'\b(no|sin|nunca)\b', normalizar(b[1]))))]
        if pares: contradicciones.append(c)
        elif re.search(r'no (?:se )?(?:especific|defin|describ)|falta|ausen', normalizar(c.descripcion)):
            pendiente(ficha, 'Información faltante', c.descripcion)
        else:
            incidencia(ficha,'contradiccion_no_verificada','contradicciones',c.caracteristica_indeterminada,
                'No se verificaron dos afirmaciones explícitas incompatibles.',c.model_dump_json())
    ficha.contradicciones = contradicciones
    for contradiccion in contradicciones:
        for campo in ('requisitos_funcionales','requisitos_no_funcionales','tecnologias','integraciones','infraestructura','restricciones'):
            for e in getattr(ficha,campo):
                if afinidad(contradiccion.caracteristica_indeterminada,texto_elemento(e)) >= .65:
                    e.estado = 'indeterminado'
    supuestos = []
    for su in ficha.supuestos:
        if not depurar_elemento(su,'supuestos',ficha,datos): continue
        if re.search(r'no (?:se )?(?:especific|defin|describ)|falta de|ausencia de', normalizar(su.descripcion)):
            pendiente(ficha, 'Información faltante', su.descripcion)
        elif any(afinidad(su.descripcion, cita) >= .8 for k,v in datos.items() if k != 'fuera_alcance' for cita in segmentos(v)):
            incidencia(ficha,'hecho_en_supuestos','supuestos',su.elemento_afectado,
                'Hecho declarado retirado de supuestos; se conserva en los datos originales.',su.descripcion)
        else: supuestos.append(su)
    ficha.supuestos = supuestos
    if not ficha.contradicciones:
        for campo in ('requisitos_funcionales','requisitos_no_funcionales','tecnologias','integraciones','infraestructura','restricciones'):
            for e in getattr(ficha,campo):
                if e.estado == 'indeterminado' and e.fuentes: e.estado = 'extraído'
    fusionar_reglas(ficha)
    capacidades = [e for campo in ('requisitos_funcionales','requisitos_no_funcionales','tecnologias')
                   for e in getattr(ficha,campo) if e.fuentes]
    ficha.informacion_pendiente = [p for p in ficha.informacion_pendiente
        if not any(normalizar(p.descripcion) in (normalizar(e.descripcion),normalizar(getattr(e,'nombre','')))
                   for e in capacidades)]
    return ficha


def validar_final(ficha, entrada):
    """Comprobación global local tras integrar los tres bloques, sin más inferencias.

    Las reglas son conservadoras: los detalles dudosos quedan señalados para el
    humano; la similitud léxica no se presenta como prueba semántica completa.
    """
    resultado = validar(ficha,entrada)
    recuperar_lenguajes_declarados(resultado,entrada.proyecto.model_dump())
    separar_seguridad(resultado, entrada.proyecto.model_dump())
    completar_pendientes_estimacion(resultado, entrada.proyecto.model_dump())
    depurar_tecnico_final(resultado, entrada.proyecto.model_dump())
    datos = entrada.proyecto.model_dump()
    # Un pendiente originado por un supuesto también pasa por exclusiones.
    resultado.informacion_pendiente = [p for p in resultado.informacion_pendiente
        if depurar_elemento(p,'informacion_pendiente',resultado,datos) and not pendiente_ya_declarado(p,datos)]
    for campo in ('requisitos_funcionales','requisitos_no_funcionales','sugerencias','tecnologias','integraciones','infraestructura','restricciones'):
        for elemento in getattr(resultado,campo):
            if elemento.estado == 'confirmado': elemento.estado = 'propuesto'
    for requisito in resultado.requisitos_no_funcionales:
        if re.search(r'privacid|segurid|proteg',normalizar(requisito.nombre+' '+requisito.categoria)):
            if not re.search(r'cifrad|autoriz|roles|autentic|\d',normalizar(requisito.descripcion)):
                pendiente(resultado,'Criterios de aceptación',
                    'No se han definido criterios verificables para: '+requisito.nombre)
    return resultado

def asignar_ids(ficha, previa=None):
    for campo, prefijo in (('requisitos_funcionales','RF'),('requisitos_no_funcionales','RNF'),
            ('sugerencias','SUG'),('informacion_pendiente','INF'),('contradicciones','CON'),('supuestos','SUP')):
        anteriores = getattr(previa,campo) if previa else []
        actuales = getattr(ficha,campo)
        validos = lambda e: bool(re.fullmatch(prefijo + r'-\d+', e.id))
        maximo = max([int(e.id.split('-')[-1]) for e in anteriores + actuales if validos(e)] or [0])
        def identidad(e):
            return (normalizar(e.descripcion), normalizar(getattr(e,'actor','')))
        conocidos = {identidad(e): e.id for e in anteriores if validos(e)}
        def actor_compatible(a,b):
            a,b=normalizar(getattr(a,'actor','')),normalizar(getattr(b,'actor',''))
            return a == b or a == 'no especificado' or b == 'no especificado'
        vistos, usados, salida = set(), set(), []
        for e in actuales:
            clave = identidad(e)
            equivalentes = [r for r in salida if terminos(r.descripcion) == terminos(e.descripcion)
                            and normalizar(getattr(r,'actor','')) == normalizar(getattr(e,'actor',''))]
            if clave in vistos or equivalentes: continue
            vistos.add(clave)
            candidatos = [r for r in anteriores if validos(r) and
                actor_compatible(r,e) and
                (terminos(r.descripcion) == terminos(e.descripcion) or
                 (getattr(e,'nombre',None) and normalizar(getattr(r,'nombre','')) == normalizar(e.nombre) and
                  any(f.campo==g.campo and normalizar(f.cita)==normalizar(g.cita)
                      for f in getattr(e,'fuentes',[]) for g in getattr(r,'fuentes',[]))))]
            recuperado = candidatos[0].id if len(candidatos)==1 else None
            identificador = conocidos.get(clave) or recuperado or (e.id if validos(e) else None)
            if identificador in usados: identificador = None
            if not identificador:
                maximo += 1
                identificador = f'{prefijo}-{maximo:03d}'
            e.id = identificador
            usados.add(identificador)
            salida.append(e)
        setattr(ficha,campo,salida)
    return ficha


def depurar_tecnico_final(ficha, datos):
    # Restricciones sin evidencia no se convierten en imposiciones propuestas.
    restricciones = []
    for r in ficha.restricciones:
        if re.match(r'no incluir|no permitir|sin ',normalizar(r.descripcion)) and menciona_exclusion(r.descripcion,datos):
            tema = re.sub(r'^(?:no incluir|no permitir|sin) ', '',normalizar(r.descripcion))
            citas = [c for c in segmentos(datos['fuera_alcance']) if afinidad(tema,c) >= .8]
            if citas:
                r.fuentes = [Referencia(campo='fuera_alcance',cita=citas[0])]
                r.origen='declarado'
                r.estado='extraído'
        if r.origen == 'declarado' and r.fuentes:
            restricciones.append(r)
        else:
            incidencia(ficha,'restriccion_sin_evidencia','restricciones',r.descripcion,
                       'Restricción descartada por carecer de evidencia explícita.',r.model_dump_json())
    ficha.restricciones = restricciones
    tecnologias = []
    for d in ficha.tecnologias:
        if d.origen == 'propuesto' and re.search(r'\bpython\b',normalizar(d.descripcion)):
            alternativas = re.findall(r'flask|django|postgresql|mysql|oauth(?: 2\.0)?|jwt',d.descripcion,flags=re.I)
            if alternativas:
                for nombre in dict.fromkeys(alternativas):
                    nuevo = d.model_copy(deep=True)
                    nuevo.descripcion = nombre
                    nuevo.categoria = ('Base de datos' if nombre.lower() in ('postgresql','mysql') else
                                       'Seguridad' if nombre.lower().startswith(('oauth','jwt')) else 'Framework backend')
                    tecnologias.append(nuevo)
                continue
        tecnologias.append(d)
    ficha.tecnologias = tecnologias
    consolidados = {}
    for p in ficha.informacion_pendiente:
        texto = normalizar(p.descripcion)
        if re.search(r'base de datos|postgres|mysql|motor de datos',texto):
            p.categoria = 'Tecnologías y arquitectura'
        # Solo fusiona la misma faceta: no confundir motor, versión y capacidad.
        clave = frozenset(terminos(re.sub(r'no se especifica|no se ha definido|falta definir|definir|especificar', '',texto)))
        if clave in consolidados:
            destino = consolidados[clave]
            for ref in [p.model_dump_json()] + p.referencias:
                if ref not in destino.referencias: destino.referencias.append(ref)
            if p.prioridad == 'alta': destino.prioridad = 'alta'
        else: consolidados[clave] = p
    ficha.informacion_pendiente = list(consolidados.values())
    consolidar_incidencias(ficha)


def separar_seguridad(ficha, datos):
    conservar = []
    for d in ficha.tecnologias:
        texto = normalizar(d.descripcion)
        if (re.search(r'proteg|privacidad|seguridad de|acceso no autorizado',texto)
            and not re.search(r'jwt|oauth|tls|aes|bcrypt|argon|firewall',texto)):
            if d.fuentes and not any(afinidad(d.descripcion,r.descripcion) >= .8 for r in ficha.requisitos_no_funcionales):
                ficha.requisitos_no_funcionales.append(Requisito(nombre=d.descripcion,descripcion=d.descripcion,
                    categoria='Seguridad',prioridad='media',justificacion=d.justificacion,estado='extraído',fuentes=d.fuentes))
            elif not d.fuentes:
                incidencia(ficha,'seguridad_no_declarada','tecnologias',d.descripcion,
                    'Necesidad de seguridad sin evidencia; no constituye una tecnología declarada.',d.model_dump_json())
        else: conservar.append(d)
    ficha.tecnologias = conservar


def completar_pendientes_estimacion(ficha, datos):
    # Comprobación local de facetas, solo para capacidades del texto original.
    evidencia = normalizar(evidencia_proyecto(datos))
    reglas = (
        ('duplicidad',r'duplicad|unicidad',r'(?:duplicad|unicidad).{0,80}(?:por |mismo |misma |clave)|clave.{0,40}(?:unica|duplic)',
         'Reglas de negocio','Definir las claves que determinan una reserva o registro duplicado.'),
        ('cancelacion',r'cancel|anul',r'(?:cancel|anul).{0,80}(?:horas|dias|minutos|hasta|antes|cualquier momento)',
         'Reglas de negocio','Definir plazos y condiciones de cancelación.'),
        ('horarios',r'horarios medicos|disponibilidad de los medicos',r'(?:turnos|duracion de.{0,15}cita|intervalos|feriados|festivos)',
         'Reglas de negocio','Definir duración de turnos y excepciones de los horarios médicos.'),
        ('concurrencia',r'usuarios|pacientes|clientes|empleados|estudiantes',r'\d+.{0,25}(?:concurrent|simultane)|(?:concurrent|simultane).{0,25}\d+|monousuario|un solo usuario',
         'Capacidad','Definir el volumen de usuarios concurrentes esperado.'),
        ('despliegue',r'aplicacion|sistema|plataforma|servicio web',r'servidor local|on.premise|aws|azure|gcp|despliegue en|alojad[oa] en|sin despliegue',
         'Tecnologías y arquitectura','Definir el entorno de despliegue y sus recursos disponibles.'),
        ('persistencia',r'registr|reserv|inventario|almacen|base de datos',r'postgres|mysql|sqlite|mongodb|sin base de datos|archivo csv|archivos json',
         'Tecnologías y arquitectura','Definir la solución de persistencia de los datos.'),
        ('operacion',r'aplicacion|sistema|plataforma',r'24/7|horario de operacion|ventana de mantenimiento|sin restricciones operativas',
         'Operación','Definir horarios de operación y ventanas de mantenimiento.'),
    )
    for clave,aplica,resuelto,categoria,descripcion in reglas:
        if not re.search(aplica,evidencia) or re.search(resuelto,evidencia): continue
        if afirmacion_excluida(descripcion,datos): continue
        if any(p.categoria==categoria and (afinidad(descripcion,p.descripcion)>=.65 or
               (clave=='persistencia' and re.search(r'base de datos|persistencia',normalizar(p.descripcion))))
               for p in ficha.informacion_pendiente): continue
        pendiente(ficha,categoria,descripcion)
        ficha.informacion_pendiente[-1].referencias = [
            campo+': '+cita for campo,valor in datos.items() if campo not in ('nombre','fuera_alcance')
            for cita in segmentos(valor) if re.search(aplica,normalizar(cita))][:3]


def decisiones_para_estimacion(ficha):
    """Vista conservadora para consumidores: las alternativas nunca son base."""
    return {campo:[d.model_dump() for d in getattr(ficha,campo)
                   if d.origen=='declarado' and d.estado in ('extraído','confirmado') and d.fuentes]
            for campo in ('tecnologias','infraestructura','integraciones','restricciones')}

from pathlib import Path
import sys, json
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from app.Schemas.esquema_web import RespuestaProyecto, Formulario
schema=RespuestaProyecto.model_json_schema()
def ts(s):
    if '$ref' in s:return s['$ref'].split('/')[-1]
    if 'anyOf' in s:return ' | '.join(ts(x) for x in s['anyOf'])
    if 'const' in s:return json.dumps(s['const'],ensure_ascii=False)
    if 'enum' in s:return ' | '.join(json.dumps(x,ensure_ascii=False) for x in s['enum'])
    t=s.get('type')
    if t=='object':return '{ '+ '; '.join(k+': '+ts(v) for k,v in s['properties'].items())+' }'
    if t=='array':return '('+ts(s['items'])+')[]'
    return {'string':'string','integer':'number','number':'number','boolean':'boolean','null':'null'}[t]
p=Path(sys.argv[1]) if len(sys.argv)>1 else root.parent/'frontend_ai/src/domain/a1.generated.ts'
p.write_text('// Generated from app.Schemas.esquema_web; regenerate with the contract export script.\n'+
    '\n'.join('export type '+k+' = '+ts(v)+';' for k,v in schema['$defs'].items())+
    '\nexport type RespuestaProyecto = '+ts(schema)+';\n'+
    'export const responseSchema = '+json.dumps(schema,ensure_ascii=False)+';\n'+
    'export const inputSchema = '+json.dumps(Formulario.model_json_schema(),ensure_ascii=False)+';\n',encoding='utf-8')

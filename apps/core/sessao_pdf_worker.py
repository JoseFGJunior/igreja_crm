"""Isolated PDF parsing, never imports Django or sends content to a service."""
import io,json,logging,sys
logging.disable(logging.CRITICAL)

def main():
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS,(512*1024*1024,512*1024*1024))
        resource.setrlimit(resource.RLIMIT_CPU,(10,10))
    except (ImportError,ValueError):pass
    from pypdf import PdfReader
    limit=int(sys.argv[1]) if len(sys.argv)>1 else 20*1024*1024
    data=sys.stdin.buffer.read(limit+1)
    try:
        reader=PdfReader(io.BytesIO(data),strict=True)
        if reader.is_encrypted:raise ValueError('senha')
        if not 1<=len(reader.pages)<=200:raise ValueError('paginas')
        forbidden={'/JS','/JavaScript','/AA','/OpenAction','/Launch','/RichMedia','/EmbeddedFiles','/XFA','/SubmitForm','/GoToR'}
        seen=set();count=0
        def inspect(obj,depth=0):
            nonlocal count
            if depth>60:raise ValueError('complexidade')
            if hasattr(obj,'idnum'):
                key=(obj.idnum,obj.generation)
                if key in seen:return
                seen.add(key);obj=obj.get_object()
            count+=1
            if count>100_000:raise ValueError('complexidade')
            if isinstance(obj,dict):
                if forbidden.intersection(obj.keys()):raise ValueError('conteudo_ativo')
                if str(obj.get('/S','')) in forbidden:raise ValueError('conteudo_ativo')
                for val in obj.values():inspect(val,depth+1)
            elif isinstance(obj,list):
                for val in obj:inspect(val,depth+1)
        inspect(reader.trailer)
        # Access every page to validate its structure before accepting original bytes.
        for page in reader.pages:
            if '/MediaBox' not in page:raise ValueError('estrutura')
    except Exception as exc:
        code=str(exc) if isinstance(exc,ValueError) and str(exc) in {'senha','paginas','complexidade','conteudo_ativo','estrutura'} else 'estrutura'
        print(json.dumps({'valid':False,'code':code}));return
    print(json.dumps({'valid':True}),flush=True)
    try:
        parts=[];length=0
        for page in reader.pages:
            text=page.extract_text() or '';length+=len(text)
            if length>200_000:raise ValueError('texto_grande')
            parts.append(text)
        text='\n\n'.join(parts).strip()
        print(json.dumps({'text':text,'state':'concluido' if text else 'revisao','code':'' if text else 'sem_texto'}))
    except Exception:print(json.dumps({'text':'','state':'falha','code':'extracao_falhou'}))

if __name__=='__main__':main()

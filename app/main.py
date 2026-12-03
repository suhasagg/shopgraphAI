import asyncio, logging, secrets, time, uuid
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request, Depends, Header
from fastapi.responses import FileResponse, Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from .config import Settings
from .catalog import MemoryCatalog, Neo4jCatalog
from .ai import AI
from .models import ShoppingRequest, ShoppingResponse
from .workflow import build_graph

logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(name)s %(message)s')
log=logging.getLogger(__name__)
REQUESTS=Counter('shopgraph_requests_total','Completed shopping requests',['mode','status'])
DURATION=Histogram('shopgraph_request_seconds','Shopping workflow duration')
STATIC=Path(__file__).parent/'static'

@asynccontextmanager
async def lifespan(app):
    settings=Settings.from_env(); ai=AI(settings); catalog=None
    try:
        catalog=MemoryCatalog() if settings.backend=='memory' else Neo4jCatalog(settings,ai)
        if not await asyncio.to_thread(catalog.health): raise RuntimeError('Catalog is empty; run ingestion first')
        app.state.settings=settings; app.state.catalog=catalog; app.state.graph=build_graph(catalog,ai); app.state.slots=asyncio.Semaphore(settings.max_concurrent)
        yield
    finally:
        if catalog: catalog.close()
        ai.close()
app=FastAPI(title='ShopGraph AI',version='1.0.0',lifespan=lifespan)
app.mount('/static',StaticFiles(directory=STATIC),name='static')

@app.middleware('http')
async def secure(request,call_next):
    # Enforce small request bodies even for chunked uploads; only JSON API accepts bodies.
    if request.url.path=='/api/shop' and request.method=='POST':
        length=request.headers.get('content-length')
        if length is not None and (not length.isdigit() or int(length)>16384): return JSONResponse({'detail':'Request too large'},413)
        body=bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body)>16384: return JSONResponse({'detail':'Request too large'},413)
        request._body=bytes(body)
    response=await call_next(request)
    response.headers['X-Content-Type-Options']='nosniff'; response.headers['X-Frame-Options']='DENY'; response.headers['Referrer-Policy']='no-referrer'
    response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    return response

def authorize(request:Request,x_api_key:str=Header(default='')):
    expected=request.app.state.settings.api_key
    if expected and not secrets.compare_digest(expected.encode(),x_api_key.encode()): raise HTTPException(401,'Invalid API key')

@app.get('/',include_in_schema=False)
def home(): return FileResponse(STATIC/'index.html')
@app.get('/health/live')
def live(): return {'status':'alive'}
@app.get('/health/ready')
async def ready(request:Request):
    try:
        if await asyncio.to_thread(request.app.state.catalog.health): return {'status':'ready'}
    except Exception: pass
    raise HTTPException(503,'Catalog not ready')
@app.get('/metrics',dependencies=[Depends(authorize)])
def metrics(): return Response(generate_latest(),media_type=CONTENT_TYPE_LATEST)
@app.get('/api/catalog',dependencies=[Depends(authorize)])
def catalog(request:Request): return request.app.state.catalog.all()
@app.post('/api/shop',response_model=ShoppingResponse,dependencies=[Depends(authorize)])
async def shop(body:ShoppingRequest,request:Request):
    trace=uuid.uuid4().hex; slots=request.app.state.slots
    try: await asyncio.wait_for(slots.acquire(),timeout=0.2)
    except TimeoutError: raise HTTPException(429,'Service busy; retry later',headers={'Retry-After':'2'})
    started=time.monotonic()
    try:
        # Hold the permit until the synchronous worker actually exits, even on cancellation.
        task=asyncio.create_task(asyncio.to_thread(request.app.state.graph.invoke,{'request':body,'trace_id':trace},{'recursion_limit':24}))
        try: result=(await asyncio.shield(task))['result']
        except asyncio.CancelledError:
            try: await task
            finally: raise
        REQUESTS.labels(result.mode,result.status).inc(); log.info('trace=%s mode=%s status=%s',trace,result.mode,result.status); return result
    except Exception:
        REQUESTS.labels(body.mode,'error').inc(); log.exception('workflow failure trace=%s',trace); raise HTTPException(503,{'message':'Shopping workflow unavailable','trace_id':trace})
    finally: DURATION.observe(time.monotonic()-started); slots.release()

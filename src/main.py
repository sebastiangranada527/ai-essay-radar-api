"""Rutas delgadas (controlador): reciben el pedido, llaman al servicio y traducen sus excepciones a 404, 409, 403 y 503.
Aquí no hay reglas del radar ni consultas a MongoDB. Vercel busca `app` en este archivo."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # src/ se importa por nombre, también en Vercel

import logging  # noqa: E402
import uuid  # noqa: E402
from functools import lru_cache  # noqa: E402
from pathlib import Path  # noqa: E402

from dotenv import load_dotenv  # noqa: E402
from fastapi import Depends, FastAPI, HTTPException, Request, Response  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import HTMLResponse, JSONResponse  # noqa: E402
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm  # noqa: E402
from pymongo.errors import PyMongoError  # noqa: E402

import settings  # noqa: E402
from auth import authenticate_user  # noqa: E402
from connection import DatabaseUnavailable, get_db  # noqa: E402
from vectors_client import VectorsClient, VectorsUnavailable  # noqa: E402
from decisions_repo import DecisionsRepo  # noqa: E402
from drafts_repo import DraftsRepo  # noqa: E402
from errors import BusinessRuleError, ForbiddenError, NotFoundError  # noqa: E402
from essays_repo import EssaysRepo  # noqa: E402
from evaluation import MockEvaluationProvider  # noqa: E402
from feeds import FixtureFeedClient, HttpFeedClient  # noqa: E402
from interests_repo import InterestsRepo  # noqa: E402
from processing_service import ProcessingService  # noqa: E402
from ranking_repo import RankingRepo  # noqa: E402
from ranking_service import RankingService  # noqa: E402
from reading_service import ReadingService  # noqa: E402
from runs_repo import RunsRepo  # noqa: E402
from schemas import (  # noqa: E402
    DraftOut, ErrorOut, FinalizedOut, IngestionIn, InterestIn, InterestOut, RankingOut, RatingIn, ReadingOut, RunOut,
    SourceIn, SourceOut, SourcePatch, TokenOut, TransitionIn, TransitionOut,
)
from security import TokenAbsent, TokenExpired, TokenInvalid, create_access_token, decode_token  # noqa: E402
from sources_repo import SourcesRepo  # noqa: E402
from sources_service import SourcesService  # noqa: E402
from users_repo import UsersRepo  # noqa: E402

load_dotenv()  # lee .env si existe; las variables que ya están en el entorno ganan
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("radar.api")

FIXTURE_DIR = Path(__file__).resolve().parent.parent / "data" / "fixture_feeds"

app = FastAPI(
    title="API del Radar de Ensayos",
    description="Port a Python del Radar de Ensayos: ingesta de feeds, ranking Top 20 (público), lectura y procesamiento. "
    "Quien tiene rol owner puede modificar; guest solo consulta.",
    version="2.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins(),
    allow_origin_regex=settings.allowed_origin_regex(),
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["X-Request-ID"],
)

bearer = OAuth2PasswordBearer(tokenUrl="token", auto_error=False)
UNAUTHORIZED = {"WWW-Authenticate": "Bearer"}


@app.middleware("http")
async def request_id(request: Request, call_next):
    """Cada petición lleva un id (cabecera X-Request-ID) para encontrarla en los registros."""
    rid = uuid.uuid4().hex[:12]
    response = await call_next(request)
    response.headers["X-Request-ID"] = rid
    return response


@lru_cache  # Singleton aproximado: un cliente de MongoDB por proceso. Si falla, no se guarda y se reintenta.
def _database():
    return get_db()


@lru_cache
def _feed_client():
    if (os.environ.get("FEED_MODE") or "http").lower() == "fixture":
        return FixtureFeedClient.from_directory(FIXTURE_DIR)
    return HttpFeedClient()


def get_users() -> UsersRepo:
    return UsersRepo(_database()["users"])


def get_sources_service() -> SourcesService:
    db = _database()
    return SourcesService(SourcesRepo(db["sources"]), EssaysRepo(db["essays"]), RunsRepo(db["ingestion_runs"]), _feed_client())


def get_ranking_service() -> RankingService:
    db = _database()
    return RankingService(EssaysRepo(db["essays"]), RankingRepo(db["ranking_runs"], db["ranking_snapshots"]),
                          InterestsRepo(db["interests"]), MockEvaluationProvider())


def get_reading_service() -> ReadingService:
    db = _database()
    return ReadingService(EssaysRepo(db["essays"]), RankingRepo(db["ranking_runs"], db["ranking_snapshots"]),
                          DecisionsRepo(db["decisions"]), InterestsRepo(db["interests"]))


def get_processing_service() -> ProcessingService:
    db = _database()
    return ProcessingService(EssaysRepo(db["essays"]), DraftsRepo(db["drafts"]), DecisionsRepo(db["decisions"]))


def current_user(token=Depends(bearer), users: UsersRepo = Depends(get_users)):
    """Autenticación: ¿quién eres? Ausente, inválido y vencido terminan aquí en 401."""
    try:
        payload = decode_token(token)
    except TokenAbsent:
        raise HTTPException(401, "Falta el token", headers=UNAUTHORIZED)
    except TokenExpired:
        raise HTTPException(401, "El token venció: inicia sesión de nuevo", headers=UNAUTHORIZED)
    except TokenInvalid:
        raise HTTPException(401, "Token inválido", headers=UNAUTHORIZED)
    user = users.get_by_email(payload["sub"])
    if user is None:
        raise HTTPException(401, "Token inválido", headers=UNAUTHORIZED)
    return {"email": user["email"], "role": user["role"]}  # el rol sale de la base, no del token


def require_owner(user=Depends(current_user)):
    """Autorización: ¿puedes modificar? Solo owner; guest consulta."""
    if user["role"] != "owner":
        raise ForbiddenError("Tu rol solo puede consultar")
    return user


@app.exception_handler(NotFoundError)
def not_found(request, exc):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(BusinessRuleError)
def rule_broken(request, exc):
    log.warning("regla rechazó la petición: %s %s", request.method, request.url.path)
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(ForbiddenError)
def forbidden(request, exc):
    return JSONResponse(status_code=403, content={"detail": str(exc)})


@app.exception_handler(DatabaseUnavailable)
@app.exception_handler(PyMongoError)
def database_down(request, exc):
    # al usuario, un mensaje genérico; al registro, el diagnóstico (nunca la URI ni la clave)
    detail = str(exc) if isinstance(exc, DatabaseUnavailable) else type(exc).__name__
    log.error("503 base no disponible: %s", detail)
    return JSONResponse(status_code=503, content={"detail": "El servicio no está disponible: intenta de nuevo en un momento"})


@app.exception_handler(VectorsUnavailable)
def vectors_down(request, exc):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


def get_vectors_client() -> VectorsClient:
    return VectorsClient()


NOT_FOUND = {404: {"model": ErrorOut, "description": "No existe"}}
CONFLICT = {409: {"model": ErrorOut, "description": "Datos válidos, pero una regla del radar los rechaza"}}
UNAUTH = {401: {"model": ErrorOut, "description": "Sin token, token inválido o vencido"}}
FORBIDDEN = {403: {"model": ErrorOut, "description": "Tu rol solo puede consultar"}}
WRITE = {**UNAUTH, **FORBIDDEN}


# --- operación y sesión ---------------------------------------------------------------------------------------------
APP_HTML = Path(__file__).parent / "static" / "app.html"


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def ui():
    return HTMLResponse(APP_HTML.read_text(encoding="utf-8"))


@app.get("/info", summary="Presentación", tags=["operación"])
def info():
    return {
        "api": "Radar de Ensayos",
        "interfaz": "/",
        "docs": "/docs",
        "health": "/health",
        "lista_publica": ["/ranking", "/sources"],
        "login": "POST /token",
    }


@app.get("/health", summary="¿Está encendida?", tags=["operación"])
def health():
    return {"status": "ok"}


@app.post("/token", response_model=TokenOut, responses=UNAUTH, summary="Iniciar sesión", tags=["sesión"])
def login(form: OAuth2PasswordRequestForm = Depends(), users: UsersRepo = Depends(get_users)):
    user = authenticate_user(users, form.username, form.password)
    if user is None:
        log.warning("inicio de sesión fallido")
        raise HTTPException(401, "Correo o clave incorrectos", headers=UNAUTHORIZED)
    return {"access_token": create_access_token(user["email"], user["role"]), "token_type": "bearer"}


# --- fuentes --------------------------------------------------------------------------------------------------------
@app.get("/sources", response_model=list[SourceOut], summary="Fuentes (feeds)", tags=["fuentes"])
def list_sources(service: SourcesService = Depends(get_sources_service)):
    return service.list_sources()


@app.post("/sources", status_code=201, response_model=SourceOut, responses={**WRITE, **CONFLICT},
          summary="Crear una fuente", tags=["fuentes"])
def create_source(data: SourceIn, user=Depends(require_owner), service: SourcesService = Depends(get_sources_service)):
    return service.create_source(data.model_dump())


@app.get("/sources/{source_id}", response_model=SourceOut, responses={**UNAUTH, **NOT_FOUND}, summary="Una fuente", tags=["fuentes"])
def get_source(source_id: str, user=Depends(current_user), service: SourcesService = Depends(get_sources_service)):
    return service.get_source(source_id)


@app.patch("/sources/{source_id}", response_model=SourceOut, responses={**WRITE, **NOT_FOUND, **CONFLICT},
           summary="Editar una fuente", tags=["fuentes"])
def update_source(source_id: str, data: SourcePatch, user=Depends(require_owner),
                  service: SourcesService = Depends(get_sources_service)):
    return service.update_source(source_id, data.model_dump(exclude_unset=True))


@app.delete("/sources/{source_id}", status_code=204, responses={**WRITE, **NOT_FOUND}, summary="Archivar una fuente", tags=["fuentes"])
def archive_source(source_id: str, user=Depends(require_owner), service: SourcesService = Depends(get_sources_service)):
    service.archive_source(source_id)
    return Response(status_code=204)


@app.post("/sources/{source_id}/pause", response_model=SourceOut, responses={**WRITE, **NOT_FOUND},
          summary="Pausar una fuente", tags=["fuentes"])
def pause_source(source_id: str, user=Depends(require_owner), service: SourcesService = Depends(get_sources_service)):
    return service.set_status(source_id, "paused")


@app.post("/sources/{source_id}/activate", response_model=SourceOut, responses={**WRITE, **NOT_FOUND},
          summary="Activar una fuente", tags=["fuentes"])
def activate_source(source_id: str, user=Depends(require_owner), service: SourcesService = Depends(get_sources_service)):
    return service.set_status(source_id, "active")


# --- ingesta y ranking ----------------------------------------------------------------------------------------------
@app.post("/ingestion/runs", status_code=201, response_model=RunOut, responses={**WRITE, **CONFLICT},
          summary="Sincronizar las fuentes activas", tags=["ingesta"])
def run_ingestion(data: IngestionIn | None = None, user=Depends(require_owner),
                  service: SourcesService = Depends(get_sources_service)):
    return service.run_ingestion(data.source_ids if data else None)


@app.get("/ingestion/runs", response_model=list[RunOut], responses=UNAUTH, summary="Últimas ingestas", tags=["ingesta"])
def list_ingestion_runs(user=Depends(current_user), service: SourcesService = Depends(get_sources_service)):
    return service.list_runs()


@app.get("/ranking", response_model=RankingOut, responses=NOT_FOUND, summary="El Top 20 vigente (público)", tags=["ranking"])
def current_ranking(service: RankingService = Depends(get_ranking_service)):
    return service.current_ranking()


@app.post("/ranking/runs", status_code=201, response_model=RunOut, responses={**WRITE, **CONFLICT},
          summary="Calcular el ranking", tags=["ranking"])
def run_ranking(user=Depends(require_owner), service: RankingService = Depends(get_ranking_service)):
    return service.run_ranking()


@app.get("/ranking/runs", response_model=list[RunOut], responses=UNAUTH, summary="Últimas corridas de ranking", tags=["ranking"])
def list_ranking_runs(user=Depends(current_user), service: RankingService = Depends(get_ranking_service)):
    return service.list_runs()


# --- lectura --------------------------------------------------------------------------------------------------------
@app.post("/essays/{essay_id}/transitions", response_model=TransitionOut, responses={**WRITE, **NOT_FOUND, **CONFLICT},
          summary="Cambiar el estado de lectura", tags=["lectura"])
def transition(essay_id: str, data: TransitionIn, user=Depends(require_owner),
               service: ReadingService = Depends(get_reading_service)):
    return service.transition(essay_id, data.action)


@app.post("/essays/{essay_id}/rating", status_code=204, responses={**WRITE, **NOT_FOUND, **CONFLICT},
          summary="Valorar un ensayo leído", tags=["lectura"])
def rate(essay_id: str, data: RatingIn, user=Depends(require_owner), service: ReadingService = Depends(get_reading_service)):
    service.rate(essay_id, data.rating, data.note)
    return Response(status_code=204)


@app.get("/reading", response_model=ReadingOut, responses=UNAUTH, summary="Tablero de lectura", tags=["lectura"])
def dashboard(user=Depends(current_user), service: ReadingService = Depends(get_reading_service)):
    return service.dashboard()


@app.get("/interests", response_model=list[InterestOut], responses=UNAUTH, summary="Temáticas", tags=["lectura"])
def list_interests(user=Depends(current_user), service: ReadingService = Depends(get_reading_service)):
    return service.list_interests()


@app.post("/interests", response_model=InterestOut, responses={**WRITE, **NOT_FOUND, **CONFLICT},
          summary="Crear o editar una temática", tags=["lectura"])
def save_interest(data: InterestIn, user=Depends(require_owner), service: ReadingService = Depends(get_reading_service)):
    return service.save_interest(data.model_dump())


# --- procesamiento --------------------------------------------------------------------------------------------------
@app.post("/essays/{essay_id}/draft", status_code=201, response_model=DraftOut, responses={**WRITE, **NOT_FOUND, **CONFLICT},
          summary="Generar el borrador de un ensayo leído", tags=["procesamiento"])
def create_draft(essay_id: str, user=Depends(require_owner), service: ProcessingService = Depends(get_processing_service)):
    return service.create_draft(essay_id)


@app.get("/essays/{essay_id}/draft", response_model=DraftOut, responses={**UNAUTH, **NOT_FOUND},
         summary="El borrador", tags=["procesamiento"])
def get_draft(essay_id: str, user=Depends(current_user), service: ProcessingService = Depends(get_processing_service)):
    return service.get_draft(essay_id)


@app.post("/essays/{essay_id}/draft/finalize", response_model=FinalizedOut, responses={**WRITE, **NOT_FOUND, **CONFLICT},
          summary="Finalizar el raw (markdown)", tags=["procesamiento"])
def finalize_draft(essay_id: str, user=Depends(require_owner), service: ProcessingService = Depends(get_processing_service)):
    return service.finalize(essay_id)


# --- relaciones entre ensayos (microservicio gRPC de vectores) --------------------------------------------------
VECTORS_DOWN = {503: {"model": ErrorOut, "description": "El microservicio de vectores no está disponible"}}


@app.post("/vectors/index", responses={**WRITE, **NOT_FOUND, **VECTORS_DOWN},
          summary="Indexar el Top en la base vectorial", tags=["relaciones"])
def index_top(_=Depends(require_owner), ranking: RankingService = Depends(get_ranking_service),
              vectors: VectorsClient = Depends(get_vectors_client)):
    return vectors.index(ranking.current_ranking()["entries"])


@app.get("/essays/{essay_id}/related", responses={**NOT_FOUND, **VECTORS_DOWN},
         summary="Ensayos relacionados (público)", tags=["relaciones"])
def related_essays(essay_id: str, k: int = 3, vectors: VectorsClient = Depends(get_vectors_client)):
    try:
        return vectors.related(essay_id, max(1, min(k, 10)))
    except LookupError as err:
        raise NotFoundError("Ese ensayo no está indexado: pulsa «Indexar Top».") from err


@app.get("/search", responses=VECTORS_DOWN, summary="Buscar en el Top por tema (público)", tags=["relaciones"])
def search_essays(q: str, k: int = 5, vectors: VectorsClient = Depends(get_vectors_client)):
    if not q.strip():
        raise BusinessRuleError("Escribe qué quieres buscar.")
    return vectors.search(q.strip()[:200], max(1, min(k, 10)))

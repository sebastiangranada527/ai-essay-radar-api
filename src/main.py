"""Rutas delgadas (controlador): reciben el pedido, llaman al servicio y traducen sus excepciones a 404, 409, 403 y 503.
Aquí no hay reglas del radar ni consultas a MongoDB. Vercel busca `app` en este archivo."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # src/ se importa por nombre, también en Vercel

import logging  # noqa: E402
import uuid  # noqa: E402
from functools import lru_cache  # noqa: E402

from dotenv import load_dotenv  # noqa: E402
from fastapi import Depends, FastAPI, HTTPException, Request, Response  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm  # noqa: E402
from pymongo.errors import PyMongoError  # noqa: E402

import settings  # noqa: E402
from auth import authenticate_user  # noqa: E402
from connection import DatabaseUnavailable, get_db  # noqa: E402
from errors import BusinessRuleError, ForbiddenError, NotFoundError  # noqa: E402
from essays_repo import EssaysRepo  # noqa: E402
from readings_repo import ReadingsRepo  # noqa: E402
from schemas import EssayOut, ErrorOut, ReadingIn, ReadingOut, TokenOut  # noqa: E402
from security import TokenAbsent, TokenExpired, TokenInvalid, create_access_token, decode_token  # noqa: E402
from service import RadarService  # noqa: E402
from users_repo import UsersRepo  # noqa: E402

load_dotenv()  # lee .env si existe; las variables que ya están en el entorno ganan
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("radar.api")

app = FastAPI(
    title="API del Radar de Ensayos",
    description="El Top 20 de ensayos (público) y las lecturas de cada persona (con sesión, POST /token). "
    "Máximo 2 lecturas profundas por persona al día; solo un ensayo efectivamente leído pasa a la wiki.",
    version="1.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins(),
    allow_origin_regex=settings.allowed_origin_regex(),
    allow_methods=["GET", "POST", "DELETE"],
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


def get_service() -> RadarService:
    db = _database()
    return RadarService(EssaysRepo(db["essays"]), ReadingsRepo(db["readings"]))


def get_users() -> UsersRepo:
    return UsersRepo(_database()["users"])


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


@app.exception_handler(NotFoundError)
def not_found(request, exc):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(BusinessRuleError)
def rule_broken(request, exc):
    log.warning("regla rechazó la petición: %s %s", request.method, request.scope.get("route").path)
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


NOT_FOUND = {404: {"model": ErrorOut, "description": "No existe"}}
CONFLICT = {409: {"model": ErrorOut, "description": "Datos válidos, pero una regla del radar los rechaza"}}
UNAUTH = {401: {"model": ErrorOut, "description": "Sin token, token inválido o vencido"}}
FORBIDDEN = {403: {"model": ErrorOut, "description": "Token válido, pero no es tuya"}}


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


@app.get("/essays", response_model=list[EssayOut], summary="El radar: Top 20 de hoy", tags=["radar"])
def list_essays(service: RadarService = Depends(get_service)):
    return service.list_radar()


@app.get("/essays/{slug}", response_model=EssayOut, responses=NOT_FOUND, summary="Un ensayo", tags=["radar"])
def read_essay(slug: str, service: RadarService = Depends(get_service)):
    return service.get_essay(slug)


@app.post("/readings", status_code=201, response_model=ReadingOut, responses={**UNAUTH, **NOT_FOUND, **CONFLICT},
          summary="Empezar a leer un ensayo", tags=["lecturas"])
def start_reading(data: ReadingIn, user=Depends(current_user), service: RadarService = Depends(get_service)):
    return service.start_reading(data, user)


@app.get("/readings", response_model=list[ReadingOut], responses=UNAUTH,
         summary="Mis lecturas (la curadora ve todas)", tags=["lecturas"])
def list_readings(user=Depends(current_user), service: RadarService = Depends(get_service)):
    return service.list_readings(user)


@app.get("/readings/{reading_id}", response_model=ReadingOut, responses={**UNAUTH, **FORBIDDEN, **NOT_FOUND},
         summary="Una lectura", tags=["lecturas"])
def read_reading(reading_id: str, user=Depends(current_user), service: RadarService = Depends(get_service)):
    return service.read_reading(reading_id, user)


@app.post("/readings/{reading_id}/finish", response_model=ReadingOut,
          responses={**UNAUTH, **FORBIDDEN, **NOT_FOUND, **CONFLICT}, summary="Marcar como leído", tags=["lecturas"])
def finish_reading(reading_id: str, user=Depends(current_user), service: RadarService = Depends(get_service)):
    return service.finish(reading_id, user)


@app.post("/readings/{reading_id}/promote", response_model=ReadingOut,
          responses={**UNAUTH, **FORBIDDEN, **NOT_FOUND, **CONFLICT}, summary="Pasar a la wiki", tags=["lecturas"])
def promote_reading(reading_id: str, user=Depends(current_user), service: RadarService = Depends(get_service)):
    return service.promote(reading_id, user)


@app.delete("/readings/{reading_id}", status_code=204, responses={**UNAUTH, **FORBIDDEN, **NOT_FOUND, **CONFLICT},
            summary="Cancelar una lectura", tags=["lecturas"])
def cancel_reading(reading_id: str, user=Depends(current_user), service: RadarService = Depends(get_service)):
    service.cancel(reading_id, user)
    return Response(status_code=204)

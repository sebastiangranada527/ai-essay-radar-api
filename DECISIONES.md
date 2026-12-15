# Decisiones

## Decisión: el tope de 2 lecturas profundas al día vive en una estrategia del dominio, no en la ruta ni en la base

- **Contexto:** el radar tiene dos tipos de lectura con reglas distintas: la profunda (2 por persona al día, y es la única
  que puede llegar a la wiki) y la rápida (5 al día, para decidir si un ensayo merece leerse a fondo). Necesitaba poner
  la regla en un lugar que se pudiera probar sin HTTP ni MongoDB y que no se llenara de `if kind == ...`.
- **Opciones que miré:**
  - **A.** Validar en la ruta (`main.py`) con un `if` por tipo.
  - **B.** Un índice o una consulta en MongoDB que impida la tercera.
  - **C.** Strategy: una clase por tipo (`DeepReading`, `SkimReading` en `src/policies.py`) y el servicio pide `policy_for(kind)`.
- **Decidí:** C. La ruta solo debe responder «¿el pedido tiene forma válida?» (422). La regla es del negocio y responde
  «¿se permite?» (409), así que va en el dominio. Con B la regla quedaría atada a MongoDB y no se podría probar con los
  dobles en memoria. Un tipo nuevo de lectura sería una clase más y una línea en `POLICIES`, más ampliar `kind` en
  `schemas.py`; `service.py` no cambia. Cambiar el tope de 2 a 3 no es una estrategia nueva: es `DeepReading.max_per_day`.
- **Patrón que descarté:** Singleton para las políticas. Ya hay una instancia compartida (`_database()` con `@lru_cache`)
  y las estrategias de `POLICIES` también son instancias únicas, pero eso no resuelve la variación entre tipos de lectura.
  Además, no guardan estado por petición, así que compartirlas es inofensivo.
- **Cómo lo compruebo:**
  ```bash
  python -m pytest tests/test_service.py::test_the_service_rejects_a_third_deep_reading_without_http   # sin HTTP ni base
  python -m pytest tests/test_http.py::test_full_task_login_201_201_409_then_cancel_204                # el mismo 409 por HTTP
  ```
  ```python
  # src/service.py
  policy_for(data.kind).check(self.readings.count_for(user["email"], data.kind, day))
  ```

## Decisión: si falta la base, responder 503 en lugar de `sys.exit`

- **Contexto:** el `connection.py` del curso termina el proceso (`sys.exit`) si falta `MONGO_URI` o MongoDB no responde.
  En Vercel eso mata la función y la petición sale como un error sin explicación.
- **Opciones que miré:** mantener `sys.exit`, o lanzar `DatabaseUnavailable` y traducirla en `main.py`.
- **Decidí:** la excepción. El usuario recibe un 503 con un mensaje genérico y el registro guarda el diagnóstico sin la URI.
  `/health` sigue respondiendo 200 porque no toca la base, y así se distingue «la función no arranca» de «no llega a Atlas».
- **Cómo lo compruebo:** `python -m pytest tests/test_http.py::test_a_missing_database_is_a_503_not_a_crash`

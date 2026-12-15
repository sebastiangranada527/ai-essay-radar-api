# Decisiones

## Decisión: la máquina de estados de lectura es una estrategia por acción, no un if/elif ni una restricción de la base

- **Contexto:** un ensayo pasa por `candidate → ranked → reading → read` (o `dismissed`, y `restored` lo devuelve a `candidate`).
  Cada acción tiene sus orígenes permitidos, su estado destino, un cambio de preferencia y si el ensayo sale del Top.
  Necesitaba que la regla se pudiera probar sin HTTP ni MongoDB y que agregar una acción no obligara a tocar un bloque enorme.
- **Opciones que miré:**
  - **A.** Un `if/elif` por acción dentro de `ReadingService.transition`.
  - **B.** Restricciones en la base (validación de esquema o actualizaciones condicionadas) que impidan la transición inválida.
  - **C.** Strategy: una clase por acción en `src/reading_rules.py` (`allowed_from`, `next_status`, `preference_delta`, `removes_from_ranking`)
    y un registro `ACTIONS`; el servicio pide `action_for(name)` y llama a `check(estado_actual)`.
- **Decidí:** C. La tabla de transiciones es dato, no control de flujo: una acción nueva es una clase y una línea en `ACTIONS`;
  el servicio no cambia. Con A la lógica crece en un solo método y mezcla reglas con efectos (decisión, interés, reemplazo en el Top).
  Con B la regla quedaría atada a MongoDB y las pruebas con repositorios en memoria no la verían. La base solo garantiza
  lo que le toca: el cambio de estado atómico (`set_status` con estado esperado), para que dos peticiones simultáneas no pasen ambas.
- **Cómo lo compruebo:**
  ```bash
  python -m pytest "tests/test_reading.py::test_every_other_status_is_a_409"                       # todo estado fuera de allowed_from da 409
  python -m pytest tests/test_http.py::test_full_reading_flow_over_http         # el mismo 409 por HTTP
  ```
  ```python
  # src/reading_service.py:50
  strategy.check(essay["status"])
  ```

## Decisión: el evaluador de ensayos va detrás de un puerto y se usa un proveedor simulado

- **Contexto:** el ranking necesita puntuar ensayos (mérito editorial, relevancia personal). En el proyecto original eso lo hace una IA
  de pago. Para un trabajo final necesito que corra sin claves ni costo y que las pruebas den siempre el mismo resultado.
- **Opciones que miré:**
  - **A.** Llamar a DeepSeek directamente desde `RankingService`.
  - **B.** Un puerto (`evaluate(stage, essay, interests)`) con `MockEvaluationProvider` como adaptador; el servicio lo recibe por constructor.
- **Decidí:** B. El servicio no sabe quién evalúa: `RankingService(essays, ranking, interests, provider, clock)`. El simulado deriva
  los puntajes de un hash sha256 del ensayo (port exacto del mock de TypeScript), así que es determinista y gratis; las pruebas
  comparan contra valores fijos. Descarté A porque ataría el ranking a una clave y a la red, haría las pruebas no deterministas y
  añadiría un costo por corrida; además un fallo del proveedor tumbaría el flujo. Un proveedor real sería otra clase con el mismo método
  y un cambio en `main.get_ranking_service`.
- **Cómo lo compruebo:**
  ```bash
  python -m pytest tests/test_evaluation.py::test_matches_the_typescript_mock_byte_for_byte
  python -m pytest tests/test_http.py::test_ranking_is_public_and_404_until_the_first_run
  ```
  ```python
  # src/main.py
  RankingService(..., InterestsRepo(db["interests"]), MockEvaluationProvider())
  ```

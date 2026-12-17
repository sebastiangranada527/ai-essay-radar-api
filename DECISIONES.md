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

## Decisión: relacionar ensayos con un microservicio gRPC de vectores (MVP)

- **Contexto:** en la presentación preliminar el profesor propuso relacionar los contenidos del Top 20 con una base vectorial
  servida por un microservicio gRPC. La API en Vercel no puede alojar un servidor gRPC (necesita HTTP/2 persistente) y la entrega era el mismo día.
- **Opciones que miré:**
  - **A.** Calcular similitudes dentro de la API FastAPI.
  - **B.** Un microservicio aparte (`vectors/`) con contrato `radar_vectors.proto` (`IndexEssays`, `RelatedEssays`, `SearchByText`),
    vectores en la colección `essay_vectors` de Atlas y dos puertos: `Embedder` y `VectorStore`.
  - **C.** Lo mismo que B pero con un modelo multilingüe (multilingual-e5-small) y Atlas Vector Search desde el primer día.
- **Decidí:** B. El contrato gRPC separa la búsqueda semántica del resto de la API y deja que crezca por su cuenta (otro lenguaje,
  otra máquina). El MVP usa `HashingEmbedder` (bolsa de palabras con hashing a 4096 dimensiones, sin descargas) y coseno sobre los
  vectores guardados en Atlas: con 20 ensayos basta y responde al instante. Descarté A porque mezcla responsabilidades y no ejercita
  gRPC; C queda como siguiente paso porque el modelo pesa ~470 MB y su despliegue (Cloud Run) no cabía en el tiempo. Cambiar a C es
  escribir otro `Embedder` y otro `VectorStore` con los mismos métodos.
- **Cómo lo compruebo:**
  ```bash
  python -m pytest tests/test_vectors.py          # servidor gRPC real en un puerto libre
  python vectors/server.py &                      # terminal 1
  python vectors/demo.py "ciencia y cerebro"      # terminal 2: indexa el Top publicado y consulta
  docker compose up -d --build api vectors && docker compose run --rm demo   # stack completo con descarga de textos
  ```
- **Ampliación:** el microservicio descarga el texto de cada ensayo del Top y lo indexa por fragmentos (solo vectores y
  extractos cortos), y todo el sistema corre con `docker compose`. Con feeds reales: 20 ensayos, 18 con texto completo.
- **Ampliación 2 (embeddings reales):** el puerto `Embedder` ganó dos adaptadores, Gemini (`gemini-embedding-001`, 768
  dimensiones) y Voyage (`voyage-4-lite`). Elegí Gemini por defecto porque su plan gratuito (100 textos por minuto) indexa
  el Top en ~2 minutos, mientras que Voyage sin tarjeta (3 peticiones y 10.000 tokens por minuto) no alcanza para un ensayo
  largo. Comprobado: «física cuántica» encuentra primero un ensayo en inglés sobre mecánica cuántica.
  `python -m pytest tests/test_vectors.py -k "gemini or voyage or embedder_choice"`

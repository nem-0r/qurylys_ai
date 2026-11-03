codex
Прочитал `CLAUDE.md`, security model и указанные модули, включая появившийся во время ревью chat-роутер. Файлы не изменял. Проверки выполнял в памяти с mock transport, без сети и изменения БД. Интеграционные гонки ниже установлены анализом кода, без воспроизведения на Postgres.

**Critical не выявлено. Ниже 23 замечания по убыванию риска.**

Метки: **Exposure** — обязательно исправить до внешнего доступа; для доверенного локального MVP допустимо временно. **Hosted** — исправить до включения платных провайдеров, даже локально. **Demo** — проблема надёжности уже локального MVP.

1. **High · Exposure — отсутствуют авторизация и границы доступа к проектам.**  
   [documents.py:47](/Users/a1/qurylys_ai/backend/src/qurylys/api/v1/documents.py:47), [jobs.py:50](/Users/a1/qurylys_ai/backend/src/qurylys/api/v1/jobs.py:50). Документы, файлы, поля, reviews и отмена jobs доступны по ID без проверки доступного пользователю проекта; проекты можно перечислить.  
   **Исправление:** добавить аутентификацию и общую проверку доступа к проекту через связь каждого объекта.

2. **High · Hosted/Exposure — произвольный `base_url` получает серверный API-ключ.**  
   [factory.py:33](/Users/a1/qurylys_ai/backend/src/qurylys/inference/factory.py:33), [openai_compat.py:77](/Users/a1/qurylys_ai/backend/src/qurylys/inference/openai_compat.py:77). `extra.base_url` разрешает POST во внутреннюю сеть или на сервер атакующего с `Authorization: Bearer …`. Research API принимает соответствующие параметры; выполнение зависит от подключения provider factory. Отправка синтетического ключа подтверждена mock transport.  
   **Исправление:** выбирать endpoint из серверного реестра, привязывать ключ к разрешённому origin и ограничивать исходящие соединения.

3. **High · Hosted — `is_hosted=false` отключает защиту платного endpoint.**  
   [factory.py:39](/Users/a1/qurylys_ai/backend/src/qurylys/inference/factory.py:39). Управляемый конфигурацией флаг заставляет guard пропустить opt-in, проверку цены и бюджет; вызов учитывается как бесплатный. Подтверждено при `hosted_llm_enabled=False` и нулевом бюджете.  
   **Исправление:** определять hosted-классификацию серверной конфигурацией endpoint, запретив клиентское переопределение.

4. **High · Hosted — `extra_body` подменяет параметры после расчёта бюджета.**  
   [openai_compat.py:116](/Users/a1/qurylys_ai/backend/src/qurylys/inference/openai_compat.py:116). Можно переопределить `model`, `max_tokens`, `messages`; резерв и цена остаются от исходной конфигурации. Проверка отправила `max_tokens=10000` вместо `1`, превысив cap одним вызовом.  
   **Исправление:** разрешать только безопасный allowlist дополнительных параметров и резервировать стоимость окончательного запроса.

5. **High · Hosted — резервирование бюджета не общее между guard.**  
   [budget.py:60](/Users/a1/qurylys_ai/backend/src/qurylys/inference/budget.py:60), [chat.py:118](/Users/a1/qurylys_ai/backend/src/qurylys/api/v1/chat.py:118). Lock и reservations принадлежат экземпляру; chat создаёт новый guard на запрос. Два экземпляра одновременно потратили `0.002` при cap `0.0011`. Разные процессы также независимы.  
   **Исправление:** атомарно резервировать бюджет в Postgres перед отправкой запроса.

6. **High · Hosted — потенциально оплаченные неуспешные вызовы считаются бесплатными.**  
   [budget.py:120](/Users/a1/qurylys_ai/backend/src/qurylys/inference/budget.py:120). После timeout или ошибки разбора ответа резерв освобождается без списания; провайдер уже мог выполнить генерацию. Три timeout-вызова оставили расход равным нулю.  
   **Исправление:** сохранять консервативное списание для запросов с неизвестным результатом до сверки с провайдером.

7. **High · Demo/Exposure — PDF bombs не ограничены жёстким временем и памятью.**  
   [documents/service.py:46](/Users/a1/qurylys_ai/backend/src/qurylys/documents/service.py:46), [pdf.py:220](/Users/a1/qurylys_ai/backend/src/qurylys/document_processing/pdf.py:220), [celery_app.py:25](/Users/a1/qurylys_ai/backend/src/qurylys/jobs/celery_app.py:25). Upload разбирает PDF внутри API. Worker проверяет deadline между страницами, а span-limit применяется после `get_text()`. Один сложный compressed stream может исчерпать память раньше проверок. Настроенный `solo` pool не обеспечивает заявленные Celery hard/soft time limits.  
   **Исправление:** выполнять весь native PDF parsing в убиваемом дочернем процессе с лимитами памяти, CPU и wall-clock.

8. **High · Exposure — короткая decimal-коррекция вызывает огромную аллокацию.**  
   [review.py:25](/Users/a1/qurylys_ai/backend/src/qurylys/documents/review.py:25). Строка вроде `1e1000000000` проходит ограничение длины и проверку finite, затем `format(number, "f")` разворачивает её в гигантскую строку. Безопасный пример `1e100000` дал 100 001 символ.  
   **Исправление:** ограничить exponent, precision и диапазон значения до форматирования.

9. **High · Exposure — нет общего ограничения потребления ресурсов.**  
   [upload_limit.py:32](/Users/a1/qurylys_ai/backend/src/qurylys/api/upload_limit.py:32), [research.py:73](/Users/a1/qurylys_ai/backend/src/qurylys/api/v1/research.py:73), [chat.py:95](/Users/a1/qurylys_ai/backend/src/qurylys/api/v1/chat.py:95). Лимит upload защищает один запрос, но не суммарное хранилище и очередь; JSON-body research не ограничен этим middleware. Поток уникальных PDF, experiments или chat-запросов расходует диск, RAM и workers.  
   **Исправление:** установить общий body limit, квоты хранения/очереди, rate limits и ограничение одновременных тяжёлых операций.

10. **High · Hosted/Demo — resume research допускает повтор активного платного вызова.**  
    [research.py:283](/Users/a1/qurylys_ai/backend/src/qurylys/api/v1/research.py:283), [experiments.py:266](/Users/a1/qurylys_ai/backend/src/qurylys/research/experiments.py:266). Resume разрешён для `in_progress` и возвращает все `started` calls в `pending` без ожидания lease. Новый worker повторяет ещё выполняющийся запрос; старый результат тоже не защищён generation token.  
    **Исправление:** восстанавливать только просроченные claims и проверять уникальный токен владельца при finish.

11. **Medium · Exposure — необработанные исключения попадают в API и логи.**  
    [jobs/service.py:324](/Users/a1/qurylys_ai/backend/src/qurylys/jobs/service.py:324), [jobs.py:29](/Users/a1/qurylys_ai/backend/src/qurylys/api/v1/jobs.py:29), [openai_compat.py:192](/Users/a1/qurylys_ai/backend/src/qurylys/inference/openai_compat.py:192). SQLAlchemy exception может содержать SQL-параметры с текстом документа; provider error сохраняет первые 300 символов ответа, которые могут содержать отражённый prompt или секрет.  
    **Исправление:** возвращать безопасные коды ошибок, редактировать диагностические данные и скрывать SQL-параметры.

12. **Medium · Demo/Exposure — восстановление jobs не запланировано автоматически.**  
    [documents/service.py:249](/Users/a1/qurylys_ai/backend/src/qurylys/documents/service.py:249), [jobs/tasks.py:35](/Users/a1/qurylys_ai/backend/src/qurylys/jobs/tasks.py:35). Ошибка enqueue подавляется с расчётом на sweeper, но встроенного beat schedule нет. Без отдельно настроенного cron задача остаётся `QUEUED`; погибший worker оставляет `PROCESSING`.  
    **Исправление:** включить проверяемый периодический recovery-процесс либо transactional outbox с обязательным dispatcher.

13. **Medium · Demo — любой `IntegrityError` ошибочно считается duplicate delivery.**  
    [jobs/service.py:317](/Users/a1/qurylys_ai/backend/src/qurylys/jobs/service.py:317). Нарушение FK, CHECK или другого unique constraint возвращает `SKIPPED`, оставляя job в `PROCESSING` вместо явного failure.  
    **Исправление:** подавлять только ожидаемый constraint дубля extraction run; остальные ошибки завершать как persistence failure.

14. **Medium · Demo/Exposure — конкурентный upload нарушает idempotency-контракт.**  
    [documents/service.py:195](/Users/a1/qurylys_ai/backend/src/qurylys/documents/service.py:195), [documents/service.py:223](/Users/a1/qurylys_ai/backend/src/qurylys/documents/service.py:223). Два одинаковых upload проходят предварительный lookup; проигравший получает unique violation уже на `flush()`, вне обработчика `IntegrityError`. Получается 500 вместо replay/контролируемого конфликта.  
    **Исправление:** охватить обработчиком весь flush/commit и сначала проверять idempotency replay победителя.

15. **Medium · Demo/Exposure — sweeper работает с устаревшими claims без блокировки и fencing.**  
    [jobs/service.py:370](/Users/a1/qurylys_ai/backend/src/qurylys/jobs/service.py:370). Два sweeper могут выбрать одну expired attempt; запоздавший способен перевести уже заново claimed job в `RETRYING`. Также sweeper и finish берут блокировки attempt/job в разном порядке, создавая риск deadlock.  
    **Исправление:** блокировать job первым через `FOR UPDATE SKIP LOCKED` и повторно проверять текущую attempt и lease.

16. **Medium · Demo — cancel проверяется только после полного pipeline и может быть пропущен.**  
    [jobs/service.py:290](/Users/a1/qurylys_ai/backend/src/qurylys/jobs/service.py:290), [jobs/service.py:215](/Users/a1/qurylys_ai/backend/src/qurylys/jobs/service.py:215). OCR не проверяет флаг на границах стадий. Кроме того, job загружен до row lock, а `_lock_job()` не обновляет ORM-объект: конкурентный cancel может завершиться статусом `COMPLETED`.  
    **Исправление:** проверять отмену между стадиями/страницами и перечитывать флаг после блокировки перед finish.

17. **Medium · Exposure — непагинированные histories растут без ограничения.**  
    [documents.py:193](/Users/a1/qurylys_ai/backend/src/qurylys/api/v1/documents.py:193), [documents.py:305](/Users/a1/qurylys_ai/backend/src/qurylys/api/v1/documents.py:305). `/jobs` возвращает всю историю с двумя дополнительными запросами на job; `/fields` включает все reviews. Повторные reprocess/review делают чтение всё дороже.  
    **Исправление:** пагинировать histories, отдельно отдавать latest review и агрегировать job metadata одним запросом.

18. **Medium · Exposure — общий timeout chat не является жёстким deadline.**  
    [chat.py:131](/Users/a1/qurylys_ai/backend/src/qurylys/api/v1/chat.py:131), [agents/runner.py:87](/Users/a1/qurylys_ai/backend/src/qurylys/agents/runner.py:87). Время проверяется перед итерацией; текущий model call и последовательность tools могут выйти за общий бюджет. Загрузка/исполнение embedder также не прерываются этим deadline.  
    **Исправление:** передавать остаток общего deadline всем операциям и изолировать непрерываемое вычисление.

19. **Medium · Demo — стандартный Celery worker не инициализирует research provider factory.**  
    [research/tasks.py:17](/Users/a1/qurylys_ai/backend/src/qurylys/research/tasks.py:17), [research/tasks.py:35](/Users/a1/qurylys_ai/backend/src/qurylys/research/tasks.py:35). Factory по умолчанию `None`; регистрация находится в CLI, а обычный worker её не вызывает. API отвечает 202, task падает до выполнения run.  
    **Исправление:** регистрировать factory при старте каждого worker и проверять её готовность.

20. **Medium · Demo — partial processing искажает реальное число страниц.**  
    [jobs/service.py:189](/Users/a1/qurylys_ai/backend/src/qurylys/jobs/service.py:189). Для PDF на 1000 страниц после обработки первых 500 `document.page_count` становится 500; ошибки отдельных страниц также уменьшают значение.  
    **Исправление:** сохранять реальный `inspection.page_count`, отдельно учитывать обработанные страницы.

21. **Medium · допустимо только при приватных каталогах — оригиналы получают world-readable permissions.**  
    [storage/local.py:76](/Users/a1/qurylys_ai/backend/src/qurylys/storage/local.py:76). `chmod(0444)` расширяет исходные права tempfile `0600`; при доступных родительских каталогах документы читаются другими OS-пользователями.  
    **Исправление:** использовать `0400` для оригиналов и `0700` для каталогов хранения. Для строго одного OS-пользователя риск можно принять временно.

22. **Low · локальный компромисс — readiness возвращает HTTP 200 при недоступной БД.**  
    [main.py:51](/Users/a1/qurylys_ai/backend/src/qurylys/api/main.py:51). Probe по status code продолжает направлять трафик на неготовый backend.  
    **Исправление:** возвращать 503 для degraded readiness; исправить перед использованием автоматических health checks.

23. **Low · локальный компромисс — credentials в URL не скрыты из `Settings.__repr__`.**  
    [config.py:26](/Users/a1/qurylys_ai/backend/src/qurylys/core/config.py:26). `database_url` и `redis_url` — обычные строки: диагностическое логирование settings раскрывает реальные пароли. Фактического такого логирования в просмотренном коде не нашёл.  
    **Исправление:** скрыть поля из repr и маскировать credentials при диагностической сериализации.

Прямого traversal через пользовательский filename, SQL injection и shell injection в Tesseract не обнаружил. UUID storage keys, проверки компонентов пути и вызов subprocess списком аргументов работают в пользу защиты. CORS по умолчанию ограничен конкретным localhost origin. Chunked upload учитывается middleware и повторно ограничивается при staging; отсутствие проверки заявленного MIME само по себе обхода не даёт — проверяются magic bytes и открытие PDF. ZIP не распаковываются. Связи `field → document` и явно заданного `run → document` проверяются; отсутствует именно авторизация доступа к проекту.

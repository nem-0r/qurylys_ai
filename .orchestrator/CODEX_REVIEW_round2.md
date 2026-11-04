codex
Найдено **19 замечаний: 2 blocking, 16 should-fix, 1 nit**. Файлы не изменял. **105 выбранных unit-тестов прошли**. Ошибки locating, очистки разделителей, освобождения резерва и fork-lock воспроизведены в памяти; DB-гонки проверены статически, без изменения БД. Повторные замечания ниже относятся к неполным исправлениям.

1. **blocking — гонка между списанием и резервированием.** [research/ledger.py:83](/Users/a1/qurylys_ai/backend/src/qurylys/research/ledger.py:83)  
   При cap=$1 процесс A читает spend=0; B записывает оплаченный $1 и освобождает резерв; A затем читает reserved=0 и разрешает ещё $1. Advisory lock защищает только `reserve()`.  
   **Исправление:** считать ledger и reservations одним SQL-запросом в одном snapshot либо сериализовать settlement тем же lock.

2. **blocking — production research не использует DB-резервы.** [research/providers.py:126](/Users/a1/qurylys_ai/backend/src/qurylys/research/providers.py:126)  
   `SpendOnlyLedger` скрывает `reserve/release`; `BudgetGuard` использует процессный fallback. Два research-worker могут одновременно потратить один остаток бюджета.  
   **Исправление:** передавать долговременный резерв через research-адаптер и удерживать его до commit результата runner.

3. **should-fix — оплачиваемые research-ошибки остаются бесплатными.** [research/providers.py:65](/Users/a1/qurylys_ai/backend/src/qurylys/research/providers.py:65), [research/runner.py:300](/Users/a1/qurylys_ai/backend/src/qurylys/research/runner.py:300)  
   При `possibly_billed=True` guard формирует консервативное списание, но `SpendOnlyLedger.record()` его выбрасывает; runner записывает failure без стоимости. Повторные read timeout обходят cap.  
   **Исправление:** переносить рассчитанную guard стоимость в атомарную запись попытки runner.

4. **should-fix — резерв освобождается даже при потере ledger-записи.** [inference/budget.py:185](/Users/a1/qurylys_ai/backend/src/qurylys/inference/budget.py:185)  
   Провайдер успешно выполнил платный запрос; `record()` завершился ошибкой, а последующий `release()` прошёл. Ни расхода, ни резерва больше нет. Воспроизведено.  
   **Исправление:** атомарно сохранять списание и закрывать резерв; при ошибке сохранения оставлять hold.

5. **should-fix — expiry забывает потенциально оплаченные вызовы.** [research/ledger.py:95](/Users/a1/qurylys_ai/backend/src/qurylys/research/ledger.py:95)  
   Worker погиб после отправки платного запроса, но до ledger commit. Через 1900 секунд hold игнорируется, стоимость исчезает навсегда; reservation не содержит связи с попыткой для сверки.  
   **Исправление:** сохранять идентификатор попытки и консервативно учитывать неопределённые расходы до reconciliation.

6. **should-fix — часть числа становится located-доказательством.** [extraction/llm/locate.py:249](/Users/a1/qurylys_ai/backend/src/qurylys/extraction/llm/locate.py:249)  
   Текст `1 250 000 тенге`, ответ модели `"250"` → `250.00`, evidence=`250`, статус located. Ошибочная сумма избегает `llm.unlocated`. Воспроизведено.  
   **Исправление:** убрать подстрочный fallback для decimal и требовать совпадение полного числового токена.

7. **should-fix — LLM-fallback снова теряет множители суммы.** [extraction/llm/locate.py:204](/Users/a1/qurylys_ai/backend/src/qurylys/extraction/llm/locate.py:204)  
   Для пропущенной правилами метки `Вознаграждение: 1,5 млн тенге` ответ `"1.5"` сохраняется как located `1.50`. Воспроизведено; исправление deterministic rules этот путь не покрывает.  
   **Исправление:** разбирать сумму вместе с множителем детерминированно и отклонять совпадение только с мантиссой.

8. **should-fix — freeze блокирует dataset слишком поздно.** [research/dataset.py:593](/Users/a1/qurylys_ai/backend/src/qurylys/research/dataset.py:593)  
   После validation/hash другая транзакция меняет variant и commits; freeze затем сохраняет старый digest для новых данных. `FOR SHARE` в child-trigger не защищает уже выполненные чтения freezer.  
   **Исправление:** брать dataset `FOR UPDATE` перед validation и вычислением hash.

9. **should-fix — перепривязка родителя обходит новую freeze-блокировку.** [0005_integrity_budget_followups.py:67](/Users/a1/qurylys_ai/backend/alembic/versions/0005_integrity_budget_followups.py:67)  
   T1 меняет variant и удерживает SHARE dataset A; T2 переносит его sample в draft B; B замораживается; T1 commits изменение уже внутри frozen B. Родительский sample не заблокирован.  
   **Исправление:** блокировать OLD/NEW sample-родителей перед определением datasets и удерживать блокировки до commit.

10. **should-fix — очистка разделителей допускает их восстановление.** [extraction/llm/prompt.py:63](/Users/a1/qurylys_ai/backend/src/qurylys/extraction/llm/prompt.py:63)  
    `DOCUMEDOCUMENT>>>NT>>>` после `_clean()` превращается в настоящий `DOCUMENT>>>`; инструкции документа оказываются за заявленной границей. Воспроизведено, включая восстановление открывающего разделителя.  
    **Исправление:** использовать разделитель, гарантированно отсутствующий во входе, либо экранирование без повторного образования разделителей.

11. **should-fix — допустимый LLM-decimal ломает сохранение всего результата.** [extraction/llm/locate.py:115](/Users/a1/qurylys_ai/backend/src/qurylys/extraction/llm/locate.py:115), [db/models.py:300](/Users/a1/qurylys_ai/backend/src/qurylys/db/models.py:300)  
    `"99999999999999999"` проходит проверку, но не помещается в `Numeric(20,4)`. Persistence transaction откатывается вместе с корректными rule-полями.  
    **Исправление:** проверять допустимый диапазон и scale до создания `LlmField`, отклоняя только проблемное поле.

12. **should-fix — исходный ответ extraction-модели теряется.** [extraction/llm/stage.py:62](/Users/a1/qurylys_ai/backend/src/qurylys/extraction/llm/stage.py:62), [jobs/service.py:128](/Users/a1/qurylys_ai/backend/src/qurylys/jobs/service.py:128)  
    После успешного fallback остаются адаптированные значения; `raw_text`, точные параметры и `ExtractionRun.raw_output` не сохраняются. Ошибочный ответ невозможно восстановить для аудита.  
    **Исправление:** провести исходный ответ и invocation metadata через `PipelineOutput` в сохраняемый extraction run.

13. **should-fix — `llm.unlocated` отсутствует для обычного upload без типа.** [validation/service.py:190](/Users/a1/qurylys_ai/backend/src/qurylys/validation/service.py:190)  
    Upload без `doc_type` получает `unknown`; reprocess допускает LLM и сохраняет unlocated-поля, но validation исключает документ целиком. Обязательного предупреждения нет.  
    **Исправление:** проверять unlocated LLM-поля независимо от типа документа.

14. **should-fix — записанный model digest не проверяется при вызове.** [research/invocation.py:90](/Users/a1/qurylys_ai/backend/src/qurylys/research/invocation.py:90)  
    Freeze принимает Ollama digest, но invocation передаёт только mutable `model_id`; после перепривязки тега runner вызовет другие веса при прежнем freeze. Аналогично `model_version` не меняет отправляемый hosted ID.  
    **Исправление:** проверять фактический digest перед вызовами и отправлять конкретный hosted snapshot ID.

15. **should-fix — неожиданный выход pipeline-лидера оставляет потомков.** [jobs/isolation.py:287](/Users/a1/qurylys_ai/backend/src/qurylys/jobs/isolation.py:287)  
    Если Python-child погибает во время Tesseract, supervisor обрабатывает return code без убийства оставшейся process group. OCR продолжает работу без прежнего wall-supervisor.  
    **Исправление:** очищать process group также после неожиданного завершения её лидера.

16. **should-fix — смерть родителя снимает wall-limit inspect-worker.** [jobs/inspect_worker.py:84](/Users/a1/qurylys_ai/backend/src/qurylys/jobs/inspect_worker.py:84)  
    Если API убит во время зависшего native parsing, worker не читает stdin EOF до возврата из `inspect()`. Родительский deadline исчезает; CPU-limit не остановит блокировку без расхода CPU.  
    **Исправление:** добавить независимый task alarm и завершение worker при смерти родителя.

17. **should-fix — fork-защита выполняется после потенциально навсегда занятого lock.** [jobs/isolation.py:410](/Users/a1/qurylys_ai/backend/src/qurylys/jobs/isolation.py:410)  
    Fork во время удержания `_pool_lock` оставляет ребёнку locked-копию без владельца. Проверка `_pool_pid` недостижима; освобождение lock родителем не помогает. Воспроизведено.  
    **Исправление:** через `os.register_at_fork` пересоздавать lock и сбрасывать унаследованное состояние пула.

18. **should-fix — chat deadline освобождает слот, оставляя вычисление работающим.** [agents/runner.py:88](/Users/a1/qurylys_ai/backend/src/qurylys/agents/runner.py:88)  
    Зависший embedding/tool переживает timeout: HTTP-запрос освобождает concurrency slot и закрывает request-scoped DB session, а executor-thread продолжает работу. Повторные запросы накапливают такие потоки.  
    **Исправление:** изолировать непрерываемые операции и сохранять владение слотом/сессией до фактического завершения worker.

19. **nit — idle TTL фактически не завершает простаивающие workers.** [jobs/isolation.py:415](/Users/a1/qurylys_ai/backend/src/qurylys/jobs/isolation.py:415)  
    После последнего upload workers могут жить неограниченно: TTL проверяется только при следующем `_acquire_worker()`, вопреки заявленному expiry через 120 секунд.  
    **Исправление:** добавить idle-timeout в worker или периодический reaper.

В **hybrid retrieval, tokenizer и фильтрации проекта** новых серьёзных дефектов не нашёл. **Rules-win** соблюдён. В механизмах **переноса статусов findings и project-lock для PATCH/review correction**, а также в **0006 CHECK/downgrade** дополнительных серьёзных замечаний не обнаружил.

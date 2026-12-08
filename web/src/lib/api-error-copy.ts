import type { Problem } from "./api/client";
import type { Locale } from "./locale-store";

type LocalizedProblem = Problem & { code?: string };
type Pair = readonly [string, string];
const messages: Record<string, Pair> = {
  "corrupt-pdf": ["Не удалось прочитать PDF. Проверьте, что файл не повреждён.", "PDF файлын оқу мүмкін болмады. Файлдың бүлінбегенін тексеріңіз."],
  "encrypted-pdf": ["PDF защищён паролем. Загрузите копию без пароля.", "PDF құпиясөзбен қорғалған. Құпиясөзсіз көшірмесін жүктеңіз."],
  duplicate: ["Этот документ уже загружен в проект.", "Бұл құжат жобаға жүктелген."],
  "unsupported-format": ["Выберите файл в формате PDF.", "PDF форматындағы файлды таңдаңыз."],
  "too-large": ["Файл превышает допустимый размер.", "Файл өлшемі рұқсат етілген шектен асады."],
  "validation-error": ["Проверьте введённые данные и повторите запрос.", "Енгізілген деректерді тексеріп, сұрауды қайталаңыз."],
  "finding-conflict": ["Замечание изменилось. Обновите данные перед повторным решением.", "Ескерту өзгерді. Қайта шешім қабылдау алдында деректерді жаңартыңыз."],
  "finding-superseded": ["Замечание относится к предыдущей проверке. Обновите список замечаний.", "Ескерту алдыңғы тексеруге жатады. Ескертулер тізімін жаңартыңыз."],
  "review-conflict": ["Поле уже изменилось. Обновите данные перед повторным решением.", "Өріс өзгерді. Қайта шешім қабылдау алдында деректерді жаңартыңыз."],
  "job-active": ["Документ уже обрабатывается. Дождитесь завершения.", "Құжат өңделуде. Аяқталуын күтіңіз."],
  "job-terminal": ["Обработка уже завершена. Обновите данные.", "Өңдеу аяқталды. Деректерді жаңартыңыз."],
  "idempotency-in-progress": ["Этот запрос ещё выполняется. Повторите попытку немного позже.", "Бұл сұрау әлі орындалуда. Сәл кейінірек қайталаңыз."],
  "idempotency-key-mismatch": ["Файл или параметры изменились. Выберите файл заново.", "Файл немесе параметрлер өзгерді. Файлды қайта таңдаңыз."],
  "no-change": ["Новое значение совпадает с текущим.", "Жаңа мән ағымдағы мәнмен бірдей."],
  "quota-exceeded": ["Достигнут лимит проекта. Проверьте доступную квоту.", "Жоба шегіне жетті. Қолжетімді квотаны тексеріңіз."],
  "budget-exceeded": ["Достигнут лимит расходов на модель.", "Модель шығындарының шегіне жетті."],
  "model-not-configured": ["Модель не настроена. Проверьте настройки сервера.", "Модель бапталмаған. Сервер баптауларын тексеріңіз."],
  "model-unavailable": ["Модель временно недоступна. Повторите попытку позже.", "Модель уақытша қолжетімсіз. Кейінірек қайталаңыз."],
  "storage-unavailable": ["Хранилище временно недоступно. Повторите попытку позже.", "Сақтау орны уақытша қолжетімсіз. Кейінірек қайталаңыз."],
  "file-missing": ["Оригинал файла недоступен. Обратитесь к администратору.", "Файлдың түпнұсқасы қолжетімсіз. Әкімшіге хабарласыңыз."],
  "review-in-progress": ["Сессия уже выполняет другой запрос. Дождитесь завершения.", "Сессия басқа сұрауды орындауда. Аяқталуын күтіңіз."],
  "review-start-failed": ["Не удалось начать сессию. Повторите попытку.", "Сессияны бастау мүмкін болмады. Қайталап көріңіз."],
  "not-pending": ["Это решение больше не ожидается. Обновите сессию.", "Бұл шешім енді күтілмейді. Сессияны жаңартыңыз."],
  "not-stalled": ["Сессию сейчас нельзя восстановить. Обновите её состояние.", "Сессияны қазір қалпына келтіру мүмкін емес. Күйін жаңартыңыз."],
};
const codes: Record<string, string> = {
  E_CORRUPT_PDF: "corrupt-pdf", E_ENCRYPTED: "encrypted-pdf", E_ENCRYPTED_PDF: "encrypted-pdf",
  E_DUPLICATE: "duplicate", E_UNSUPPORTED_FORMAT: "unsupported-format", E_TOO_LARGE: "too-large",
  E_JOB_ACTIVE: "job-active", E_TERMINAL: "job-terminal", E_IDEMPOTENCY_IN_PROGRESS: "idempotency-in-progress",
  E_QUOTA: "quota-exceeded", E_STORAGE: "storage-unavailable", E_INTEGRITY: "file-missing",
};
const statusMessages: Record<number, Pair> = {
  400: messages["validation-error"],
  401: ["Требуется доступ к API.", "API-ге кіру қажет."],
  403: ["Недостаточно прав для этого действия.", "Бұл әрекетке құқық жеткіліксіз."],
  404: ["Запрошенные данные не найдены. Проверьте ссылку и выбранный проект.", "Сұралған деректер табылмады. Сілтемені және таңдалған жобаны тексеріңіз."],
  409: ["Данные изменились или действие уже выполняется. Обновите данные.", "Деректер өзгерді немесе әрекет орындалуда. Деректерді жаңартыңыз."],
  413: messages["too-large"], 415: messages["unsupported-format"], 422: messages["validation-error"],
  429: ["Достигнут лимит запросов. Повторите попытку позже.", "Сұраулар шегіне жетті. Кейінірек қайталаңыз."],
};
const fallback: Pair = ["Не удалось выполнить запрос. Повторите попытку позже.", "Сұрауды орындау мүмкін болмады. Кейінірек қайталаңыз."];
const fields: Record<string, Pair> = {
  name: ["Название", "Атауы"], description: ["Описание", "Сипаттама"], value: ["Значение", "Мән"],
  corrected_value: ["Исправленное значение", "Түзетілген мән"], reason_code: ["Причина", "Себеп"],
  project_id: ["Проект", "Жоба"], document_id: ["Документ", "Құжат"], comment: ["Комментарий", "Пікір"],
};
/** Interpret stable protocol identifiers; never put arbitrary server exception text in the UI. */
export function apiErrorCopy(problem: LocalizedProblem | undefined, locale: Locale): string {
  const index = locale === "kk" ? 1 : 0;
  const slug = problem?.type?.split(/[/:]/).pop() ?? "";
  const key = (problem?.code && codes[problem.code]) || slug;
  return (messages[key] ?? statusMessages[problem?.status ?? 0] ?? fallback)[index];
}
export function apiValidationCopy(error: NonNullable<Problem["errors"]>[number], locale: Locale): string {
  const index = locale === "kk" ? 1 : 0;
  const name = "loc" in error && Array.isArray(error.loc) ? error.loc.at(-1) : undefined;
  const field = fields[name ?? ""] ?? ["Поле запроса", "Сұрау өрісі"];
  return `${field[index]}: ${locale === "kk" ? "мәнін тексеріңіз." : "проверьте значение."}`;
}

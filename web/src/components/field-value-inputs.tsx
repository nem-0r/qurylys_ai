"use client";
import { useState } from "react";
import { durationUnits, parseDeadline, parseParty } from "@/lib/field-values";
import { ru } from "@/lib/i18n";

/** Reviews accept strings, including JSON-encoded structured values. */
export function correctionValue(data: FormData): string {
  const text = (key: string) => String(data.get(key) ?? "").trim();
  switch (text("structure")) {
    case "party":
      return JSON.stringify({ legal_form: text("legal_form"), name: text("party_name") });
    case "duration":
      return JSON.stringify({ kind: "duration", amount: Number(text("amount")), unit: text("unit") });
    case "date":
      return JSON.stringify({ kind: "date", date: text("date") });
    default:
      return text("value");
  }
}

export function FieldValueInputs({ type, value }: { type: string; value: string | null }) {
  const deadline = parseDeadline(value);
  const party = parseParty(value);
  const [kind, setKind] = useState(deadline?.kind ?? "duration");
  // Unknown shapes remain editable verbatim so opening a dialog never discards data.
  if (type === "deadline" && (deadline || value === null)) {
    return <>
      <label>Вид срока
        <select value={kind} onChange={(e) => setKind(e.target.value as "duration" | "date")}>
          <option value="duration">Продолжительность</option>
          <option value="date">Дата завершения</option>
        </select>
      </label>
      <input type="hidden" name="structure" value={kind} />
      {kind === "duration" ? <>
        <label>Количество
          <input name="amount" type="number" min="0" max={Number.MAX_SAFE_INTEGER} step="1" required defaultValue={deadline?.kind === "duration" ? deadline.amount : ""} />
        </label>
        <label>Единица срока
          <select name="unit" defaultValue={deadline?.kind === "duration" ? deadline.unit : "calendar_day"}>
            {Object.entries(durationUnits).map(([unit, forms]) => <option key={unit} value={unit}>{forms[2]}</option>)}
          </select>
        </label>
      </> : <label>Дата завершения
        <input name="date" type="date" min="0001-01-01" max="9999-12-31" required defaultValue={deadline?.kind === "date" ? deadline.date : ""} />
      </label>}
    </>;
  }
  if (type === "party" && (party || value === null)) {
    const forms = [...new Set(["ЖШС", "ТОО", "ООО", "АО", "АҚ", "ИП", "ЖК", "ГУ", "КГУ", "ГКП", "РГП", ...(party ? [party.legal_form] : [])])];
    return <>
      <input type="hidden" name="structure" value="party" />
      <label>Организационно-правовая форма
        <select name="legal_form" defaultValue={party?.legal_form ?? "ЖШС"} required>
          {forms.map((form) => <option key={form} value={form}>{form}</option>)}
        </select>
      </label>
      <label>Название организации
        <input name="party_name" defaultValue={party?.name ?? ""} required maxLength={1800} pattern={".*\\S.*"} />
      </label>
    </>;
  }
  return <label>{ru.analyzer.value}
    <input name="value" type={type === "date" ? "date" : "text"} defaultValue={value ?? ""} required maxLength={2000} className={["party", "deadline"].includes(type) ? "field-raw" : undefined} />
  </label>;
}

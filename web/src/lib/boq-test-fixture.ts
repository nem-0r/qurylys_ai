import type { BoqLine, DocumentPage } from "./api/types";

export const line: BoqLine = {
  id: "line-1", row_index: 0, row_kind: "item", page_no: 1,
  item_code: "01", description: "Құрылыс <script>alert(1)</script>", unit_raw: "куб.м", unit_normalized: "м3",
  quantity: "0.00000001", unit_price: "9007199254740993.0100", line_total: null,
  quantity_raw: "0,00000001", unit_price_raw: "9 007 199 254 740 993,0100", line_total_raw: "?",
  section: "Раздел 1", method: "rule", table_mode: "grid", parse_flags: ["unparseable:line_total"],
  row_bbox: [10, 20, 500, 40], page_width: 600, page_height: 800,
  cells: { description: { text: "Құрылыс <script>", page_no: 1, bbox: [20, 20, 200, 40] }, quantity: { text: "0,00000001", page_no: 2, bbox: [50, 50, 100, 70] } },
};
export const pages: DocumentPage[] = [
  { page_no: 1, width: 600, height: 800, rotation: 0, has_text_layer: true, is_probably_scanned: false },
  { page_no: 2, width: 800, height: 600, rotation: 90, has_text_layer: true, is_probably_scanned: false },
];


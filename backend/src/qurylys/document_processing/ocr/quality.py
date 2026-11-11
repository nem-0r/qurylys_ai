"""Per-page OCR quality score (deterministic, no model).

``score = mean_confidence x dictionary_factor x garbage_factor x density_factor`` in 0..1.

* mean confidence: Tesseract word confidence / 100 (engine-native, uncalibrated). Alone it is NOT
  a quality gate (measured: confidence 94 while 3% of the characters were recovered), hence the
  other factors.
* dictionary factor: share of alphabetic tokens (>= 2 letters) that are common RU/KK/EN words or
  construction-document vocabulary, scaled so ``DICT_TARGET`` (ordinary prose) counts as 1;
  shrunk toward the target with ``DICT_PRIOR_TOKENS`` pseudo-tokens so a table page with six words
  is not judged on a 6-sample ratio.
  Garbage and sideways/upside-down text has almost no hits.
* garbage factor: 1 - 4 x share of replacement-like characters (``© ! | ¦ ¬ § ~ ^ ` etc.).
* density factor: recognised characters relative to the amount of ink on the page (Otsu mask).
  Clean text pages carry 225-404 ink pixels per recognised character; illumination-damaged pages
  with 3-34% of the text recovered carry 57 000+. Below ``1/INK_PX_PER_CHAR_OK`` of expected
  characters per ink pixel the factor falls linearly. Not applied when ink is unknown, so
  sparse-but-clean pages (title page, stamp) are not penalised.

The score decides which preprocessing variant of a page is kept and whether the page is marked
``ocr_low_quality``. It never edits text.
"""

# ruff: noqa: RUF001
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

DICT_TARGET = 0.30
INK_PX_PER_CHAR_OK = 1500.0  # measured 225-404 px of ink per recognised char on clean pages
DICT_PRIOR_TOKENS = 10  # pseudo-tokens at DICT_TARGET: small samples (table pages) get the doubt
GOOD_SCORE = 0.55  # accept the first variant at or above this
LOW_QUALITY_SCORE = 0.30  # best variant below this -> page marked ocr_low_quality
GARBAGE_CHARS = frozenset("©!|¦¬§~^`\\{}<>®™°±¤¶")

_FOLD = str.maketrans("әғқңөұүһіё", "агкноуухие")
_WORD = re.compile(r"[^\W\d_]{2,}", re.UNICODE)

# Exact short function words and stems (``*`` suffix = prefix match for tokens of len >= 5).
_RAW = """
и в во не что он на я с со как а то все она так его но да ты к у же вы за бы по только ее мне было
вот от меня еще нет о из ему теперь когда даже ну вдруг ли если уже или ни быть был него до вас
нибудь опять уж вам ведь там потом себя ничего ей может они тут где есть надо ней для мы тебя
их чем была сам чтоб без будто чего раз тоже себе под будет ж тогда кто этот того потому этого
какой совсем ним здесь этом один почти мой тем чтобы нее сейчас были куда зачем всех никогда
можно при два об другой хоть после над больше тот через эти нас про всего них какая много
разве три эту моя впрочем хорошо свою этой перед иногда лучше чуть том нельзя такой им более
всегда конечно всю между этом настоящий настоящего настоящим договор* договора договоре контракт*
подряд* подрядчик* заказчик* исполнитель* стороны сторона сторон сторону срок* стоимость* цена
цены сумма суммы сумму итого всего ндс без включая работ работы работа работы выполн* оплата
оплат* дата номер приложение приложения ведомость* объем* объём* количество наименование единица
измерения изм. цена стоимость раздел* земляные фундаментные устройство* монтаж* бетон* разработка
грунта экскаватором объект* строительств* строительно* календарных календарные дней дня дней
тенге тг рублей руб. акт* статья пункт* настоящ* порядок порядк* ответственност* гарантия
гарантийн* смета сметн* проект* материал* оборудовани* генеральный директор* подпись печать
город* область* республик* казахстан* года год году месяц* организаци* общество* товарищество*
ответственностью акционерное
және мен бен пен үшін бұл осы бір екі үш төрт бес жылғы жыл күн күнтізбелік мерзім* мерзімі
шарт* шартың шартты шарттың тапсырыс* мердігер* беруші жұмыс* жұмыстар* жұмыстарды құны құн* баға*
бағасы жиыны барлығы бөлім* көлем* өлшем* өлш* бірлік* атауы атау қосымша тоқсан теңге ққс
қоса алғанда бұдан әрі аталады жағынан екінші төмендегідей жасасты міндеттенеді орындау* орындауға
құрылыс* монтаж* ғимарат* нысан* нысанында республикасы қазақстан* қала* облыс* жшс ақ тоо
жк ип ао llp jsc ltd
the and of to in for is on that by this with from or an be as at are shall agreement contract
works work total amount price date number unit quantity item description
""".split()  # noqa: SIM905

_EXACT: frozenset[str] = frozenset(w.translate(_FOLD) for w in _RAW if not w.endswith("*"))
_STEMS: tuple[str, ...] = tuple(w[:-1].translate(_FOLD) for w in _RAW if w.endswith("*"))


def _is_hit(token: str) -> bool:
    t = token.lower().translate(_FOLD)
    if t in _EXACT:
        return True
    return len(t) >= 5 and any(t.startswith(s) for s in _STEMS)


def alpha_tokens(texts: Sequence[str]) -> list[str]:
    out: list[str] = []
    for t in texts:
        out.extend(_WORD.findall(t))
    return out


def dictionary_hits(texts: Sequence[str]) -> int:
    return sum(1 for t in alpha_tokens(texts) if _is_hit(t))


@dataclass(frozen=True)
class PageQuality:
    score: float
    mean_confidence: float
    dictionary_ratio: float
    garbage_share: float
    chars_per_mp: float
    n_words: int
    n_chars: int

    def as_dict(self) -> dict[str, float | int]:
        return {
            "score": self.score,
            "mean_confidence": self.mean_confidence,
            "dictionary_ratio": self.dictionary_ratio,
            "garbage_share": self.garbage_share,
            "chars_per_mp": self.chars_per_mp,
            "n_words": self.n_words,
            "n_chars": self.n_chars,
        }


def score_page(
    texts: Sequence[str],
    confidences: Sequence[float | None],
    width_px: int,
    height_px: int,
    ink_px: float | None = None,
) -> PageQuality:
    chars = sum(len(t.replace(" ", "")) for t in texts)
    if not texts or chars == 0:
        return PageQuality(0.0, 0.0, 0.0, 0.0, 0.0, 0, 0)
    confs = [c for c in confidences if c is not None]
    mean_conf = (sum(confs) / len(confs) / 100.0) if confs else 0.0
    toks = alpha_tokens(texts)
    ratio = (sum(1 for t in toks if _is_hit(t)) / len(toks)) if toks else 0.0
    garbage = sum(1 for t in texts for ch in t if ch in GARBAGE_CHARS) / chars
    mp = max(width_px * height_px / 1e6, 1e-6)
    density = chars / mp
    # a page of numbers only (no alphabetic tokens) is judged on confidence/garbage/density
    hits = sum(1 for t in toks if _is_hit(t))
    shrunk = (hits + DICT_TARGET * DICT_PRIOR_TOKENS) / (len(toks) + DICT_PRIOR_TOKENS)
    dict_factor = 1.0 if not toks else min(1.0, shrunk / DICT_TARGET)
    garbage_factor = max(0.0, 1.0 - 4.0 * garbage)
    density_factor = 1.0 if not ink_px else min(1.0, chars * INK_PX_PER_CHAR_OK / ink_px)
    score = mean_conf * dict_factor * garbage_factor * density_factor
    return PageQuality(
        score=round(score, 4),
        mean_confidence=round(mean_conf, 4),
        dictionary_ratio=round(ratio, 4),
        garbage_share=round(garbage, 4),
        chars_per_mp=round(density, 2),
        n_words=len(texts),
        n_chars=chars,
    )

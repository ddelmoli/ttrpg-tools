"""Build a *clean* fillable AD&D 1e character form from the scanned
"Permanent Character Folder" (DriveThruRPG) and fill it from campaign data.

Why this exists: the legacy `character-fillable.pdf` was auto-generated over
this same scan by a third party, which produced offset field names, a hidden
duplicate-label OCG layer, and malformed parent/kid fields (see
`char_pdf.py` / memory `char-pdf-fill-system`). Here we instead place
*our own* correctly-named, correctly-positioned AcroForm text fields over the
scan, so none of those problems can occur.

This is a PARALLEL output — it does not touch the existing sheet pipeline.

Pipeline:
  build_blank(src_scan_pdf, out) -> writes a fillable blank (scan page as the
      background image + clean flat text-field widgets). Run once; the result is
      checked into global/sheet_templates/clean/ so the Downloads scan is not a
      runtime dependency.
  fill(cfg, key) -> bytes : maps character data onto the field names and fills
      the stored blank via char_pdf._fill (clone + bake /AP, both-renderer safe).

Field rects are in PDF points (origin bottom-left); they were located from a
PIL line/box detector over a 200dpi render of the scan and verified visually in
both poppler and macOS PDFKit. Coordinates: the scan page is US-Letter
(612x792pt); the source image is 1700x2200px (~2.778 px/pt).
"""
from __future__ import annotations

from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
CLEAN_DIR = BASE / "global" / "sheet_templates" / "clean"
PAGE3_BLANK = CLEAN_DIR / "character-record-page3.pdf"

# Source scan page index for the front "Character Record" (0-based).
_SCAN_PAGE3 = 2


# --- Page-3 field spec -------------------------------------------------------
# Each entry: (field_name, (x0, y0, x1, y1)). The rect's bottom edge sits on the
# form's printed write-in line; height ~13pt gives room for the text. Verified
# against the scan in poppler + PDFKit.
#
# COVERAGE: identity / header block (verified). The dense derived-ability grid,
# saving-throw adjustments, movement, vision/resistances/psionics, combat
# adjustments, weapons-of-proficiency lines and the weapons table are not yet
# mapped — see module notes / the build-out plan.
PAGE3_FIELDS: list[tuple[str, tuple[float, float, float, float]]] = [
    ("player_name",     (58, 718, 178, 731)),
    ("campaign",        (452, 717, 571, 730)),
    ("character_name",  (70, 667, 298, 683)),
    ("place_of_origin", (335, 659, 558, 672)),
    ("class",           (103, 637, 183, 650)),
    ("level",           (221, 637, 298, 650)),
    ("race",            (362, 637, 558, 650)),
    ("alignment",       (132, 624, 291, 637)),
    ("religion",        (368, 623, 558, 636)),
    ("patron_deity",    (138, 610, 298, 623)),
]


def build_blank(src_scan_pdf: str | Path, out_path: Path = PAGE3_BLANK,
                fields=PAGE3_FIELDS, page_index: int = _SCAN_PAGE3) -> Path:
    """Create a clean fillable blank: the scanned form page as the background
    plus our own flat AcroForm text fields. Returns the written path."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import (DictionaryObject, NameObject, NumberObject,
        TextStringObject, ArrayObject, BooleanObject, FloatObject)

    reader = PdfReader(str(src_scan_pdf))
    writer = PdfWriter()
    writer.add_page(reader.pages[page_index])
    page = writer.pages[0]
    page_ref = page.indirect_reference

    helv = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
        NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
    })
    helv_ref = writer._add_object(helv)
    dr = DictionaryObject({NameObject("/Font"):
                           DictionaryObject({NameObject("/Helv"): helv_ref})})

    field_refs = ArrayObject()
    annots = ArrayObject()
    for name, (x0, y0, x1, y1) in fields:
        widget = DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"),
            NameObject("/Subtype"): NameObject("/Widget"),
            NameObject("/FT"): NameObject("/Tx"),
            NameObject("/T"): TextStringObject(name),
            NameObject("/Ff"): NumberObject(0),
            NameObject("/Rect"): ArrayObject(
                [FloatObject(x0), FloatObject(y0), FloatObject(x1), FloatObject(y1)]),
            NameObject("/F"): NumberObject(4),          # Print
            NameObject("/P"): page_ref,
            NameObject("/DA"): TextStringObject("/Helv 0 Tf 0 g"),  # auto-size
            NameObject("/Q"): NumberObject(0),          # left-aligned
            NameObject("/BS"): DictionaryObject(
                {NameObject("/W"): NumberObject(0), NameObject("/S"): NameObject("/S")}),
        })
        ref = writer._add_object(widget)
        field_refs.append(ref)
        annots.append(ref)
    page[NameObject("/Annots")] = annots

    acro = DictionaryObject({
        NameObject("/Fields"): field_refs,
        NameObject("/DR"): dr,
        NameObject("/DA"): TextStringObject("/Helv 0 Tf 0 g"),
        NameObject("/NeedAppearances"): BooleanObject(False),
    })
    writer._root_object[NameObject("/AcroForm")] = writer._add_object(acro)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "wb") as fh:
        writer.write(fh)
    return out_path


def _field_values(cfg: dict, key: str) -> dict:
    """Map campaign character data onto the clean page-3 field names."""
    import char_pdf as _cp
    ch = _cp._char(cfg, key) or {}
    v: dict[str, str] = {}

    def put(field, value):
        if value not in (None, ""):
            v[field] = str(value)

    put("character_name", ch.get("label", key))
    put("class", ch.get("cls"))
    put("level", ch.get("level"))
    put("race", (ch.get("race", "") or "").title())
    put("alignment", ch.get("alignment"))
    put("campaign", cfg.get("name") or cfg.get("_name"))

    # Religion / patron deity for priestly classes (reuse char_pdf's deity scan).
    cls_l = (ch.get("cls", "") or "").strip().lower()
    if cls_l in _cp._PRIEST_PATRON_CLASSES:
        bg = (ch.get("deity") or ch.get("background") or "").lower()
        for token, (church, _sym) in _cp._DEITY_MAP.items():
            if token in bg:
                put("religion", _cp._deity_name(token))
                put("patron_deity", _cp._deity_name(token))
                break
    return v


def fill(cfg: dict, key: str) -> bytes:
    """Fill the stored clean page-3 blank from character data. Reuses
    char_pdf._fill (clone + bake appearances, poppler/PDFKit safe)."""
    import char_pdf as _cp
    return _cp._fill(PAGE3_BLANK, _field_values(cfg, key))

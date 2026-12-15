#!/usr/bin/env python3
"""Jednorazowy generator przykładowych PDF-ów do labu RAG (wynik jest w repo: data/docs/*.pdf)."""

import os
from pathlib import Path

from dotenv import load_dotenv
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

load_dotenv()

DOCS_DIR = Path(os.environ.get("RAG_DOCS_DIR", Path(__file__).parent / "data" / "docs"))

# Font z polskimi znakami - pierwszy znaleziony w systemie
FONT_CANDIDATES = [
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/Library/Fonts/Arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
]
font_path = next((p for p in FONT_CANDIDATES if Path(p).exists()), None)
if not font_path:
    raise SystemExit("Nie znaleziono fontu TTF z polskimi znakami - dodaj ścieżkę do FONT_CANDIDATES")
pdfmetrics.registerFont(TTFont("Body", font_path))

H = ParagraphStyle("H", fontName="Body", fontSize=16, leading=20, spaceAfter=10)
P = ParagraphStyle("P", fontName="Body", fontSize=11, leading=15, spaceAfter=8)

# nazwa pliku -> strony; każda strona to lista (nagłówek, [akapity])
PDFS = {
    "instrukcja-magazyn.pdf": [
        ("Instrukcja pracy magazynu - pakowanie", [
            "Każda paczka jest pakowana w kartonie dobranym do rozmiaru produktu. Puste miejsca "
            "wypełniamy folią bąbelkową lub papierem. Laptopy pakujemy zawsze w podwójny karton.",
            "Na paczce umieszczamy etykietę z numerem zamówienia ORD-XXXXX oraz kodem kreskowym "
            "przewoźnika. Paczki fragile oznaczamy dodatkową naklejką 'UWAGA SZKŁO'.",
        ]),
        ("Instrukcja pracy magazynu - zwroty", [
            "Zwrócona paczka jest otwierana przy kamerze. Pracownik sprawdza kompletność i stan "
            "towaru w ciągu 2 dni roboczych od dostarczenia. Sprzęt elektroniczny przechodzi test "
            "funkcjonalny, a następnie wraca na stan lub trafia do kategorii Outlet.",
            "Po pozytywnej weryfikacji magazyn przekazuje informację do działu finansowego, "
            "który inicjuje zwrot pieniędzy.",
        ]),
    ],
    "cennik-dostaw-2025.pdf": [
        ("Cennik dostaw 2025", [
            "Kurier InPost: 14,99 zł (1-2 dni robocze). Paczkomat InPost: 9,99 zł (1-3 dni robocze). "
            "Odbiór osobisty w Warszawie: 0 zł.",
            "Dostawa jest darmowa dla zamówień powyżej 200 zł. Dostawa za granicę (Czechy, Słowacja) "
            "kosztuje 39 zł i trwa 3-5 dni roboczych - usługa dostępna od stycznia 2025.",
        ]),
    ],
}

DOCS_DIR.mkdir(parents=True, exist_ok=True)
for name, pages in PDFS.items():
    story = []
    for i, (title, paragraphs) in enumerate(pages):
        if i:
            story.append(PageBreak())
        story.append(Paragraph(title, H))
        for text in paragraphs:
            story.append(Paragraph(text, P))
            story.append(Spacer(1, 4))
    SimpleDocTemplate(str(DOCS_DIR / name), pagesize=A4, title=name).build(story)
    print("OK", name)

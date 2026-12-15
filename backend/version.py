"""Single source of truth for PDF Studio version, update feed URL, and local changelog."""

from __future__ import annotations

import os

APP_VERSION = "2.2.1"

# Replace OWNER/REPO with your GitHub repository before publishing OTA releases,
# or override at runtime via PDF_STUDIO_UPDATE_URL or the in-app Updates modal.
DEFAULT_MANIFEST_URL = os.environ.get(
    "PDF_STUDIO_UPDATE_URL",
    "https://raw.githubusercontent.com/riology/pdf-studio/main/release/manifest.json",
)

LOCAL_CHANGELOG: list[dict] = [
    {
        "version": "2.2.1",
        "date": "2026-12-15",
        "highlights": [
            "Updated Gemini AI translation engine to gemini-3.5-flash-lite with automatic model fallback.",
        ],
    },
    {
        "version": "2.2.0",
        "date": "2026-12-15",
        "highlights": [
            "New Hybrid PDF Translate tool: translate clicked paragraphs (with live editable preview), current page, or full PDF in place while preserving fonts, colors, tables, and images.",
            "Built-in Free translation across 21 languages + Auto-detect (no API key required) plus optional Pro BYOK engines (DeepL, Gemini AI, OpenAI) with local API key storage.",
            "Full English & French UI support and one-click Ctrl+Z Undo for all translations.",
        ],
    },
    {
        "version": "2.1.0",
        "date": "2026-12-15",
        "highlights": [
            "Fixed French & European accent font rendering — TrueType fonts now keep your selected font, Bold, and Italic for é, è, ê, ç, œ, €, « ».",
            "Added 6 new French-friendly TrueType fonts: Palatino Linotype, Constantia, Candara, Corbel, Franklin Gothic, and Segoe Print.",
            "Stronger word detection engine with Unicode NFC normalization, accent/kerning/elision merging, and span-level recovery.",
            "Upgraded Find & Replace with accent-insensitive French search (é = e) and true in-place line-reflow editing with Font/Size/Bold/Italic/Color controls.",
        ],
    },
    {
        "version": "2.0.1",
        "date": "2026-12-15",
        "highlights": [
            "Cleaner Updates & What's New dialog with internal OTA feed URL hidden from end users.",
            "Verified silent OTA self-update pipeline via GitHub Releases.",
        ],
    },
    {
        "version": "2.0.0",
        "date": "2026-12-15",
        "highlights": [
            "Frameless native Windows desktop window with integrated titlebar controls and drag region.",
            "OTA Updates, What's New changelog modal, and live announcement notices via GitHub Releases.",
            "Text Transform controls in Add Text (case AA/aa/Ab, -180° to 180° rotation, X/Y/W sliders, and direct page drag).",
            "5-color translucent highlighter overlay (Red, Green, Blue, Yellow, Purple) and Select Pan mode for zoomed pages.",
            "Word-by-word & paragraph MS Word-style PDF text editing with 12 TrueType fonts and table-safe redaction.",
            "Full English & French interface with Ocean-Blue light/dark themes and Prism-Warp glass controls.",
        ],
    },
]

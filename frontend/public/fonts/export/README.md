# PDF export fonts

These static TrueType fonts are embedded in PDFs, and are fetched only when the user requests a PDF.

- `Junicode-Regular.ttf`: unmodified Junicode 2.226, `Junicode/TTF/Junicode-Regular.ttf` from the [official release](https://github.com/psb1558/Junicode-font/releases/tag/v2.226). Junicode covers medieval Latin abbreviation characters used in manuscript transcriptions. License: `Junicode-OFL.txt`.
- `IBMPlexSans-SemiBold.ttf`: unmodified copy of the application's bundled font in `src/app/fonts/`. See that directory's README for its original Google Fonts source. Used for section headings and page numbers. License: `IBMPlexSans-OFL.txt`.

Keep each license with its font. The exported text is drawn directly, rather than interpreted as HTML.

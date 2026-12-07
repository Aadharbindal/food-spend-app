# Vendored test fonts

Used only by the synthetic invoice generator (`../synth/generate.py`), loaded by repo-relative
path so the fixture PDFs are identical on every OS. Never load a system font.

| File | Source | Version | sha256 | Licence |
|---|---|---|---|---|
| `DejaVuSans.ttf` | <https://github.com/dejavu-fonts/dejavu-fonts/releases/download/version_2_37/dejavu-fonts-ttf-2.37.zip> | 2.37 | `7da195a74c55bef988d0d48f9508bd5d849425c1770dba5d7bfc6ce9ed848954` | Bitstream Vera / Arev permissive licence (not OFL, free to redistribute): `DejaVuSans-LICENSE.txt` |
| `NotoSansDevanagari-Regular.ttf` | <https://github.com/notofonts/devanagari/releases/download/NotoSansDevanagari-v2.006/NotoSansDevanagari-v2.006.zip> (unhinted) | 2.006 | `216921eded5a97435fa0638deca66496bf51f52fa3467f566deb9938c25a71de` | SIL OFL 1.1: `NotoSansDevanagari-OFL.txt` |

DejaVu Sans has the rupee sign (U+20B9) and Latin text but no Devanagari; Noto Sans Devanagari
has Devanagari but no Latin. No vendored font has colour emoji glyphs, so fixtures use U+2605.

# Snapshot format v1

A snapshot is the *redacted* `ExtractedDocument` of an invoice, stored (encrypted) so the order
can be re-parsed when the parser improves. `ExtractedDocument.to_json()` writes it and
`ExtractedDocument.from_json()` reads it (`api/src/app/parsers/document.py`).

## Shape

```json
{
  "schema_version": 1,
  "producer": "string or null",
  "pages": [
    {
      "number": 1,
      "width": 612.0,
      "height": 792.0,
      "lines": [
        {
          "text": "Tax Invoice",
          "top": 57.68,
          "bottom": 64.68,
          "words": [
            {"text": "Tax", "x0": 282.0, "top": 57.68, "x1": 294.71, "bottom": 64.68}
          ]
        }
      ]
    }
  ]
}
```

- `number` is 1-based. Words are objects, never arrays.
- Every float (`width`, `height`, `top`, `bottom`, `x0`, `x1`) is rounded to 2 decimals on write.
  Rounding never changes a parse result; a test covers every synthetic fixture.

## Refusal rules

`from_json` raises `SnapshotFormatError` (a `ValueError`) when:

- the text is not JSON, or any level is not the expected type (object or list);
- `schema_version` is missing or is not exactly the integer `1` (checked first, so a future
  format fails as an unsupported version);
- a leaf has the wrong type (`text` and `producer` strings, `producer` may be null, `number`
  an integer, coordinates int or float; booleans never count as numbers);
- any object at any level (document, page, line, word) has an unknown or a missing key.

Refusing loudly is deliberate: a stored snapshot that cannot be read exactly must not be
silently re-parsed from guessed data.

## Changing the format

The committed file `api/tests/fixtures/snapshots/v1_zomato_single_item.json` is a real v1
snapshot, made once from the synthetic `zomato_single_item` fixture and never regenerated. A
change to `ExtractedDocument` must keep `test_v1_snapshot_fixture_reparses_to_the_same_invoice`
green, or add a v2 together with a loader that still reads v1.

## Lines that are not text on the page

A known logo (`app.parsers.logos`) is stored as a line with one word, `[logo toing]` or `[logo swiggy]`, at
the picture's place. The format is the same; a reader that does not know such a line sees ordinary text.
A Swiggy bill's snapshot holds the page as `app.parsers.swiggy.columns.arrange` leaves it: one field per
line, and `Restaurant City: <city>` in place of the restaurant's address. An order email's is one page of
labelled lines too (`app.parsers.swiggy.email_fields.arrange`), whatever pages it was printed on.

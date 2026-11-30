# Extraction fixtures

Real binary documents, kept in the repository so `.doc` and `.odt` extraction is
verified against files a word processor actually produced. Hand-built fixtures
would only prove the parser agrees with itself: the awkward parts of both formats
— the Word piece table, tracked-change deletions, footnotes nested inside the
paragraph that cites them — appear only in genuine output.

| File | Source | Exercises |
| :--- | :--- | :--- |
| `testWORD.doc` | Apache Tika test corpus | OLE2 piece table, `HYPERLINK` field instructions, tables, headers and footers |
| `testDOC.odt` | Apache Tika test corpus | ODF headings, footnote, comment with author, drawing text, tracked-change deletion |
| `sample.xls` | generated with `xlwt` | Legacy BIFF workbook, one header row and one data row |
| `multisheet.xls` | generated with `xlwt` | Two tabs (`Foodtrucks`, `Begudes`), so extraction cannot stop at the first sheet |

Both come from the [Apache Tika](https://tika.apache.org/) project's test
resources and are licensed under the Apache License 2.0.

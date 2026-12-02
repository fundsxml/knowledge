# FundsXML Knowledge Pack

Generates the **FundsXML knowledge pack**: one JSON file per schema version that describes every element of
[FundsXML](https://github.com/fundsxml/schema) in a form tools and AI agents can look up without reading a 2.5 MB XSD.
It answers questions like *where does a value go*, *what does this element allow*, *which element carries
TPT datapoint 12 or EMT field 00096* and *what changed between two versions*.

The pack is the knowledge layer for a FundsXML MCP server: the FundsXML plugin of
[FreeXmlToolkit](https://github.com/karlkauc/FreeXmlToolkit) (`fxt-cli mcp`) and a planned read-only server
serve their lookup tools from it. It is derived from the schema only, so it is versioned and released with it.

## Usage

Needs Python 3.12 or later, no other packages, and a checkout of the schema repository.

```bash
git clone https://github.com/fundsxml/schema.git ../schema
git clone https://github.com/fundsxml/knowledge.git && cd knowledge

python3 -m fundsxml_knowledge                      # schema working tree -> dist/fundsxml-knowledge-<version>.json(.gz)
python3 -m fundsxml_knowledge --git-ref 4.2.11     # a released version
python3 -m fundsxml_knowledge.diff dist/fundsxml-knowledge-4.2.11.json dist/fundsxml-knowledge-4.2.12.json
python3 -m unittest -v
```

The schema checkout is found through `--schema PATH`, then `$FUNDSXML_SCHEMA`, then a folder `schema` or
`fundsxml_schema` next to this repository. The version label is the tag name with `--git-ref`; for the working
tree it is the unreleased version of `CHANGELOG.md` when that is newer than the schema's `version` attribute.
The same input gives the same bytes, also in the `.gz`.

## What the pack contains

| Key | Content |
|---|---|
| `schema_version`, `source` | version label, the schema's `version` attribute, commit of fundsxml/schema |
| `templates` | regulatory templates below `RegulatoryReportings` (EMT, EET, TPT, EPT, EFT, …) with version and container path |
| `types` | every named and anonymous type: base, enumeration, facets, documentation, effective attributes and child elements (inherited first) |
| `elements` | every element declaration, keyed `<owner type>/<name>` (anonymous types as `{…}`): type, `min`, `max`, `required`, `choice` alternatives, documentation (en, de, fr), `since`, `deprecated`, examples, `key`/`keyref` |
| `paths` | every element path of an instance document with its declaration, about 24,000 for 4.2.12; recursion (`ParentCompany`) is cut and listed in `recursive_paths` |
| `fields` | datapoints named in the documentation: `kind: field` with template, version, code, label and path, or `kind: range` for a group element that covers a code range (EET indicators such as 31050–31080) |
| `changes` | `@since` / `@deprecated` index per version, and the `CHANGELOG.md` sections |

An element, as in the pack:

```json
"{PositionType/Future}/InitialMargin": {
  "name": "InitialMargin", "module": "FundsXML4_PortfolioData.xsd", "type": "FundAmountType",
  "min": 0, "max": 1, "required": false,
  "doc": {"en": "Initial margin deposited for this futures position as of the valuation date", "de": "…", "fr": "…"},
  "since": "4.2.12"
}
```

and a datapoint:

```json
{"template": "TPT", "version": "8.0", "kind": "field", "code": "12",
 "label": "CIC_code_of_the_instrument CIC code - Alphanumeric (4)",
 "path": "/FundsXML4/RegulatoryReportings/IndirectReporting/TripartiteTemplateSolvencyII_V8/Portfolio/Positions/Position/CICCodeOfTheInstrument"}
```

### Limits

- Datapoints come from the schema documentation as written. Where a code is missing, wrong or used twice, the
  pack shows it the same way; EET indicators are only known as ranges, because the schema does not name their
  single datapoints. A curated mapping table is a later step.
- Mapping from regulation-neutral core elements (positions, assets) to TPT datapoints is not derived yet.
- `xs:assert`, `xs:key`/`xs:keyref` and `xs:unique` are recorded as written, not evaluated.

## Release checks: `diff`

`python3 -m fundsxml_knowledge.diff OLD NEW` compares two packs and lists added and removed elements (one line per
declaration), additions without `@since <new version>`, changes the `CHANGELOG.md` of the new version does not
mention, and datapoints added or removed per template. It exits with 1 when something is unmarked, unlisted or
removed, so it can gate a schema release. CI runs it against the latest release tag and puts the result in the
job summary.

## Licence

MIT, like the schema.

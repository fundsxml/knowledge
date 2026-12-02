---
title: Schema versions, @since and @deprecated
keywords: version, since, deprecated, veraltet, new, neu, changelog, compatibility, upgrade, migration
---
FundsXML 4.x is meant to evolve additively: a new version adds optional elements and template containers, so a
document valid against an older 4.x version normally stays valid; check the version's `CHANGELOG.md` section for
exceptions. Elements added in recent versions carry `@since <version>` in their documentation, and the changes of a version are in the schema repository's `CHANGELOG.md` (changes tool).

An element that is replaced is not removed at once: it is marked `@deprecated` with what to use instead, and stays
valid until a later major version. Where a renamed element and its successor sit side by side, the schema offers both
as a choice, for example `/FundsXML4/RegulatoryReportings/DirectReporting/EMT_V4_3/FinancialInstrument/AdditionalInformationUK2/OtherSpecificInvestmentNeed`
(deprecated) or `/FundsXML4/RegulatoryReportings/DirectReporting/EMT_V4_3/FinancialInstrument/AdditionalInformationUK2/ProducesClientFacingDisclosuresUK`.
New documents use the successor. Older template versions (for example `/FundsXML4/RegulatoryReportings/DirectReporting/EMT`
for EMT V1) stay in the schema for old data; deliver the version the recipient asks for.

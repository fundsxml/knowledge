---
title: Document structure
keywords: root, ControlData, top level, blocks, document, Aufbau, Dokument
---
A FundsXML document has the root `/FundsXML4`. Only `/FundsXML4/ControlData` is mandatory; it carries
`/FundsXML4/ControlData/UniqueDocumentID`, `/FundsXML4/ControlData/DocumentGenerated`,
`/FundsXML4/ControlData/ContentDate` and `/FundsXML4/ControlData/DataSupplier` (all required).

The other top-level blocks are optional and independent of each other:

- `/FundsXML4/Funds` - funds with their static data, dynamic data (NAV, portfolios) and share classes
- `/FundsXML4/AssetMasterData` - the securities and other assets that positions, transactions and earnings point to
- `/FundsXML4/AssetMgmtCompanyDynData` - data of the management company
- `/FundsXML4/Documents` - linked or embedded documents (prospectus, reports)
- `/FundsXML4/RegulatoryReportings` - regulatory templates (EMT, EET, TPT, EPT, KIID, EMIR, EFT)
- `/FundsXML4/CountrySpecificData` - national extensions (AT, DE, DK, FR, LU, NL)

A document can carry only what it needs: an EMT file needs `ControlData` and
`/FundsXML4/RegulatoryReportings/DirectReporting/EMT_V4_3`; a NAV delivery needs `ControlData` and `Funds`.

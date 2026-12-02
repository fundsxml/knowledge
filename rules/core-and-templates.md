---
title: Core data and regulatory templates
keywords: template, EMT, EET, TPT, EPT, regulatory, core, neutral, Solvency, naming, mapping, datapoint
---
FundsXML keeps two layers apart:

- The core (`/FundsXML4/Funds`, `/FundsXML4/AssetMasterData`) is regulation-neutral: element names and code values
  describe the fact (`/FundsXML4/AssetMasterData/Asset/CreditQualityStep`,
  `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Positions/Position/PlaceOfDeposit`), not the regulation
  or the template datapoint that uses it.
- Regulatory templates are copies of the published FinDatEx and regulator templates, one container per template
  version, under `/FundsXML4/RegulatoryReportings/DirectReporting` (EMT, EET, KIID, PRIIPs KID, EMIR, EFT) and
  `/FundsXML4/RegulatoryReportings/IndirectReporting` (TPT for Solvency II, EPT for PRIIPs). Their documentation
  names the datapoint numbers (use map_field).

The same fact can therefore appear twice: in the core and in a template block (TPT V8 datapoint 107 is
`/FundsXML4/RegulatoryReportings/IndirectReporting/TripartiteTemplateSolvencyII_V8/Portfolio/Positions/Position/QRTPositionInformation/PlaceOfDeposit`).
Fill the template block when the recipient wants the template; the core elements are what converters fill a
template from. A regulatory assessment that applies to several asset types sits on the asset itself
(`/FundsXML4/AssetMasterData/Asset/IsInfrastructureInvestment`, `/FundsXML4/AssetMasterData/Asset/LongTermEquityEligibility`),
not inside one `AssetDetails` type.

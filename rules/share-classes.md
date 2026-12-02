---
title: Share classes
keywords: share class, share classes, anteilsklasse, anteilsklassen, tranche, ISIN, distribution, ausschüttung, dividend, thesaurierung, accumulating, flows, subscriptions, redemptions, mittelzuflüsse, fees, hedged, reference share class
---

Investors hold share classes, not funds. Everything an investor sees per class lives in
`/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass` (single fund) or
`/FundsXML4/Funds/Fund/Subfunds/Subfund/ShareClasses/ShareClass` (umbrella):

- identification: `Identifiers` (the ISIN of the class), `Names`, `Currency` – all three required
- characteristics: `/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/ShareClassType` (type code and
  earning use: `D` distributing, `P` partly distributing, `R` reinvesting), `CurrencyHedgedFlag`, `IsReferenceShareClass`,
  `OpenToNewInvestorsFlag`, registration countries, investment restrictions
- per date: prices, total asset values (see prices-and-nav)
- distributions: `/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/Distributions/Distribution`
  (ex date, payment date, gross and net amount in total and per share, status `ESTIMATED` or `OFFICIAL`)
- subscriptions and redemptions: `/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/Flows/Flow`
  (`TransactionType` `SUB` or `RED`, single or grouped by period)
- fees of the class: `/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/Fees/Fee` (see costs-and-fees)
- performance: `/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/PerformanceFigures`

The fund element itself carries what all classes share: legal structure, companies, the portfolio
(`/FundsXML4/Funds/Fund/FundDynamicData/Portfolios`) and the fund volume. A portfolio that belongs to one class
only (e.g. a hedging overlay) goes into `/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/Portfolios`.

A fund held by another fund is a position of asset type `SC` that points to an asset whose details are in
`/FundsXML4/AssetMasterData/Asset/AssetDetails/ShareClass` (see look-through).

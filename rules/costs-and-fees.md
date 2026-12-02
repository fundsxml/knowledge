---
title: Costs and fees
keywords: cost, costs, kosten, fee, fees, gebühren, gebühr, management fee, verwaltungsgebühr, performance fee, ongoing charges, laufende kosten, OGC, TER, transaction costs, transaktionskosten, entry, exit, ausgabeaufschlag
---

Costs appear in four places; pick by what is reported:

| What | Where |
|---|---|
| Fee structure of a share class (management fee, custody fee, ... with minimum and maximum, paid or received, values per period) | `/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/Fees/Fee` |
| Published ongoing costs of the fund (OGC, performance fee, ... as a percentage, with publication date and validity) | `/FundsXML4/Funds/Fund/FundStaticData/OngoingCosts/OngoingCost` |
| Accrued fees in the portfolio (a liability the fund holds) | a position of asset type `FE`: `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Positions/Position/Fee` |
| Costs of a single trade | `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Transactions/Transaction/Expenses` |

`/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/Fees/Fee/Type` and `PayReceive` are required. `Type` is free text (the wording of the prospectus). Since 4.2.12 the optional
`/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/Fees/Fee/ListedType` gives the kind as a code:
`MANAGEMENT`, `PERFORMANCE`, `ALL_IN`, `ADMINISTRATION`, `CUSTODY`, `DISTRIBUTION`, `SUBSCRIPTION`, `REDEMPTION`,
`CONVERSION` or `OTHER`. Deliver it whenever the kind is known; readers of older documents have to interpret `Type`.

The cost figures of the regulatory templates (EMT ex-ante and ex-post costs, PRIIPs cost tables) are reported in
the templates themselves, e.g. below `/FundsXML4/RegulatoryReportings/DirectReporting/EMT_V4_3`; they are
computed figures in the template's own definition, not a copy of the fee structure above (see core-and-templates).

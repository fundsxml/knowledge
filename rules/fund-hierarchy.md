---
title: Single fund or umbrella with subfunds
keywords: single fund, umbrella, subfund, Teilfonds, share class, Anteilsklasse, SingleFundFlag, hierarchy
---
Every fund is a `/FundsXML4/Funds/Fund` with `Identifiers`, `Names`, `Currency` and `SingleFundFlag` (all required).
`/FundsXML4/Funds/Fund/SingleFundFlag` decides the shape, and the content follows from a choice:

- `true`: the fund itself holds the share classes, in `/FundsXML4/Funds/Fund/SingleFund`
  (`/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass`).
- `false` (umbrella): each subfund is a `/FundsXML4/Funds/Fund/Subfunds/Subfund` with its own `Identifiers`,
  `Names`, `Currency`, `SubfundStaticData`, `SubfundDynamicData` and
  `/FundsXML4/Funds/Fund/Subfunds/Subfund/ShareClasses/ShareClass`.

Fund-level data that does not depend on the shape is in `/FundsXML4/Funds/Fund/FundStaticData` (legal structure,
domicile, benchmarks, liquidity management) and `/FundsXML4/Funds/Fund/FundDynamicData` (total asset values,
portfolios). Prices and distributions belong to the share class:
`/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/Prices/Price/NavPrice`,
`/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/Distributions/Distribution`. There is no price element on
the fund itself.

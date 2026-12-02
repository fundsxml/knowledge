---
title: Static and dynamic data, dates and corrections
keywords: static, dynamic, stammdaten, bewegungsdaten, NavDate, date, stichtag, ActionCode, correction, korrektur, delete, modify, ContentDate, subfund
---

FundsXML separates what rarely changes from what is reported per date.

- **Static data** (master data) of a fund: `/FundsXML4/Funds/Fund/FundStaticData` (domicile, legal structure,
  fiscal year, companies, benchmarks, ongoing costs). A subfund of an umbrella has its own
  `/FundsXML4/Funds/Fund/Subfunds/Subfund/SubfundStaticData`.
- **Dynamic data** of a fund: `/FundsXML4/Funds/Fund/FundDynamicData` (total asset values, portfolios,
  benchmark values); for a subfund `/FundsXML4/Funds/Fund/Subfunds/Subfund/SubfundDynamicData` (same type).
- A **share class** carries both in one element: static fields (identifiers, currency, type, flags) next to
  dynamic lists (prices, total asset values, distributions, flows).

Every dynamic entry carries its own date, so one document can hold several dates:

| Data | Date element |
|---|---|
| Prices | `/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/Prices/Price/NavDate` |
| Total asset values | `/FundsXML4/Funds/Fund/FundDynamicData/TotalAssetValues/TotalAssetValue/NavDate` |
| Portfolio (positions, transactions, earnings, breakdowns) | `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/NavDate` |
| Distributions | `/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/Distributions/Distribution/ExDate` |

`/FundsXML4/ControlData/ContentDate` is the date the document as a whole refers to; it does not replace the
dates of the entries.

**Corrections.** Prices, distributions and flows carry an `ActionCode`: `C` create, `M` modify (replaces the
entry of the same date), `D` delete, e.g. `/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/Prices/Price/ActionCode`.
Transactions and earnings are cancelled with `CancellationFlag` and the ID of the original
(`/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Transactions/Transaction/OriginalTransactionID`).
A document that corrects an earlier one names it in `/FundsXML4/ControlData/RelatedDocumentIDs/RelatedDocumentID`.

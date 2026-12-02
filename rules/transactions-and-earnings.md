---
title: Transactions and earnings
keywords: transaction, transactions, transaktion, transaktionen, trade, trades, coupons, dividends, earnings, kauf, verkauf, buy, sell, corporate action, kapitalmaßnahme, earning, ertrag, coupon, kupon, dividend, dividende, ausschüttung, settlement, cancellation, storno
---

Movements of a portfolio are reported next to its positions, under the portfolio of the same `NavDate`:

- trades and other movements: `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Transactions/Transaction`
- income received from holdings (coupons, dividends, fund distributions):
  `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Earnings/Earning`

Both point to the instrument through an IDREF to the asset master data:
`/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Transactions/Transaction/AssetUniqueID` and
`/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Earnings/Earning/AssetUniqueID` (see references).

A transaction has a `TransactionID` and a `TransactionKind` (`BUY`, `SELL`, `LENDING_BUY`, `LENDING_SELL`,
`CORP_ACTION`, `CASH`, `REPO_OPEN` …, `DERIV_OPEN` … `DERIV_ROLL`) and the quantity without sign
(`/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Transactions/Transaction/NominalOrUnitsOrContracts`);
the direction is in the kind. Prices, market value, settlement amount and fees
(`/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Transactions/Transaction/Expenses`) follow;
derivative, bond, corporate action and FX spot details are a choice at the end.

An earning has an `EarningID`, `EarningKind` (`Coupon`, `Dividend`, `Fund distribution`, ...), `EntryDate`,
`EntryCurrency` and `EntryValue`.

Cancel a transaction or earning with a new entry: `CancellationFlag` true and the ID of the original in
`OriginalTransactionID` resp. `OriginalEarningID`.

Not to be confused with the share class's own **flows** (investors subscribing and redeeming,
`/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/Flows/Flow`) and **distributions** (what the class pays
to its investors, `/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/Distributions/Distribution`).

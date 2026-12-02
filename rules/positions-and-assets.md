---
title: Positions and asset types
keywords: position, positions, positionen, holding, holdings, assets, bestand, portfolio, asset, wertpapier, security, instrument, AssetType, asset type, equity, bond, anleihe, aktie, derivative, derivat, future, option, swap, account, konto, cash, market value, kurswert, TotalValue, percentage, gewicht
---

A holding is split in two: **what the instrument is** (asset master data, once per document) and **how much the
fund holds of it** (the position, per portfolio date).

- instrument: `/FundsXML4/AssetMasterData/Asset` with `UniqueID`, `Name`, `Currency`, `AssetType` (all
  required) and the type-specific details in `/FundsXML4/AssetMasterData/Asset/AssetDetails`
- holding: `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Positions/Position` with `UniqueID`
  (the reference to the asset, see references), `TotalValue` (required) and the type-specific holding details

**The asset type decides three things together.** The code in `/FundsXML4/AssetMasterData/Asset/AssetType`,
the child of `AssetDetails` and the child of the position have the same meaning:

| AssetType | Asset details | Position details |
|---|---|---|
| `EQ` equity | `/FundsXML4/AssetMasterData/Asset/AssetDetails/Equity` | `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Positions/Position/Equity` |
| `BO` bond (incl. convertibles) | `/FundsXML4/AssetMasterData/Asset/AssetDetails/Bond` | `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Positions/Position/Bond` |
| `SC` share class of a fund | `/FundsXML4/AssetMasterData/Asset/AssetDetails/ShareClass` | `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Positions/Position/ShareClass` |
| `FU` future | `/FundsXML4/AssetMasterData/Asset/AssetDetails/Future` | `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Positions/Position/Future` |
| `OP` option | `/FundsXML4/AssetMasterData/Asset/AssetDetails/Option` | `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Positions/Position/Option` |
| `AC` account (cash) | `/FundsXML4/AssetMasterData/Asset/AssetDetails/Account` | `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Positions/Position/Account` |

The other codes follow the same pattern: `WA` Warrant, `CE` Certificate, `FX` FXForward, `SW` Swap, `RP` Repo,
`FT` FixedTimeDeposit, `CM` CallMoney, `FE` Fee, `RE` RealEstate, `RT` REIT, `LO` Loan, `RI` Right,
`CO` Commodity, `PE` PrivateEquity, `CP` CommercialPaper. `IX` (Index) and `CR` (Crypto) have asset details but
no position details of their own.

What goes where:

- the instrument's terms (coupon, maturity, issuer, contract size, underlying, ratings, classifications) belong
  to the asset; they are the same in every fund that holds it
- quantities and values belong to the position: nominal or units (e.g.
  `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Positions/Position/Bond/Nominal`), prices,
  market value, accrued interest
- `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Positions/Position/TotalValue` is the full value
  including accrued interest; in fund currency, the total values of all positions must add up to the fund volume
  (its total net asset value). `TotalPercentage` is
  that value relative to the fund (or share class) volume
- cash, fees, receivables and liabilities are positions too (asset types `AC`, `FE`), so the positions add up
  to the net asset value

Identifiers (ISIN, ...) are on the asset; `Position/Identifiers` is optional and only repeats them.

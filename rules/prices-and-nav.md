---
title: Prices and net asset values
keywords: price, prices, preis, preise, NAV, nettoinventarwert, net asset value, kurs, anteilspreis, rücknahmepreis, ausgabepreis, subscription, redemption, fondsvolumen, volume, shares outstanding, umlaufende anteile, estimated, official
---

**Prices belong to the share class**, never to the fund: a fund has no price of its own, only its share classes
do. One `Price` per date:

- `/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/Prices/Price/NavPrice` – NAV per share (required)
- `/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/Prices/Price/SubscriptionPrice` and
  `/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/Prices/Price/RedemptionPrice` – issue and redemption
  price per share
- `/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/Prices/Price/PriceCurrency` and `NavDate` are
  required; `PriceNature` says whether the price is `OFFICIAL`, `ESTIMATED` or `TECHNICAL`
- further price types, different from the official NAV, in `/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/Prices/Price/OtherPrices`

The prices are plain decimals with `PriceCurrency`, not amounts with a `ccy` attribute.

**Net asset values (volumes)** exist on two levels, with the same type:

- fund (or subfund): `/FundsXML4/Funds/Fund/FundDynamicData/TotalAssetValues/TotalAssetValue/TotalNetAssetValue`
- share class: `/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/TotalAssetValues/TotalAssetValue/TotalNetAssetValue`,
  with `/FundsXML4/Funds/Fund/SingleFund/ShareClasses/ShareClass/TotalAssetValues/TotalAssetValue/SharesOutstanding`
  and `Ratio` (the share class's weight in the fund, summing to 100 %)

`TotalNetAssetValue` is a `FundAmountType`: give it in the fund currency and, for a share class in another
currency, also in the share class currency, each `Amount` marked with its flag (see amounts-currencies).
NAV per share × shares outstanding should match the share class net asset value of the same date.

In an umbrella the same elements sit below `/FundsXML4/Funds/Fund/Subfunds/Subfund/ShareClasses/ShareClass` and
`/FundsXML4/Funds/Fund/Subfunds/Subfund/SubfundDynamicData/TotalAssetValues`.

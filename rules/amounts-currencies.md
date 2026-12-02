---
title: Amounts and currencies
keywords: amount, currency, ccy, Währung, Betrag, isFundCcy, isShareClassCcy, multi-currency, FundAmountType, AmountType
---
Monetary values are containers of one or more `Amount` elements, one per currency, each with the attribute `ccy`
(ISO 4217, three upper-case letters):

```xml
<TotalNetAssetValue>
  <Amount ccy="EUR" isFundCcy="true">100000000.00</Amount>
  <Amount ccy="USD">108500000.00</Amount>
</TotalNetAssetValue>
```

Two types are used:

- `AmountType` - `Amount` carries only `ccy` (for example
  `/FundsXML4/AssetMasterData/Asset/AssetDetails/Future/InitialMarginPerContract`).
- `FundAmountType` - `Amount` carries `ccy` and the flags `isFundCcy`, `isSubfundCcy` and `isShareClassCcy`
  that mark which amount is in the fund's, subfund's or share class's currency (for example
  `/FundsXML4/Funds/Fund/FundDynamicData/TotalAssetValues/TotalAssetValue/TotalNetAssetValue` and
  `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Positions/Position/TotalValue`).

The fund's own currency is `/FundsXML4/Funds/Fund/Currency`; an asset's currency is
`/FundsXML4/AssetMasterData/Asset/Currency`. Describe the element to see which type it has.

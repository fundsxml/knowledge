---
title: References between blocks (ID/IDREF, key/keyref)
keywords: reference, UniqueID, IDREF, ID, link, asset, position, keyref, benchmark, Verweis, Referenz
---
Positions, transactions and earnings do not repeat the security's master data; they point to an asset:

| From | To | Constraint |
|---|---|---|
| `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Positions/Position/UniqueID` | `/FundsXML4/AssetMasterData/Asset/UniqueID` | xs:IDREF → xs:ID |
| `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Transactions/Transaction/AssetUniqueID` | `/FundsXML4/AssetMasterData/Asset/UniqueID` | xs:IDREF → xs:ID |
| `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Earnings/Earning/AssetUniqueID` | `/FundsXML4/AssetMasterData/Asset/UniqueID` | xs:IDREF → xs:ID |
| `/FundsXML4/Funds/Fund/FundDynamicData/Benchmarks/Benchmark/BenchmarkID` | `/FundsXML4/Funds/Fund/FundStaticData/Benchmarks/Benchmark/BenchmarkID` | keyref `benchmarkDynamicRef` → key `benchmarkID` (on `Fund`) |

An asset's `UniqueID` is unique in the whole document (xs:ID: it must start with a letter or `_`, so use
`ASSET_AT0000A0XXXX` rather than a bare ISIN). The security identifiers themselves are in
`/FundsXML4/AssetMasterData/Asset/Identifiers` (ISIN, LEI, …); a position can repeat them in
`/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Positions/Position/Identifiers`, but the link is `UniqueID`.
A document with positions therefore also needs `AssetMasterData`, or the IDREFs do not resolve.

---
title: Look-through of target funds
keywords: look-through, look through, target fund, Zielfonds, fund of funds, Dachfonds, decomposed, TPT 95, original portfolio, Durchschau
---
FundsXML models look-through through the fund hierarchy, not with a field on each position that names the fund it
came from:

1. The holding fund has a position in the target fund: the asset is a share class (`AssetType` `SC`, details in
   `/FundsXML4/AssetMasterData/Asset/AssetDetails/ShareClass`), the position's details are in
   `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/Positions/Position/ShareClass`.
2. The target fund is delivered as a fund of its own (another `/FundsXML4/Funds/Fund`) with its own portfolio.
3. Where the decomposed holdings are wanted directly, `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/PositionsDecomposed`
   holds them: the share class holdings replaced by the scaled-down positions of the target fund, with
   `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/PositionsDecomposed/LookThroughLevels` (required)
   and `/FundsXML4/Funds/Fund/FundDynamicData/Portfolios/Portfolio/PositionsDecomposed/LookThroughLimit`.

Template fields that name the source portfolio of a look-through line (such as TPT "original portfolio") are derived
from this hierarchy by the converter; do not add a per-position source-fund element for them.

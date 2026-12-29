import polars as pl

from market import RETURN_STACKED, Cols
from sleeves.common import BONDS, LEGS, WORLD

(
    LEGS
    .select(
        "date",
        pl.coalesce("RSST", pl.col("SPY").add(pl.col("trend"))),
        pl.coalesce("RSIT", pl.col("EFA").add(pl.col("trend"))),
        pl.coalesce("RSSY", pl.col("SPY").add(pl.col("carry"))),
        pl.coalesce("RSBT", BONDS.add(pl.col("trend"))),
        pl.coalesce("RSBY", BONDS.add(pl.col("carry"))),
        pl.coalesce(
            "RSSB",
            pl
            .coalesce(pl.col("VTI").mul(0.654).add(pl.col("VXUS").mul(0.373)), WORLD)
            .add(pl.col("IEF").mul(0.8))
            .sub(pl.col("rf")),
        ),
    )
    .drop_nulls()
    .select("date", pl.exclude("date").log1p())
    .unpivot(index="date", variable_name="ticker", value_name=Cols.LogReturn)
    .sort("ticker", "date")
    .sink_parquet(RETURN_STACKED.joinpath("funds.parquet"))
)

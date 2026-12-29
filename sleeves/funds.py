import polars as pl

from market import RETURN_STACKED, Cols
from sleeves.common import PRICES, RF, TICKER

(
    PRICES
    .pivot(on="ticker", on_columns=TICKER.categories, index="date", values="r")
    .join(pl.scan_parquet(RETURN_STACKED.joinpath("trend.parquet")), on="date")
    .join(pl.scan_parquet(RETURN_STACKED.joinpath("carry.parquet")), on="date")
    .join(RF, on="date")
    .with_columns(
        pl
        .col("SHY")
        .mul(0.2)
        .add(pl.col("IEF").mul(0.45))
        .add(pl.col("TLT").mul(0.05))
        .add(pl.col("rf").mul(0.3))
        .alias("bonds"),
        pl.coalesce(
            pl.col("VTI").mul(0.654).add(pl.col("VXUS").mul(0.373)), "VT"
        ).alias("world"),
    )
    .select(
        "date",
        pl.coalesce("RSST", pl.col("SPY").add(pl.col("trend"))),
        pl.coalesce("RSIT", pl.col("EFA").add(pl.col("trend"))),
        pl.coalesce("RSSY", pl.col("SPY").add(pl.col("carry"))),
        pl.coalesce("RSBT", pl.col("bonds").add(pl.col("trend"))),
        pl.coalesce("RSBY", pl.col("bonds").add(pl.col("carry"))),
        pl.coalesce(
            "RSSB", pl.col("world").add(pl.col("IEF").mul(0.8)).sub(pl.col("rf"))
        ),
    )
    .drop_nulls()
    .select("date", pl.exclude("date").log1p())
    .unpivot(index="date", variable_name="ticker", value_name=Cols.LogReturn)
    .sort("ticker", "date")
    .sink_parquet(RETURN_STACKED.joinpath("funds.parquet"))
)

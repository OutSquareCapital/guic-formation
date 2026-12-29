import polars as pl

from market import RETURN_STACKED
from sleeves.common import ASSETS, beta, crossover, replica, sleeve

(
    ASSETS
    .with_columns(
        pl.col("excess_r").fill_null(0).log1p().cum_sum().over("ticker").alias("level")
    )
    .with_columns(pl.col("level").pipe(crossover).alias("position"))
    .pipe(replica)
    .join(sleeve("RSST"), on="date", how="left")
    .sort("date")
    .select(
        "date",
        pl.coalesce(
            "sleeve", pl.col("sleeve").is_not_null().pipe(beta).mul(pl.col("replica"))
        ).alias("trend"),
    )
    .sink_parquet(RETURN_STACKED.joinpath("trend.parquet"))
)

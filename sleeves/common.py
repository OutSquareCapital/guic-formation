import math

import polars as pl

from market import CLEAN, RETURN_STACKED, get_all_names

TICKER = get_all_names().pipe(pl.Enum)
UNIVERSE = Seq(
    "SPY", "EFA", "EEM", "IEF", "TLT", "UUP", "FXE", "FXY", "GLD", "USO", "DBC"
)

PRICES = (
    pl
    .scan_parquet(CLEAN.joinpath("*.parquet"))
    .select("date", pl.col("ticker").cast(TICKER), pl.col("close").cast(pl.Float64))
    .sort("ticker", "date")
    .with_columns(pl.col("close").pct_change().over("ticker").alias("r"))
)
WIDE = PRICES.pivot(
    on="ticker", on_columns=TICKER.categories, index="date", values="r"
)
WORLD = pl.coalesce("VT", pl.mean_horizontal("VTI", "EFA"))


def monthly(index: str) -> pl.LazyFrame:
    return (
        pl
        .scan_parquet(RETURN_STACKED.joinpath("clean.parquet"))
        .filter(pl.col("ticker").eq(index))
        .sort("date")
        .select(
            pl.col("date").dt.truncate("1mo").alias("m"),
            pl.col("close").pct_change().alias("r"),
        )
    )


RF = (
    PRICES
    .filter(pl.col("ticker").eq("SPY"))
    .select("date", pl.col("date").dt.truncate("1mo").alias("m"))
    .join(monthly("Treasury Bill"), on="m", how="left")
    .sort("date")
    .select(
        "date",
        pl
        .col("r")
        .fill_null(strategy="forward")
        .log1p()
        .truediv(pl.len().over("m"))
        .exp()
        .sub(1)
        .alias("rf"),
    )
)
LEGS = (
    WIDE
    .join(pl.scan_parquet(RETURN_STACKED.joinpath("trend.parquet")), on="date")
    .join(pl.scan_parquet(RETURN_STACKED.joinpath("carry.parquet")), on="date")
    .join(RF, on="date")
)
BONDS = (
    pl
    .col("SHY")
    .mul(0.2)
    .add(pl.col("IEF").mul(0.45))
    .add(pl.col("TLT").mul(0.05))
    .add(pl.col("rf").mul(0.3))
)

ASSETS = (
    PRICES
    .filter(pl.col("ticker").is_in(UNIVERSE))
    .join(RF, on="date", how="left")
    .sort("ticker", "date")
    .with_columns(
        pl.col("r").sub(pl.col("rf")).alias("excess_r"),
        pl
        .lit(0.1)
        .truediv(pl.col("r").rolling_std(63).mul(math.sqrt(252)))
        .shift(1)
        .over("ticker")
        .alias("sizing"),
    )
)


def crossover(level: pl.Expr) -> pl.Expr:
    windows = Seq(5, 10, 21, 42, 63, 126, 189, 252, 378, 504)
    return (
        windows
        .iter()
        .product(windows)
        .filter(lambda pair: pair[0] < pair[1] and pair[0] <= 126 and pair[1] >= 21)
        .map(lambda pair: level.rolling_mean(pair[0]).sub(level.rolling_mean(pair[1])))
        .map(lambda spread: spread.truediv(spread.rolling_std(252)).tanh())
        .pipe(lambda zs: pl.mean_horizontal(zs, ignore_nulls=False))
        .shift(1)
        .over("ticker")
    )


def replica(positions: pl.LazyFrame) -> pl.LazyFrame:
    leg = pl.col("position").mul(pl.col("sizing")).mul(pl.col("excess_r"))
    return (
        positions
        .group_by("date")
        .agg(leg.mean().alias("replica"), leg.count().alias("assets"))
        .filter(pl.col("assets").ge(6))
        .drop("assets")
    )


def sleeve(fund: str) -> pl.LazyFrame:
    return (
        PRICES
        .filter(pl.col("ticker").is_in(Seq(fund, "SPY")))
        .group_by("date")
        .agg(
            pl
            .col("r")
            .filter(pl.col("ticker").eq(fund))
            .first()
            .sub(pl.col("r").filter(pl.col("ticker").eq("SPY")).first())
            .alias("sleeve")
        )
    )


def beta(fit: pl.Expr) -> pl.Expr:
    return pl.cov(pl.col("sleeve").filter(fit), pl.col("replica").filter(fit)).truediv(
        pl.col("replica").filter(fit).var()
    )

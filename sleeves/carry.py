from datetime import date

import polars as pl

from market import DATA, RETURN_STACKED
from sleeves.common import (
    ASSETS,
    PRICES,
    RF,
    TICKER,
    beta,
    crossover,
    monthly,
    replica,
    sleeve,
)

FUTURES = Dict(
    USO="CL=F", CPER="HG=F", CORN="ZC=F", WEAT="ZW=F", SOYB="ZS=F", CANE="SB=F"
)
FUTURE = FUTURES.values().pipe(pl.Enum)
REAL_FROM = date(2024, 6, 1)

uso = pl.col("roll").filter(pl.col("ticker").eq("USO")).first()
tbill = pl.col("DTB3")
us = pl.col("IR3TIB01USM156N")
fit = pl.col("sleeve").is_not_null()
daily = (
    ASSETS
    .join(
        pl.scan_parquet(DATA.joinpath("dividends", "clean.parquet")).with_columns(
            pl.col("ticker").cast(TICKER)
        ),
        on=Seq("date", "ticker"),
        how="left",
    )
    .join(
        PRICES
        .filter(pl.col("ticker").is_in(FUTURES.keys()))
        .with_columns(
            pl
            .col("ticker")
            .replace_strict(FUTURES, return_dtype=FUTURE)
            .alias("future")
        )
        .join(
            pl
            .scan_parquet(DATA.joinpath("futures", "clean.parquet"))
            .filter(pl.col("ticker").is_in(FUTURES.values()))
            .sort("ticker", "date")
            .select(
                "date",
                pl.col("ticker").cast(FUTURE).alias("future"),
                pl.col("close").pct_change().over("ticker").alias("r_future"),
            ),
            on=Seq("date", "future"),
            how="left",
        )
        .join(RF, on="date", how="left")
        .sort("ticker", "date")
        .with_columns(
            pl.col("r").sub(pl.col("r_future")).sub(pl.col("rf")).alias("roll")
        )
        .with_columns(
            pl
            .when(pl.col("roll").abs().lt(0.2))
            .then("roll")
            .rolling_mean(504, min_samples=252)
            .over("ticker")
            .mul(252)
            .alias("roll")
        )
        .group_by("date")
        .agg(
            uso.alias("USO"),
            uso
            .mul(0.6)
            .add(pl.col("roll").filter(pl.col("ticker").ne("USO")).mean().mul(0.4))
            .alias("DBC"),
        )
        .unpivot(index="date", variable_name="ticker", value_name="roll")
        .with_columns(pl.col("ticker").cast(TICKER)),
        on=Seq("date", "ticker"),
        how="left",
    )
    .sort("date")
    .join_asof(
        pl
        .scan_parquet(DATA.joinpath("fred", "clean.parquet"))
        .group_by("date")
        .agg(
            iterator.of(
                "DTB3",
                "DGS10",
                "DGS30",
                "IR3TIB01USM156N",
                "IR3TIB01EZM156N",
                "IR3TIB01JPM156N",
                "IR3TIB01GBM156N",
                "IR3TIB01CAM156N",
                "IR3TIB01SEM156N",
                "IR3TIB01CHM156N",
            ).map(
                lambda series: (
                    pl
                    .col("close")
                    .filter(pl.col("ticker").eq(series))
                    .first()
                    .alias(series)
                )
            )
        )
        .sort("date")
        .select("date", pl.exclude("date").fill_null(strategy="forward").truediv(100)),
        on="date",
    )
    .sort("ticker", "date")
    .with_columns(
        pl
        .when(pl.col("ticker").is_in(Seq("SPY", "EFA", "EEM")))
        .then(
            pl
            .col("dividend")
            .fill_null(0)
            .rolling_sum_by("date", "365d")
            .over("ticker")
            .truediv(pl.col("close"))
            .sub(tbill)
        )
        .when(pl.col("ticker").eq("IEF"))
        .then(pl.col("DGS10").sub(tbill))
        .when(pl.col("ticker").eq("TLT"))
        .then(pl.col("DGS30").sub(tbill))
        .when(pl.col("ticker").eq("FXE"))
        .then(pl.col("IR3TIB01EZM156N").sub(us))
        .when(pl.col("ticker").eq("FXY"))
        .then(pl.col("IR3TIB01JPM156N").sub(us))
        .when(pl.col("ticker").eq("UUP"))
        .then(
            us.sub(
                pl.mean_horizontal(
                    "IR3TIB01EZM156N",
                    "IR3TIB01JPM156N",
                    "IR3TIB01GBM156N",
                    "IR3TIB01CAM156N",
                    "IR3TIB01SEM156N",
                    "IR3TIB01CHM156N",
                )
            )
        )
        .when(pl.col("ticker").eq("GLD"))
        .then(tbill.neg())
        .otherwise(pl.col("roll"))
        .alias("carry")
    )
    .with_columns(
        pl
        .col("carry")
        .shift(1)
        .sign()
        .over("ticker")
        .mul(0.75)
        .add(pl.col("carry").pipe(crossover).mul(0.25))
        .alias("position")
    )
    .pipe(replica)
    .join(
        ASSETS.group_by("date").agg(
            pl.col("r").abs().mul(pl.col("sizing")).mean().alias("shock")
        ),
        on="date",
    )
    .join(sleeve("RSSY"), on="date", how="left")
    .with_columns(
        pl.col("date").dt.truncate("1mo").alias("m"), fit.pipe(beta).alias("beta")
    )
    .with_columns(
        pl.col("sleeve").sub(pl.col("beta").mul(pl.col("replica"))).alias("eps")
    )
    .with_columns(
        pl.col("eps").sub(pl.col("eps").filter(fit).mean()),
        iterator
        .of(0.25, 0.5, 0.75)
        .map(
            lambda q: pl.col("shock").gt(
                pl.col("shock").filter(fit).quantile(q, "linear")
            )
        )
        .pipe(pl.sum_horizontal)
        .alias("shock_class"),
    )
)
pool = (
    daily
    .filter(fit)
    .sort("date")
    .select(
        "shock_class", "eps", pl.int_range(pl.len()).over("shock_class").alias("draw")
    )
)
log_return = pl.col("log_return")
(
    iterator
    .of(
        daily
        .filter(pl.col("date").lt(REAL_FROM))
        .join(
            monthly("Futures Yield")
            .join(monthly("Treasury Bill"), on="m")
            .select("m", pl.col("r").sub(pl.col("r_right")).alias("fy")),
            on="m",
        )
        .filter(pl.col("m").gt(pl.col("m").min()))
        .join(
            pool.group_by("shock_class").agg(pl.len().alias("pool_size")),
            on="shock_class",
        )
        .with_columns(
            pl.col("date").hash(0).mod(pl.col("pool_size")).cast(pl.Int64).alias("draw")
        )
        .drop("eps")
        .join(pool, on=Seq("shock_class", "draw"))
        .with_columns(
            pl
            .col("beta")
            .mul(pl.col("replica"))
            .add(pl.col("eps"))
            .log1p()
            .alias("log_return")
        )
        .select(
            "date",
            log_return
            .add(
                pl
                .col("fy")
                .log1p()
                .sub(log_return.sum().over("m"))
                .truediv(pl.len().over("m"))
            )
            .exp()
            .sub(1)
            .alias("carry"),
        ),
        daily.filter(pl.col("date").ge(REAL_FROM), fit).select(
            "date", pl.col("sleeve").alias("carry")
        ),
    )
    .pipe(pl.concat)
    .sort("date")
    .sink_parquet(RETURN_STACKED.joinpath("carry.parquet"))
)

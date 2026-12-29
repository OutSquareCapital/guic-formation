from typing import Final

import plotly.express as px
import polars as pl
from plotly.graph_objects import Figure

from market import (
    RETURN_STACKED,
    TEMPLATE,
    Cols,
    log_equity_dd,
    portfolios,
)
from sleeves.common import BONDS, LEGS, WIDE, WORLD

BENCHMARK: Final = "60/40"
STOCKS: Final = pl.mean_horizontal("SPY", "EFA")
TOTAL_RETURN: Final = Cols.LogReturn.col().sum().exp().sub(1).mul(100)
SIMPLE: Final = Cols.LogReturn.col().exp().sub(1)
EXCESS: Final = SIMPLE.sub(pl.col("rf"))
RELATIVE: Final = Cols.LogReturn.col().sub(pl.col("benchmark"))


def allocate(exposures: pl.DataFrame) -> pl.LazyFrame:
    stocks = pl.col("stocks")
    trend = pl.col("trend")
    carry = pl.col("carry")
    rssb = pl.lit(100).sub(trend).sub(carry)
    rsit = stocks.sub(rssb).truediv(2)
    rssy = (
        stocks
        .add(carry)
        .sub(100)
        .clip(lower_bound=0)
        .add(pl.min_horizontal(rsit, carry))
        .truediv(2)
    )
    return exposures.lazy().select(
        "portfolio",
        "stocks",
        pl.lit(200).sub(stocks).sub(trend).sub(carry).alias("bonds"),
        "trend",
        "carry",
        rsit.sub(rssy).alias("RSST"),
        rsit.alias("RSIT"),
        rssb.alias("RSSB"),
        rssy.alias("RSSY"),
        trend.sub(rsit.mul(2)).add(rssy).alias("RSBT"),
        carry.sub(rssy).alias("RSBY"),
    )


def backtest(exposures: pl.DataFrame) -> pl.DataFrame:
    return (
        portfolios(
            pl.concat((
                pl.scan_parquet(RETURN_STACKED.joinpath("funds.parquet")),
                WIDE.select(
                    Cols.Date,
                    pl.lit(BENCHMARK).alias(Cols.Ticker),
                    WORLD
                    .mul(0.6)
                    .add(pl.col("IEF").mul(0.4))
                    .log1p()
                    .alias(Cols.LogReturn),
                ).drop_nulls(),
            )),
            pl.concat((
                exposures.pipe(allocate).unpivot(
                    on=pl.selectors.starts_with("RS"),
                    index="portfolio",
                    variable_name=Cols.Ticker,
                    value_name="weight",
                ),
                pl.LazyFrame({
                    "portfolio": BENCHMARK,
                    Cols.Ticker: BENCHMARK,
                    "weight": 100.0,
                }),
            )),
            aligned=True,
        )
        .join(
            pl.concat((
                exposures
                .pipe(allocate)
                .join(LEGS, how="cross", suffix="_return")
                .select(
                    Cols.Date,
                    pl.col("portfolio").alias(Cols.Ticker),
                    pl.col("stocks").mul(STOCKS).alias("stocks_leg"),
                    pl.col("bonds").mul(BONDS).alias("bonds_leg"),
                    pl.col("trend").mul(pl.col("trend_return")).alias("trend_leg"),
                    pl.col("carry").mul(pl.col("carry_return")).alias("carry_leg"),
                ),
                LEGS.select(
                    Cols.Date,
                    pl.lit(BENCHMARK).alias(Cols.Ticker),
                    WORLD.mul(60).alias("stocks_leg"),
                    pl.col("IEF").mul(40).alias("bonds_leg"),
                    pl.lit(0.0).alias("trend_leg"),
                    pl.lit(0.0).alias("carry_leg"),
                ),
            )),
            on=(Cols.Date, Cols.Ticker),
        )
        .join(
            LEGS.select(Cols.Date, "rf", STOCKS.alias("stock_return")),
            on=Cols.Date,
        )
        .sort(Cols.Ticker, Cols.Date)
        .with_columns(
            Cols.LogReturn
            .col()
            .filter(Cols.Ticker.col().eq(BENCHMARK))
            .first()
            .over(Cols.Date)
            .alias("benchmark")
        )
        .with_columns(
            pl.col("roc").exp().sub(1).mul(100).alias("rolling_return"),
            SIMPLE
            .rolling_std(252)
            .mul(16)
            .mul(100)
            .over(Cols.Ticker)
            .alias("rolling_vol"),
            EXCESS
            .rolling_mean(252)
            .truediv(EXCESS.rolling_std(252))
            .mul(16)
            .over(Cols.Ticker)
            .alias("rolling_sharpe"),
            RELATIVE
            .rolling_sum(252)
            .exp()
            .sub(1)
            .mul(100)
            .over(Cols.Ticker)
            .alias("rolling_relative_return"),
            pl
            .rolling_corr(SIMPLE, pl.col("stock_return"), window_size=252)
            .over(Cols.Ticker)
            .alias("rolling_stock_corr"),
            SIMPLE.rolling_skew(252).over(Cols.Ticker).alias("rolling_skew"),
            SIMPLE
            .rolling_kurtosis(252)
            .over(Cols.Ticker)
            .alias("rolling_kurtosis"),
        )
        .collect()
    )


def period_returns(df: pl.DataFrame, every: str) -> pl.LazyFrame:
    return (
        df
        .lazy()
        .group_by(Cols.Ticker, Cols.Date.col().dt.truncate(every))
        .agg(TOTAL_RETURN.alias("return"))
        .sort(Cols.Ticker, Cols.Date)
    )


def stats(df: pl.DataFrame) -> pl.DataFrame:
    annualized = Cols.LogReturn.col().mean().mul(252).exp().sub(1).mul(100)
    max_drawdown = Cols.LogReturn.col().cum_sum().pipe(log_equity_dd).min()
    rolling_return = (
        Cols.LogReturn.col().rolling_sum(252).exp().sub(1).mul(100)
    )
    period_return = pl.col("return")
    return (
        df
        .lazy()
        .group_by(Cols.Ticker)
        .agg(
            TOTAL_RETURN.alias("Total return %"),
            annualized.alias("Annualized return %"),
            SIMPLE.std().mul(16).mul(100).alias("Volatility %"),
            EXCESS
            .mean()
            .truediv(EXCESS.std())
            .mul(16)
            .alias("Sharpe"),
            EXCESS
            .mean()
            .truediv(EXCESS.clip(upper_bound=0).pow(2).mean().sqrt())
            .mul(16)
            .alias("Sortino"),
            max_drawdown.alias("Max drawdown %"),
            annualized.truediv(max_drawdown.abs()).alias("Return / max drawdown"),
            pl
            .col("stocks_leg")
            .std()
            .truediv(pl.sum_horizontal(pl.selectors.ends_with("_leg").std()))
            .mul(100)
            .alias("Risk from stocks %"),
            RELATIVE
            .rolling_sum(756)
            .min()
            .exp()
            .sub(1)
            .mul(100)
            .alias("Worst 3y vs benchmark %"),
            rolling_return.mean().alias("Average rolling 1y %"),
            rolling_return.max().alias("Best rolling 1y %"),
            rolling_return.min().alias("Worst rolling 1y %"),
        )
        .join(
            period_returns(df, "1mo")
            .group_by(Cols.Ticker)
            .agg(
                period_return.min().alias("Worst month %"),
                period_return.gt(0).mean().mul(100).alias("Positive months %"),
            ),
            on=Cols.Ticker,
        )
        .sort(Cols.Ticker)
        .with_columns(pl.selectors.float().cast(pl.Float64).round(2))
        .collect()
        .transpose(
            include_header=True,
            header_name="stat",
            column_names=Cols.Ticker,
        )
    )


def plot(df: pl.DataFrame, y: str, title: str, log_y: bool) -> Figure:
    return px.line(
        df,
        x=Cols.Date,
        y=y,
        color=Cols.Ticker,
        template=TEMPLATE,
        title=title,
        log_y=log_y,
    )

import marimo

__generated_with = "0.26.1"
app = marimo.App(width="full")

with app.setup(hide_code=True):
    from datetime import date
    from typing import Final, TypedDict
    from collections.abc import Sequence
    import marimo as mo
    import plotly.express as px
    import polars as pl

    from allocation import (
        STOCKS,
        TOTAL_RETURN,
        allocate,
        backtest,
        period_returns,
        plot,
        stats,
    )
    from market import TEMPLATE, Cols
    from sleeves.common import BONDS, LEGS

    class Alloc(TypedDict):
        portfolio: str
        stocks: int
        trend: int
        carry: int

    def retained(*alloc: Alloc) -> pl.DataFrame:
        return pl.from_dicts(alloc)

    RETAINED: Final = retained(
        {"portfolio": "Max alts", "stocks": 75, "trend": 50, "carry": 50},
        {"portfolio": "EW", "stocks": 75, "trend": 40, "carry": 40},
        {"portfolio": "Max bonds", "stocks": 75, "trend": 25, "carry": 25},
        {"portfolio": "50/50/50/50", "stocks": 50, "trend": 50, "carry": 50},
    )
    retained_backtest = backtest(RETAINED)
    components = (
        LEGS
        .select(
            Cols.Date,
            STOCKS.sub(pl.col("rf")).alias("stocks"),
            BONDS.sub(pl.col("rf")).alias("bonds"),
            "trend",
            "carry",
        )
        .sort(Cols.Date)
        .collect()
    )


@app.cell(hide_code=True)
def _():
    mo.md(r"""
    # Allocation proposal for the GUIC core portfolio

    ## Analysis

    As voted by the GUIC members, `75%` (on a 200% leveraged total) of the allocation will be in stocks.

    Due to the fact that there's no `trend + carry` stacked ETF, and that we wanted a *50 US/50 international* split for stocks, the actual possibilities were constrained.

    It's why we can't, for example, choose `75% stocks/62.5% trend/62.5% carry`.

    Trend and carry have zero correlation over the full period, and a similar volatility. A naive equal weighting is therefore the best we can do for them.

    In consequence, the only question remaining was: *how many bonds do we want*?

    And it's why we end up with 3 retained possibilities for the final allocation split.

    The proposed splits are:

    - **equal weighted** (`EW`) split. 75% stocks, the rest is split almost equally between trend, carry, and bonds, with a slight over-allocation to bonds since they are much less volatile
    - **max alts** split, which maximizes *trend* and *carry* allocations relative to bonds
    - **max bonds** split, which, you guessed it, favors bonds: three times more than trend or carry, so that each of the three carries about the same risk.

    ## Portfolio manager recommendation

    I recommend going with the `max alts` variant.

    The carry and trend strategies can both be directionally long bonds, which is the same as the bonds sleeve.

    More importantly, bonds have a much lower stdev than trend and carry.

    This means that even if the correlation is lower for bonds, their "diversification power" is lower than trend and carry, because, picture the following situation:

    ---
    > My bonds worked great! They were perfectly anti-correlated to stocks, they went up 3%!

    Cool, I guess? Stocks went down 15% during the same period.

    ---
    """)


@app.cell(hide_code=True)
def _():
    mo.md(r"""
    # Portfolio weights
    """)


@app.cell(hide_code=True)
def _():
    (
        RETAINED
        .pipe(allocate)
        .unpivot(
            on=("stocks", "bonds", "trend", "carry"),
            index="portfolio",
            variable_name="asset",
            value_name="exposure",
        )
        .collect()
        .pipe(
            px.bar,
            x="asset",
            y="exposure",
            color="portfolio",
            color_discrete_map=iterator
            .from_iter(
                retained_backtest.get_column(Cols.Ticker).unique().sort()
            )
            .zip(px.colors.qualitative.Plotly)
            .collect(dict[str | int, str]),
            barmode="group",
            text_auto=True,
            template=TEMPLATE,
            title="Exposure by asset %",
        )
    )


@app.cell(hide_code=True)
def _():
    colors = (
        iterator
        .of("RSST", "RSIT", "RSSB", "RSSY", "RSBT", "RSBY")
        .zip(px.colors.qualitative.Plotly)
        .collect(dict[str | int, str])
    )
    (
        RETAINED
        .pipe(allocate)
        .unpivot(
            on=pl.selectors.starts_with("RS"),
            index="portfolio",
            variable_name="etf",
            value_name="weight",
        )
        .filter(pl.col("weight").gt(0))
        .collect()
        .pipe(
            px.pie,
            names="etf",
            values="weight",
            color="etf",
            color_discrete_map=colors,
            facet_col="portfolio",
            template=TEMPLATE,
            title="Weight by ETF %",
        )
        .update_traces(textinfo="label+percent", sort=False)
    )


@app.cell(hide_code=True)
def _():
    mo.md(r"""
    # Full history since **December 2007**

    ## Data sources

    To extend the history, each fund has been simulated before its launch with various techniques ([Click to see the full methodology (in French)](https://github.com/OutSquareCapital/guic-formation/blob/master/return-stacked-research.md)).


    Below are the details:

    | ETF | Real fund since | Simulated before with |
    |-----|-----------------|-----------------------|
    | **RSBT** | February 2023 | US Treasury ETFs + trend |
    | **RSST** | September 2023 | US stocks (SPY) + trend |
    | **RSSB** | December 2023 | Global stocks (VTI, VXUS, VT, EFA) + US Treasuries (IEF) |
    | **RSSY** | May 2024 | US stocks (SPY) + carry |
    | **RSBY** | August 2024 | US Treasury ETFs + carry |
    | **RSIT** | May 2026[^1] | International stocks (EFA) + trend |

    ## Benchmark: 60/40

    | Weight | Asset | ETF |
    |--------|-------|-----|
    | **60%** | Global stocks | VT (50% VTI + 50% EFA before June 2008)  |
    | **40%** | US Treasuries (7-10 years) | IEF |

    ---

    ## How to read the numbers

    | Term | In plain words | Better when |
    |------|----------------|-------------|
    | **Annualized return** | Average growth per year | higher |
    | **Volatility** | How much the portfolio moves up and down | lower |
    | **Sharpe** | Return above cash, for each unit of volatility | higher |
    | **Sortino** | Same as Sharpe, but only counts the bad days as risk | higher |
    | **Max drawdown** | Worst loss from a peak to the following low | closer to 0 |
    | **Return / max drawdown** | Yearly return compared to the worst loss | higher |
    | **Risk from stocks** | Share of the risk of the portfolio carried by stocks.[^2] | lower |
    | **Worst 3y vs benchmark** | Worst result against the 60/40 over any 3 years | closer to 0 |
    | **Rolling 1y `stat`** | The same number, recomputed every day over the last year. `stat` being volatility, returns, etc. | |
    | **Correlation with stocks** | 1: moves with stocks. 0: no link. -1: moves the opposite way | lower |
    | **Skew** | Which side the extreme days are on. Negative: the biggest moves are mostly losses | higher |
    | **Kurtosis** | How often extreme days happen. 0 is a normal bell curve, higher means more surprises | lower |

    [^1]: `RSIT` is only partly simulated since September 2023. Its trend part comes from the real `RSST`.

    [^2]: *risk* being defined by the standard deviation, without taking into account correlation. That's why stocks take up 81% of the risk of a 60/40: they are much more volatile than bonds.
    """)


@app.cell(hide_code=True)
def _():
    stats(retained_backtest)


@app.cell(hide_code=True)
def _():
    mo.md(r"""
    # Portfolio components visualized
    """)


@app.cell(hide_code=True)
def _():
    (
        components.with_columns(
            pl.exclude(Cols.Date).add(1).cum_prod().mul(100)
        ).pipe(
            px.line,
            x=Cols.Date,
            y=["stocks", "bonds", "trend", "carry"],
            template=TEMPLATE,
            title="Components equity above cash, base 100",
            log_y=True,
        )
    )


@app.cell(hide_code=True)
def _():
    weekly_components = (
        components
        .lazy()
        .group_by(Cols.Date.col().dt.truncate("1w"))
        .agg(pl.exclude(Cols.Date).sum())
        .sort(Cols.Date)
        .collect()
    )
    return (weekly_components,)


@app.cell(hide_code=True)
def _(weekly_components):
    (
        weekly_components.select(
            Cols.Date,
            *iterator
            .of("stocks", "bonds", "trend", "carry")
            .combinations(2)
            .map_star(
                lambda a, b: pl.rolling_corr(a, b, window_size=52).alias(
                    f"{a} / {b}"
                )
            ),
        ).pipe(
            lambda df: px.line(
                df,
                x=Cols.Date,
                y=df.drop(Cols.Date).columns,
                template=TEMPLATE,
                title="Rolling 1y correlation of weekly returns",
            )
        )
    )


@app.cell(hide_code=True)
def _(weekly_components):
    (
        weekly_components
        .drop(Cols.Date)
        .corr()
        .pipe(
            lambda df: px.imshow(
                df,
                x=df.columns,
                y=df.columns,
                zmin=-1,
                zmax=1,
                color_continuous_scale="RdBu_r",
                text_auto=".2f",
                template=TEMPLATE,
                title="Correlation of weekly returns",
            )
        )
    )


@app.cell(hide_code=True)
def _():
    mo.md(r"""
    # Portfolio proposals visualized
    """)


@app.cell(hide_code=True)
def _():
    (
        period_returns(retained_backtest, "1y")
        .select(
            Cols.Date.col().dt.year(),
            Cols.Ticker,
            pl.col("return").cast(pl.Float64).round(1),
        )
        .filter(Cols.Date.col().gt(2007))
        .collect()
        .pipe(
            px.density_heatmap,
            x=Cols.Date,
            y=Cols.Ticker,
            z="return",
            color_continuous_scale="RdYlGn",
            color_continuous_midpoint=0,
            text_auto=True,
            template=TEMPLATE,
            title="Returns per year (%)",
        )
        .update_xaxes(type="category")
    )


@app.cell(hide_code=True)
def _():
    plot(retained_backtest, "pct_equity", "Equity, base 100", log_y=True)


@app.cell(hide_code=True)
def _():
    plot(retained_backtest, "dd", "Drawdowns %", log_y=False)


@app.cell(hide_code=True)
def _():
    plot(
        retained_backtest,
        "rolling_return",
        "Rolling 1y return %",
        log_y=False,
    ).add_hline(0)


@app.cell(hide_code=True)
def _():
    plot(
        retained_backtest,
        "rolling_vol",
        "Rolling 1y volatility %",
        log_y=False,
    )


@app.cell(hide_code=True)
def _():
    plot(
        retained_backtest, "rolling_sharpe", "Rolling 1y Sharpe", log_y=False
    ).add_hline(0)


@app.cell(hide_code=True)
def _():
    plot(
        retained_backtest,
        "rolling_relative_return",
        "Rolling 1y return vs 60/40 %",
        log_y=False,
    ).add_hline(0)


@app.cell(hide_code=True)
def _():
    plot(
        retained_backtest,
        "rolling_stock_corr",
        "Rolling 1y correlation with stocks",
        log_y=False,
    )


@app.cell(hide_code=True)
def _():
    plot(retained_backtest, "rolling_skew", "Rolling 1y skew", log_y=False)


@app.cell(hide_code=True)
def _():
    plot(
        retained_backtest,
        "rolling_kurtosis",
        "Rolling 1y kurtosis",
        log_y=False,
    )


@app.cell(hide_code=True)
def _():
    (
        retained_backtest
        .lazy()
        .join(
            pl.LazyFrame({
                "crisis": Seq(
                    "Financial crisis 2007-09",
                    "Euro debt 2010",
                    "Euro debt 2011",
                    "China and oil 2015-16",
                    "Fed tightening 2018",
                    "Covid 2020",
                    "Inflation 2022",
                    "Rates 2023",
                    "Tariffs 2025",
                ),
                "start": (
                    date(2007, 12, 1),
                    date(2010, 4, 23),
                    date(2011, 7, 22),
                    date(2015, 5, 21),
                    date(2018, 9, 20),
                    date(2020, 2, 19),
                    date(2021, 12, 31),
                    date(2023, 7, 31),
                    date(2025, 2, 19),
                ),
                "end": (
                    date(2009, 3, 9),
                    date(2010, 7, 2),
                    date(2011, 10, 3),
                    date(2016, 2, 11),
                    date(2018, 12, 24),
                    date(2020, 3, 23),
                    date(2022, 10, 14),
                    date(2023, 10, 27),
                    date(2025, 4, 8),
                ),
            }),
            how="cross",
        )
        .filter(
            Cols.Date.col().gt(pl.col("start")),
            Cols.Date.col().le(pl.col("end")),
        )
        .group_by("crisis", "start", Cols.Ticker)
        .agg(TOTAL_RETURN.alias("return"))
        .sort("start", Cols.Ticker)
        .collect()
        .pipe(
            px.bar,
            x="crisis",
            y="return",
            color=Cols.Ticker,
            barmode="group",
            template=TEMPLATE,
            title="Return by crisis %",
        )
    )


if __name__ == "__main__":
    app.run()

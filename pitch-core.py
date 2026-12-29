import marimo

__generated_with = "0.26.1"
app = marimo.App(width="full", layout_file="layouts/pitch-core.slides.json")

with app.setup(hide_code=True):
    from dataclasses import dataclass
    from enum import StrEnum, auto
    from pathlib import Path
    from typing import Self, Final

    import marimo as mo
    import plotly.express as px
    import polars as pl
    import yfinance as yf
    from pyochain.abc import PyoIterator, PyoSequence

    PARQUET: Final[str] = ".parquet"
    DATA: Final[Path] = Path("data")
    RAW: Final[Path] = DATA.joinpath("raw")
    CLEAN: Final[Path] = DATA.joinpath("clean")
    RETURN_STACKED: Final[Path] = DATA.joinpath("return_stacked")
    TEMPLATE: Final[str] = "plotly_dark"

    class Cols(StrEnum):
        Date = auto()
        Close = auto()
        Ticker = auto()
        LogReturn = auto()

        def col(self) -> pl.Expr:
            return pl.col(self.value)

    class Etf(StrEnum):
        RSST = "RSST"
        RSIT = "RSIT"
        RSSB = "RSSB"
        RSSY = "RSSY"
        RSBT = "RSBT"
        RSBY = "RSBY"

    @dataclass(slots=True)
    class Ticker:
        name: str
        raw: Path
        clean: Path

        @classmethod
        def from_name(cls, name: str) -> Self:
            raw = RAW.joinpath(name).with_suffix(PARQUET)
            clean = CLEAN.joinpath(name).with_suffix(PARQUET)
            return cls(name, raw, clean)

        def scan(self, raw: bool = False) -> pl.LazyFrame:
            path = self.raw if raw else self.clean
            return pl.scan_parquet(path)

        def download(self) -> Self:
            data = yf.download(self.name, period="max")
            pl.from_pandas(data, include_index=True).write_parquet(self.raw)
            return self

        # TODO: correctly handle volume updates. Would add a lot of complexity
        def update(self) -> None:
            old = self.scan()
            anchor = (
                old.select(Cols.Date.col().top_k(2).min()).collect().item()
            )
            on_anchor = Cols.Date.col().eq(anchor)
            new = (
                pl
                .from_pandas(
                    yf.download(self.name, start=anchor), include_index=True
                )
                .lazy()
                .pipe(self.normalize)
            )
            ratio = (
                new
                .filter(on_anchor)
                .select(Cols.Close.col().alias("ratio"))
                .join(old.filter(on_anchor).select(Cols.Close), how="cross")
                .select(pl.col("ratio").truediv(Cols.Close.col()))
            )
            (
                pl
                .concat([
                    old
                    .filter(Cols.Date.col().lt(anchor))
                    .join(ratio, how="cross")
                    .with_columns(
                        pl.selectors
                        .float()
                        .exclude("ratio")
                        .mul(pl.col("ratio"))
                    )
                    .drop("ratio"),
                    new,
                ])
                .collect()
                .write_parquet(self.clean)
            )

        def cleaned(self) -> pl.LazyFrame:
            return self.normalize(pl.scan_parquet(self.raw))

        def normalize(self, lf: pl.LazyFrame) -> pl.LazyFrame:
            prefix = "('"
            suffix = f"', '{self.name}')"
            return (
                lf
                .select(
                    pl.col("Date").name.to_lowercase(),
                    pl
                    .all()
                    .exclude("Date")
                    .name.replace(suffix, "", literal=True)
                    .name.replace(prefix, "", literal=True)
                    .name.to_lowercase(),
                )
                .with_columns(pl.lit(self.name).alias(Cols.Ticker))
                .cast({
                    Cols.Date: pl.Date,
                    pl.selectors.float(): pl.Float32,
                    "volume": pl.UInt64(),
                })
            )

    def get_all_names(folder: Path = CLEAN) -> PyoIterator[str]:
        return iterator.from_iter(folder.glob(f"*{PARQUET}")).map(
            lambda p: p.stem
        )


@app.cell(hide_code=True)
def _():
    tickers = mo.ui.text(label="Add tickers", full_width=True)

    button = mo.ui.run_button(label="Download", kind="success")
    refresh = mo.ui.run_button(label="Refresh prices")
    get_slots, set_slots = mo.state(
        pl.DataFrame(schema={Cols.Ticker: pl.String, "weight": pl.Float64})
    )
    get_portfolios, set_portfolios = mo.state(
        pl.DataFrame(
            schema={
                "portfolio": pl.String,
                Cols.Ticker: pl.String,
                "weight": pl.Float64,
            }
        )
    )
    return (
        button,
        get_portfolios,
        get_slots,
        refresh,
        set_portfolios,
        set_slots,
        tickers,
    )


@app.cell(hide_code=True)
def _(get_slots):
    slots = mo.ui.array(
        iterator
        .from_iter(get_slots().iter_rows())
        .map_star(
            lambda t, w: mo.ui.dictionary({
                Cols.Ticker: mo.ui.dropdown(
                    options=get_all_names().collect(list),
                    value=t,
                    searchable=True,
                ),
                "weight": mo.ui.slider(
                    start=0,
                    stop=100,
                    step=1,
                    value=w,
                    show_value=True,
                    include_input=True,
                ),
            })
        )
        .collect(Seq)
    )
    return (slots,)


@app.cell(hide_code=True)
def _():
    mo.md(r"""
    #What is Return Stacking?
    "Layering one investment return on top of another, so that each $1 exposed provides more than $1 of market exposure". Also known as Portable Alpha (an investment strategy used to generate returns in excess of a specific market index)

    How this works:
    1. Choose a target index for beta exposure
    2. Target return is then replicated using a market-linked instrument (requires cash through a margin requirement)
    3. Invest the remaining funds in an alpha-seeking source (the alpha exposure generates the excess returns)
    """)


@app.cell(hide_code=True)
def _():
    mo.md(r"""
    #Therefore, What is Returned Stacked ETFs?
    Returned Stacked ETFs is an asset management company with 1.41 billion USD under management... their core idea can be summarized as capital efficiency. Their ETFs "stack" various assets, such as bonds, managed futures, yield, on top of core stock and bond exposure. Return Stacked ports alpha onto beta (allowing excess returns (alpha) without having to forego beta). Extra exposure is derived from leverage.
    """)


@app.cell(hide_code=True)
def _():
    mo.md(r"""
    #Why is this attractive for investors?
    Holding return stacked ETFs adds a diversifying asset class/alternative return strategy that doesn't require any "selling" or "adjusting the portfolio" to make room for these returns...
    ###Instead, for every dollar invested, an extra dollar is basically stacked on top for free, and this extra dollar reaps the benefits from the diversification/alternative return strategy.

    Summarized, the main benefits are: diversifcation without dilution, capital efficiency (leverage benefits without the direct individual exposure), reduced tracking error and crisis risk offset (e.g., holding an ETF with both stocks and bonds is beneficial during various crises)
    """)


@app.cell(hide_code=True)
def _():
    mo.md(r"""
    #Trend and Carry
    Trend and carry: complementary investing styles.

    Trend following: follows sustained price moves ==> goes long when the market is up, short when the market is down; carry harvests yield/roll differences when prices stay flat (the expected return if the price does not change)/move towards spot.


    An investor ideally wants both... captures uncorrelated risk-adjusted returns during a market shock (returns come from different sources): Blending them means at least one of them returns a hit during a market shock.

    *The overall result is a higher Sharpe ratio, which means extra return for us despite doing almost nothing*.
    """)


@app.cell(hide_code=True)
def _():
    mo.md(r"""
    # Core selection: Return Stacked ETFs
    1. RSST: US stocks and managed futures, net assets $528.59 million, NAV: $31.89
    2. RSIT: International stocks and managed futures, net assets: $19.85 million, NAV: $19.85
    3. RSSB: Global stocks and bonds: $480.27 million, NAV: $480.27 million
    4. RSBY: Bonds and futures yield, net assets: $44.75 million, NAV: $17.90
    5. RSSY: US stocks and futures yields: $98.98 million, NAV: $24.29


    *Futures yield: a systematic carry strat. traded through futures contracts --> commodities, currencies, bonds, equities... harvest roll yield/carry (economic return of holding an asset - holding cost).*

    *Managed futures: traded futures contracts, both long and short... trend following.*
    """)


@app.cell(hide_code=True)
def _():
    mo.md(r"""
    #Core selection: Return Stacked ETFs



    | NAME | Exp. R. | YTD | AuM | Shares | Underlying / Liquidity |
    |------|---------|-----|-----|--------|------------------------|
    | RSST | 0.99% | +14.39% | $547 mill. | 152.6k | Treasury notes, euro FX, equity index |
    | RSIT | 0.98% | +2.42% | N/A | 33.6k | Trend-following futures, MSCI and EAFE futures |
    | RSSB | 0.39% | +27.92% | $488 mill. | 66.8k | Treasury futures |
    | RSBY | 1.01% | N/A (recent) | $168 mill. | 25k | Moderate: commodities, contracts less deep than financial futures |
    | RSSY | 0.99% | +16.28% | $102 mill. | 34.5k | Currency futures (high liquidity) |
    """)


@app.cell(hide_code=True)
def _(set_portfolios, set_slots, slots):
    current = pl.DataFrame(
        slots.value, schema={Cols.Ticker: pl.String, "weight": pl.Float64}
    )
    filled = current.filter(
        Cols.Ticker.col().is_not_null(), pl.col("weight").gt(0)
    )
    total = filled.select(pl.col("weight").sum()).item()
    name = (
        iterator
        .from_iter(filled.iter_rows())
        .map_star(lambda t, w: t if w == 100 else f"{t} {w:g}")
        .join(" / ")
    )
    new_slot = mo.ui.button(
        label="Add Ticker",
        on_click=lambda _: set_slots(pl.concat([current, current.clear(1)])),
    )
    remove_slots = mo.ui.array(
        Range(current.height)
        .iter()
        .map(
            lambda i: mo.ui.button(
                label="✕",
                kind="danger",
                on_click=lambda _: set_slots(
                    current
                    .with_row_index()
                    .filter(pl.col("index").ne(i))
                    .drop("index")
                ),
            )
        )
        .collect(list)
    )
    add_button = mo.ui.button(
        label="Add",
        kind="success",
        disabled=total != 100,
        on_click=lambda _: set_portfolios(
            lambda df: pl.concat([
                df,
                filled.select(pl.lit(name).alias("portfolio"), pl.all()),
            ])
        ),
    )
    return add_button, name, new_slot, remove_slots, total


@app.cell(hide_code=True)
def _(get_portfolios):
    portfolio_names = Seq(
        get_portfolios()
        .select(pl.col("portfolio").unique(maintain_order=True))
        .to_series()
    )
    return (portfolio_names,)


@app.cell(hide_code=True)
def _(portfolio_names, set_portfolios):
    remove_portfolios = (
        portfolio_names
        .iter()
        .map(
            lambda n: mo.ui.button(
                label="✕",
                kind="danger",
                on_click=lambda _: set_portfolios(
                    lambda df: df.filter(pl.col("portfolio").ne(n))
                ),
            )
        )
        .collect(Seq)
        .pipe(mo.ui.array)
    )
    return (remove_portfolios,)


@app.cell(hide_code=True)
def _(
    add_button,
    button,
    name,
    new_slot,
    portfolio_names,
    refresh,
    remove_portfolios,
    remove_slots,
    slots,
    tickers,
    total,
):
    mo.callout(
        mo.vstack(
            [
                mo.md("## Market data"),
                mo.hstack(
                    [tickers, button, refresh], widths=[4, 1, 1], align="end"
                ),
                mo.md("## Add portfolio"),
                mo.vstack(
                    iterator
                    .from_iter(slots.elements)
                    .zip(remove_slots.elements)
                    .map_star(
                        lambda s, r: mo.hstack(
                            [s[Cols.Ticker], s["weight"], r],
                            justify="start",
                            align="end",
                        )
                    )
                    .collect(list)
                ),
                new_slot,
                mo.hstack(
                    [
                        mo.md(
                            iterator
                            .of(name, f"Total: {total:g} %")
                            .filter()
                            .join(" · ")
                        ),
                        add_button,
                    ],
                    justify="start",
                    align="center",
                ),
                mo.md("## Portfolios"),
                mo.vstack(
                    iterator
                    .from_iter(portfolio_names)
                    .zip(remove_portfolios.elements)
                    .map_star(
                        lambda n, r: mo.hstack(
                            [mo.md(n), r], justify="start", align="center"
                        )
                    )
                    .collect(list)
                ),
            ],
            gap=1,
        )
    )


@app.cell(hide_code=True)
def _(button, tickers):
    if button.value:
        (
            Iter(tickers.value.upper().split())
            .map(Ticker.from_name)
            .map(Ticker.download)
            .for_each(lambda t: t.cleaned().sink_parquet(t.clean))
        )


@app.cell(hide_code=True)
def _():
    def load_returns(names: PyoIterator[str]) -> pl.LazyFrame:
        return (
            names
            .map(Ticker.from_name)
            .map(Ticker.scan)
            .collect(pl.concat)
            .with_columns(
                Cols.Close
                .col()
                .log()
                .diff()
                .over(Cols.Ticker)
                .alias(Cols.LogReturn)
            )
            .select(*Cols)
            .drop_nulls()
        )

    def portfolios(
        returns: pl.LazyFrame, allocations: pl.LazyFrame, aligned: bool
    ) -> pl.LazyFrame:
        return (
            returns
            .join(allocations, on=Cols.Ticker)
            .group_by(Cols.Date, "portfolio")
            .agg(
                pl
                .col("weight")
                .mul(Cols.LogReturn.col().exp())
                .sum()
                .truediv(pl.col("weight").sum())
                .log()
                .cast(pl.Float32)
                .alias(Cols.LogReturn)
            )
            .sort(Cols.Date)
            .select(
                Cols.Date,
                pl.col("portfolio").alias(Cols.Ticker),
                Cols.LogReturn,
            )
            .pipe(
                lambda lf: (
                    lf.filter(
                        Cols.Date.col().ge(
                            Cols.Date.col().min().over(Cols.Ticker).max()
                        )
                    )
                    if aligned
                    else lf
                )
            )
            .with_columns(
                Cols.LogReturn
                .col()
                .cum_sum()
                .over(Cols.Ticker)
                .alias("equity"),
                Cols.LogReturn
                .col()
                .exp()
                .cum_prod()
                .mul(100)
                .over(Cols.Ticker)
                .alias("pct_equity"),
                Cols.LogReturn
                .col()
                .rolling_sum(252)
                .over(Cols.Ticker)
                .alias("roc"),
            )
            .with_columns(
                pl
                .col("equity")
                .pipe(log_equity_dd)
                .over(Cols.Ticker)
                .alias("dd"),
            )
        )

    def log_equity_dd(expr: pl.Expr):
        return expr.sub(expr.cum_max()).exp().sub(1).mul(100)

    def risk_adjusted(lf: pl.LazyFrame) -> pl.LazyFrame:
        return lf.group_by(Cols.Ticker).agg(
            Cols.LogReturn
            .col()
            .mean()
            .truediv(Cols.LogReturn.col().std())
            .mul(16)
            .round(2)
            .alias("rar"),
            Cols.LogReturn.col().std().mul(16).alias("vol"),
            pl.col("dd").min().alias("max_dd"),
        )

    return load_returns, portfolios, risk_adjusted


@app.cell(hide_code=True)
def _(get_portfolios, load_returns, portfolios, refresh, risk_adjusted):
    if refresh.value:
        get_all_names().map(Ticker.from_name).for_each(Ticker.update)
    mo.stop(
        get_portfolios().is_empty(),
        mo.md("Add at least one portfolio."),
    )
    WINDOWS = Seq(4, 8, 16, 32, 64, 128, 256)

    def strats(
        windows: PyoSequence[int] = WINDOWS,
    ) -> PyoSequence[pl.Expr]:
        return Seq(
            windows
            .iter()
            .map(
                lambda w: Cols.LogReturn.col().rolling_sum(w).pipe(long_short)
            )
            .reduce(pl.Expr.add)
            .truediv(windows.len())
            .shift(1)
            .mul(2)
            .mul(Cols.LogReturn)
            .over(Cols.Ticker)
            .cast(pl.Float32)
            .alias(Cols.LogReturn),
            Cols.Ticker.col().add("_strat"),
        )

    def long_short(c: pl.Expr) -> pl.Expr:
        return c.gt(0).cast(pl.Int8).mul(2).sub(1)

    def long_only(c: pl.Expr) -> pl.Expr:
        return c.gt(0).cast(pl.UInt8)

    df: pl.DataFrame = portfolios(
        get_portfolios()
        .select(Cols.Ticker.col().unique())
        .pipe(lambda df: Iter(df.to_series()))
        .pipe(load_returns),
        get_portfolios().lazy(),
        aligned=True,
    ).collect()

    grouped = (
        df.lazy().pipe(risk_adjusted).sort("rar", descending=True).collect()
    )
    return df, grouped


@app.cell(hide_code=True)
def _(grouped):
    px.bar(
        grouped,
        y="rar",
        x=Cols.Ticker,
        color=Cols.Ticker,
        title="Risk adjusted returns",
        template=TEMPLATE,
    )


@app.cell(hide_code=True)
def _(df: pl.DataFrame):
    px.line(
        df,
        x=Cols.Date,
        y="equity",
        color=Cols.Ticker,
        template=TEMPLATE,
        title="Log equity",
    )


@app.cell(hide_code=True)
def _(df: pl.DataFrame):
    px.line(
        df,
        x=Cols.Date,
        y="pct_equity",
        color=Cols.Ticker,
        template=TEMPLATE,
        title="Returns by percentage",
        log_y=True,
    )


@app.cell(hide_code=True)
def _():
    mo.md(r"""

    """)


@app.cell(hide_code=True)
def _(df: pl.DataFrame):
    px.line(
        df,
        x=Cols.Date,
        y="roc",
        color=Cols.Ticker,
        template=TEMPLATE,
        title="Rolling returns",
    )


@app.cell(hide_code=True)
def _(df: pl.DataFrame):
    px.line(
        df,
        x=Cols.Date,
        y="dd",
        color=Cols.Ticker,
        template=TEMPLATE,
        title="Drawdowns",
    )


@app.cell(hide_code=True)
def _(load_returns, portfolios, risk_adjusted):
    grid = (
        iterator
        .from_iter(Etf)
        .map(lambda e: pl.select(pl.int_range(0, 101, 10).alias(e)).lazy())
        .reduce(
            lambda acc, lf: acc.join(lf, how="cross").filter(
                pl.sum_horizontal(pl.all()).le(100)
            )
        )
        .filter(
            pl.sum_horizontal(pl.all()).eq(100),
            pl.sum_horizontal(Etf.RSST, Etf.RSSY).eq(pl.col(Etf.RSIT)),
        )
        .with_row_index("portfolio")
        .pipe(
            lambda weights: (
                portfolios(
                    iterator
                    .from_iter(Etf)
                    .pipe(load_returns)
                    .pipe(
                        lambda returns: pl.concat([
                            returns,
                            returns.filter(
                                Cols.Ticker.col().eq(Etf.RSST),
                                Cols.Date.col().lt(
                                    Cols.Date
                                    .col()
                                    .filter(Cols.Ticker.col().eq(Etf.RSIT))
                                    .min()
                                ),
                            ).with_columns(
                                pl.lit(Etf.RSIT).alias(Cols.Ticker)
                            ),
                        ])
                    ),
                    weights.unpivot(
                        index="portfolio",
                        variable_name=Cols.Ticker,
                        value_name="weight",
                    ).filter(pl.col("weight").gt(0)),
                    aligned=True,
                )
                .pipe(risk_adjusted)
                .pipe(
                    lambda df: weights.join(
                        df,
                        left_on="portfolio",
                        right_on=Cols.Ticker,
                    )
                )
            ).collect()
        )
    )
    return (grid,)


@app.cell(hide_code=True)
def _(grid):
    px.parallel_coordinates(
        grid,
        dimensions=Seq(*Etf, "rar"),
        color="rar",
        template=TEMPLATE,
        title="Risk adjusted returns by allocation",
    )


@app.cell(hide_code=True)
def _():
    stocks = mo.ui.slider(
        start=0, stop=100, step=10, value=50, label="Stocks %", show_value=True
    )
    metric = mo.ui.dropdown(options=Seq("rar", "max_dd", "vol"), value="rar")
    mo.hstack([stocks, metric], justify="start")
    return metric, stocks


@app.cell(hide_code=True)
def _(grid, metric, stocks):
    px.scatter_3d(
        grid.filter(
            pl.sum_horizontal(Etf.RSST, Etf.RSIT, Etf.RSSB, Etf.RSSY).eq(
                stocks.value
            )
        ),
        x=Etf.RSST,
        y=Etf.RSSY,
        z=Etf.RSBT,
        color=metric.value,
        hover_data=Seq(*Etf),
        template=TEMPLATE,
        title=f"{metric.value} at {stocks.value}% stocks",
    )


@app.cell(hide_code=True)
def _():
    stacked_idxs: pl.DataFrame = (
        pl
        .scan_parquet(RETURN_STACKED.joinpath("trend.parquet"))
        .join(
            pl.scan_parquet(RETURN_STACKED.joinpath("carry.parquet")),
            on=Cols.Date,
        )
        .sort(Cols.Date)
        .select(
            Cols.Date,
            pl.col("trend", "carry").add(1).cum_prod().mul(100),
        )
        .unpivot(
            index=Cols.Date,
            variable_name=Cols.Ticker,
            value_name="pct_equity",
        )
        .collect()
    )
    stacked_idxs
    return (stacked_idxs,)


@app.cell
def _(stacked_idxs: pl.DataFrame):
    px.line(
        stacked_idxs,
        x=Cols.Date,
        y="pct_equity",
        color=Cols.Ticker,
        template=TEMPLATE,
        title="Simulated trend and carry sleeves",
        log_y=True,
    )


if __name__ == "__main__":
    app.run()

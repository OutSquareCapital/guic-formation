import marimo

__generated_with = "0.25.2"
app = marimo.App(width="full")

with app.setup:
    from dataclasses import dataclass
    from collections.abc import Sequence
    from pathlib import Path
    from typing import Self
    from enum import StrEnum, auto
    import os
    import marimo as mo
    import plotly.express as px
    import polars as pl
    import yfinance as yf
    from pyochain import Iter, Seq, Dict
    from pyochain.abc import PyoIterator, PyoSequence


@app.cell
def _():
    PARQUET = ".parquet"
    DATA = Path("data")
    RAW = DATA.joinpath("raw")
    CLEAN = DATA.joinpath("clean")
    TEMPLATE = "plotly_dark"

    class Cols(StrEnum):
        Date = auto()
        Close = auto()
        Ticker = auto()
        LogReturn = auto()

        def col(self) -> pl.Expr:
            return pl.col(self.value)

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
                pl.from_pandas(
                    yf.download(self.name, start=anchor), include_index=True
                )
                .lazy()
                .pipe(self.normalize)
            )
            ratio = (
                new.filter(on_anchor)
                .select(Cols.Close.col().alias("ratio"))
                .join(old.filter(on_anchor).select(Cols.Close), how="cross")
                .select(pl.col("ratio").truediv(Cols.Close.col()))
            )
            (
                pl.concat(
                    [
                        old.filter(Cols.Date.col().lt(anchor))
                        .join(ratio, how="cross")
                        .with_columns(
                            pl.selectors.float()
                            .exclude("ratio")
                            .mul(pl.col("ratio"))
                        )
                        .drop("ratio"),
                        new,
                    ]
                )
                .collect()
                .write_parquet(self.clean)
            )

        def cleaned(self) -> pl.LazyFrame:
            return self.normalize(pl.scan_parquet(self.raw))

        def normalize(self, lf: pl.LazyFrame) -> pl.LazyFrame:
            prefix = "('"
            suffix = f"', '{self.name}')"
            return (
                lf.select(
                    pl.col("Date").name.to_lowercase(),
                    pl.all()
                    .exclude("Date")
                    .name.replace(suffix, "", literal=True)
                    .name.replace(prefix, "", literal=True)
                    .name.to_lowercase(),
                )
                .with_columns(pl.lit(self.name).alias(Cols.Ticker))
                .cast(
                    {
                        Cols.Date: pl.Date,
                        pl.selectors.float(): pl.Float32,
                        "volume": pl.UInt64(),
                    }
                )
            )

    def get_all_names(folder: Path = CLEAN) -> PyoIterator[str]:
        return Iter(folder.glob(f"*{PARQUET}")).map(lambda p: p.stem)

    TICKERS = pl.Enum(get_all_names())
    return Cols, TEMPLATE, Ticker, get_all_names


@app.cell
def _(Cols):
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


@app.cell
def _(Cols, get_all_names, get_slots):
    slots = mo.ui.array(
        Iter(get_slots().iter_rows())
        .map_star(
            lambda t, w: mo.ui.dictionary(
                {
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
                }
            )
        )
        .collect(Seq)
    )
    return (slots,)


@app.cell
def _(Cols, set_portfolios, set_slots, slots):
    current = pl.DataFrame(
        slots.value, schema={Cols.Ticker: pl.String, "weight": pl.Float64}
    )
    filled = current.filter(
        Cols.Ticker.col().is_not_null(), pl.col("weight").gt(0)
    )
    total = filled.select(pl.col("weight").sum()).item()
    name = (
        Iter(filled.iter_rows())
        .map_star(lambda t, w: t if w == 100 else f"{t} {w:g}")
        .join(" / ")
    )
    new_slot = mo.ui.button(
        label="Add Ticker",
        on_click=lambda _: set_slots(pl.concat([current, current.clear(1)])),
    )
    remove_slots = mo.ui.array(
        Iter(range(current.height))
        .map(
            lambda i: mo.ui.button(
                label="✕",
                kind="danger",
                on_click=lambda _: set_slots(
                    current.with_row_index()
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
            lambda df: pl.concat(
                [df, filled.select(pl.lit(name).alias("portfolio"), pl.all())]
            )
        ),
    )
    return add_button, name, new_slot, remove_slots, total


@app.cell
def _(get_portfolios):
    portfolio_names = Seq(
        get_portfolios()
        .select(pl.col("portfolio").unique(maintain_order=True))
        .to_series()
    )
    return (portfolio_names,)


@app.cell
def _(portfolio_names, set_portfolios):
    remove_portfolios = (
        portfolio_names.iter()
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
    Cols,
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
                    Iter(slots.elements)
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
                            Iter((name, f"Total: {total:g} %"))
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
                    Iter(portfolio_names)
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
    return


@app.cell(hide_code=True)
def _(Ticker, button, tickers):
    if button.value:
        (
            Iter(tickers.value.upper().split())
            .map(Ticker.from_name)
            .map(Ticker.download)
            .for_each(lambda t: t.cleaned().sink_parquet(t.clean))
        )
    return


@app.cell
def _(Cols, Ticker, get_all_names, get_portfolios, refresh):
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
            windows.iter()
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

    def portfolios() -> pl.LazyFrame:
        return (
            get_portfolios()
            .select(Cols.Ticker.col().unique())
            .pipe(lambda df: Iter(df.to_series()))
            .map(Ticker.from_name)
            .map(Ticker.scan)
            .collect(pl.concat)
            .with_columns(
                Cols.Close.col()
                .log()
                .diff()
                .over(Cols.Ticker)
                .alias(Cols.LogReturn)
            )
            .select(*Cols)
            .drop_nulls()
            .join(get_portfolios().lazy(), on=Cols.Ticker)
            .group_by(Cols.Date, "portfolio")
            .agg(
                pl.col("weight")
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
            .filter(
                Cols.Date.col().ge(
                    Cols.Date.col().min().over(Cols.Ticker).max()
                )
            )
            .with_columns(
                Cols.LogReturn.col()
                .cum_sum()
                .over(Cols.Ticker)
                .alias("equity"),
                Cols.LogReturn.col()
                .exp()
                .cum_prod()
                .mul(100)
                .over(Cols.Ticker)
                .alias("pct_equity"),
                Cols.LogReturn.col()
                .rolling_sum(252)
                .over(Cols.Ticker)
                .alias("roc"),
            )
            .with_columns(
                pl.col("equity")
                .pipe(_log_equity_dd)
                .over(Cols.Ticker)
                .alias("dd"),
            )
        )

    def _log_equity_dd(expr: pl.Expr):
        return expr.sub(expr.cum_max()).exp().sub(1).mul(100)

    df: pl.DataFrame = portfolios().collect()

    grouped = (
        df.lazy()
        .group_by(Cols.Ticker)
        .agg(
            Cols.LogReturn.col()
            .mean()
            .truediv(Cols.LogReturn.col().std())
            .mul(16)
            .round(2)
            .alias("rar"),
        )
        .sort("rar", descending=True)
        .collect()
    )
    return df, grouped


@app.cell
def _(Cols, TEMPLATE, grouped):
    px.bar(
        grouped,
        y="rar",
        x=Cols.Ticker,
        color=Cols.Ticker,
        title="Risk adjusted returns",
        template=TEMPLATE,
    )
    return


@app.cell
def _(Cols, TEMPLATE, df: pl.DataFrame):
    px.line(
        df,
        x=Cols.Date,
        y="equity",
        color=Cols.Ticker,
        template=TEMPLATE,
        title="Log equity",
    )
    return


@app.cell
def _(Cols, TEMPLATE, df: pl.DataFrame):
    px.line(
        df,
        x=Cols.Date,
        y="pct_equity",
        color=Cols.Ticker,
        template=TEMPLATE,
        title="Returns by percentage",
        log_y=True,
    )
    return


@app.cell(hide_code=True)
def _():
    mo.md(r"""

    """)
    return


@app.cell(hide_code=True)
def _(Cols, TEMPLATE, df: pl.DataFrame):
    px.line(
        df,
        x=Cols.Date,
        y="roc",
        color=Cols.Ticker,
        template=TEMPLATE,
        title="Rolling returns",
    )
    return


@app.cell
def _(Cols, TEMPLATE, df: pl.DataFrame):
    px.line(
        df,
        x=Cols.Date,
        y="dd",
        color=Cols.Ticker,
        template=TEMPLATE,
        title="Drawdowns",
    )
    return


if __name__ == "__main__":
    app.run()

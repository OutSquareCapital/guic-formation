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
    from pyochain.abc import PyoIterator


@app.cell
def _():
    PARQUET = ".parquet"
    DATA = Path("data")
    RAW = DATA.joinpath("raw")
    CLEAN = DATA.joinpath("clean")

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

        def download(self) -> Self:
            data = yf.download(self.name, period="max")
            pl.from_pandas(data, include_index=True).write_parquet(self.raw)
            return self

        def cleaned(self) -> pl.LazyFrame:
            prefix = "('"
            suffix = f"', '{self.name}')"
            return (
                pl.scan_parquet(self.raw)
                .select(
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

    return Cols, Ticker, get_all_names


@app.cell
def _():
    tickers = mo.ui.text(label="Ajouter des tickers", full_width=True)

    button = mo.ui.run_button(label="Télécharger", kind="success")
    return button, tickers


@app.cell(hide_code=True)
def _(button, selection, tickers):
    _boxes = Iter(selection.elements.values()).collect(Seq)
    mo.callout(
        mo.vstack(
            [
                mo.md("## Données de marché"),
                mo.hstack([tickers, button], widths=[4, 1], align="end"),
                mo.md(f"**{_boxes.len()} tickers disponibles**"),
                mo.hstack(_boxes, wrap=True, justify="start"),
            ],
            gap=1,
        )
    )
    return


@app.cell(hide_code=True)
def _(Ticker, button, get_all_names, tickers):
    if button.value:
        (
            Iter(tickers.value.upper().split())
            .map(Ticker.from_name)
            .map(Ticker.download)
            .for_each(lambda t: t.cleaned().sink_parquet(t.clean))
        )

    selection = (
        get_all_names()
        .map(lambda n: (n, mo.ui.checkbox(label=n)))
        .collect(Dict)
        .pipe(mo.ui.dictionary)
    )
    return (selection,)


@app.cell
def _(Cols, Ticker, selection):
    mo.stop(
        not any(selection.value.values()),
        mo.md("Coche au moins un ticker."),
    )
    WINDOWS = Seq((4, 8, 16, 32, 64, 128, 256))

    def strat_cols() -> Sequence[pl.Expr]:
        return (
            WINDOWS.iter()
            .map(
                lambda w: Cols.LogReturn.col().rolling_sum(w).pipe(long_short)
            )
            .reduce(pl.Expr.add)
            .truediv(WINDOWS.len())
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

    def get_data():
        return (
            Iter(selection.value)
            .filter(selection.value.get)
            .map(Ticker.from_name)
            .map(lambda t: pl.scan_parquet(t.clean))
            .collect(pl.concat)
            .with_columns(
                Cols.Close.col()
                .log()
                .diff()
                .over(Cols.Ticker)
                .alias(Cols.LogReturn)
            )
            .select(*Cols)
        )

    def _log_equity_dd(expr: pl.Expr):
        return expr.sub(expr.cum_max()).exp().sub(1)

    df: pl.DataFrame = (
        get_data()
        .drop_nulls()
        .with_columns(
            Cols.LogReturn.col().cum_sum().over(Cols.Ticker).alias("equity"),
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
            Cols.LogReturn.col()
            .exp()
            .cum_prod()
            .mul(100)
            .sub(1)
            .over(Cols.Ticker)
            .alias("pct_equity"),
        )
        .collect()
    )

    df.group_by(Cols.Ticker).agg(
        Cols.LogReturn.col()
        .mean()
        .truediv(Cols.LogReturn.col().std())
        .mul(16)
        .round(2)
        .alias("rar"),
    ).sort("rar", descending=True)
    return (df,)


@app.cell
def _(Cols, df: pl.DataFrame):
    px.line(
        df,
        x=Cols.Date,
        y="equity",
        color=Cols.Ticker,
        template="plotly_dark",
        title="Log equity",
    )
    return


@app.cell
def _(Cols, df: pl.DataFrame):
    px.line(
        df,
        x=Cols.Date,
        y="pct_equity",
        color=Cols.Ticker,
        template="plotly_dark",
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
def _(df: pl.DataFrame):
    px.line(
        df,
        x="date",
        y="roc",
        color="ticker_name",
        template="plotly_dark",
        title="Rolling returns",
    )
    return


@app.cell
def _(Cols, df: pl.DataFrame):
    px.line(
        df,
        x=Cols.Date,
        y="dd",
        color=Cols.Ticker,
        template="plotly_dark",
        title="Drawdowns",
    )
    return


if __name__ == "__main__":
    app.run()

import marimo

__generated_with = "0.25.2"
app = marimo.App(width="full")

with app.setup:
    from dataclasses import dataclass
    from pathlib import Path
    from typing import Self

    import marimo as mo
    import plotly.express as px
    import polars as pl
    import yfinance as yf
    from pyochain import Seq, Iter
    from pyochain.abc import PyoIterator


@app.cell(hide_code=True)
def _():
    PARQUET = ".parquet"
    CLEAN = Path("clean_data")

    @dataclass(slots=True)
    class Ticker:
        name: str
        raw: Path
        clean: Path

        @classmethod
        def from_name(cls, name: str) -> Self:
            raw = Path(f"{name}_raw").with_suffix(PARQUET)
            clean = CLEAN.joinpath(name).with_suffix(PARQUET)
            return cls(name, raw, clean)

        def download(self) -> Self:
            data = yf.download(self.name, period="max")
            pl.from_pandas(data, include_index=True).write_parquet(self.raw)
            return self

        def clean_up(self) -> None:
            return (
                pl.scan_parquet(self.raw)
                .select(rename_all(self.name))
                .sink_parquet(self.clean)
            )

    def rename_all(ticker_name: str) -> str:
        prefix = "('"
        suffix = f"', '{ticker_name}')"
        return (
            pl.col("Date").cast(pl.Date).name.to_lowercase(),
            pl.all()
            .exclude("Date")
            .name.replace(suffix, "", literal=True)
            .name.replace(prefix, "", literal=True)
            .name.to_lowercase(),
        )

    def get_all_names() -> PyoIterator[str]:
        return Iter(CLEAN.glob("*.parquet")).map(lambda p: p.stem)

    tickers = mo.ui.text(label="Ajouter des tickers", full_width=True)

    button = mo.ui.run_button(label="Télécharger", kind="success")
    return Ticker, button, get_all_names, tickers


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
            .for_each(Ticker.clean_up)
        )

    selection = mo.ui.dictionary(
        get_all_names()
        .map(lambda n: (n, mo.ui.checkbox(label=n)))
        .collect(dict)
    )
    return (selection,)


@app.cell
def _(Ticker, selection):
    mo.stop(
        not any(selection.value.values()),
        mo.md("Coche au moins un ticker."),
    )
    BASE_COLS = ("date", "close", "ticker_name", "log_return")

    def long_short(c: pl.Expr) -> pl.Expr:
        return pl.when(c.gt(0)).then(pl.lit(1)).otherwise(pl.lit(-1))

    def long_only(c: pl.Expr) -> pl.Expr:
        return c.gt(0).cast(pl.UInt8)

    def get_data():
        return (
            Iter(selection.value)
            .filter(selection.value.get)
            .map(Ticker.from_name)
            .map(
                lambda t: pl.scan_parquet(t.clean).with_columns(
                    pl.lit(t.name).alias("ticker_name")
                )
            )
            .collect(pl.concat)
            .with_columns(
                pl.col("close")
                .log()
                .diff()
                .over("ticker_name")
                .alias("log_return")
            )
            .select(BASE_COLS)
        )

    df: pl.DataFrame = (
        get_data()
        .drop_nulls()
        .with_columns(
            pl.col("log_return")
            .rolling_sum(16)
            .pipe(long_short)
            .shift(1)
            .mul("log_return")
            .alias("log_return"),
            pl.col("ticker_name").add("_strat")
        )
        
        .sort("date")
        .pipe(lambda df: pl.concat([get_data(), df]))
        .with_columns(
            pl.col("log_return")
            .cum_sum()
            .over("ticker_name")
            .alias("equity")
        )
        .collect()
    )
    df
    return (df,)


@app.cell(hide_code=True)
def _(df: pl.DataFrame):
    px.line(
        df,
        x="date",
        y="equity",
        color="ticker_name",
        template="plotly_dark",
        title="All tickers",
    )
    return


@app.cell
def _(df: pl.DataFrame):
    px.line(
        df,
        x="date",
        y="equity",
        color="ticker_name",
        template="plotly_dark",
        title="All tickers",
    )
    return


@app.cell(hide_code=True)
def _():
    mo.md(r"""

    """)
    return


@app.cell(hide_code=True)
def _(std_means):
    px.bar(
        std_means,
        x="ticker_name",
        y="std",
        color="ticker_name",
        template="plotly_dark",
        title="All tickers",
    )
    return


@app.cell(hide_code=True)
def _(df: pl.DataFrame):
    px.line(
        df,
        x="date",
        y="roc",
        color="ticker_name",
        template="plotly_dark",
        title="All tickers",
    )
    return


if __name__ == "__main__":
    app.run()

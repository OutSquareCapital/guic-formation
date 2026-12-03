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
    from pyochain import Iter, Seq
    from pyochain.abc import PyoIterator


@app.cell
def _():
    PARQUET = ".parquet"
    RAW = Path("raw_data")
    CLEAN = Path("clean_data")

    @dataclass(slots=True)
    class Ticker:
        name: str
        raw: Path
        clean: Path

        @classmethod
        def from_name(cls, name: str) -> Self:
            raw = RAW.joinpath(f"{name}_raw").with_suffix(PARQUET)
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
        get_all_names().map(lambda n: (n, mo.ui.checkbox(label=n))).collect(dict)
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
        return c.gt(0).cast(pl.Int8).mul(2).sub(1)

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
                pl.col("close").log().diff().over("ticker_name").alias("log_return")
            )
            .select(BASE_COLS)
        )

    def _log_equity_dd(expr: pl.Expr):
        return expr.sub(expr.cum_max()).exp().sub(1)

    WINDOWS = Seq((4, 8, 16, 32, 64, 128, 256))
    df: pl.DataFrame = (
        get_data()
        .drop_nulls()
        .with_columns(
            WINDOWS.iter()
            .map(lambda w: pl.col("log_return").rolling_sum(w).pipe(long_short))
            .reduce(pl.Expr.add)
            .truediv(WINDOWS.len())
            .shift(1)
            .mul(2)
            .mul("log_return")
            .over("ticker_name")
            .alias("log_return"),
            pl.col("ticker_name").add("_strat"),
        )
        .sort("date")
        .pipe(lambda df: pl.concat([get_data(), df]))
        .with_columns(
            pl.col("log_return").cum_sum().over("ticker_name").alias("equity"),
            pl.col("log_return").rolling_sum(252).over("ticker_name").alias("roc"),
        )
        .with_columns(
            pl.col("equity").pipe(_log_equity_dd).over("ticker_name").alias("dd"),
            pl.col("log_return")
            .exp()
            .cum_prod()
            .mul(100)
            .sub(1)
            .over("ticker_name")
            .alias("pct_equity"),
        )
        .collect()
    )

    df.group_by("ticker_name").agg(
        pl.col("log_return")
        .mean()
        .truediv(pl.col("log_return").std())
        .mul(16)
        .round(2)
        .alias("rar"),
    ).sort("rar", descending=True)
    return (df,)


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


@app.cell
def _(df: pl.DataFrame):
    px.line(
        df,
        x="date",
        y="pct_equity",
        color="ticker_name",
        template="plotly_dark",
        title="All tickers",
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
        x="date",
        y="roc",
        color="ticker_name",
        template="plotly_dark",
        title="All tickers",
    )


@app.cell
def _(df: pl.DataFrame):
    px.line(
        df,
        x="date",
        y="dd",
        color="ticker_name",
        template="plotly_dark",
        title="All tickers",
    )


if __name__ == "__main__":
    app.run()

from dataclasses import dataclass
from enum import StrEnum, auto
from pathlib import Path
from typing import Final, Self

import polars as pl
import yfinance as yf
from pyochain.abc import PyoIterator

PARQUET: Final[str] = ".parquet"
DATA: Final[Path] = Path("data")
RAW: Final[Path] = DATA.joinpath("raw")
CLEAN: Final[Path] = DATA.joinpath("clean")
RETURN_STACKED: Final[Path] = DATA.joinpath("return_stacked")
TEMPLATE: Final = "plotly_dark"


class Cols(StrEnum):
    Date = auto()
    Close = auto()
    Ticker = auto()
    LogReturn = "log_return"

    def col(self) -> pl.Expr:
        return pl.col(self.value)


SCHEMA: Final = {
    Cols.Date: pl.Date,
    pl.selectors.float(): pl.Float32,
    "volume": pl.UInt64,
}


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
        pl.from_pandas(data, include_index=True).write_parquet(self.raw)  # pyright: ignore[reportCallIssue, reportArgumentType]
        return self

    # TODO: correctly handle volume updates. Would add a lot of complexity
    def update(self) -> None:
        old = self.scan()
        anchor = old.select(Cols.Date.col().top_k(2).min()).collect().item()
        on_anchor = Cols.Date.col().eq(anchor)
        new = (
            pl  # pyright: ignore[reportCallIssue]
            .from_pandas(yf.download(self.name, start=anchor), include_index=True)  # pyright: ignore[reportArgumentType]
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
                    pl.selectors.float().exclude("ratio").mul(pl.col("ratio"))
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
            .cast(SCHEMA)
        )


def get_all_names(folder: Path = CLEAN) -> PyoIterator[str]:
    return iterator.from_iter(folder.glob(f"*{PARQUET}")).map(lambda p: p.stem)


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

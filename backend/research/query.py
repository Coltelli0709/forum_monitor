"""Validated, human-editable watchlists. Data is separate from credentials and user settings."""

import unicodedata
from datetime import date
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from backend.observations.filings import SYMBOL
from backend.research.sources import SOURCES

Word = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=48)]


def normalize(text):
    return unicodedata.normalize("NFKC", text).casefold()


class Watch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: Word
    symbol: str = Field(default="", pattern=r"^(?:[0-9]{6}\.(?:SH|SZ|BJ))?$")
    aliases: list[Word] = Field(default_factory=list, max_length=16)
    exclude: list[Word] = Field(default_factory=list, max_length=16)

    @field_validator("symbol", mode="before")
    @classmethod
    def normalize_symbol(cls, value):
        return value.upper().strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def clean(self):
        if self.symbol and not SYMBOL.fullmatch(self.symbol):
            raise ValueError('股票代码与交易所不匹配')
        if any(
            not any(c.isalnum() for c in term) or not term.isprintable()
            for term in [self.name, *self.aliases, *self.exclude]
        ):
            raise ValueError("名称或关键词需包含字母、汉字或数字，不能含换行")
        if {normalize(t) for t in [self.name, *self.aliases]} & {normalize(t) for t in self.exclude}:
            raise ValueError("命中词和排除词不能相同")
        return self


class Watchlist(BaseModel):
    model_config = ConfigDict(extra="forbid")
    watches: list[Watch] = Field(max_length=50)

    @field_validator("watches")
    @classmethod
    def distinct(cls, rows):
        names = [normalize(r.name) for r in rows]
        symbols = [r.symbol for r in rows if r.symbol]
        if len(set(names)) != len(names) or len(set(symbols)) != len(symbols):
            raise ValueError("名称或股票代码重复。同一标的的多个产品请写进别名")
        return rows


class Query(Watchlist):
    end: date = Field(default_factory=date.today)
    days: int = Field(default=7, ge=1, le=90, strict=True)
    channels: list[str] = Field(default_factory=lambda: list(SOURCES), min_length=1, max_length=len(SOURCES))
    include_ocr: bool = True

    @model_validator(mode="after")
    def valid(self):
        if not self.watches:
            raise ValueError("请先添加观察对象")
        if self.end > date.today() or self.end.year < 2000:
            raise ValueError("截止日须在 2000 年至今天之间")
        if set(self.channels) - SOURCES.keys() or len(set(self.channels)) != len(self.channels):
            raise ValueError("未知或重复的来源")
        return self

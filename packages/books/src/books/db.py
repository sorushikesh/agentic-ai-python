"""MongoDB connection and the BSON mapping for `Decimal` and `date`.

`Decimal` values are stored as BSON Decimal128, never as doubles, so money keeps exact
paise. Plain `date` values are stored as midnight UTC, since BSON has no date-only type.
Both conversions happen in PyMongo's codec layer, so the rest of the code only sees
`Decimal` and `date`.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from bson.codec_options import CodecOptions, TypeCodec, TypeEncoder, TypeRegistry
from bson.decimal128 import Decimal128
from pymongo import MongoClient
from pymongo.collection import Collection as MongoCollection
from pymongo.database import Database as MongoDatabase

type Document = dict[str, Any]
type Database = MongoDatabase[Document]
type Collection = MongoCollection[Document]


class DecimalCodec(TypeCodec):
    @property
    def python_type(self) -> type[Decimal]:
        return Decimal

    @property
    def bson_type(self) -> type[Decimal128]:
        return Decimal128

    def transform_python(self, value: Decimal) -> Decimal128:
        return Decimal128(value)

    def transform_bson(self, value: Decimal128) -> Decimal:
        return value.to_decimal()


class DateEncoder(TypeEncoder):
    @property
    def python_type(self) -> type[date]:
        return date

    def transform_python(self, value: date) -> datetime:
        return datetime(value.year, value.month, value.day, tzinfo=UTC)


CODEC_OPTIONS: CodecOptions[Document] = CodecOptions(
    document_class=dict,
    tz_aware=True,
    tzinfo=UTC,
    type_registry=TypeRegistry([DecimalCodec(), DateEncoder()]),
)


def connect(uri: str) -> MongoClient[Document]:
    """A pooled, thread-safe client: create one per process and share it."""
    return MongoClient(uri, appname="books")


def books_database(client: MongoClient[Document], name: str) -> Database:
    """The books database, with the Decimal and date codecs applied to every collection."""
    return client.get_database(name, codec_options=CODEC_OPTIONS)

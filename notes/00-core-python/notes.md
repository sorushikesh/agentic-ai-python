# Core Python — Notes

## 1. Python language essentials

### 1.1 Variables and basic types

```python
name: str = "Ada"
age: int = 36
active: bool = True
price: float = 19.95
```

Java:

```java
String name = "Ada";
int age = 36;
boolean active = true;
double price = 19.95;
```

Useful built-in collections:

```python
names: list[str] = ["Ada", "Grace"]
ages: dict[str, int] = {"Ada": 36}
unique_ids: set[int] = {10, 20, 30}
coordinates: tuple[float, float] = (19.0, 73.0)
```

Python lists are mutable; tuples are immutable. A `dict` is an insertion-ordered mapping.

### 1.2 Functions

```python
def calculate_total(price: float, quantity: int = 1) -> float:
    return price * quantity
```

- Parameters can have defaults.
- `-> float` is a return type hint.
- Python supports keyword arguments: `calculate_total(price=12.5, quantity=3)`.

```python
def add_item(item: str, items: list[str] | None = None) -> list[str]:
    if items is None:
        items = []
    items.append(item)
    return items
```

### 1.3 Dataclasses

A dataclass generates common methods such as `__init__`, `__repr__` and equality.

```python
from dataclasses import dataclass

@dataclass
class Product:
    id: int
    name: str
    price: float

product = Product(id=1, name="Keyboard", price=1200.0)
```

Java equivalent: a `record` for an immutable data carrier, or a POJO with generated boilerplate.

For immutable dataclasses:

```python
@dataclass(frozen=True)
class Money:
    amount: int
    currency: str
```

### 1.4 Enums

```python
from enum import StrEnum

class OrderStatus(StrEnum):
    PENDING = "pending"
    PAID = "paid"
    CANCELLED = "cancelled"
```

`StrEnum` is available in Python 3.11+. It makes enum members behave like strings in many contexts. Use ordinary `Enum` when string behaviour is not needed.

### 1.5 `match` statements

Python's structural pattern matching is similar to, but more expressive than, a Java `switch`.

```python
def describe_status(status: OrderStatus) -> str:
    match status:
        case OrderStatus.PENDING:
            return "Awaiting payment"
        case OrderStatus.PAID:
            return "Payment received"
        case OrderStatus.CANCELLED:
            return "Order cancelled"
```

Patterns can also match tuples, mappings and object shapes. Include a wildcard `case _` when a fallback is appropriate.

### 1.6 Comprehensions

Comprehensions create collections concisely and are conceptually similar to Java Stream pipelines.

```python
prices = [100, 200, 300, 400]

# List comprehension
discounted = [price * 0.9 for price in prices if price >= 200]

# Set comprehension
price_bands = {price // 100 for price in prices}

# Dictionary comprehension
price_by_id = {index: price for index, price in enumerate(prices)}
```

Java equivalent:

```java
List<Double> discounted = prices.stream()
    .filter(price -> price >= 200)
    .map(price -> price * 0.9)
    .toList();
```


### 1.7 Iterators and generators

An iterator produces values one at a time. A generator function uses `yield` and suspends its execution between values.

```python
def read_batches(total: int, batch_size: int):
    start = 0
    while start < total:
        yield range(start, min(start + batch_size, total))
        start += batch_size

for batch in read_batches(100, 10):
    process(batch)
```

Generators are lazy and can reduce memory use when processing large sequences. They are generally single-pass.

Java comparison: `Iterator`, `Iterable`, and lazy Stream operations. A Python generator is not exactly equivalent to a Java Stream.

### 1.8 Context managers

A context manager manages setup and clean-up around a block. The `with` statement guarantees clean-up even if an exception occurs.

```python
with open("data.txt", encoding="utf-8") as file:
    content = file.read()
```

Java comparison: try-with-resources and `AutoCloseable`.

A custom context manager can be implemented with `__enter__` and `__exit__`, or with `contextlib.contextmanager`.

```python
from contextlib import contextmanager

@contextmanager
def managed_resource():
    print("acquire")
    try:
        yield
    finally:
        print("release")

with managed_resource():
    print("work")
```

### 1.9 Decorators

A decorator wraps a function or class to add behaviour. It is often used for logging, timing, authorisation and framework features.

```python
from functools import wraps
from collections.abc import Callable
from typing import TypeVar

F = TypeVar("F", bound=Callable[..., object])

def log_call(function: F) -> F:
    @wraps(function)
    def wrapper(*args: object, **kwargs: object) -> object:
        print(f"Calling {function.__name__}")
        return function(*args, **kwargs)
    return wrapper  # type: ignore[return-value]

@log_call
def create_order() -> str:
    return "created"
```

`@log_call` is syntactic sugar for `create_order = log_call(create_order)`.

Java comparison: annotations often declare metadata; Spring AOP/proxies can add cross-cutting behaviour. Python decorators directly transform or wrap the decorated object.

---

## 2. Typing and static analysis


### 2.1 Basic type hints

```python
def find_product(product_id: int) -> str | None:
    if product_id == 1:
        return "Keyboard"
    return None
```

`str | None` is the modern union syntax (Python 3.10+). `list[str]`, `dict[str, int]` and similar built-in generic forms are supported in modern Python.

### 2.2 Generics — Python 3.12+ syntax

Python 3.12 introduced type parameter syntax.

```python
def first[T](items: list[T]) -> T | None:
    return items[0] if items else None
```

A generic class:

```python
class Repository[T]:
    def get(self, item_id: int) -> T | None:
        raise NotImplementedError
```

This is similar to Java's `T`, `Repository<T>` and generic methods, but Python's type system has its own inference and variance rules.


### 2.3 Protocol

A `Protocol` defines a structural interface: a type is compatible if it provides the required members. It does not need to explicitly inherit from the protocol.

```python
from typing import Protocol

class Notifier(Protocol):
    def send(self, message: str) -> None: ...

class EmailNotifier:
    def send(self, message: str) -> None:
        print(f"Email: {message}")

def notify(notifier: Notifier, message: str) -> None:
    notifier.send(message)
```

Java comparison: interface-based polymorphism. The key difference is that Python protocols support structural typing.

### 2.4 TypedDict

`TypedDict` describes the expected keys and value types of a dictionary.

```python
from typing import TypedDict, NotRequired

class ProductPayload(TypedDict):
    name: str
    price: float
    description: NotRequired[str]
```

This is useful for describing dictionary-shaped data. It does not perform runtime validation. Use Pydantic when actual validation is required.

### 2.5 mypy strict mode

mypy checks type correctness without running the program.

Install it as a development dependency and run:

```bash
uv add --dev mypy
uv run mypy --strict src
```
---

## 3. Pydantic v2 and pydantic-settings

### 3.1 Pydantic models

Pydantic parses and validates data at runtime and produces typed model instances.

```python
from pydantic import BaseModel, Field

class ProductCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    price: float = Field(gt=0)
    quantity: int = Field(ge=0)
```

Create a model:

```python
product = ProductCreate(
    name="Keyboard",
    price=1200,
    quantity=5,
)
```

Invalid input raises a `ValidationError`.

### 3.2 Input and output schemas

Keep API request/response schemas separate from the documents stored in MongoDB where that improves clarity and control. MongoDB's `_id` is an `ObjectId`; convert it to a string at the API edge.

```python
from pydantic import BaseModel

class ProductCreate(BaseModel):
    name: str
    price: float

class ProductResponse(BaseModel):
    id: str  # str(document["_id"])
    name: str
    price: float
```

This is similar to using request and response DTOs in Spring Boot.

### 3.3 pydantic-settings

Use settings classes to load configuration from environment variables and supported sources.

In a Flask app, configuration usually lives in `app.config` instead. The books service loads defaults from a class and then overrides them from prefixed environment variables:

```python
app.config.from_object("books.config.Config")  # MONGO_URI, DATABASE, SEED_DATA
app.config.from_prefixed_env("BOOKS")         # BOOKS_MONGO_URI=... overrides MONGO_URI
```

pydantic-settings still fits code outside a web framework, such as scripts and agents:

```python
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    mongodb_uri: str
    mongodb_db: str = "inventory"
    environment: str = "development"
    debug: bool = False

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

settings = Settings()
```

Example `.env`:

```dotenv
MONGODB_URI=mongodb://user:password@localhost:27017/?authSource=admin
MONGODB_DB=inventory
ENVIRONMENT=development
DEBUG=true
```

Do not commit secrets. Use environment variables or a secret manager in production.

---

## 4. Async Python and concurrency

### 4.1 Event loop

The event loop schedules and runs asynchronous tasks. An `async def` function returns a coroutine; it does not run to completion merely because it was called.

```python
import asyncio

async def main() -> None:
    print("start")
    await asyncio.sleep(1)
    print("end")

asyncio.run(main())
```

`await` suspends the current coroutine while an awaitable operation is pending, allowing other tasks to run.

### 4.2 Concurrent tasks

```python
import asyncio

async def fetch_one(name: str) -> str:
    await asyncio.sleep(1)
    return f"result-{name}"

async def main() -> None:
    first, second = await asyncio.gather(
        fetch_one("A"),
        fetch_one("B"),
    )
    print(first, second)

asyncio.run(main())
```

### 4.3 `asyncio.TaskGroup`

`TaskGroup` (Python 3.11+) provides structured concurrency. Child tasks are scoped to the group; leaving the context waits for them, and failures trigger coordinated cancellation behaviour.

```python
import asyncio

async def worker(name: str) -> None:
    await asyncio.sleep(1)
    print(name)

async def main() -> None:
    async with asyncio.TaskGroup() as group:
        group.create_task(worker("A"))
        group.create_task(worker("B"))

asyncio.run(main())
```

Prefer `TaskGroup` when related tasks should share a clear lifetime and failure boundary.

### 4.4 httpx async client

Reuse an `AsyncClient` rather than creating a new client for every request.

```python
import asyncio
import httpx

async def main() -> None:
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get("https://example.com")
        response.raise_for_status()
        print(response.status_code)

asyncio.run(main())
```

Use async HTTP clients when calling external services concurrently from async code. A Flask view is synchronous (one request per worker thread), so inside one use the plain `httpx.Client`.

### 4.5 Async, threads or processes?

| Workload                        | Suitable approach                     | Reason                                 |
|---------------------------------|---------------------------------------|----------------------------------------|
| Many network/database waits     | `asyncio`                             | Efficiently handles I/O waiting        |
| Blocking I/O library            | Thread, often via `asyncio.to_thread` | Keeps blocking work off the event loop |
| CPU-heavy Python computation    | Process pool / multiprocessing        | Uses multiple processes and CPU cores  |
| Simple synchronous request flow | Normal synchronous code               | Often simpler and entirely adequate    |

---

## 5. Java-to-Python differences worth remembering

| Concern              | Java / Spring                       | Python                                           |
|----------------------|-------------------------------------|--------------------------------------------------|
| Type enforcement     | Compile-time static types           | Runtime dynamic typing; optional static checking |
| Data carrier         | Record / POJO                       | Dataclass / Pydantic model                       |
| Interface            | Explicit interface                  | ABC or structural `Protocol`                     |
| Dependency injection | Spring container                    | Flask extensions, `g`, or explicit composition   |
| Validation           | Bean Validation                     | Pydantic                                         |
| Web framework        | Spring MVC / WebFlux                | Flask (app factory, blueprints) on Gunicorn      |
| Database access      | Spring Data MongoDB, `MongoTemplate` | PyMongo (`MongoClient`), Beanie                 |
| Migration            | Mongock                             | Versioned migration scripts, `$jsonSchema`       |
| Unit testing         | JUnit                               | pytest                                           |
| Mocking              | Mockito                             | `unittest.mock`                                  |
| Build/dependencies   | Maven / Gradle                      | uv + pyproject.toml                              |
| Resource cleanup     | try-with-resources                  | `with` context manager                           |
| Concurrency          | Threads, executors, virtual threads | asyncio, threads, processes                      |


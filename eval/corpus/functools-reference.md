# functools — Quick Reference

`functools.wraps(fn)` — copies `__name__`, `__doc__`, `__module__`, and
`__wrapped__` from the wrapped function onto the wrapper. Apply it inside a
decorator, or the decorated function loses its identity and its docstring.

`functools.lru_cache(maxsize=128, typed=False)` — memoises calls in a
least-recently-used cache. The default `maxsize` is **128**; pass `maxsize=None` for
an unbounded cache. `functools.cache` is exactly that, spelled shorter.

`functools.partial(fn, *args, **kwargs)` — freezes some arguments and returns a new
callable taking the rest.

`functools.cached_property` — computes once per instance and stores the result in
the instance `__dict__`.

`functools.reduce(fn, iterable, initial)` — folds an iterable down to a single value.

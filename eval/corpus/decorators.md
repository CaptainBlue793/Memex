# Python Decorators

A Python decorator is a function that wraps another function to extend or
change its behaviour without modifying the wrapped function's source code.

Decorators are applied with the `@` syntax placed directly above a function
definition. A decorator that preserves the wrapped function's name and
docstring typically uses `functools.wraps`.

Common uses include logging, timing, caching, and access control.

# Context Managers

A context manager wraps a block of code so setup runs before it and cleanup runs
after it — even when the block raises. It is invoked with the `with` statement.

The protocol is two methods. `__enter__` runs on the way in and returns the value
bound by `as`; `__exit__` runs on the way out and receives whatever exception
occurred, and can suppress it by returning a truthy value.

`contextlib.contextmanager` turns a generator into a context manager: everything
before the single `yield` is setup, everything after it is cleanup.

Typical uses are file handles, locks, database transactions, and temporarily
changing some piece of global state.

# Generators

A generator function is any function containing `yield`. Calling it returns an
iterator that produces values lazily, one at a time, instead of building an entire
list in memory first.

Execution suspends at each `yield` and resumes exactly where it left off on the next
`next()` call, so local state survives between values. That lets a generator stand
in for a sequence far larger than memory — or an infinite one — at constant cost.

Generator expressions use comprehension syntax in parentheses, and `yield from`
delegates to a sub-generator.

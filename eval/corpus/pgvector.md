# pgvector

pgvector is an extension that adds a `vector` column type to PostgreSQL, so
embeddings live in the same database as the relational data that describes them and
are queried with ordinary SQL.

It provides the `<->` (L2), `<=>` (cosine), and `<#>` (inner product) distance
operators, and two approximate index types: **ivfflat**, which clusters vectors into
lists and probes a few of them, and **hnsw**, which builds a navigable small-world
graph.

The appeal is operational rather than raw speed — no second datastore to run, back
up, and keep in sync, and joins and transactions behave exactly as they already do.

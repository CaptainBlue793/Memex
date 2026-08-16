# ChromaDB

ChromaDB is an embedded vector database that runs in-process, with no separate
server required. It stores dense vector embeddings and persists them to disk.

Search is performed by nearest-neighbour similarity. ChromaDB compares a query
vector against stored vectors using cosine distance and returns the closest
matches.

Memex uses ChromaDB to hold the embeddings of every text chunk it indexes.

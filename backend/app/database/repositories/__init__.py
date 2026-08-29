"""Repository layer for the PostgreSQL-backed CommuteDB data.

Repositories in this package accept a SQLAlchemy ``Session`` and expose the
stable dictionary shapes expected by the API layer. Routers
are not supposed to import the ORM models directly — that keeps the migration
contained and keeps the routers' response format untouched.
"""
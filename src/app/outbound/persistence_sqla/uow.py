from app.outbound.persistence_sqla.database import SessionLocal


class UnitOfWork:
    """
    The Unit of Work (UoW) pattern manages database transaction boundaries.

    Why do we need this?
    In a financial ledger or complex workflow, multiple database changes must happen together.
    For example, a task payout or money transfer requires:
    1. Deducting money from Account A.
    2. Adding money to Account B.

    If step 1 succeeds but step 2 crashes, we cannot leave the database half-updated.
    The UoW pattern guarantees 'Atomicity' (All-or-Nothing): either everything succeeds
    and commits, or an error happens and everything rolls back automatically.
    """

    def __init__(self):
        # We store the session maker so we can spin up a fresh database session when needed
        self.session_maker = SessionLocal

    def __enter__(self):
        # Python's 'with' statement triggers this automatically when entering a block.
        # It creates a brand-new, isolated database session just for this transaction.
        self.session = self.session_maker()

        # We return 'self' so we can access the session inside our services/repositories if needed
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        # Python's 'with' statement triggers this automatically when leaving the block,
        # whether the code finishes successfully or throws an error.
        try:
            if exc_type:
                # If an error/exception happened inside the block,
                # roll back all database changes immediately to keep data clean and safe.
                self.session.rollback()
            else:
                # If everything went smoothly without errors, permanently save (commit) the changes to Postgres.
                self.session.commit()
        except Exception:
            # If something goes wrong *during* the commit itself, roll back just in case.
            self.session.rollback()
            raise
        finally:
            # Always close the session to release the connection back to the database pool.
            self.session.close()
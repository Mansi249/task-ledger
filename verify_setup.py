from app.outbound.persistence_sqla.database import engine, Base
from app.outbound.persistence_sqla.models.user import UserModel, WorkspaceModel
from app.outbound.persistence_sqla.models.task import TaskModel
from app.outbound.persistence_sqla.models.ledger import LedgerAccountModel
from app.outbound.cache.redis_client import redis_client

def test_outbound_connections():
    print("--------------------------------------------------")
    print("1. Testing PostgreSQL Connection & Table Creation...")
    try:
        # This tells SQLAlchemy to create all tables defined by Base metadata in Postgres
        Base.metadata.create_all(bind=engine)
        print("✅ SUCCESS: Connected to PostgreSQL and created all tables successfully!")
    except Exception as e:
        print(f"❌ POSTGRES ERROR: {e}")

    print("--------------------------------------------------")
    print("2. Testing Redis Connection...")
    try:
        # Ping the Redis container to check if it responds
        is_redis_alive = redis_client.ping()
        if is_redis_alive:
            print("✅ SUCCESS: Connected to Redis container successfully!")
        else:
            print("❌ REDIS ERROR: Redis did not respond to ping.")
    except Exception as e:
        print(f"❌ REDIS ERROR: {e}")
    print("--------------------------------------------------")

if __name__ == "__main__":
    test_outbound_connections()
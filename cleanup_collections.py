from qdrant_client import QdrantClient

client = QdrantClient("localhost", port=6333)

# Collections to delete (legacy/duplicate names)
cols_to_delete = ["colleges_b_tech", "colleges_m_tech", "colleges_b_e", "colleges_m_e"]

existing = {c.name for c in client.get_collections().collections}

print("🧹 Cleaning up duplicate/legacy collections...")

for col in cols_to_delete:
    if col in existing:
        client.delete_collection(col)
        print(f"❌ Deleted legacy collection: {col}")
    else:
        print(f"✓ Collection {col} does not exist (Clean)")

print("\n✨ Transformation verification:")
print("Any future 'B.Tech' data will go into -> 'colleges_btech'")
print("Any future 'M.Tech' data will go into -> 'colleges_mtech'")

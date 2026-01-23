from qdrant_client import QdrantClient

client = QdrantClient("localhost", port=6333)

# STRICT LIST from User Images
ALLOWED = {
    "colleges_master",
    "colleges_arts",
    "colleges_bca",
    "colleges_bsc",
    "colleges_btech",
    "colleges_commerce",
    "colleges_law",
    "colleges_mba",
    "colleges_mca",
    "colleges_msc",
    "colleges_phd"
}

existing = {c.name for c in client.get_collections().collections}

print("🧹 Enforcing strict collection list from User Images...")

for col in existing:
    if col not in ALLOWED:
        print(f"❌ Deleting unapproved collection: {col}")
        client.delete_collection(col)
    else:
        print(f"✅ Kept: {col}")

print("\nDone. Only approved collections remain.")

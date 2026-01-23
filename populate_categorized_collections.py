import json
import hashlib
from qdrant_client import QdrantClient
from qdrant_client.http import models
from sentence_transformers import SentenceTransformer
import time

# Initialize
client = QdrantClient("localhost", port=6333)
print("⏳ Loading AI Model...")
model = SentenceTransformer("all-MiniLM-L6-v2")

COLLECTIONS = [
    "college_overview",
    "college_rankings",
    "college_courses_and_fees",
    "college_placements",
    "college_facilities"
]

def init_collections():
    print("🔧 Creating category-specific collections...")
    
    for collection_name in COLLECTIONS:
        exists = client.collection_exists(collection_name)
        
        if exists:
            print(f"✅ Collection '{collection_name}' already exists")
        else:
            print(f"📡 Creating collection: {collection_name}")
            client.create_collection(
                collection_name=collection_name,
                vectors_config=models.VectorParams(
                    size=384,
                    distance=models.Distance.COSINE
                )
            )
            
            # Create Index on University Name
            client.create_payload_index(
                collection_name=collection_name,
                field_name="university_name",
                field_schema=models.PayloadSchemaType.KEYWORD
            )
            print(f"✅ Created: {collection_name}")

def get_text_for_embedding(data, section):
    """Convert different data structures to string for embedding"""
    if isinstance(data, str):
        return data
    elif isinstance(data, list):
        return " ".join([str(x) for x in data])
    elif isinstance(data, dict):
        # Convert dict to string representation "key: value. key: value."
        parts = []
        for k, v in data.items():
            if isinstance(v, list):
                # For courses, getting a bit deep, but ok
                parts.append(f"{k}: {len(v)} items")
            else:
                parts.append(f"{k}: {v}")
        return ". ".join(parts)
    return str(data)

def index_data():
    print("\n🚀 Indexing data into categorized collections...")
    
    try:
        with open("data.json", "r", encoding="utf-8") as f:
            colleges = json.load(f)
    except FileNotFoundError:
        print("❌ data.json not found.")
        return

    total_stats = {c: 0 for c in COLLECTIONS}

    for i, college in enumerate(colleges):
        name = college.get("university_name", "Unknown")
        url = college.get("contact_info", {}).get("website", "")
        
        print(f"[{i+1}/{len(colleges)}] Processing {name}...")

        # Mapping of Collection Name -> JSON Key
        mappings = {
            "college_overview": "overview",
            "college_rankings": "rankings",
            "college_courses_and_fees": "courses_and_fees",
            "college_placements": "placements",
            "college_facilities": "facilities"
        }

        for collection_name, json_key in mappings.items():
            if json_key not in college:
                continue
                
            data_content = college[json_key]
            if not data_content:
                continue

            # 1. Prepare Text for Vector
            content_text = get_text_for_embedding(data_content, json_key)
            rich_text = f"{name} - {json_key}: {content_text}"[:1000] # Limit for embedding speed

            # 2. Generate Vector
            vector = model.encode(rich_text).tolist()

            # 3. Create ID
            point_id = int(hashlib.md5(f"{name}_{collection_name}".encode()).hexdigest(), 16) % (10**15)

            # 4. Upsert
            try:
                client.upsert(
                    collection_name=collection_name,
                    points=[
                        models.PointStruct(
                            id=point_id,
                            vector=vector,
                            payload={
                                "university_name": name,
                                "college_url": url,
                                "category": json_key,
                                "content": data_content
                            }
                        )
                    ]
                )
                total_stats[collection_name] += 1
            except Exception as e:
                print(f"  ❌ Error indexing {collection_name}: {e}")

    print("\n✅ Indexing Complete!")
    print("Stats:")
    for col, count in total_stats.items():
        print(f"  {col}: {count}")

if __name__ == "__main__":
    init_collections()
    index_data()

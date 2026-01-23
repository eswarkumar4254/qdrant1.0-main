from qdrant_client import QdrantClient
from qdrant_client.http import models
import hashlib
import json
from sentence_transformers import SentenceTransformer

class CollegeDB:
    def __init__(self):
        self.client = QdrantClient("localhost", port=6333)
        self._model = None # Lazy load
        self.collection_name = "colleges_master"
        self._ensure_collection()

    @property
    def model(self):
        if self._model is None:
            print("⏳ Loading AI Model (Lazy)...")
            self._model = SentenceTransformer("all-MiniLM-L6-v2")
        return self._model

    COLLECTIONS = [
        "colleges_master", 
        "colleges_btech", 
        "colleges_mtech", 
        "colleges_mba", 
        "colleges_phd",
        "colleges_other"
    ]

    def _ensure_collection(self):
        """Ensure the master and category collections exist and have proper indexes."""
        existing_cols = {c.name for c in self.client.get_collections().collections}
        
        for col_name in self.COLLECTIONS:
            if col_name not in existing_cols:
                print(f"🔧 Creating collection: {col_name}")
                self.client.create_collection(
                    collection_name=col_name,
                    vectors_config=models.VectorParams(
                        size=384,
                        distance=models.Distance.COSINE
                    )
                )
            
            # Ensure Full Text Index on Name for fast retrieval
            self.client.create_payload_index(
                collection_name=col_name,
                field_name="university_name",
                field_schema=models.TextIndexParams(
                    type="text",
                    tokenizer=models.TokenizerType.WORD,
                    lowercase=True
                )
            )

    def search_college(self, college_name):
        """
        Check if college exists using Full Text Search primarily in master collection.
        """
        # 1. Try Full Text Search (Fastest) in Master
        text_filter = models.Filter(
            must=[models.FieldCondition(key="university_name", match=models.MatchText(text=college_name))]
        )
        
        try:
            res = self.client.scroll(
                collection_name="colleges_master",
                scroll_filter=text_filter,
                limit=1,
                with_payload=True
            )[0]
            
            if res:
                print(f"✅ Found in Qdrant (Text Match): {res[0].payload['university_name']}")
                return res[0].payload
        except Exception: pass

        # 2. Fallback to Vector Search
        print("⚡ Text match failed, trying vector search...")
        vector = self.model.encode(college_name).tolist()
        
        results = self.client.query_points(
            collection_name="colleges_master",
            query=vector,
            limit=1,
            with_payload=True,
            score_threshold=0.8
        ).points
        
        if results:
            print(f"✅ Found in Qdrant (Vector): {results[0].payload['university_name']}")
            return results[0].payload
            
        return None

    def save_college(self, college_data):
        """
        Save/Upsert college data to Master and Category-Specific Collections.
        """
        name = college_data.get("university_name")
        if not name: return False
        
        print(f"💾 Saving to Qdrant: {name}")
        
        # Consistent ID Generation
        point_id = int(hashlib.md5(name.encode()).hexdigest(), 16) % (10**15)
        
        # Rich Text Vectorization
        courses_txt = str(college_data.get("courses_and_fees", college_data.get("courses", {})))
        text_for_vector = f"{name}. {college_data.get('location', '')}. Courses: {courses_txt}"[:8000]
        
        vector = self.model.encode(text_for_vector).tolist()
        
        point = models.PointStruct(id=point_id, vector=vector, payload=college_data)

        # 1. Upsert to MASTER
        self.client.upsert(collection_name="colleges_master", points=[point])
        
        # --- NEW: SECTIONAL COLLECTIONS (Overview, Placements, etc.) ---
        # Fetch existing collections ONCE here to use for all checks
        existing_collections = {c.name for c in self.client.get_collections().collections}
        
        # Define the 5 specific collections requested
        sectional_map = {
            "colleges_overview": {"overview": college_data.get("overview", {})},
            "colleges_courses_fees": {"courses_and_fees": college_data.get("courses_and_fees", {})},
            "colleges_placements": {"placements": college_data.get("placements", {})},
            "colleges_facilities": {"facilities": college_data.get("facilities", [])},
            "colleges_rankings": {"rankings": college_data.get("rankings", [])}
        }
        
        for section_col, section_data in sectional_map.items():
            # Create Section-Only Payload
            section_payload = {
                "university_name": name,
                "scraped_at": college_data.get("scraped_at"),
                **section_data
            }
            # Create Point
            sec_point = models.PointStruct(id=point_id, vector=vector, payload=section_payload)
            
            # Ensure Collection Exists
            if section_col not in existing_collections:
                print(f"🆕 Creating sectional collection: {section_col}")
                try:
                    self.client.create_collection(
                        collection_name=section_col,
                        vectors_config=models.VectorParams(size=384, distance=models.Distance.COSINE)
                    )
                    self.client.create_payload_index(
                        collection_name=section_col, field_name="university_name",
                        field_schema=models.TextIndexParams(type="text", tokenizer=models.TokenizerType.WORD, lowercase=True)
                    )
                    existing_collections.add(section_col)
                except Exception as e:
                     if "already exists" not in str(e).lower(): print(f"⚠️ Creation failed for {section_col}: {e}")
            
            # Upsert
            print(f"   💾 Sectional Save: {section_col}")
            self.client.upsert(collection_name=section_col, points=[sec_point])

        # 2. Upsert to Dynamic Category Collections based on Content
        courses = college_data.get("courses_and_fees", {}) 
        if not courses and college_data.get("courses"):
             courses = college_data.get("courses")
             
        import re
        

        
        # Normalization Map to prevent duplicates like b_tech vs btech
        # We group similar degrees into one collection
        norm_map = {
            "b_tech": "btech", "btech": "btech", "be": "btech", "b_e": "btech",
            "m_tech": "mtech", "mtech": "mtech", "me": "mtech", "m_e": "mtech",
            "mba": "mba", "management": "mba", "pgdm": "mba",
            "bba": "bba", "b_b_a": "bba",
            "bca": "bca", "mca": "mca",
            "phd": "phd", "doctorate": "phd", "ph_d": "phd",
            "bsc": "bsc", "b_sc": "bsc", "msc": "msc", "m_sc": "msc",
            "com": "commerce", "bcom": "commerce", "mcom": "commerce",
            "arts": "arts", "ba": "arts", "ma": "arts",
            "arch": "architecture", "barch": "architecture", "b_arch": "architecture", "march": "architecture",
            "law": "law", "llb": "law", "llm": "law",
            "des": "design", "bdes": "design", "mdes": "design",
            "pharm": "pharmacy", "bpharm": "pharmacy", "mpharm": "pharmacy",
            "bed": "education", "med": "education",
            "medical": "medical", "mbbs": "medical", "bds": "medical", "md": "medical",
            "nursing": "nursing"
        }
        
        # 1. Collect all candidates for collections
        target_suffixes = set()
        
        # A. Check Keys
        for k in courses.keys():
            target_suffixes.add(k)
            
        # B. Deep Scan Values
        def extract_degrees(text):
            text = text.lower()
            found = set()
            
            # Engineering
            if "b.tech" in text or "b.e." in text: found.add("btech")
            if "m.tech" in text or "m.e." in text: found.add("mtech")
            
            # Management
            if "mba" in text or "pgdm" in text: found.add("mba")
            if "bba" in text: found.add("bba")
            
            # Science / Arts / Commerce
            if "b.sc" in text or "bsc" in text: found.add("bsc")
            if "m.sc" in text or "msc" in text: found.add("msc")
            if "b.com" in text or "bcom" in text: found.add("commerce")
            if "b.a" in text or " b.a." in text: found.add("arts")
            
            # Architecture / Design
            if "b.arch" in text: found.add("architecture")
            if "m.arch" in text: found.add("architecture")
            if "b.des" in text or "des" in text: found.add("design")
            
            # Law
            if "llb" in text or "law" in text: found.add("law")
            
            # Medical / Pharmacy / Nursing
            if "mbbs" in text or "bds" in text or "medical" in text: found.add("medical")
            if "pharm" in text: found.add("pharmacy")
            if "nursing" in text: found.add("nursing")
            
            # Comp App
            if "bca" in text: found.add("bca")
            if "mca" in text: found.add("mca")
            
            # Research
            if "phd" in text or "ph.d" in text: found.add("phd")
            
            return list(found)

        for v in courses.values():
            if isinstance(v, list):
                for item in v:
                    name = ""
                    if isinstance(item, dict): name = item.get("course_name", "")
                    else: name = str(item)
                    
                    matches = extract_degrees(name)
                    target_suffixes.update(matches)

        # Iterate over discovered categories
        for raw_key in target_suffixes:
            # 1. Base Cleanup (alphanumeric + underscore)
            clean_key = re.sub(r'[^a-zA-Z0-9]', '_', raw_key.lower())
            clean_key = re.sub(r'_+', '_', clean_key).strip('_')
            
            if not clean_key or len(clean_key) < 2: continue
            
            # 2. Normalize
            final_suffix = clean_key
            if clean_key in norm_map:
                final_suffix = norm_map[clean_key]
            else:
                # Heuristic fallback for compound keys
                parts = clean_key.split('_')
                if parts[-1] in norm_map:
                    final_suffix = norm_map[parts[-1]]
            
            # STRICT FILTER: Only allow collections found in User Images
            VALID_ID_SUFFIXES = {
                "btech", "mba", "mca", "msc", "phd", 
                "law", "arts", "commerce", "bca", "bsc"
            }
            
            if final_suffix not in VALID_ID_SUFFIXES:
                # Skip collections not in the strict allowed list
                # These courses will only exist in 'colleges_master'
                print(f"   ⚠️ Skipping restricted collection: colleges_{final_suffix}")
                continue

            col_name = f"colleges_{final_suffix}"
            
            # 3. Check Creation
            if col_name not in existing_collections:
                print(f"🆕 Creating new dynamic collection: {col_name}")
                try:
                    self.client.create_collection(
                        collection_name=col_name,
                        vectors_config=models.VectorParams(
                            size=384,
                            distance=models.Distance.COSINE
                        )
                    )
                    # Create Index
                    self.client.create_payload_index(
                        collection_name=col_name,
                        field_name="university_name",
                        field_schema=models.TextIndexParams(
                            type="text",
                            tokenizer=models.TokenizerType.WORD,
                            lowercase=True
                        )
                    )
                    existing_collections.add(col_name)
                except Exception as e:
                     if "already exists" not in str(e).lower():
                        print(f"⚠️ Failed to create collection {col_name}: {e}")

                print(f"🆕 Creating new dynamic collection: {col_name}")
                try:
                    self.client.create_collection(
                        collection_name=col_name,
                        vectors_config=models.VectorParams(
                            size=384,
                            distance=models.Distance.COSINE
                        )
                    )
                    # Create Index
                    self.client.create_payload_index(
                        collection_name=col_name,
                        field_name="university_name",
                        field_schema=models.TextIndexParams(
                            type="text",
                            tokenizer=models.TokenizerType.WORD,
                            lowercase=True
                        )
                    )
                    existing_collections.add(col_name) # Add to local cache so we don't try again in this loop
                except Exception as e:
                    # If error is "already exists", just ignore
                    if "already exists" not in str(e).lower():
                        print(f"⚠️ Failed to create collection {col_name}: {e}")
            
            # 4. Upsert
            print(f"   📂 Distributed to Dynamic Collection: {col_name}")
            self.client.upsert(collection_name=col_name, points=[point])
            
        return True

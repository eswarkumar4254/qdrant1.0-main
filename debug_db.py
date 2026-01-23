from qdrant_db.storage import CollegeDB
import json

db = CollegeDB()
data = db.search_college("Shiv Nadar University")
if data:
    print(json.dumps({
        "overview": data.get("overview"),
        "courses_and_fees": data.get("courses_and_fees"),
        "rankings": data.get("rankings"),
        "facilities": data.get("facilities")
    }, indent=2, default=str))
else:
    print("No data found")

from qdrant_db.storage import CollegeDB
import json

db = CollegeDB()
data = db.search_college("Shiv Nadar University")
with open("debug_output.txt", "w") as f:
    if data:
        f.write(json.dumps(data.get("courses_and_fees"), indent=2))
        f.write("\n")
        f.write(json.dumps(data.get("overview"), indent=2))
        f.write("\n")
        f.write(json.dumps(data.get("rankings"), indent=2))
    else:
        f.write("No data found")

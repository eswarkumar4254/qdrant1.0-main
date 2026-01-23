from scraper.scraper import CollegeScraper
from qdrant_db.storage import CollegeDB
from scraper.sources import find_college_url
from dotenv import load_dotenv
import os

# Load env to get the new API key
load_dotenv()

def force_update(college_name):
    print(f"🔄 Force Updating: {college_name}")
    
    # 1. Get URL (uses your new improved logic)
    url = find_college_url(college_name)
    if not url:
        print("❌ URL not found!")
        return

    # 2. Scrape (now with valid API KEY)
    scraper = CollegeScraper()
    data = scraper.scrape(college_name, url)
    
    # 3. Save to DB (overwriting old bad entry)
    db = CollegeDB()
    db.save_college(data)
    
    print("\n✅ Update Complete! New Data:")
    import json
    print(json.dumps(data, indent=2))

if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        rescrape_name = sys.argv[1]
    else:
        rescrape_name = "Jamia Millia Islamia"
    force_update(rescrape_name)

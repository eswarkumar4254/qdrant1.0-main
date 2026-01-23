import os
import sys
import json
from dotenv import load_dotenv

# Load .env file
load_dotenv()

from qdrant_db.storage import CollegeDB
from scraper.sources import find_college_url
from scraper.scraper import CollegeScraper

def main():
    print("=================================================")
    print("🎓 College Data Agent (Qdrant Powered)")
    print("=================================================")
    
    # 1. User Input & Argument Parsing
    args = sys.argv[1:]
    force_rescrape = False

    if "--force" in args:
        force_rescrape = True
        args.remove("--force")
    elif "-f" in args:
        force_rescrape = True
        args.remove("-f")

    if args:
        college_name = " ".join(args)
    else:
        college_name = input("👉 Enter College Name: ").strip()

    if not college_name:
        print("❌ No name entered.")
        return

    # 2. Resolve Canonical Name & URL
    # We do this FIRST so we check Qdrant for the *correct* entity
    url, canonical_name = find_college_url(college_name)
    
    target_name = canonical_name if canonical_name else college_name
    
    if canonical_name and canonical_name.lower() != college_name.lower():
        print(f"🔄 Resolved '{college_name}' -> Canonical: '{target_name}'")
    
    # 3. Check Database (unless forced)
    db = CollegeDB()
    
    if not force_rescrape:
        print(f"🔎 Checking Knowledge Base for: {target_name}")
        existing_data = db.search_college(target_name)
        
        if existing_data:
            print("\n✅ DATA FOUND IN LOCAL STORE:")
            print(json.dumps(existing_data, indent=2, default=str))
            return
    else:
        print(f"\n🔄 Force rescrape requested for '{target_name}'...")

    # 4. Not found or Forced? Scrape it.
    print(f"\nCreating new entry for '{target_name}'...")
    
    if not url:
        print("❌ Could not find an official website in local registry.")
        print("ℹ️  Tip: Add it to universities.json or try a different name.")
        return

    scraper = CollegeScraper()
    # Pass the CANONICAL name to the scraper so the vector entry is standardized
    scraped_data = scraper.scrape(target_name, url=url)
    
    # 5. Save to DB
    success = db.save_college(scraped_data)
    
    if success:
        print("\n🎉 Success! Data saved to Knowledge Base.")
        print(json.dumps(scraped_data, indent=2, default=str))
    else:
        print("⚠️ Failed to save data.")

if __name__ == "__main__":
    main()

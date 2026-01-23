import requests
from bs4 import BeautifulSoup
import json
import time
from .cleaner import clean_text

class CollegeScraper:
    def __init__(self):
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
        }

    def scrape(self, college_name, url=None):
        """
        Main entry point. Scrapes official URL -> Falls back/Augments with Secondary Sources.
        """
        # 0. PRE-FETCH AUTHORITATIVE LOCATION
        from .sources import load_college_data, clean_text_tokens
        
        auth_location = "India"
        colleges = load_college_data()
        
        # Try to find exact match for location
        found_college = next((c for c in colleges if c.get("name") == college_name or c.get("university_name") == college_name), None)
        
        if found_college:
            auth_location = found_college.get("state") or found_college.get("location") or "India"
        
        data = {
           "university_name": college_name,
           "scraped_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "location": auth_location, 
           "courses": {"Other": []},
           "overview": ""
        }
        
        text_content = ""
        primary_success = False

        # 1. PRIMARY SOURCE SCRAPING
        if url:
            # Handle if url is passed as (url, name) tuple from search
            if isinstance(url, tuple): url = url[0]
            
            print(f"🌍 Scraping content from: {url}")
            try:
                import urllib3
                urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
                
                # Fetch Page
                response = None
                try:
                    response = requests.get(url, headers=self.headers, timeout=15, verify=False)
                except requests.exceptions.RequestException:
                    if "www." in url: alt = url.replace("www.", "")
                    else: alt = url.replace("://", "://www.")
                    print(f"🔄 Retrying with: {alt}")
                    response = requests.get(alt, headers=self.headers, timeout=15, verify=False)
                
                soup = BeautifulSoup(response.text, "html.parser")
                
                # Basic Metadata
                if soup.title: data["university_name"] = soup.title.string.strip()[:100]
                
                # Main Text
                main_text = clean_text(" ".join([p.get_text() for p in soup.find_all(['p', 'h1', 'h2', 'h3', 'li', 'td', 'th'])][:500]))
                
                # Internal Crawling
                internal_text = ""
                keywords = {
                    "about": ["about", "history", "profile"],
                    "admissions": ["admission", "fee", "apply"],
                    "academics": ["academic", "course", "program", "faculty"],
                    "placements": ["placement", "recruit", "stat"],
                    "facilities": ["facility", "campus", "hostel"],
                    "contact": ["contact", "address"]
                }
                
                visited = set()
                print("🕷️  Scanning sub-pages...")
                
                for cat, tags in keywords.items():
                    candidates = []
                    for link in soup.find_all('a', href=True):
                        href = link['href']
                        txt = link.get_text().lower()
                        if any(t in txt for t in tags) and href not in visited:
                            if href.startswith("/"): href = url.rstrip("/") + href
                            elif not href.startswith("http"): continue
                            if url.split("//")[1].split("/")[0] in href:
                                candidates.append((len(txt), href))
                    
                    candidates.sort(key=lambda x: x[0])
                    if candidates:
                        target = candidates[0][1]
                        visited.add(target)
                        print(f"   └── {cat.upper()}: {target}")
                        try:
                            sub = requests.get(target, headers=self.headers, timeout=8, verify=False)
                            sub_soup = BeautifulSoup(sub.text, "html.parser")
                            internal_text += clean_text(" ".join([x.get_text() for x in sub_soup.find_all(['p', 'div', 'li', 'td'])][:300])) + "\n"
                        except: pass

                text_content = (main_text + "\n" + internal_text)[:40000]
                data["college_url"] = url
                primary_success = len(text_content) > 500
                
            except Exception as e:
                print(f"⚠️ Primary Scraping Failed: {e}")
                primary_success = False

        # 2. SECONDARY SOURCE SCRAPING (If primary failed or just to augment)
        # We ALWAYS augment now to ensure "Detailed" info
        print("🌍 Aggregating Secondary Sources (Wikipedia, Shiksha, etc)...")
        from .sources import find_info_sources
        sec_urls = find_info_sources(college_name)
        
        secondary_text = ""
        for s_url in sec_urls[:3]: # Limit to top 3 to save time
            try:
                print(f"   └── Fetching: {s_url}")
                s_res = requests.get(s_url, headers=self.headers, timeout=10, verify=False)
                s_soup = BeautifulSoup(s_res.text, "html.parser")
                # heavy extraction
                secondary_text += f"\nSOURCE: {s_url}\n" + clean_text(" ".join([x.get_text() for x in s_soup.find_all(['p', 'table', 'li', 'h2'])][:400]))
            except: pass
            
        if not primary_success:
            print("⚠️ Primary source failed/insufficient. Relying on Secondary Sources.")
            text_content = secondary_text
        else:
            text_content += "\n\n--- SECONDARY SOURCES ---\n" + secondary_text

        # 3. LLM EXTRACTION
        if not text_content:
            print("❌ No data found from any source.")
            return data

        print(f"🧠 Processing {len(text_content)} chars with AI...")
        try:
            from groq import Groq
            client = Groq()
            
            prompt = f"""
            You are a meticulous data extraction engine. Extract EXHAUSTIVE details about '{college_name}' from the text below.
            
            RULES:
            1. DO NOT SUMMARIZE. Capture every specific detail found.
            2. For COURSES: You MUST extract specific details for every program.
               - 'B.Tech in CSE' -> must have specialization: 'Computer Science', duration:'4 years', fee:'...'.
               - Find distinct Eligibility criteria (e.g. '10+2 with 60%') and Tuition Fees.
            3. For Placements: Extract specific numbers (packages, percentages), companies, and year-specific stats.
            4. For Facilities: List every single facility mentioned.
            5. If a piece of information is NOT found, use empty strings or lists. Do NOT use generic text like "Various courses available".
            
            Return ONLY a JSON object with this exact schema:
            {{
                "university_name": "{college_name}",
                "overview": {{
                    "established_year": "Year",
                    "location": "City, State",
                    "type": "Private/Government/Deemed etc",
                    "campus_size": "Size in acres",
                    "description": "Detailed multi-sentence description...",
                    "accreditations": ["NAAC", "NBA", etc]
                }},
                "rankings": ["Rank 1 in...", "Rank 5 in... (include year/agency)"],
                "courses_and_fees": {{
                    "B.Tech": [
                        {{
                            "course_name": "B.Tech in Computer Science",
                            "specialization": "Computer Science and Engineering",
                            "duration": "4 years",
                            "total_tuition_fee": "Rs. 10,00,000",
                            "eligibility": "10+2 with 60% marks in PCM"
                        }}
                    ],
                    "M.Tech": [
                        {{
                            "course_name": "M.Tech in ...",
                            "specialization": "...",
                            "duration": "2 years",
                            "total_tuition_fee": "...",
                            "eligibility": "..."
                        }}
                    ],
                    "MBA": [
                        {{
                            "course_name": "MBA in Marketing",
                            "specialization": "Marketing",
                            "duration": "2 years",
                            "total_tuition_fee": "...",
                            "eligibility": "Graduation with 50%"
                        }}
                    ],
                    "Other Programs": [{{ "course_name": "...", "details": "..." }}]
                }},
                "placements": {{
                    "description": "Detailed summary...",
                    "highest_package": "Exact Value",
                    "average_package": "Exact Value",
                    "median_package": "Exact Value",
                    "placement_rate": "Percentage",
                    "major_recruiters": ["Company1", "Company2", ...]
                }},
                "facilities": ["Specific Facility 1", "Specific Facility 2", "Hostel names", "Lab names"...]
            }}
            
            TEXT: {text_content[:12000]}
            """
            
            comp = client.chat.completions.create(
                model="llama-3.1-8b-instant",
                messages=[{"role": "user", "content": prompt}],
                temperature=0,
                response_format={"type": "json_object"}
            )
            
            llm_data = json.loads(comp.choices[0].message.content)
            data.update(llm_data)

            # --- CHECK FOR SPARSE DATA & AGGRESSIVELY AUGMENT (RESTORED) ---
            
            # Define Sparse Conditions
            courses_data = data.get("courses_and_fees", {})
            
            has_courses = False
            total_courses = 0
            if isinstance(courses_data, dict):
                for key, val in courses_data.items():
                    if isinstance(val, list):
                        total_courses += len(val)
            if total_courses > 2: has_courses = True

            placements = data.get("placements", {})
            p_desc = placements.get("description", "")
            has_good_placements = len(str(p_desc)) > 100 or (placements.get("highest_package") and "specified" not in str(placements.get("highest_package")).lower())
            
            # Force secondary search if ANY key metric is weak
            is_data_sparse = not has_courses or not has_good_placements
            
            if is_data_sparse:
                print("⚠️ Data found is sparse. Launching AGGRESSIVE secondary search...")
                from .sources import find_info_sources
                secondary_urls = find_info_sources(college_name)
                
                extra_text = ""
                for sec_url in secondary_urls:
                    print(f"🌍 Scraping secondary (Augmenting): {sec_url}")
                    try:
                        sec_res = requests.get(sec_url, headers=self.headers, timeout=10, verify=False)
                        sec_soup = BeautifulSoup(sec_res.text, "html.parser")
                        tables = clean_text(" ".join([t.get_text() for t in sec_soup.find_all('table')][:3]))
                        body = clean_text(" ".join([p.get_text() for p in sec_soup.find_all(['p', 'li', 'td'])][:100]))
                        extra_text += f"\nSOURCE: {sec_url}\n{tables}\n{body}\n"
                    except: pass
                
                if extra_text:
                    print(f"🧠 Augmenting data with secondary source info ({len(extra_text)} chars)...")
                    augment_prompt = f"""
                    You are a data augmentor. Improve the existing JSON with new info.
                    
                    GOAL: FILL MISSING GAP.
                    - If courses are empty, find them in NEW TEXT.
                    - If placement stats are missing, find them.
                    
                    CURRENT JSON: {json.dumps(data)}
                    
                    NEW TEXT: {extra_text[:12000]}
                    
                    Return the UPDATED JSON object only.
                    """
                        
                    aug_completion = client.chat.completions.create(
                        model="llama-3.1-8b-instant",
                        messages=[{"role": "user", "content": augment_prompt}],
                        temperature=0,
                        response_format={"type": "json_object"}
                    )
                    data.update(json.loads(aug_completion.choices[0].message.content))

            # --- TARGETED SEARCHES FOR SPECIFIC MISSING BLOCKS ---
            
            # Check for missing fees/details to trigger targeted search
            missing_fees_count = 0
            if isinstance(data.get("courses_and_fees"), dict):
                 for k, v in data["courses_and_fees"].items():
                     if isinstance(v, list):
                         for c in v:
                             f = c.get("total_tuition_fee") or c.get("fees")
                             if not f or "specified" in str(f).lower(): missing_fees_count += 1
            
            # 3.1 Force Course Search if low count OR high missing fees
            if total_courses < 5 or (total_courses > 0 and missing_fees_count > total_courses / 3):

                print("⚠️ Course listing is still thin. Searching specifically for 'Courses and Fees'...")
                from .sources import find_specific_sources
                course_urls = find_specific_sources(college_name, "courses fees structure complete list")
                
                c_text = ""
                for c_url in course_urls:
                    print(f"📚 Scraping course data: {c_url}")
                    try:
                        c_res = requests.get(c_url, headers=self.headers, timeout=10, verify=False)
                        c_soup = BeautifulSoup(c_res.text, "html.parser")
                        c_text += clean_text(" ".join([x.get_text() for x in c_soup.find_all(['table', 'tr', 'td', 'h3'])][:400])) + "\n"
                    except: pass
                    
                if c_text:
                    print("🧠 Augmenting course data...")
                    c_prompt = f"""
                    Extract a COMPLETE list of courses for '{college_name}'.
                    Update 'courses_and_fees' with specific fees/eligibility if found.
                    
                    NEW TEXT: {c_text[:12000]}
                    
                    Return purely the 'courses_and_fees' JSON part wrapped in a root object.
                    """
                    try:
                        c_comp = client.chat.completions.create(
                            model="llama-3.1-8b-instant",
                            messages=[{"role": "user", "content": c_prompt}],
                            temperature=0, 
                            response_format={"type": "json_object"}
                        )
                        new_c_data = json.loads(c_comp.choices[0].message.content)
                        if "courses_and_fees" in new_c_data:
                            # Merge lists carefully
                            if "courses_and_fees" not in data: data["courses_and_fees"] = {}
                            data["courses_and_fees"].update(new_c_data["courses_and_fees"])
                    except Exception as ce:
                        print(f"⚠️ Course augmentation failed: {ce}")

            # 3.2 Targeted Placement Search (RESTORED)
            placement_valid = data.get("placements", {}).get("highest_package") and "specified" not in str(data.get("placements", {}).get("highest_package")).lower() and "..." not in str(data.get("placements", {}).get("highest_package"))
            if not placement_valid:
                print("⚠️ Placement data generic. Searching specifically for 'Placement Report'...")
                from .sources import find_specific_sources
                place_urls = find_specific_sources(college_name, "placement report details highest average package")
                
                p_text = ""
                for p_url in place_urls:
                    print(f"💰 Scraping placement data: {p_url}")
                    try:
                        p_res = requests.get(p_url, headers=self.headers, timeout=10, verify=False)
                        p_soup = BeautifulSoup(p_res.text, "html.parser")
                        p_text += clean_text(" ".join([x.get_text() for x in p_soup.find_all(['table', 'p', 'li'])][:300])) + "\n"
                    except: pass
                
                if p_text:
                    print(f"🧠 Augmenting placement data ({len(p_text)} chars)...")
                    p_prompt = f"""
                    Extract detailed placement stats for '{college_name}'.
                    Update 'placements'.
                    
                    NEW TEXT: {p_text[:10000]}
                    
                    Return purely the 'placements' JSON part wrapped in a root object.
                    """
                    try:
                        p_comp = client.chat.completions.create(
                            model="llama-3.1-8b-instant",
                            messages=[{"role": "user", "content": p_prompt}],
                            temperature=0, 
                            response_format={"type": "json_object"}
                        )
                        new_p_data = json.loads(p_comp.choices[0].message.content)
                        if "placements" in new_p_data:
                            data["placements"].update(new_p_data["placements"])
                    except Exception as pe:
                        print(f"⚠️ Placement augmentation failed: {pe}")

            # 4. FINAL CLEANUP & NORMALIZATION
            def normalize_final_courses(c_data):
                if not isinstance(c_data, dict): return c_data
                
                grouped = {
                    "B.Tech": [], "M.Tech": [], "MBA": [], "MCA": [], "Ph.D": [],
                    "B.Sc": [], "M.Sc": [], "B.Com": [], "B.A": [], "BCA": [], "BBA": [],
                    "Pharmacy": [], "Medical": [], "Law": [], "Architecture": [],
                    "Other Programs": []
                }
                
                for k, v in c_data.items():
                    k_lower = k.lower().replace(".", "").replace(" ", "")
                    target = "Other Programs"
                    
                    if "btech" in k_lower or "be" in k_lower: target = "B.Tech"
                    elif "mtech" in k_lower or "me" in k_lower: target = "M.Tech"
                    elif "mba" in k_lower or "pgdm" in k_lower: target = "MBA"
                    elif "mca" in k_lower: target = "MCA"
                    elif "bca" in k_lower: target = "BCA"
                    elif "bba" in k_lower: target = "BBA"
                    elif "phd" in k_lower: target = "Ph.D"
                    elif "bsc" in k_lower: target = "B.Sc"
                    elif "msc" in k_lower: target = "M.Sc"
                    elif "bcom" in k_lower: target = "B.Com"
                    elif "ba" in k_lower and "mba" not in k_lower: target = "B.A" # Avoid matching MBA
                    elif "pharm" in k_lower: target = "Pharmacy"
                    elif "mbbs" in k_lower or "bds" in k_lower: target = "Medical"
                    elif "law" in k_lower or "llb" in k_lower: target = "Law"
                    elif "arch" in k_lower: target = "Architecture"
                    
                    # Process entry
                    entries = []
                    if isinstance(v, list): entries = v
                    elif isinstance(v, dict): 
                        item = v.copy()
                        item["course_name"] = k
                        entries = [item]
                    
                    for entry in entries:
                        if isinstance(entry, str): entry = {"course_name": entry}
                        
                        # Data Extraction & Cleanup
                        c_name = entry.get("course_name", k)
                        spec = entry.get("specialization", "")
                        if not spec and "-" in k: 
                            try: spec = k.split("-", 1)[1].strip()
                            except: pass
                            
                        fees = entry.get("total_tuition_fee") or entry.get("fees") or "Not Specified"
                        elig = entry.get("eligibility", "Not Specified")
                        dur = entry.get("duration", "")

                        # REORDERED DICT CONSTRUCTION
                        # We build a new dict in specific order: Name -> Spec -> Duration -> Elig -> Fee
                        ordered_entry = {
                            "course_name": c_name,
                            "specialization": spec,
                            "duration": dur,
                            "eligibility": elig,
                            "total_tuition_fee": fees  # Force FEE to be LAST
                        }
                        
                        grouped[target].append(ordered_entry)
                        
                # Filter empty
                return {k: v for k, v in grouped.items() if v}

            if data.get("courses_and_fees"):
                 data["courses_and_fees"] = normalize_final_courses(data["courses_and_fees"])
                 # Flatten for legacy support
                 data["courses"] = data["courses_and_fees"]
                 
            # Clean "Not specified"
            def clean(obj):
                if isinstance(obj, dict):
                    for k, v in obj.items():
                        if isinstance(v, str) and ("specified" in v.lower() or "not found" in v.lower()): obj[k] = ""
                        else: clean(v)
            clean(data)
            
        except Exception as e:
            print(f"⚠️ AI Extraction Error: {e}")
            import traceback
            traceback.print_exc()
            
        return data

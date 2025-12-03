import os
import re
import csv
import pdfplumber
import pandas as pd
import difflib
import unicodedata
from datetime import datetime

# ==========================================
# CONFIGURATION
# ==========================================

INPUT_FOLDER = "./protokoll"
OUTPUT_FILE = "medalj_underlag.csv"
VERK_CSV_FILE = "verkare.csv"

# Regex for "Valärenden" start
SECTION_START_PATTERN = re.compile(r"val[aä¨\s]*renden", re.IGNORECASE)

# Regex for Elections
ELECTION_PATTERN = re.compile(r"(?:•|o|\-|\*|–)?\s*([A-Za-z\u00C0-\u00FF\-\s\´\`\'\.]+?)\s+v[aä¨\s]*ljs\s+(?:som|till)\s+([A-Za-zÅÄÖåäö\-\s]+)(?:\.|$)")

ROLE_POINTS = [
    {"points": 4, "type": "Styrelse", "keywords": ["ordförande", "vice ordförande", "kassör", "sekreterare", "sportchef", "informationsansvarig", "klubbmästare", "studierådsordförande", "studiesocialt ansvarig"]},
    {"points": 3, "type": "Verk", "keywords": ["skrubbverk", "sportverk", "klubbverk"]},
    {"points": 1, "type": "Suppleant", "keywords": ["suppleant"]},
    {"points": 2, "type": "Förtroendevald", "keywords": ["fullmäktige", "valberedning", "revisor", "programråd", "ledamot"]},
]

UNIQUE_GROUPS = ["valberedning", "programråd", "fullmäktige", "revisor", "styrelse"]

# Roles that get medals/points in the SAME year they are elected/active
EARLY_MEDAL_KEYWORDS = ["fullmäktige", "programråd"]

# ==========================================
# FUNCTIONS
# ==========================================

def fix_text(text):
    if not text: return ""
    text = unicodedata.normalize('NFC', text)
    text = text.replace("¨a", "ä").replace("a¨", "ä")
    text = text.replace("¨o", "ö").replace("o¨", "ö")
    text = text.replace("¨A", "Ä").replace("A¨", "Ä")
    text = text.replace("¨O", "Ö").replace("O¨", "Ö")
    text = text.replace("°a", "å").replace("˚a", "å")
    text = text.replace("°A", "Å").replace("˚A", "Å")
    text = re.sub(r"e\s*[´']", "é", text)
    text = re.sub(r"[´']\s*e", "é", text)
    text = re.sub(r"E\s*[´']", "É", text)
    text = re.sub(r"[´']\s*E", "É", text)
    return text

def get_points_and_type(role_text):
    role_text = role_text.lower()
    ignored_keywords = ["mötes", "justerare", "rösträknare", "sekreterare för mötet"]
    for ignore in ignored_keywords:
        if ignore in role_text:
            return 0, "Ignored"
    for category in ROLE_POINTS:
        for keyword in category["keywords"]:
            if keyword in role_text:
                return category["points"], category["type"]
    return 0, "Okänd"

def get_role_group(role_text):
    role_text = role_text.lower()
    for group in UNIQUE_GROUPS:
        if group in role_text:
            return group
    return role_text

def resolve_fuzzy_name(database, new_name):
    existing_names = list(database.keys())
    if new_name in existing_names: return new_name, False
    
    # Check for Subset Match (e.g. "Lukas Thöming" == "Lukas Lindén Thöming")
    new_parts = set(new_name.lower().split())
    if len(new_parts) >= 2:
        for db_name in existing_names:
            db_parts = set(db_name.lower().split())
            if new_parts.issubset(db_parts): return db_name, False 
            if db_parts.issubset(new_parts): return db_name, True 

    # Fuzzy Match
    best_match = None
    best_ratio = 0.0
    for db_name in existing_names:
        ratio = difflib.SequenceMatcher(None, new_name.lower(), db_name.lower()).ratio()
        avg_len = (len(new_name) + len(db_name)) / 2
        edits = (1.0 - ratio) * avg_len
        if edits <= 2.5:
            if ratio > best_ratio:
                best_match = db_name
                best_ratio = ratio

    if best_match:
        if len(new_name) > len(best_match): return best_match, True 
        else: return best_match, False
            
    return new_name, False

def parse_pdf(file_path):
    results = []
    filename = os.path.basename(file_path)
    date_match = re.search(r"(\d{4})_(\d{2})_(\d{2})", filename)
    if date_match:
        year = int(date_match.group(1))
        month = int(date_match.group(2))
        mandate_year = year + 1 if month > 8 else year
    else:
        print(f"⚠️  Skipping {filename}: Invalid date format.")
        return []

    print(f"Processing {filename}...")

    try:
        with pdfplumber.open(file_path) as pdf:
            full_text = ""
            for page in pdf.pages:
                text = page.extract_text()
                if text: full_text += fix_text(text) + "\n"
            
            match_start = SECTION_START_PATTERN.search(full_text)
            if match_start:
                processing_text = full_text[match_start.start():]
            else:
                print(f"   ⚠️ 'Valärenden' NOT found. Scanning full text.")
                processing_text = full_text

            lines = processing_text.split('\n')
            for line in lines:
                line = line.strip()
                if "ljs" in line.lower():
                    match = ELECTION_PATTERN.search(line)
                    if match:
                        name = match.group(1).strip()
                        role = match.group(2).strip().rstrip('.')
                        name = re.sub(r'^[•o\-\*–]\s*', '', name) 

                        points, role_type = get_points_and_type(role)
                        if points > 0:
                            results.append({
                                "name": name,
                                "role": role,
                                "type": role_type,
                                "points": points,
                                "mandate_year": mandate_year
                            })
    except Exception as e:
        print(f"❌ Error parsing {filename}: {e}")
        
    return results

def calculate_medals(database):
    output_rows = []
    current_year = datetime.now().year
    
    print(f"\n📅 Current Year: {current_year}")

    for name, data in database.items():
        sorted_work = sorted(data['work'], key=lambda x: x['year'])
        
        total_points = 0
        medals_history = []
        work_history_str = []
        
        has_bronze = False
        has_silver = False
        has_gold = False

        for work in sorted_work:
            work_year = work['year']
            role_text = work['role'].lower()
            
            is_early_award = any(k in role_text for k in EARLY_MEDAL_KEYWORDS)
            
            # Logic for when points count
            count_points = (work_year <= current_year) if is_early_award else (work_year < current_year)
            
            # Logic for Medal Display Year (When do they receive it?)
            award_year = work_year if is_early_award else work_year + 1

            # Format History String
            status = ""
            if not count_points and work_year >= current_year:
                status = "[Pågående]"
            
            work_history_str.append(f"{work['role']} ({work_year}) {status}".strip())
            
            if count_points:
                total_points += work['points']
                
                # Check thresholds
                if total_points >= 2 and not has_bronze:
                    medals_history.append(f"Brons ({award_year})")
                    has_bronze = True
                if total_points >= 4 and not has_silver:
                    medals_history.append(f"Silver ({award_year})")
                    has_silver = True
                if total_points >= 10 and not has_gold:
                    medals_history.append(f"Guld ({award_year})")
                    has_gold = True

        # --- Check for NEW medal to award NOW (Current Year) ---
        new_medal = ""
        
        if f"Guld ({current_year})" in medals_history: new_medal = "Guld"
        elif f"Silver ({current_year})" in medals_history and "Guld" not in new_medal: new_medal = "Silver"
        elif f"Brons ({current_year})" in medals_history and "Silver" not in new_medal and "Guld" not in new_medal: new_medal = "Brons"
        
        # Check backlog (Last Year)
        if not new_medal:
            last_year = current_year - 1
            if f"Guld ({last_year})" in medals_history: new_medal = "Guld"
            elif f"Silver ({last_year})" in medals_history: new_medal = "Silver"
            elif f"Brons ({last_year})" in medals_history: new_medal = "Brons"

        # --- CLEANUP HISTORY ---
        # The history list currently contains "Guld (2025)" if they earned it this year.
        # But since they are receiving it NOW, we don't want it in the 'History' column yet.
        # We filter out any medal tagged with (current_year).
        
        display_history = [m for m in medals_history if f"({current_year})" not in m]

        row = {
            "Namn": name,
            "Medaljhistorik": ", ".join(display_history),
            "Arbetshistorik": "; ".join(work_history_str),
            "Nuvarande Poäng": total_points,
            "Ny Medalj": new_medal
        }
        output_rows.append(row)
        
    return output_rows

def add_person_to_db(database, person):
    """Helper to add a person to the database, handling fuzzy merging and duplicates."""
    raw_name = person['name']
    
    canonical_name, upgrade_needed = resolve_fuzzy_name(database, raw_name)
    
    if upgrade_needed:
        print(f"   📝 Merging/Renaming: '{canonical_name}' -> '{raw_name}'")
        database[raw_name] = database.pop(canonical_name)
        canonical_name = raw_name 
    
    if canonical_name not in database:
        database[canonical_name] = {'work': []}
    
    role = person['role']
    year = person['mandate_year']
    points = person['points']
    
    current_group = get_role_group(role)
    existing_entry_index = -1
    
    for i, w in enumerate(database[canonical_name]['work']):
        if w['year'] == year:
            existing_group = get_role_group(w['role'])
            if existing_group == current_group:
                existing_entry_index = i
                break
    
    if existing_entry_index > -1:
        existing_role = database[canonical_name]['work'][existing_entry_index]['role']
        is_upgrade = "sammankallande" in role.lower() or "ordförande" in role.lower()
        was_specific = "sammankallande" in existing_role.lower() or "ordförande" in existing_role.lower()
        
        if is_upgrade and not was_specific:
            database[canonical_name]['work'][existing_entry_index]['role'] = role
            database[canonical_name]['work'][existing_entry_index]['points'] = points
    else:
        database[canonical_name]['work'].append({
            'role': role,
            'points': points,
            'year': year
        })

def main():
    if not os.path.exists(INPUT_FOLDER):
        print(f"Error: Folder '{INPUT_FOLDER}' does not exist.")
        return

    # 1. READ PDFs
    all_files = [f for f in os.listdir(INPUT_FOLDER) if f.endswith(".pdf")]
    database = {}
    print(f"Found {len(all_files)} PDF files.")
    
    total_entries = 0

    for filename in all_files:
        path = os.path.join(INPUT_FOLDER, filename)
        elected_people = parse_pdf(path)
        total_entries += len(elected_people)
        
        for person in elected_people:
            add_person_to_db(database, person)

    # 2. READ VERKARE CSV
    if os.path.exists(VERK_CSV_FILE):
        print(f"\n📂 Reading {VERK_CSV_FILE}...")
        try:
            with open(VERK_CSV_FILE, "r", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f, delimiter=";")
                csv_entries = 0
                for row in reader:
                    if not row or "Namn" not in row or not row["Namn"]: continue
                    try:
                        year_val = int(row["År"].strip())
                    except: continue

                    person = {
                        "name": row["Namn"].strip(),
                        "role": row["Verk"].strip(),
                        "points": 3,
                        "mandate_year": year_val
                    }
                    add_person_to_db(database, person)
                    csv_entries += 1
                print(f"   Loaded {csv_entries} entries from CSV.")
                total_entries += csv_entries
        except Exception as e:
            print(f"❌ Error reading CSV: {e}")
    else:
        print(f"\nℹ️  {VERK_CSV_FILE} not found. Skipping manual entries.")

    if total_entries == 0:
        print("\n❌ No data found (PDFs or CSV).")
        return

    # 3. CALCULATE AND EXPORT
    final_data = calculate_medals(database)
    final_data.sort(key=lambda x: (-x['Nuvarande Poäng'], x['Namn']))

    df = pd.DataFrame(final_data)
    cols = ["Nuvarande Poäng", "Namn", "Medaljhistorik", "Arbetshistorik", "Ny Medalj"]
    
    for col in cols:
        if col not in df.columns: df[col] = ""
    df = df[cols]
    
    df.to_csv(OUTPUT_FILE, index=False, encoding='utf-8-sig', sep=';')
    print(f"\n✅ Success! Exported {len(final_data)} people to {OUTPUT_FILE}")

if __name__ == "__main__":
    main()
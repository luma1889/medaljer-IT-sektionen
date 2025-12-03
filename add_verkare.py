import csv
import os
import difflib
from datetime import datetime

CSV_FILE = "verkare.csv"

# Configuration
VERK_TYPES = {
    "1": "Klubbverket",
    "2": "Skrubbverket",
    "3": "Sportverket"
}

def load_data():
    """
    Loads data into a dictionary structure.
    Includes error handling for corrupt rows.
    """
    people = {}
    if os.path.exists(CSV_FILE):
        try:
            with open(CSV_FILE, "r", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f, delimiter=";")
                for row_num, row in enumerate(reader, start=2):
                    try:
                        # Validate row completeness
                        if not row or "Namn" not in row or "År" not in row:
                            continue
                            
                        name = row["Namn"].strip()
                        verk = row["Verk"].strip()
                        year_str = row["År"].strip()
                        
                        # Validate Year (This catches the '2023Emma' error)
                        if not year_str.isdigit():
                            print(f"⚠️  Varning: Rad {row_num} i CSV är trasig (År='{year_str}'). Hoppar över.")
                            continue
                            
                        year = int(year_str)
                        
                        if name not in people:
                            people[name] = []
                        people[name].append({"verk": verk, "year": year})
                        
                    except Exception as e:
                        print(f"⚠️  Kunde inte läsa rad {row_num}: {e}")
        except Exception as e:
            print(f"❌ Fel vid läsning av fil: {e}")
            
    return people

def resolve_fuzzy_name(existing_names, new_name):
    """Finds existing name with ~2 character margin of error."""
    # 1. Exact match
    for name in existing_names:
        if name.lower() == new_name.lower():
            return name, True

    # 2. Fuzzy match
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

    return best_match, False

def save_row(name, verk, year):
    """Safely appends a row, ensuring newlines exist."""
    file_exists = os.path.exists(CSV_FILE) and os.path.getsize(CSV_FILE) > 0
    
    # 1. Ensure file ends with a newline before appending
    if file_exists:
        with open(CSV_FILE, "rb+") as f:
            f.seek(-1, 2)  # Go to last byte
            last_char = f.read(1)
            if last_char != b'\n' and last_char != b'\r':
                # File is missing newline at EOF, add it
                f.write(b'\r\n')

    # 2. Write the new row
    with open(CSV_FILE, "a", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=";")
        
        if not os.path.exists(CSV_FILE) or os.path.getsize(CSV_FILE) == 0:
            writer.writerow(["Namn", "Verk", "År"])
            
        writer.writerow([name, verk, year])

def main():
    print("--- 🏅 IT-SEKTIONEN: LÄGG TILL VERKARE 🏅 ---")
    current_year = datetime.now().year
    
    while True:
        people_db = load_data()
        existing_names = list(people_db.keys())

        print("\n" + "="*40)
        print("Skriv namn på person (eller 'q' för att avsluta):")
        name_input = input("> ").strip()
        
        if name_input.lower() == 'q':
            break
        if not name_input:
            continue

        # Check for similar names
        match, is_exact = resolve_fuzzy_name(existing_names, name_input)
        final_name = name_input
        
        if match:
            final_name = match
            print(f"\n✅ Hittade: {final_name}")
            print("   Har gjort följande:")
            for entry in people_db[final_name]:
                print(f"   - {entry['verk']} ({entry['year']})")
            
            if not is_exact:
                print(f"\n(Din inmatning '{name_input}' ändrades till '{match}')")
        else:
            print(f"\n✨ Ny person: {final_name}")

        # Select Verk
        print(f"\nVilket verk ska läggas till?")
        print("1. Klubbverket")
        print("2. Skrubbverket")
        print("3. Sportverket")
        
        verk_choice = input("> ").strip()
        if verk_choice not in VERK_TYPES:
            print("❌ Ogiltigt val.")
            continue
        
        selected_verk = VERK_TYPES[verk_choice]

        # Select Year
        print(f"\nBlev vald för nuvarande år ({current_year})? (y/n)")
        year_choice = input("> ").lower()
        
        if year_choice == 'y' or year_choice == '':
            selected_year = current_year
        else:
            print("Ange årtal (YYYY):")
            try:
                val = input("> ").strip()
                if not val.isdigit(): raise ValueError
                selected_year = int(val)
            except ValueError:
                print("❌ Ogiltigt årtal.")
                continue

        # === DUPLICATE CHECK ===
        is_duplicate = False
        if final_name in people_db:
            for entry in people_db[final_name]:
                if entry['verk'] == selected_verk and entry['year'] == selected_year:
                    is_duplicate = True
                    break
        
        if is_duplicate:
            print(f"\n❌ STOPP: {final_name} är redan registrerad som {selected_verk} för {selected_year}.")
        else:
            save_row(final_name, selected_verk, selected_year)
            print(f"\n✅ SPARAD: {final_name} -> {selected_verk} ({selected_year})")

if __name__ == "__main__":
    main()
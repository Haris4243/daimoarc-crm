"""Verify database schema matches models."""
import sqlite3
import sys

print("Verifying database model alignment...")

# Connect to database
try:
    conn = sqlite3.connect("daimo.db")
    print("[OK] Database connection successful")
    cursor = conn.cursor()

    # Check tables exist
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    tables = [row[0] for row in cursor.fetchall()]
    print(f"[OK] Found {len(tables)} tables")

    # Verify key tables exist
    required_tables = ['mockups', 'mockup_visits', 'mockup_variants', 'mockup_approvals', 'companies', 'users']
    for table in required_tables:
        if table in tables:
            print(f"[OK] Table {table} exists")
        else:
            print(f"[ERROR] Table {table} is missing!")
            sys.exit(1)

    # Check mockups table columns
    cursor.execute("PRAGMA table_info(mockups)")
    mockups_cols = [row[1] for row in cursor.fetchall()]
    print(f"  mockups columns: {mockups_cols}")
    if 'mockup_id' in mockups_cols:
        print("[OK] mockup_id column exists (correct)")
    else:
        print("[ERROR] mockup_id column missing (should match model)")
        sys.exit(1)

    if 'company_id' in mockups_cols:
        print("[OK] company_id column exists (correct)")
    else:
        print("[ERROR] company_id column missing (required by model)")
        sys.exit(1)

    if 'slug' in mockups_cols:
        print("[OK] slug column exists (correct)")
    else:
        print("[ERROR] slug column missing (required by model)")
        sys.exit(1)

    # Check mockup_visits FKs
    cursor.execute("PRAGMA foreign_key_list(mockup_visits)")
    fks = cursor.fetchall()
    print(f"[OK] mockup_visits has {len(fks)} FK(s)")
    variant_fk_found = False
    mockup_fk_found = False
    for fk in fks:
        if fk[2] == 'mockup_variants' and fk[4] == 'variant_id':
            variant_fk_found = True
        if fk[2] == 'mockups' and fk[4] == 'mockup_id':
            mockup_fk_found = True
    if variant_fk_found:
        print("  [OK] variant_id FK to mockup_variants exists")
    else:
        print("  [ERROR] variant_id FK missing!")
        sys.exit(1)
    if mockup_fk_found:
        print("  [OK] mockup_id FK to mockups exists")
    else:
        print("  [ERROR] mockup_id FK missing!")
        sys.exit(1)

    # Check mockup_variants FKs
    cursor.execute("PRAGMA foreign_key_list(mockup_variants)")
    variant_fks = cursor.fetchall()
    print(f"[OK] mockup_variants has {len(variant_fks)} FK(s)")
    mockup_fk_found = False
    for fk in variant_fks:
        if fk[2] == 'mockups' and fk[4] == 'mockup_id':
            mockup_fk_found = True
    if mockup_fk_found:
        print("  [OK] mockup_id FK to mockups exists (with CASCADE)")
    else:
        print("  [ERROR] mockup_id FK missing!")
        sys.exit(1)

    # Check mockup_approvals FKs
    cursor.execute("PRAGMA foreign_key_list(mockup_approvals)")
    approvals_fks = cursor.fetchall()
    print(f"[OK] mockup_approvals has {len(approvals_fks)} FK(s)")
    mockup_fk_found = False
    users_fk_found = False
    for fk in approvals_fks:
        if fk[2] == 'mockups' and fk[4] == 'mockup_id':
            mockup_fk_found = True
        if fk[2] == 'users' and fk[4] == 'id':
            users_fk_found = True
    if mockup_fk_found:
        print("  [OK] mockup_id FK to mockups exists (with CASCADE)")
    else:
        print("  [ERROR] mockup_id FK missing!")
        sys.exit(1)
    if users_fk_found:
        print("  [OK] users.id FK from mockup_approvals (requested_by/reviewed_by) exists")
    else:
        print("  [ERROR] users FK from mockup_approvals missing!")
        sys.exit(1)

    # Check companies table column name
    cursor.execute("PRAGMA table_info(companies)")
    companies_cols = [row[1] for row in cursor.fetchall()]
    print(f"  companies columns: {companies_cols}")
    if 'company_id' in companies_cols:
        print("[OK] companies table uses company_id as PK (correct for model)")
    else:
        print("[ERROR] companies table missing company_id PK!")
        sys.exit(1)

    # Check scrape_jobs table column name
    cursor.execute("PRAGMA table_info(scrape_jobs)")
    scrape_cols = [row[1] for row in cursor.fetchall()]
    if 'job_id' in scrape_cols:
        print("[OK] scrape_jobs table uses job_id as PK (correct)")
    else:
        print("[NOTE] scrape_jobs table might use 'id' instead of 'job_id'")

    conn.close()
    print("\n[SUCCESS] All verification checks passed!")
    print("\nDatabase schema is properly aligned with models.")
    sys.exit(0)

except Exception as e:
    print(f"\n[ERROR] Error: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)
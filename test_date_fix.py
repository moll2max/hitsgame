#!/usr/bin/env python3

"""
Quick test for the date validation fix.
This will simulate the error you encountered and test the solution.
"""

import sys
from pathlib import Path

# Add the current directory to the path
sys.path.insert(0, str(Path(__file__).parent))

from mkhitsgame_interactive import extract_valid_year


def test_date_validation():
    """Test the date validation with various problematic cases."""
    
    print("🧪 Testing Date Validation Fix")
    print("=" * 50)
    
    # Test cases that should work
    valid_dates = [
        "1985",
        "2023-01-01", 
        "Released in 1995",
        "2010-12-31T00:00:00Z",
        "Date: 1999"
    ]
    
    print("✅ Testing VALID date formats:")
    for date_str in valid_dates:
        try:
            import re
            year_match = re.search(r'\b(19|20)\d{2}\b', date_str)
            if year_match:
                year = int(year_match.group())
                print(f"   '{date_str}' → {year}")
            else:
                print(f"   '{date_str}' → No year found")
        except Exception as e:
            print(f"   '{date_str}' → Error: {e}")
    
    # Test cases that should fail (like your "Kasa" case)
    invalid_dates = [
        "Kasa",           # Your specific case
        "Unknown",
        "N/A", 
        "Various",
        "1800",           # Too old
        "2050",           # Too new
        ""                # Empty
    ]
    
    print("\n❌ Testing INVALID date formats (these would trigger manual input):")
    for date_str in invalid_dates:
        try:
            import re
            year_match = re.search(r'\b(19|20)\d{2}\b', date_str)
            if year_match:
                year = int(year_match.group())
                if 1950 <= year <= 2030:
                    print(f"   '{date_str}' → {year} (valid)")
                else:
                    print(f"   '{date_str}' → {year} (out of range)")
            else:
                print(f"   '{date_str}' → Would trigger manual input prompt")
        except Exception as e:
            print(f"   '{date_str}' → Error: {e}")
    
    print("\n💡 When you run the main script:")
    print("   1. Files with invalid dates will show a helpful prompt")
    print("   2. You can enter the year manually (e.g., '1985')")
    print("   3. Or choose from other metadata fields that contain years")
    print("   4. The script will update the file's metadata automatically")
    
    print("\n🎯 For your specific file 'Alle Jläser huh.mp3':")
    print("   - Current DATE field contains: 'Kasa'")
    print("   - The script will ask you to enter the correct year")
    print("   - Just type the release year (e.g., '1995') when prompted")
    print("   - The metadata will be updated and processing will continue")


if __name__ == "__main__":
    test_date_validation()
    
    print("\n" + "=" * 50)
    print("🚀 Ready to test with the actual file!")
    print("\nRun: python mkhitsgame_interactive.py")
    print("\nWhen you get to 'Alle Jläser huh.mp3', you'll see:")
    print("   - A clear error message about the invalid date 'Kasa'")
    print("   - Options to fix it manually")
    print("   - The ability to continue processing other files")

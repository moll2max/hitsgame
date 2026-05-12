#!/usr/bin/env python3

"""
Test script for the improved FFmpeg metadata handling.
This will test the problematic file that was causing issues.
"""

import os
import sys
from pathlib import Path

# Add the current directory to the path so we can import our modules
sys.path.insert(0, str(Path(__file__).parent))

from ffmpeg_utils import diagnose_ffmpeg_issue, update_mp3_metadata_robust, get_mp3_metadata_info


def test_problematic_file():
    """Test the specific file that was causing issues."""
    
    # The problematic file from your error message
    file_path = r"tracks\Ohne dich geht es nicht!_1.mp3"
    
    print("🎵 Testing Improved FFmpeg Metadata Handling")
    print("=" * 60)
    
    # Check if file exists
    if not os.path.exists(file_path):
        print(f"❌ File not found: {file_path}")
        print("\nLooking for MP3 files in tracks directory...")
        
        tracks_dir = Path("tracks")
        if tracks_dir.exists():
            mp3_files = list(tracks_dir.glob("*.mp3"))
            if mp3_files:
                print("Found MP3 files:")
                for i, mp3_file in enumerate(mp3_files, 1):
                    print(f"  {i}. {mp3_file.name}")
                
                # Use the first MP3 file for testing
                file_path = str(mp3_files[0])
                print(f"\nUsing {file_path} for testing instead...")
            else:
                print("No MP3 files found in tracks directory!")
                return
        else:
            print("Tracks directory not found!")
            return
    
    print(f"\n📁 Testing file: {os.path.basename(file_path)}")
    print("-" * 40)
    
    # Step 1: Get current metadata info
    print("1️⃣ Getting current metadata...")
    metadata_info, success = get_mp3_metadata_info(file_path)
    
    if success:
        print("✅ Successfully read metadata:")
        print(f"   Duration: {metadata_info.get('duration', 'Unknown')} seconds")
        print(f"   Bitrate: {metadata_info.get('bitrate', 'Unknown')} bps")
        print(f"   Codec: {metadata_info.get('codec', 'Unknown')}")
        
        format_tags = metadata_info.get('format_tags', {})
        if format_tags:
            print("   Current tags:")
            for key, value in format_tags.items():
                display_value = value if len(value) <= 40 else value[:37] + "..."
                print(f"     {key}: {display_value}")
        else:
            print("   No metadata tags found")
    else:
        print("❌ Failed to read metadata")
        return
    
    # Step 2: Run diagnostics
    print("\n2️⃣ Running comprehensive diagnostics...")
    print("-" * 40)
    try:
        diagnose_ffmpeg_issue(file_path)
    except Exception as e:
        print(f"❌ Diagnostics failed: {e}")
    
    # Step 3: Test metadata update (the operation that was failing)
    print("\n3️⃣ Testing metadata update (the failing operation)...")
    print("-" * 40)
    
    # Test updating the artist tag (this was the failing operation)
    test_artist = "Höhner (Test Update)"
    print(f"Attempting to update ARTIST to: {test_artist}")
    
    success = update_mp3_metadata_robust(file_path, "ARTIST", test_artist, debug=True)
    
    if success:
        print("✅ Metadata update succeeded!")
        
        # Verify the update worked
        print("\n4️⃣ Verifying the update...")
        updated_info, verify_success = get_mp3_metadata_info(file_path)
        
        if verify_success:
            updated_tags = updated_info.get('format_tags', {})
            artist_value = updated_tags.get('artist', 'Not found')
            print(f"Updated artist value: {artist_value}")
            
            if test_artist in artist_value:
                print("✅ Update verification successful!")
            else:
                print("⚠️  Update may not have been applied correctly")
        
        # Restore from backup if it exists
        backup_file = file_path + ".backup"
        if os.path.exists(backup_file):
            print(f"\n5️⃣ Restoring from backup...")
            try:
                # Restore the original file
                import shutil
                shutil.copy2(backup_file, file_path)
                os.remove(backup_file)
                print("✅ Original file restored successfully")
            except Exception as e:
                print(f"⚠️  Could not restore backup: {e}")
                print(f"Manual restore needed: copy {backup_file} to {file_path}")
    else:
        print("❌ Metadata update failed")
        print("\n💡 This indicates the issue persists. Possible causes:")
        print("   - File corruption")
        print("   - FFmpeg installation issues")
        print("   - File permission problems")
        print("   - Character encoding issues")
    
    print("\n" + "=" * 60)
    print("🏁 Test completed!")


def test_interactive_mode():
    """Test the interactive mode with a simple case."""
    
    print("\n🎮 Testing Interactive Mode")
    print("=" * 40)
    
    # Find an MP3 file to test with
    tracks_dir = Path("tracks")
    if not tracks_dir.exists():
        print("❌ Tracks directory not found")
        return
    
    mp3_files = list(tracks_dir.glob("*.mp3"))
    if not mp3_files:
        print("❌ No MP3 files found in tracks directory")
        return
    
    test_file = str(mp3_files[0])
    print(f"Testing with: {os.path.basename(test_file)}")
    
    # Get current metadata
    metadata_info, success = get_mp3_metadata_info(test_file)
    if success:
        raw_tags = metadata_info.get('format_tags', {})
        
        print("\nThis would normally trigger the interactive metadata fixing:")
        print(f"  File: {os.path.basename(test_file)}")
        print(f"  Available tags: {list(raw_tags.keys())}")
        print("\nNote: Run the main script to test interactive mode fully")
    else:
        print("❌ Could not read metadata for testing")


if __name__ == "__main__":
    print("🔧 FFmpeg Metadata Fix - Test Suite")
    print("\nThis will test the improved FFmpeg functionality")
    print("that should fix the error you were experiencing.\n")
    
    # Change to the correct directory if needed
    script_dir = Path(__file__).parent
    os.chdir(script_dir)
    
    try:
        # Test the problematic file
        test_problematic_file()
        
        # Test interactive mode info
        test_interactive_mode()
        
    except KeyboardInterrupt:
        print("\n\n⚠️  Test interrupted by user")
    except Exception as e:
        print(f"\n\n❌ Test failed with error: {e}")
        import traceback
        traceback.print_exc()
    
    print("\n💡 Next steps:")
    print("   1. If tests pass, run: python mkhitsgame_interactive.py")
    print("   2. The improved error handling should help with metadata issues")
    print("   3. Use the diagnostic option (4) if you encounter problems")

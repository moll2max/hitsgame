#!/usr/bin/env python3

import subprocess
import json
import sys

def check_mp3_tags(fname):
    """Test function to check what tags are in an MP3 file."""
    try:
        out = subprocess.check_output([
            "ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", fname
        ], encoding="utf-8", stderr=subprocess.DEVNULL)
        
        data = json.loads(out)
        format_tags = data.get("format", {}).get("tags", {})
        
        print(f"Tags found in {fname}:")
        if format_tags:
            for key, value in format_tags.items():
                print(f"  {key}: {value}")
        else:
            print("  No tags found!")
            
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    check_mp3_tags(r"tracks\10 Liter Kölsch.mp3")

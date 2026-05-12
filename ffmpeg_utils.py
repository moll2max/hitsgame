#!/usr/bin/env python3

"""
Improved FFmpeg utilities for handling MP3 metadata with proper error handling.
Fixes encoding issues and provides comprehensive diagnostics.
"""

import subprocess
import os
import sys
import shutil
import tempfile
from pathlib import Path
from typing import Optional, Dict, Tuple


def detect_ffmpeg_container(file_path: Path) -> Tuple[str, str]:
    """
    Detect a safe output container for ffmpeg copy operations.

    Returns:
        Tuple of (muxer_name, file_extension)
    """
    try:
        probe_cmd = [
            "ffprobe",
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            str(file_path),
        ]
        result = subprocess.run(
            probe_cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        if result.returncode != 0:
            return "mp3", ".mp3"

        import json

        data = json.loads(result.stdout)
        format_name = data.get("format", {}).get("format_name", "")
        formats = set(format_name.split(","))

        if {"mov", "mp4", "m4a", "3gp", "3g2", "mj2"} & formats:
            return "mp4", ".m4a"
        if "mp3" in formats:
            return "mp3", ".mp3"
        if "flac" in formats:
            return "flac", ".flac"
    except Exception:
        pass

    return "mp3", ".mp3"

def diagnose_ffmpeg_issue(file_path: str) -> None:
    """
    Comprehensive diagnostic for FFmpeg issues with MP3 files.
    """
    
    print("🔍 FFmpeg Diagnostic Tool")
    print("=" * 50)
    
    file_path = Path(file_path)
    
    # 1. Basic file checks
    print("📁 FILE SYSTEM CHECKS:")
    print(f"   File exists: {file_path.exists()}")
    
    if file_path.exists():
        stat = file_path.stat()
        print(f"   File size: {stat.st_size:,} bytes")
        print(f"   File permissions: {oct(stat.st_mode)[-3:]}")
        print(f"   Absolute path: {file_path.absolute()}")
    else:
        print("   ❌ File doesn't exist - stopping diagnosis")
        return
    
    # 2. Check FFmpeg availability
    print("\n🔧 FFMPEG AVAILABILITY:")
    try:
        result = subprocess.run(['ffmpeg', '-version'], 
                              capture_output=True, text=True, timeout=10)
        if result.returncode == 0:
            version_line = result.stdout.split('\n')[0]
            print(f"   ✅ FFmpeg found: {version_line}")
        else:
            print(f"   ❌ FFmpeg error: {result.stderr}")
    except FileNotFoundError:
        print("   ❌ FFmpeg not found in PATH")
        return
    except Exception as e:
        print(f"   ❌ FFmpeg check failed: {e}")
        return
    
    # 3. File format probe
    print("\n📊 FILE FORMAT ANALYSIS:")
    try:
        probe_cmd = ['ffprobe', '-v', 'quiet', '-print_format', 'json', 
                     '-show_format', '-show_streams', str(file_path)]
        result = subprocess.run(probe_cmd, capture_output=True, text=True, timeout=30)
        
        if result.returncode == 0:
            print("   ✅ File is readable by FFmpeg")
            # Parse basic info from ffprobe output
            import json
            try:
                data = json.loads(result.stdout)
                if 'format' in data:
                    format_info = data['format']
                    print(f"   Format: {format_info.get('format_name', 'Unknown')}")
                    print(f"   Duration: {format_info.get('duration', 'Unknown')} seconds")
                    print(f"   Bitrate: {format_info.get('bit_rate', 'Unknown')} bps")
                
                if 'streams' in data and data['streams']:
                    stream = data['streams'][0]
                    print(f"   Codec: {stream.get('codec_name', 'Unknown')}")
                    print(f"   Sample rate: {stream.get('sample_rate', 'Unknown')} Hz")
            except json.JSONDecodeError:
                print("   ⚠️  Could not parse format details")
        else:
            print(f"   ❌ FFprobe failed: {result.stderr}")
    except Exception as e:
        print(f"   ❌ Format analysis failed: {e}")
    
    # 4. Test the exact failing command
    print("\n⚡ TESTING METADATA UPDATE:")
    muxer_name, temp_extension = detect_ffmpeg_container(file_path)
    temp_file = file_path.with_name(file_path.stem + ".metadata_test" + temp_extension)
    
    try:
        # Test command similar to the failing one
        test_cmd = [
            'ffmpeg',
            '-i', str(file_path),
            '-metadata', 'artist=Test Artist',
            '-codec', 'copy',
            '-f', muxer_name,
            '-y',
            str(temp_file),
        ]
        
        print(f"   Command: {' '.join(test_cmd)}")
        result = subprocess.run(test_cmd, capture_output=True, text=True, timeout=60)
        
        print(f"   Return code: {result.returncode}")
        if result.stdout:
            print(f"   STDOUT: {result.stdout}")
        if result.stderr:
            print(f"   STDERR: {result.stderr}")
        
        if result.returncode == 0:
            print("   ✅ Metadata update works!")
            # Clean up temp file
            if temp_file.exists():
                temp_file.unlink()
        else:
            print("   ❌ Metadata update fails")
            
            # Suggest alternative approaches
            print("\n💡 SUGGESTED FIXES:")
            
            # Try with different encoding approach
            print("   Trying alternative metadata syntax...")
            alt_cmd = [
                'ffmpeg',
                '-i', str(file_path),
                '-metadata:s:a:0', 'artist=Test Artist',
                '-codec', 'copy',
                '-f', muxer_name,
                '-y',
                str(temp_file),
            ]
            alt_result = subprocess.run(alt_cmd, capture_output=True, text=True, timeout=60)
            
            if alt_result.returncode == 0:
                print("   ✅ Alternative metadata syntax works!")
                if temp_file.exists():
                    temp_file.unlink()
            else:
                print("   ❌ Alternative syntax also fails")
    
    except Exception as e:
        print(f"   ❌ Command test failed: {e}")
    finally:
        # Clean up any temp files
        if temp_file.exists():
            try:
                temp_file.unlink()
            except:
                pass
    
    print(f"\n{'='*50}")
    print("🏁 Diagnosis complete!")


def update_mp3_metadata_robust(file_path: str, tag_name: str, value: str, debug: bool = False) -> bool:
    """
    Update MP3 metadata with robust error handling and encoding support.
    
    Args:
        file_path (str): Path to the MP3 file
        tag_name (str): Tag name (ARTIST, TITLE, DATE, etc.)
        value (str): Value to set
        debug (bool): Enable debug output
    
    Returns:
        bool: True if successful, False otherwise
    """
    
    # Convert to Path object for better handling
    file_path = Path(file_path)
    
    # Check if file exists
    if not file_path.exists():
        print(f"❌ File not found: {file_path}")
        return False
    
    # Check file size (empty files can cause issues)
    file_size = file_path.stat().st_size
    if file_size == 0:
        print(f"❌ File is empty: {file_path}")
        return False
    
    if debug:
        print(f"📁 Processing: {file_path}")
        print(f"📊 File size: {file_size:,} bytes")
        print(f"🏷️  Setting {tag_name}: {value}")
    
    # Map our standard tag names to ffmpeg metadata names
    tag_map = {
        "ARTIST": "artist",
        "TITLE": "title", 
        "DATE": "date",
        "ORIGINALDATE": "date"
    }
    
    ffmpeg_tag = tag_map.get(tag_name, tag_name.lower())
    
    # Create a temporary file in the same directory, using a container that
    # matches the actual media format rather than trusting the file extension.
    temp_dir = file_path.parent
    muxer_name, temp_extension = detect_ffmpeg_container(file_path)
    with tempfile.NamedTemporaryFile(suffix=temp_extension, dir=temp_dir, delete=False) as temp_file:
        temp_path = Path(temp_file.name)
    
    try:
        # Build FFmpeg command with proper encoding
        cmd = [
            'ffmpeg',
            '-i', str(file_path),           # Input file
            '-metadata', f'{ffmpeg_tag}={value}',  # Set metadata
            '-codec', 'copy',               # Don't re-encode (faster)
            '-f', muxer_name,               # Force a valid output container
            '-y',                          # Overwrite output file
            str(temp_path)                 # Output to temp file
        ]
        
        if debug:
            print(f"🔧 FFmpeg command: {' '.join(cmd)}")
        
        # Run FFmpeg with proper encoding settings
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',  # Replace encoding errors instead of failing
            timeout=60  # 60 second timeout
        )
        
        if debug:
            print(f"📤 Return code: {result.returncode}")
            if result.stdout:
                print(f"📝 STDOUT: {result.stdout}")
            if result.stderr:
                print(f"⚠️  STDERR: {result.stderr}")
        
        # Check if FFmpeg succeeded
        if result.returncode != 0:
            print(f"❌ FFmpeg failed with return code: {result.returncode}")
            print(f"Error details: {result.stderr}")
            
            # Try alternative metadata syntax
            if debug:
                print("🔄 Trying alternative metadata syntax...")
            
            alt_cmd = [
                'ffmpeg',
                '-i', str(file_path),
                '-metadata:s:a:0', f'{ffmpeg_tag}={value}',  # Alternative syntax
                '-codec', 'copy',
                '-f', muxer_name,
                '-y',
                str(temp_path)
            ]
            
            alt_result = subprocess.run(
                alt_cmd,
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=60
            )
            
            if alt_result.returncode == 0:
                if debug:
                    print("✅ Alternative syntax succeeded!")
                result = alt_result  # Use the successful result
            else:
                print(f"❌ Alternative syntax also failed: {alt_result.stderr}")
                return False
        
        # Check if temp file was created and has reasonable size
        if not temp_path.exists():
            print("❌ Temporary file was not created")
            return False
        
        temp_size = temp_path.stat().st_size
        if temp_size == 0:
            print("❌ Temporary file is empty")
            return False
        
        # Size check - new file should be similar size (within 10% difference)
        size_diff_percent = abs(temp_size - file_size) / file_size * 100
        if size_diff_percent > 10:
            print(f"⚠️  Warning: File size changed significantly ({size_diff_percent:.1f}%)")
            print(f"Original: {file_size:,} bytes, New: {temp_size:,} bytes")
        
        # Create backup and replace original file
        backup_path = file_path.with_suffix(file_path.suffix + '.backup')
        
        # Create backup
        shutil.copy2(file_path, backup_path)
        if debug:
            print(f"💾 Backup created: {backup_path}")
        
        # Replace original with updated file
        shutil.move(str(temp_path), str(file_path))
        
        # Remove backup if everything succeeded (optional - you might want to keep backups)
        # backup_path.unlink()
        
        if debug:
            print(f"✅ Successfully updated {tag_name} for: {file_path.name}")
        
        return True
        
    except subprocess.TimeoutExpired:
        print("❌ FFmpeg operation timed out")
        return False
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        return False
    finally:
        # Clean up temp file if it still exists
        if temp_path.exists():
            try:
                temp_path.unlink()
            except:
                pass


def get_mp3_metadata_info(file_path: str) -> Tuple[Dict[str, str], bool]:
    """
    Get comprehensive metadata information from MP3 file.
    
    Returns:
        Tuple of (metadata_dict, success_flag)
    """
    try:
        # Get metadata using ffprobe
        cmd = [
            "ffprobe", "-v", "quiet", "-print_format", "json", 
            "-show_format", "-show_streams", file_path
        ]
        
        result = subprocess.run(
            cmd, 
            capture_output=True, 
            text=True, 
            encoding='utf-8',
            errors='replace'
        )
        
        if result.returncode != 0:
            print(f"❌ FFprobe failed: {result.stderr}")
            return {}, False
        
        import json
        data = json.loads(result.stdout)
        
        # Extract format tags
        format_tags = data.get("format", {}).get("tags", {})
        format_name = data.get("format", {}).get("format_name", "Unknown")
        
        # Also get stream info
        streams = data.get("streams", [])
        
        info = {
            "format_name": format_name,
            "format_tags": format_tags,
            "duration": data.get("format", {}).get("duration", "Unknown"),
            "bitrate": data.get("format", {}).get("bit_rate", "Unknown"),
            "size": data.get("format", {}).get("size", "Unknown"),
        }
        
        if streams:
            stream = streams[0]
            info.update({
                "codec": stream.get("codec_name", "Unknown"),
                "sample_rate": stream.get("sample_rate", "Unknown"),
                "channels": stream.get("channels", "Unknown")
            })
        
        return info, True
        
    except Exception as e:
        print(f"❌ Error getting metadata info: {e}")
        return {}, False


# Legacy compatibility function - replaces the old update_mp3_tag
def update_mp3_tag(fname: str, tag_name: str, value: str) -> bool:
    """
    Legacy wrapper for the old update_mp3_tag function.
    Now uses the robust implementation.
    """
    print(f"Updating {tag_name} to: {value}")
    
    success = update_mp3_metadata_robust(fname, tag_name, value, debug=False)
    
    if success:
        print(f"✓ Successfully updated {tag_name}")
        backup_fname = fname + ".backup"
        if os.path.exists(backup_fname):
            print(f"  Backup saved as: {os.path.basename(backup_fname)}")
    else:
        print(f"✗ Error updating metadata")
    
    return success


if __name__ == "__main__":
    # Test with the problematic file if run directly
    if len(sys.argv) > 1:
        file_path = sys.argv[1]
        print(f"Running diagnostics on: {file_path}")
        diagnose_ffmpeg_issue(file_path)
    else:
        print("Usage: python ffmpeg_utils.py <mp3_file_path>")
        print("or import this module to use the improved functions")

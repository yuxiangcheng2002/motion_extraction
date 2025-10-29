# Posy Shift: a motion extraction technique with CLI control

A Python script that extracts and visualizes motion from videos using four different techniques: standard motion trails, chromatic RGB separation, fixed frame comparison, and frame difference analysis. Transform ordinary footage into glowing, abstract animations that reveal movement over time.

## Inspiration

This project automates the motion extraction technique created by **Michiel de Boer (Posy)**, a YouTube creator who develops educational experiments and artistic applications of video techniques.

The technique isolates and visualizes changes occurring over time by removing static elements from footage, transforming ordinary scenes into glowing, abstract animations that reveal imperceptible movements.

**Original Tutorial:**
- **Video:** [Motion Extraction](https://www.youtube.com/watch?v=NSS6yAMZF78) by Posy
- **Article:** [Motion Extraction on Colossal](https://www.thisiscolossal.com/2024/01/motion-extraction/)

**Technical Implementations:**
- **[Posy Motion Extraction - Part 1](https://martinoshelf.neocities.org/posy-motion-part1)** by Martino Trapanotto (May 2024)
  - Comprehensive technical exploration of motion extraction approaches
  - Compares Python/OpenCV implementations (frame subtraction, weighted blending) with FFmpeg solutions
  - Discusses `tblend` and `tmix` filters for temporal blending
  - Addresses memory efficiency and practical implementation challenges

This script automates the entire process with a simple command-line interface, making the technique accessible to anyone.

## Install

### Requirements
- Python 3.7 or higher
- FFmpeg (automatically installed via moviepy)

### Setup

1. Navigate to the project folder:
```bash
cd motion_extraction
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

That's it! The script will automatically handle FFmpeg installation through `imageio_ffmpeg`.

## Quick Start

Run the script:
```bash
python motion_extraction.py
```

**Enter your video file path, then press Enter 5 times to use default settings!**

**Press Ctrl+C anytime to exit the script.**

That's it - the script will start processing with optimal defaults (including automatic edge trimming).

## Effect Modes

The script offers four different motion extraction techniques:

### 1. Standard Motion (Default)
- **What it does**: Overlays a delayed, inverted copy of the video on itself
- **Best for**: General motion visualization, showing movement trails
- **Effect**: Classic "ghost" or motion trail effect
- **Example use**: Visualizing dance movements, sports action, traffic flow

### 2. Chromatic Motion (Rainbow Effect)
- **What it does**: Applies different time delays to Red, Green, and Blue channels separately
- **Best for**: Artistic psychedelic effects, highlighting motion with color
- **Effect**: Rainbow-colored motion trails with RGB separation (chromatic aberration)
- **Example use**: Music videos, abstract art, creative motion visualization

### 3. Fixed Frame Comparison
- **What it does**: Compares all frames to one specific reference frame
- **Best for**: Showing cumulative changes from a baseline moment
- **Effect**: Reveals everything that changed since a specific point in time
- **Example use**: Surveillance analysis, time-lapse changes, "what moved" detection

### 4. Frame Difference (Analytical)
- **What it does**: Subtracts delayed frames to show pure motion differences
- **Best for**: Technical/analytical applications, clean motion isolation
- **Effect**: Motion appears as bright silhouettes on dark background (amplified for visibility)
- **Example use**: Quality control, scientific analysis, motion tracking, security monitoring

## Usage

### Interactive Mode

The script uses a streamlined interface where **you can press Enter to use all defaults**:

1. **Video Path**: Enter the full path to your video file (required)
2. **Output Path**: Press Enter for `motion_extracted.mp4` in the same folder
3. **Time Delay**: Press Enter for 1.0 seconds
4. **Quality**: Press Enter for full quality (option 1)
5. **Trim Edges**: Press Enter to trim (Yes) - removes delay time from start/end
6. **Confirm**: Press Enter to start processing

### Example Session (Using All Defaults)

The script displays:

```
╔════════════════════════════════════════════════════════════╗
║                                                            ║
║              M O T I O N   E X T R A C T I O N             ║
║                                                            ║
║           Extract motion trails from your videos          ║
║                                                            ║
╚════════════════════════════════════════════════════════════╝

  💡 TIP: Press Enter to use default settings

──────────────────────────────────────────────────────────────

📹 VIDEO INPUT

  Enter video file path: /Users/me/Videos/dance.mp4
  ✓ File found

──────────────────────────────────────────────────────────────

💾 OUTPUT DESTINATION

  Default: motion_extracted.mp4
  Press Enter for default, or type new path:
  ✓ Output: motion_extracted.mp4

──────────────────────────────────────────────────────────────

⏱️  TIME DELAY SETTINGS

  ℹ️  Longer delay = more dramatic | Shorter delay = more subtle

  Time delay in seconds [1.0]:
  ✓ Delay: 1.0s

──────────────────────────────────────────────────────────────

🎬 QUALITY SETTINGS

  1 → Full quality (slower, original resolution)
  2 → 75% size (~2x faster)
  3 → 50% size (~4x faster)

  Choose quality [1]:
  ✓ Quality: 100% (full)

──────────────────────────────────────────────────────────────

✂️  TRIM SETTINGS

  Trim 1.0s from start/end to keep only overlapping section?

  Trim edges [Y/n]:
  ✓ Trim: Yes

══════════════════════════════════════════════════════════════

📋 PROCESSING SUMMARY

┌────────────────────────────────────────────────────────────┐
│  Input:     dance.mp4                                      │
│  Output:    motion_extracted.mp4                           │
│  Delay:     1.0s                                           │
│  Quality:   100%                                           │
│  Trim:      Yes                                            │
│  Opacity:   50%                                            │
└────────────────────────────────────────────────────────────┘

══════════════════════════════════════════════════════════════

🚀 Start processing? [Y/n]:

⚙️  Processing...

📂 Loading video: dance.mp4
🎨 Creating inverted copy...
🔄 Inverting colors...
💧 Setting opacity to 50%
⏰ Applying time delay of 1.0 seconds...
🎬 Compositing videos...
✂️  Trimming 1.0s from start and end...
✓ Output duration: 120.00 seconds

──────────────────────────────────────────────────────────────

💾 Writing output to: motion_extracted.mp4
⏳ This may take a while for long videos...

🚀 Using hardware acceleration (VideoToolbox)...
MoviePy - Building video motion_extracted.mp4...
[Progress bars appear here]

══════════════════════════════════════════════════════════════

✅ PROCESSING COMPLETE!

📁 Output saved: motion_extracted.mp4
📍 Location: /Users/me/Videos

══════════════════════════════════════════════════════════════
```

### Example Session (Custom Settings)

When you want to customize settings, just type your values instead of pressing Enter:

```
⏱️  TIME DELAY SETTINGS

  ℹ️  Longer delay = more dramatic | Shorter delay = more subtle

  Time delay in seconds [1.0]: 2.5
  ✓ Delay: 2.5s

──────────────────────────────────────────────────────────────

🎬 QUALITY SETTINGS

  1 → Full quality (slower, original resolution)
  2 → 75% size (~2x faster)
  3 → 50% size (~4x faster)

  Choose quality [1]: 3
  ✓ Quality: 50% (much faster)

──────────────────────────────────────────────────────────────

✂️  TRIM SETTINGS

  Trim 2.5s from start/end to keep only overlapping section?

  Trim edges [Y/n]: n
  ✓ Trim: No
```

The interface responds with visual checkmarks to confirm your choices!

## What It Does

The script creates a unique motion visualization effect through these steps:

1. **Loads** your input video
2. **Creates** a duplicate copy
3. **Inverts** colors on the copy (negative effect)
4. **Sets** the copy to 50% opacity (semi-transparent)
5. **Delays** the copy by your specified time offset
6. **Overlays** the delayed copy on top of the original
7. **Renders** the final composite video

### Result

This creates a "ghost" or "motion trail" effect where you see an inverted, semi-transparent version of the video slightly behind the current action, effectively visualizing motion and change over time.

## Parameters

**Default values shown in brackets [like this] - just press Enter to use them!**

### Time Delay
How many seconds the inverted overlay lags behind the original video.

**Key concept**:
- **Longer delay** = More highlight of change (dramatic effect)
- **Shorter delay** = More responsive (subtle effect)

| Value | Effect |
|-------|--------|
| 0.1-0.5 | Subtle motion blur/trail - very responsive |
| **1.0** | **Standard motion visualization (default)** |
| 1.5-2.5 | Pronounced ghosting effect - highlights changes |
| 3.0+ | Dramatic long-exposure-like effect - major changes visible |

**Tip**: Start with 1.0 (default) and adjust based on your video's pace. Fast-moving content works well with shorter delays, while slower content benefits from longer delays.

### Quality (Resolution)
Controls output resolution for speed vs quality tradeoff.

| Option | Resolution | Speed | Use Case |
|--------|-----------|-------|----------|
| **1** | **100% (original)** | **Slowest** | **Final output, archival (default)** |
| 2 | 75% | ~2x faster | Good balance for HD content |
| 3 | 50% | ~4x faster | Quick previews, testing |

**Note**: Processing time is roughly proportional to pixel count. A 1080p video at 50% size processes at 540p (1/4 the pixels = ~4x faster).

**Tip**: For first-time users, just press Enter to use option 1. For faster testing, try option 3.

### Opacity
Fixed at **0.5 (50%)** for optimal motion visualization. This value provides the best balance between seeing the original video and the motion trail effect.

### Trim Edges
Controls whether to trim the start and end of the output video by the time delay amount.

**Default: Yes (trim enabled)**

| Setting | Output Duration | Description |
|---------|----------------|-------------|
| **Yes (default)** | Same as input | Trims delay time from start and end, keeping only the section where both videos overlap |
| No | Input + delay time | Keeps full video including sections where only one layer is visible |

**Why trim?**
- **Start**: For the first `time_delay` seconds, the overlay hasn't started yet
- **End**: After original ends, only the delayed overlay continues for `time_delay` seconds
- **Trimming removes these sections**, keeping only the part where both layers are active

**Example**:
- Input video: 60 seconds
- Time delay: 1 second
- With trim (default): Output = 60 seconds (original length)
- Without trim: Output = 61 seconds (includes 1s intro + 1s outro of partial content)

## Performance Optimizations

The script includes several speed optimizations:

### Automatic Optimizations
- **Hardware Acceleration**: Uses VideoToolbox on macOS for GPU-accelerated encoding
- **Multi-threading**: Utilizes 8 CPU threads for parallel processing
- **Fast Preset**: Uses x264 "ultrafast" preset to prioritize speed
- **Bitrate Reduction**: Lower bitrate (2000k video, 128k audio) for faster encoding
- **Frame Rate**: Outputs at 24 FPS for reduced processing time

### User Optimizations
- **Resolution Scaling**: Choose option 2 (75%) or 3 (50%) for dramatically faster processing
- **Short Test Clips**: Test settings on a 10-30 second clip before processing long videos
- **Close Other Apps**: Free up CPU/RAM for faster processing

### Performance Expectations

For a **1080p, 60 FPS, 10-minute video**:
- Full quality (100%): ~20-40 minutes
- 75% size: ~10-20 minutes
- 50% size: ~5-10 minutes

*Actual times vary based on CPU, GPU, and video complexity.*

## Output

- **File Name**: `motion_extracted.mp4` (by default)
- **Format**: MP4 with H.264 video codec and AAC audio
- **Duration**:
  - With trim (default): Same as original input
  - Without trim: Original duration + time delay (e.g., 5 min video with 1s delay = 5:01 output)
- **File Size**: Larger than original due to ultrafast encoding preset

## Supported Formats

### Input
- MP4, AVI, MOV, MKV, FLV, WMV
- Any format supported by FFmpeg

### Output
- MP4 (H.264 video, AAC audio)

## Troubleshooting

### FFmpeg Issues
- **Error**: FFmpeg not found
- **Solution**: The script should auto-install FFmpeg via `imageio_ffmpeg`. If it fails, manually install: `pip install imageio_ffmpeg`

### File Not Found
- **Error**: Video file not found
- **Solution**: Use absolute paths (e.g., `/Users/name/video.mp4` not `~/video.mp4`). You can drag-and-drop files into terminal to auto-fill paths.

### Slow Processing
- **Issue**: Taking too long to process
- **Solution**:
  - Choose quality option 3 (50% size)
  - Test on a shorter clip first
  - Ensure other applications aren't using CPU/GPU
  - Consider upgrading to a faster computer for very long/high-res videos

### Out of Memory
- **Error**: Memory error during processing
- **Solution**:
  - Use quality option 3 (50% size) to reduce memory usage
  - Close other applications
  - Process shorter segments of the video separately

### Hardware Acceleration Failed
- **Message**: "Hardware acceleration failed, using software encoding..."
- **Solution**: This is normal and the script automatically falls back to software encoding. It will be slower but still work.

### Output Quality
- **Issue**: Output looks blocky or low quality
- **Solution**: The "ultrafast" preset prioritizes speed over quality. For better quality, you can edit the script to use preset='medium' (but processing will be much slower).

## Tips & Tricks

- **Super Quick**: Just enter video path and press Enter 5 times - uses optimal defaults!
- **Test First**: Always test with a short clip (10-30 seconds) before processing a full video
- **Trimming (Default)**: Keeps output same length as input by removing partial sections at start/end
- **No Trim Option**: Type 'n' at trim prompt to keep full video including intro/outro effects
- **Experiment with Delay**: Different time delays create different artistic effects
- **Fast Motion Content**: Use shorter delays (0.2-0.5s) for fast-paced action
- **Slow Motion Content**: Use longer delays (2.0-5.0s) for dramatic visualization
- **Multiple Passes**: Process the output video again for a compound effect
- **Drag & Drop**: Drag video files into terminal to auto-fill the path

## Requirements

Dependencies listed in `requirements.txt`:
- `moviepy==2.2.1` - Video editing library
- `imageio_ffmpeg>=0.6.0` - FFmpeg wrapper
- `numpy>=1.25.0` - Numerical processing
- `pillow>=9.2.0` - Image processing

## License

Free to use and modify for personal and commercial projects.

## Credits

**Original Technique:**
- Motion extraction technique created by **Michiel de Boer (Posy)**
- YouTube: [Posy's Channel](https://www.youtube.com/@PosyMusic)
- Tutorial: [Motion Extraction](https://www.youtube.com/watch?v=NSS6yAMZF78)
- Featured on: [Colossal](https://www.thisiscolossal.com/2024/01/motion-extraction/)

**This Project:**
- Automates Posy's motion extraction technique with a Python CLI tool
- Makes the technique easily accessible with a simple command-line interface
- Offers four modes: Standard Motion, Chromatic Motion (RGB separation), Fixed Frame Comparison, and Frame Difference (analytical)
- User-friendly interactive prompts with quality options and smart edge trimming

**Related Projects:**
- [cog-posy-motion-extraction](https://github.com/chigozienri/cog-posy-motion-extraction) by chigozienri - Cog wrapper for Replicate API deployment
  - Uses FFmpeg bash scripts for frame-level processing
  - Offers frame-based offsets and advanced color delay modes
  - Designed for API/cloud deployment on Replicate

**Built with:**
- [MoviePy](https://zulko.github.io/moviepy/) - Python video editing library
- [FFmpeg](https://ffmpeg.org/) - Multimedia processing framework

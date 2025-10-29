"""
Motion Extraction
Creates a delayed, inverted, semi-transparent overlay of a video on itself
to extract and visualize motion over time
"""

from moviepy import VideoFileClip, CompositeVideoClip, vfx, ImageClip
import os
import sys
import numpy as np


def process_video_with_delay(input_path, output_path, time_delay=1.0, opacity=0.5, scale_factor=1.0, trim_edges=False):
    """
    Process a video by overlaying a delayed, inverted copy on top of itself

    Args:
        input_path (str): Path to the input video
        output_path (str): Path for the output video
        time_delay (float): Time delay in seconds for the overlay (default: 1.0)
        opacity (float): Opacity of overlay (0.0 to 1.0, default: 0.5)
        scale_factor (float): Scale down factor for faster processing (0.5 = half size, 1.0 = original)
        trim_edges (bool): Trim start and end by time_delay to keep only overlapping section (default: False)
    """
    print(f"📂 Loading video: {os.path.basename(input_path)}")
    original = VideoFileClip(input_path)

    # Optionally resize for faster processing
    if scale_factor < 1.0:
        print(f"📐 Resizing to {int(scale_factor*100)}% of original size...")
        original = original.resize(scale_factor)

    print("🎨 Creating inverted copy...")
    # Create a copy of the video
    overlay = VideoFileClip(input_path)

    # Remove audio from overlay to prevent audio doubling
    overlay = overlay.without_audio()

    if scale_factor < 1.0:
        overlay = overlay.resize(scale_factor)

    # Apply invert colors effect
    print("🔄 Inverting colors...")
    overlay = overlay.with_effects([vfx.InvertColors()])

    # Set opacity
    print(f"💧 Setting opacity to {int(opacity*100)}%")
    overlay = overlay.with_opacity(opacity)

    # Apply time delay by setting start time
    print(f"⏰ Applying time delay of {time_delay} seconds...")
    overlay = overlay.with_start(time_delay)

    # Position the overlay (center by default)
    overlay = overlay.with_position(("center", "center"))

    # Composite the videos
    # The final duration will be original duration + time_delay
    print("🎬 Compositing videos...")
    final = CompositeVideoClip([original, overlay])

    # Optionally trim edges to keep only overlapping section
    if trim_edges:
        print(f"✂️  Trimming {time_delay}s from start and end...")
        # Trim from start (time_delay) to end minus time_delay
        # This keeps only the section where both original and overlay are active
        final = final.subclipped(time_delay, final.duration - time_delay)
        print(f"✓ Output duration: {final.duration:.2f} seconds")

    # Write output with maximum speed optimizations
    print()
    print("─" * 62)
    print()
    print(f"💾 Writing output to: {os.path.basename(output_path)}")
    print("⏳ This may take a while for long videos...")
    print()

    # Optimize encoding settings
    import platform
    if platform.system() == "Darwin":  # macOS
        # Try hardware acceleration first with VideoToolbox
        try:
            print("🚀 Using hardware acceleration (VideoToolbox)...")
            final.write_videofile(
                output_path,
                codec='h264_videotoolbox',  # Mac hardware encoder
                audio_codec='aac',
                fps=24,
                bitrate='2000k',
                audio_bitrate='128k'
            )
        except Exception as e:
            # Fallback to software encoding if hardware fails
            print("⚠️  Hardware acceleration unavailable")
            print("🔧 Using optimized software encoding...")
            final.write_videofile(
                output_path,
                codec='libx264',
                audio_codec='aac',
                threads=8,
                preset='ultrafast',
                fps=24,
                bitrate='2000k',
                audio_bitrate='128k'
            )
    else:
        # For non-Mac systems - use optimized software encoding
        print("🔧 Using optimized software encoding...")
        final.write_videofile(
            output_path,
            codec='libx264',
            audio_codec='aac',
            threads=8,
            preset='ultrafast',
            fps=24,
            bitrate='2000k',
            audio_bitrate='128k'
        )

    # Clean up
    original.close()
    overlay.close()
    final.close()

    print()
    print("═" * 62)
    print()
    print("✅ PROCESSING COMPLETE!")
    print()
    print(f"📁 Output saved: {os.path.basename(output_path)}")
    print(f"📍 Location: {os.path.dirname(output_path)}")
    print()
    print("═" * 62)
    print()


def process_chromatic_mode(input_path, output_path, red_delay=0.5, green_delay=1.0, blue_delay=1.5, opacity=0.5, scale_factor=1.0, trim_edges=False):
    """
    Process video with chromatic aberration effect - RGB channels delayed separately

    Args:
        input_path (str): Path to the input video
        output_path (str): Path for the output video
        red_delay (float): Time delay for red channel in seconds
        green_delay (float): Time delay for green channel in seconds
        blue_delay (float): Time delay for blue channel in seconds
        opacity (float): Opacity of overlay (0.0 to 1.0, default: 0.5)
        scale_factor (float): Scale down factor for faster processing
        trim_edges (bool): Trim edges to keep only overlapping section
    """
    print(f"📂 Loading video: {os.path.basename(input_path)}")
    original = VideoFileClip(input_path)

    if scale_factor < 1.0:
        print(f"📐 Resizing to {int(scale_factor*100)}% of original size...")
        original = original.resize(scale_factor)

    print("🌈 Creating chromatic motion effect...")
    print(f"  Red delay: {red_delay}s | Green: {green_delay}s | Blue: {blue_delay}s")

    # Create a single chromatic overlay with per-channel delays
    print("  🔴🟢🔵 Applying per-channel time delays...")

    # Create custom frame function that combines RGB channels with different delays
    def make_chromatic_frame(get_frame, t):
        """Create frame with RGB channels from different time points"""
        # Get original frame at current time
        original_frame = get_frame(t)

        # Calculate delayed times for each channel
        t_red = max(0, t - red_delay)
        t_green = max(0, t - green_delay)
        t_blue = max(0, t - blue_delay)

        # Get inverted frames at delayed times
        try:
            red_frame = 255 - get_frame(t_red)
            green_frame = 255 - get_frame(t_green)
            blue_frame = 255 - get_frame(t_blue)
        except:
            # If we're beyond video duration, use black
            red_frame = np.zeros_like(original_frame)
            green_frame = np.zeros_like(original_frame)
            blue_frame = np.zeros_like(original_frame)

        # Combine channels: take R from red_frame, G from green_frame, B from blue_frame
        chromatic_frame = np.zeros_like(original_frame)
        chromatic_frame[:, :, 0] = red_frame[:, :, 0]      # Red channel
        chromatic_frame[:, :, 1] = green_frame[:, :, 1]    # Green channel
        chromatic_frame[:, :, 2] = blue_frame[:, :, 2]     # Blue channel

        # Blend with original using opacity
        result = (original_frame * (1 - opacity) + chromatic_frame * opacity).astype(np.uint8)
        return result

    # Apply the chromatic transformation using transform
    final = original.transform(make_chromatic_frame)

    # Trim edges if requested
    if trim_edges:
        max_delay = max(red_delay, green_delay, blue_delay)
        print(f"✂️  Trimming {max_delay}s from start and end...")
        final = final.subclipped(max_delay, final.duration - max_delay)
        print(f"✓ Output duration: {final.duration:.2f} seconds")

    # Write output
    write_output(final, output_path)

    # Clean up
    original.close()
    final.close()

    print_completion(output_path)


def process_fixed_frame_mode(input_path, output_path, reference_time=0.0, opacity=0.5, scale_factor=1.0):
    """
    Process video by comparing all frames to one fixed reference frame

    Args:
        input_path (str): Path to the input video
        output_path (str): Path for the output video
        reference_time (float): Time of the reference frame in seconds
        opacity (float): Opacity of overlay (0.0 to 1.0, default: 0.5)
        scale_factor (float): Scale down factor for faster processing
    """
    print(f"📂 Loading video: {os.path.basename(input_path)}")
    original = VideoFileClip(input_path)

    if scale_factor < 1.0:
        print(f"📐 Resizing to {int(scale_factor*100)}% of original size...")
        original = original.resize(scale_factor)

    print(f"📍 Creating fixed frame comparison (reference: {reference_time}s)...")

    # Get the reference frame
    print(f"  Extracting reference frame at {reference_time}s...")
    reference_frame = original.get_frame(reference_time)

    # Invert the reference frame
    reference_frame_inverted = 255 - reference_frame

    # Create an ImageClip from the inverted reference frame
    reference_clip = ImageClip(reference_frame_inverted)
    reference_clip = reference_clip.with_duration(original.duration)
    reference_clip = reference_clip.with_opacity(opacity)
    reference_clip = reference_clip.with_position(("center", "center"))

    print("🎬 Compositing with fixed reference frame...")
    final = CompositeVideoClip([original, reference_clip])

    # Write output
    write_output(final, output_path)

    # Clean up
    original.close()
    reference_clip.close()
    final.close()

    print_completion(output_path)


def write_output(final, output_path):
    """Helper function to write video output with optimizations"""
    print()
    print("─" * 62)
    print()
    print(f"💾 Writing output to: {os.path.basename(output_path)}")
    print("⏳ This may take a while for long videos...")
    print()

    import platform
    if platform.system() == "Darwin":  # macOS
        try:
            print("🚀 Using hardware acceleration (VideoToolbox)...")
            final.write_videofile(
                output_path,
                codec='h264_videotoolbox',
                audio_codec='aac',
                fps=24,
                bitrate='2000k',
                audio_bitrate='128k'
            )
        except Exception as e:
            print("⚠️  Hardware acceleration unavailable")
            print("🔧 Using optimized software encoding...")
            final.write_videofile(
                output_path,
                codec='libx264',
                audio_codec='aac',
                threads=8,
                preset='ultrafast',
                fps=24,
                bitrate='2000k',
                audio_bitrate='128k'
            )
    else:
        print("🔧 Using optimized software encoding...")
        final.write_videofile(
            output_path,
            codec='libx264',
            audio_codec='aac',
            threads=8,
            preset='ultrafast',
            fps=24,
            bitrate='2000k',
            audio_bitrate='128k'
        )


def process_frame_difference_mode(input_path, output_path, time_delay=1.0, scale_factor=1.0, trim_edges=False):
    """
    Process video using frame subtraction to show pure motion differences

    Args:
        input_path (str): Path to the input video
        output_path (str): Path for the output video
        time_delay (float): Time delay in seconds for frame comparison
        scale_factor (float): Scale down factor for faster processing
        trim_edges (bool): Trim edges to keep only overlapping section
    """
    print(f"📂 Loading video: {os.path.basename(input_path)}")
    original = VideoFileClip(input_path)

    if scale_factor < 1.0:
        print(f"📐 Resizing to {int(scale_factor*100)}% of original size...")
        original = original.resize(scale_factor)

    print(f"➖ Creating frame difference effect (delay: {time_delay}s)...")
    print("  Subtracting delayed frames to isolate motion...")

    # Create custom frame function that subtracts delayed frames
    def make_difference_frame(get_frame, t):
        """Subtract delayed frame from current frame to show motion"""
        # Get current frame
        current_frame = get_frame(t)

        # Get delayed frame
        t_delayed = max(0, t - time_delay)
        try:
            delayed_frame = get_frame(t_delayed)
        except:
            # If beyond duration, use black
            delayed_frame = np.zeros_like(current_frame)

        # Subtract frames - motion appears as differences
        # Using absolute difference to show motion regardless of direction
        difference = np.abs(current_frame.astype(np.int16) - delayed_frame.astype(np.int16)).astype(np.uint8)

        # Amplify the differences for better visibility
        # Multiply by a factor to make subtle movements more visible
        amplified = np.clip(difference * 3, 0, 255).astype(np.uint8)

        return amplified

    # Apply the frame difference transformation
    final = original.transform(make_difference_frame)

    # Trim edges if requested
    if trim_edges:
        print(f"✂️  Trimming {time_delay}s from start and end...")
        final = final.subclipped(time_delay, final.duration - time_delay)
        print(f"✓ Output duration: {final.duration:.2f} seconds")

    # Write output
    write_output(final, output_path)

    # Clean up
    original.close()
    final.close()

    print_completion(output_path)


def print_completion(output_path):
    """Helper function to print completion message"""
    print()
    print("═" * 62)
    print()
    print("✅ PROCESSING COMPLETE!")
    print()
    print(f"📁 Output saved: {os.path.basename(output_path)}")
    print(f"📍 Location: {os.path.dirname(output_path)}")
    print()
    print("═" * 62)
    print()


if __name__ == "__main__":
    try:
        # ASCII Art Banner
        print()
        print("╔════════════════════════════════════════════════════════════╗")
        print("║                                                            ║")
        print("║              M O T I O N   E X T R A C T I O N             ║")
        print("║                                                            ║")
        print("║           Extract motion trails from your videos          ║")
        print("║                                                            ║")
        print("╚════════════════════════════════════════════════════════════╝")
        print()
        print("  💡 TIP: Press Enter to use default settings")
        print("  ⌨️  Press Ctrl+C to exit anytime")
        print()
        print("─" * 62)
        print()

        # Get input video path
        print("📹 VIDEO INPUT")
        print()
        while True:
            input_video = input("  Enter video file path: ").strip()
            # Remove quotes if user copied path with quotes
            input_video = input_video.strip('"').strip("'")

            if os.path.exists(input_video):
                print(f"  ✓ File found")
                break
            else:
                print("  ✗ Error: File not found!")
                print()

        print()
        print("─" * 62)
        print()

        # Get output path
        print("💾 OUTPUT DESTINATION")
        print()
        default_output = os.path.join(os.path.dirname(input_video), "motion_extracted.mp4")
        print(f"  Default: {os.path.basename(default_output)}")
        output_input = input("  Press Enter for default, or type new path: ").strip()
        output_video = output_input.strip('"').strip("'") if output_input else default_output
        print(f"  ✓ Output: {os.path.basename(output_video)}")

        print()
        print("─" * 62)
        print()

        # Mode selection
        print("🎨 EFFECT MODE")
        print()
        print("  1 → Standard Motion (default)")
        print("      Delayed inverted overlay - classic motion trails")
        print()
        print("  2 → Chromatic Motion (rainbow effect)")
        print("      RGB channels with different delays - colorful motion trails")
        print()
        print("  3 → Fixed Frame Comparison")
        print("      Compare all frames to one reference point - show all changes")
        print()
        print("  4 → Frame Difference (analytical)")
        print("      Pure frame subtraction - clean motion silhouettes")
        print()
        mode_input = input("  Choose mode [1]: ").strip()
        if mode_input == "2":
            effect_mode = "chromatic"
            print("  ✓ Mode: Chromatic Motion")
        elif mode_input == "3":
            effect_mode = "fixed"
            print("  ✓ Mode: Fixed Frame Comparison")
        elif mode_input == "4":
            effect_mode = "difference"
            print("  ✓ Mode: Frame Difference")
        else:
            effect_mode = "standard"
            print("  ✓ Mode: Standard Motion")

        print()
        print("─" * 62)
        print()

        # Mode-specific parameters
        if effect_mode == "standard":
            # Get time delay
            print("⏱️  TIME DELAY SETTINGS")
            print()
            print("  ℹ️  Longer delay = more dramatic | Shorter delay = more subtle")
            print()
            while True:
                try:
                    delay_input = input("  Time delay in seconds [1.0]: ").strip()
                    time_delay = float(delay_input) if delay_input else 1.0
                    if time_delay < 0:
                        print("  ✗ Must be positive!")
                        continue
                    print(f"  ✓ Delay: {time_delay}s")
                    break
                except ValueError:
                    print("  ✗ Invalid number!")

            print()
            print("─" * 62)
            print()

        elif effect_mode == "chromatic":
            # Get chromatic settings
            print("🌈 CHROMATIC SETTINGS")
            print()
            print("  ℹ️  Creates rainbow motion trails with RGB color separation")
            print()
            while True:
                try:
                    base_input = input("  Base delay in seconds [1.0]: ").strip()
                    base_delay = float(base_input) if base_input else 1.0
                    if base_delay < 0:
                        print("  ✗ Must be positive!")
                        continue
                    break
                except ValueError:
                    print("  ✗ Invalid number!")

            print()
            while True:
                try:
                    spread_input = input("  RGB spread (color separation) [0.5]: ").strip()
                    spread = float(spread_input) if spread_input else 0.5
                    if spread < 0:
                        print("  ✗ Must be positive!")
                        continue
                    break
                except ValueError:
                    print("  ✗ Invalid number!")

            # Calculate RGB delays
            red_delay = max(0, base_delay - spread)
            green_delay = base_delay
            blue_delay = base_delay + spread

            print()
            print(f"  ✓ Red: {red_delay}s | Green: {green_delay}s | Blue: {blue_delay}s")
            print(f"  ℹ️  Higher spread = more rainbow effect | Lower = subtle color shift")

            print()
            print("─" * 62)
            print()

        elif effect_mode == "fixed":
            # Get fixed frame settings
            print("📍 FIXED FRAME SETTINGS")
            print()
            print("  ℹ️  All frames compared to one reference point in time")
            print()
            while True:
                try:
                    ref_input = input("  Reference time in seconds [0.0]: ").strip()
                    reference_time = float(ref_input) if ref_input else 0.0
                    if reference_time < 0:
                        print("  ✗ Must be positive!")
                        continue
                    print(f"  ✓ Comparing all frames to {reference_time}s reference")
                    break
                except ValueError:
                    print("  ✗ Invalid number!")

            print()
            print("─" * 62)
            print()

        elif effect_mode == "difference":
            # Get frame difference settings
            print("➖ FRAME DIFFERENCE SETTINGS")
            print()
            print("  ℹ️  Shows pure motion as differences between frames")
            print()
            while True:
                try:
                    delay_input = input("  Time delay in seconds [1.0]: ").strip()
                    time_delay = float(delay_input) if delay_input else 1.0
                    if time_delay < 0:
                        print("  ✗ Must be positive!")
                        continue
                    print(f"  ✓ Delay: {time_delay}s")
                    break
                except ValueError:
                    print("  ✗ Invalid number!")

            print()
            print("─" * 62)
            print()

        # Ask about quality/speed tradeoff
        print("🎬 QUALITY SETTINGS")
        print()
        print("  1 → Full quality (slower, original resolution)")
        print("  2 → 75% size (~2x faster)")
        print("  3 → 50% size (~4x faster)")
        print()
        quality_input = input("  Choose quality [1]: ").strip()
        if quality_input == "2":
            scale_factor = 0.75
            print("  ✓ Quality: 75% (faster)")
        elif quality_input == "3":
            scale_factor = 0.5
            print("  ✓ Quality: 50% (much faster)")
        else:
            scale_factor = 1.0
            print("  ✓ Quality: 100% (full)")

        print()
        print("─" * 62)
        print()

        # Ask about trimming edges (only for standard, chromatic, and difference modes)
        if effect_mode in ["standard", "chromatic", "difference"]:
            print("✂️  TRIM SETTINGS")
            print()
            if effect_mode == "standard" or effect_mode == "difference":
                print(f"  Trim {time_delay}s from start/end to keep only overlapping section?")
            else:  # chromatic
                max_delay = blue_delay
                print(f"  Trim {max_delay}s from start/end to keep only overlapping section?")
            print()
            trim_input = input("  Trim edges [Y/n]: ").strip().lower()
            trim_edges = trim_input == "" or trim_input in ['y', 'yes']
            print(f"  ✓ Trim: {'Yes' if trim_edges else 'No'}")

            print()
            print("─" * 62)
            print()
        else:
            # Fixed mode doesn't need trimming
            trim_edges = False

        # Set opacity to fixed value
        opacity = 0.5

        # Confirm settings
        print()
        print("═" * 62)
        print()
        print("📋 PROCESSING SUMMARY")
        print()
        print("┌────────────────────────────────────────────────────────────┐")
        print(f"│  Input:     {os.path.basename(input_video)[:44]:<44} │")
        print(f"│  Output:    {os.path.basename(output_video)[:44]:<44} │")

        # Mode-specific summary
        if effect_mode == "standard":
            mode_str = "Standard Motion"
            print(f"│  Mode:      {mode_str:<44} │")
            print(f"│  Delay:     {str(time_delay) + 's':<44} │")
            print(f"│  Trim:      {('Yes' if trim_edges else 'No'):<44} │")
        elif effect_mode == "chromatic":
            mode_str = "Chromatic Motion"
            print(f"│  Mode:      {mode_str:<44} │")
            print(f"│  RGB:       R:{red_delay}s G:{green_delay}s B:{blue_delay}s{'':<22} │")
            print(f"│  Trim:      {('Yes' if trim_edges else 'No'):<44} │")
        elif effect_mode == "fixed":
            mode_str = "Fixed Frame"
            print(f"│  Mode:      {mode_str:<44} │")
            print(f"│  Reference: {str(reference_time) + 's':<44} │")
        elif effect_mode == "difference":
            mode_str = "Frame Difference"
            print(f"│  Mode:      {mode_str:<44} │")
            print(f"│  Delay:     {str(time_delay) + 's':<44} │")
            print(f"│  Trim:      {('Yes' if trim_edges else 'No'):<44} │")

        print(f"│  Quality:   {str(int(scale_factor*100)) + '%':<44} │")
        print(f"│  Opacity:   {str(int(opacity*100)) + '%':<44} │")
        print("└────────────────────────────────────────────────────────────┘")
        print()
        print("═" * 62)
        print()

        confirm = input("🚀 Start processing? [Y/n]: ").strip().lower()
        if confirm == "" or confirm in ['y', 'yes']:
            print()
            print("⚙️  Processing...")
            print()

            # Call appropriate processing function based on mode
            if effect_mode == "standard":
                process_video_with_delay(
                    input_path=input_video,
                    output_path=output_video,
                    time_delay=time_delay,
                    opacity=opacity,
                    scale_factor=scale_factor,
                    trim_edges=trim_edges
                )
            elif effect_mode == "chromatic":
                process_chromatic_mode(
                    input_path=input_video,
                    output_path=output_video,
                    red_delay=red_delay,
                    green_delay=green_delay,
                    blue_delay=blue_delay,
                    opacity=opacity,
                    scale_factor=scale_factor,
                    trim_edges=trim_edges
                )
            elif effect_mode == "fixed":
                process_fixed_frame_mode(
                    input_path=input_video,
                    output_path=output_video,
                    reference_time=reference_time,
                    opacity=opacity,
                    scale_factor=scale_factor
                )
            elif effect_mode == "difference":
                process_frame_difference_mode(
                    input_path=input_video,
                    output_path=output_video,
                    time_delay=time_delay,
                    scale_factor=scale_factor,
                    trim_edges=trim_edges
                )
        else:
            print()
            print("❌ Cancelled")
            print()
    except KeyboardInterrupt:
        print()
        print()
        print("❌ Script stopped by user (Ctrl+C)")
        print()
        sys.exit(0)

from flask import Flask, render_template, request, jsonify
import os
import subprocess
import threading
import math
import json

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 100 * 1024 * 1024 * 1024  # 100GB max file size
app.config['UPLOAD_FOLDER'] = './uploads'

# Global dictionary to track progress
progress_tracker = {}

def get_video_duration(video_path):
    """Get video duration in seconds using ffprobe"""
    cmd = [
        'ffprobe',
        '-v', 'error',
        '-show_entries', 'format=duration',
        '-of', 'default=noprint_wrappers=1:nokey=1',
        video_path
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    return float(result.stdout.strip())

def get_video_size(video_path):
    """Get video file size in bytes"""
    return os.path.getsize(video_path)

def split_video(video_path, movie_title, target_size_gb, job_id):
    """Split video into parts without losing quality"""
    try:
        # Calculate target size in bytes
        target_size_bytes = target_size_gb * 1024 * 1024 * 1024
        
        # Get video duration and size
        duration = get_video_duration(video_path)
        file_size = get_video_size(video_path)
        
        # Calculate number of parts needed
        num_parts = math.ceil(file_size / target_size_bytes)
        
        # Calculate duration per part
        duration_per_part = duration / num_parts
        
        # Create output folder
        output_folder = os.path.join(app.config['UPLOAD_FOLDER'], movie_title)
        os.makedirs(output_folder, exist_ok=True)
        
        progress_tracker[job_id] = {
            'status': 'processing',
            'progress': 0,
            'current_part': 0,
            'total_parts': num_parts,
            'message': 'Starting split process...'
        }
        
        # Split video into parts
        for i in range(num_parts):
            start_time = i * duration_per_part
            
            # For the last part, don't specify duration to get everything remaining
            output_file = os.path.join(output_folder, f'{movie_title}_part{i+1}.mp4')
            
            if i < num_parts - 1:
                # Use segment duration for all parts except the last
                cmd = [
                    'ffmpeg',
                    '-ss', str(start_time),
                    '-i', video_path,
                    '-t', str(duration_per_part),
                    '-c:v', 'copy',
                    '-c:a', 'copy',
                    '-avoid_negative_ts', 'make_zero',
                    output_file
                ]
            else:
                # Last part - get everything remaining
                cmd = [
                    'ffmpeg',
                    '-ss', str(start_time),
                    '-i', video_path,
                    '-c:v', 'copy',
                    '-c:a', 'copy',
                    '-avoid_negative_ts', 'make_zero',
                    output_file
                ]
            
            progress_tracker[job_id].update({
                'current_part': i + 1,
                'message': f'Processing part {i+1} of {num_parts}...'
            })
            
            # Run ffmpeg command
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True
            )
            
            # Wait for completion
            process.wait()
            
            # Update progress
            progress_percentage = ((i + 1) / num_parts) * 100
            progress_tracker[job_id]['progress'] = progress_percentage
        
        progress_tracker[job_id].update({
            'status': 'completed',
            'progress': 100,
            'message': f'Successfully split video into {num_parts} parts!',
            'output_folder': output_folder
        })
        
    except Exception as e:
        progress_tracker[job_id].update({
            'status': 'error',
            'message': str(e)
        })

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/upload', methods=['POST'])
def upload_file():
    """Handle file upload with streaming to avoid memory issues"""
    try:
        if 'video' not in request.files:
            return jsonify({'error': 'No file provided'}), 400
        
        file = request.files['video']
        movie_title = request.form.get('movie_title', 'video')
        target_size = float(request.form.get('target_size', 3.5))
        
        if file.filename == '':
            return jsonify({'error': 'No file selected'}), 400
        
        # Generate job ID
        job_id = os.urandom(16).hex()
        
        # Save uploaded file with streaming to handle large files
        os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], file.filename)
        
        # Stream file to disk in chunks to avoid memory issues
        with open(file_path, 'wb') as f:
            while True:
                chunk = file.stream.read(8192)  # 8KB chunks
                if not chunk:
                    break
                f.write(chunk)
        
        # Start splitting in background thread
        thread = threading.Thread(
            target=split_video,
            args=(file_path, movie_title, target_size, job_id)
        )
        thread.start()
        
        return jsonify({
            'success': True,
            'job_id': job_id,
            'message': 'Upload complete. Starting split process...'
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/progress/<job_id>')
def get_progress(job_id):
    """Get progress of splitting operation"""
    if job_id in progress_tracker:
        return jsonify(progress_tracker[job_id])
    return jsonify({'error': 'Job not found'}), 404

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000, threaded=True)

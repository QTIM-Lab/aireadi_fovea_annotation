#!/usr/bin/env python3
"""
Flask app for creating ground truth fovea annotations on OCT volumes (test set only).
Multi-user support with volume assignment.
"""

from flask import Flask, render_template, send_from_directory, jsonify, request, redirect, url_for, Blueprint
import os
import pandas as pd
from datetime import datetime

# Create blueprint
bp = Blueprint('aireadi_fovea_annotation', __name__, url_prefix='/aireadi_fovea_annotation/')

# Paths
VOLUMES_DIR = "/scratch90/russ/ai_readi_segmentation_dive/topcon_maestro2"
OUTPUT_FILE = "/scratch90/russ/ai_readi_segmentation_dive/annotation_app/NJ_fovea_annotations.csv"
COHORT_FILE = "/scratch90/russ/ai_readi_segmentation_dive/2_9_2026_with_disease/2_9_2026_train_test_split_with_annotation.csv"

# Ensure output directory exists
os.makedirs(os.path.dirname(OUTPUT_FILE), exist_ok=True)


def load_test_volumes():
    """Load test set volumes from the cohort file"""
    if not os.path.exists(COHORT_FILE):
        return []
    
    df = pd.read_csv(COHORT_FILE)
    # Filter to test split only
    test_df = df[df['NJ_annotate'] == True]
    # Get unique volume_ids
    test_volumes = test_df['volume_id'].unique().tolist()
    return sorted(test_volumes)


def get_volume_list():
    """Get list of test set volumes that exist in the filesystem"""
    test_volumes = load_test_volumes()
    
    volumes = []
    for vol_name in test_volumes:
        vol_path = os.path.join(VOLUMES_DIR, vol_name, "pngs")
        if os.path.isdir(vol_path):
            volumes.append(vol_name)
    
    return volumes


def assign_volumes_to_users(volumes):
    """Split volumes 50/50 between User1 and User2"""
    # Sort for consistent assignment
    sorted_volumes = sorted(volumes)
    mid_point = len(sorted_volumes) // 2
    
    return {
        'User1': sorted_volumes[:mid_point],
        'User2': sorted_volumes[mid_point:]
    }


def get_user_volumes(user):
    """Get volumes assigned to a specific user"""
    all_volumes = get_volume_list()
    assignments = assign_volumes_to_users(all_volumes)
    return assignments.get(user, [])


def load_annotations():
    """Load existing annotations"""
    if os.path.exists(OUTPUT_FILE):
        try:
            df = pd.read_csv(OUTPUT_FILE)
            return df.set_index('id').to_dict('index')
        except Exception as e:
            print(f"Error loading annotations: {e}")
            return {}
    return {}


def save_annotation(vol_id, fovea_x, fovea_y, comment, user):
    """Save a single annotation to the output CSV"""
    if os.path.exists(OUTPUT_FILE):
        df = pd.read_csv(OUTPUT_FILE)
    else:
        df = pd.DataFrame(columns=['id', 'fovea_x', 'fovea_y', 'comment', 'user', 'timestamp'])
    
    if vol_id in df['id'].values:
        df.loc[df['id'] == vol_id, 'fovea_x'] = fovea_x
        df.loc[df['id'] == vol_id, 'fovea_y'] = fovea_y
        df.loc[df['id'] == vol_id, 'comment'] = comment
        df.loc[df['id'] == vol_id, 'user'] = user
        df.loc[df['id'] == vol_id, 'timestamp'] = datetime.now().isoformat()
    else:
        new_row = pd.DataFrame([{
            'id': vol_id,
            'fovea_x': fovea_x,
            'fovea_y': fovea_y,
            'comment': comment,
            'user': user,
            'timestamp': datetime.now().isoformat()
        }])
        df = pd.concat([df, new_row], ignore_index=True)
    
    df.to_csv(OUTPUT_FILE, index=False)
    return True


@bp.route('/', strict_slashes=False)
@bp.route('', strict_slashes=False)
def root():
    return redirect(url_for('aireadi_fovea_annotation.user_select'))


@bp.route('/users', strict_slashes=False)
def user_select():
    """User selection page"""
    return render_template('user_select.html')


@bp.route('/volumes', strict_slashes=False)
def list_volumes():
    """List all test set volumes with their annotation status"""
    user = request.args.get('user')
    if not user or user not in ['User1', 'User2']:
        return redirect(url_for('aireadi_fovea_annotation.user_select'))
    
    reviewed_filter = request.args.get('reviewed', 'all')
    
    annotations = load_annotations()
    user_volumes = get_user_volumes(user)
    
    volume_data = []
    for vol_name in user_volumes:
        is_annotated = vol_name in annotations
        
        # Apply reviewed filter
        if reviewed_filter == 'yes' and not is_annotated:
            continue
        if reviewed_filter == 'no' and is_annotated:
            continue
        
        annotation = annotations.get(vol_name, {})
        volume_data.append({
            'name': vol_name,
            'is_annotated': is_annotated,
            'fovea_x': annotation.get('fovea_x', ''),
            'fovea_y': annotation.get('fovea_y', ''),
            'comment': annotation.get('comment', ''),
            'annotated_by': annotation.get('user', '')
        })
    
    total_volumes = len(user_volumes)
    annotated_count = sum(1 for v in user_volumes if v in annotations)
    
    return render_template('volumes.html',
                           volumes=volume_data,
                           current_reviewed_filter=reviewed_filter,
                           total_count=total_volumes,
                           annotated_count=annotated_count,
                           current_user=user)


@bp.route('/annotate', strict_slashes=False)
def annotate_volume():
    """Annotate a specific volume"""
    volume = request.args.get('volume')
    user = request.args.get('user')
    
    if not volume:
        return 'Missing volume parameter', 400
    if not user or user not in ['User1', 'User2']:
        return redirect(url_for('aireadi_fovea_annotation.user_select'))
    
    # Verify this volume is assigned to this user
    user_volumes = get_user_volumes(user)
    if volume not in user_volumes:
        return 'This volume is not assigned to you', 403
    
    annotations = load_annotations()
    existing = annotations.get(volume, {})
    
    reviewed_filter = request.args.get('reviewed', 'all')
    
    return render_template('annotate.html',
                           volume=volume,
                           existing_fovea_x=existing.get('fovea_x', ''),
                           existing_fovea_y=existing.get('fovea_y', ''),
                           existing_comment=existing.get('comment', ''),
                           reviewed_filter=reviewed_filter,
                           current_user=user)


@bp.route('/image', strict_slashes=False)
def serve_image():
    """Serve an image from a volume"""
    volume = request.args.get('volume')
    filename = request.args.get('filename')
    if not volume or not filename:
        return 'Missing volume or filename', 400
    image_folder = os.path.join(VOLUMES_DIR, volume, "pngs")
    return send_from_directory(image_folder, filename)


@bp.route('/images_in_volume', strict_slashes=False)
def images_in_volume():
    """Get list of images in a volume"""
    volume = request.args.get('volume')
    if not volume:
        return jsonify([])
    images_folder = os.path.join(VOLUMES_DIR, volume, "pngs")
    if not os.path.isdir(images_folder):
        return jsonify([])
    image_files = [f for f in os.listdir(images_folder) if f.lower().endswith('.png')]
    image_files.sort()
    return jsonify(image_files)


@bp.route('/image_dimensions', strict_slashes=False)
def get_image_dimensions():
    """Get the dimensions of images in a volume"""
    volume = request.args.get('volume')
    if not volume:
        return jsonify({'error': 'Missing volume'}), 400
    
    images_folder = os.path.join(VOLUMES_DIR, volume, "pngs")
    if not os.path.isdir(images_folder):
        return jsonify({'error': 'Volume not found'}), 404
    
    image_files = [f for f in os.listdir(images_folder) if f.lower().endswith('.png')]
    if not image_files:
        return jsonify({'error': 'No images in volume'}), 404
    
    from PIL import Image
    first_image_path = os.path.join(images_folder, sorted(image_files)[0])
    with Image.open(first_image_path) as img:
        width, height = img.size
    
    return jsonify({'width': width, 'height': height, 'num_slices': len(image_files)})


@bp.route('/save_annotation', methods=['POST'], strict_slashes=False)
def save_annotation_route():
    """Save annotation for a volume"""
    data = request.get_json()
    if not data:
        return jsonify({'status': 'error', 'message': 'No data provided'}), 400
    
    vol_id = data.get('volume')
    fovea_x = data.get('fovea_x')
    fovea_y = data.get('fovea_y')
    comment = data.get('comment', '')
    user = data.get('user')
    
    if not vol_id:
        return jsonify({'status': 'error', 'message': 'Missing volume'}), 400
    if not user or user not in ['User1', 'User2']:
        return jsonify({'status': 'error', 'message': 'Invalid user'}), 400
    
    # Verify volume assignment
    user_volumes = get_user_volumes(user)
    if vol_id not in user_volumes:
        return jsonify({'status': 'error', 'message': 'Volume not assigned to this user'}), 403
    
    try:
        save_annotation(vol_id, fovea_x, fovea_y, comment, user)
        return jsonify({'status': 'success', 'message': 'Annotation saved'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500


@bp.route('/next_volume', strict_slashes=False)
def get_next_volume():
    """Get the next volume to annotate"""
    current_volume = request.args.get('volume')
    user = request.args.get('user')
    reviewed_filter = request.args.get('reviewed', 'all')
    
    if not current_volume:
        return jsonify({'status': 'error', 'message': 'No current volume'}), 400
    if not user or user not in ['User1', 'User2']:
        return jsonify({'status': 'error', 'message': 'Invalid user'}), 400
    
    annotations = load_annotations()
    user_volumes = get_user_volumes(user)
    
    # Build filtered list
    filtered_volumes = []
    for vol_name in user_volumes:
        is_annotated = vol_name in annotations
        
        if vol_name == current_volume:
            filtered_volumes.append(vol_name)
            continue
        
        if reviewed_filter == 'yes' and not is_annotated:
            continue
        if reviewed_filter == 'no' and is_annotated:
            continue
        
        filtered_volumes.append(vol_name)
    
    # Find current index
    try:
        current_idx = filtered_volumes.index(current_volume)
    except ValueError:
        return jsonify({'status': 'error', 'message': 'Current volume not found'}), 400
    
    if current_idx + 1 < len(filtered_volumes):
        return jsonify({'status': 'success', 'next_volume': filtered_volumes[current_idx + 1]})
    
    return jsonify({'status': 'error', 'message': 'No more volumes'})


@bp.route('/volume_metadata', strict_slashes=False)
def get_volume_metadata():
    """Get metadata for a specific volume (for preloading)"""
    volume = request.args.get('volume')
    if not volume:
        return jsonify({'error': 'Missing volume'}), 400
    
    annotations = load_annotations()
    existing = annotations.get(volume, {})
    
    return jsonify({
        'existing_fovea_x': existing.get('fovea_x'),
        'existing_fovea_y': existing.get('fovea_y'),
        'existing_comment': existing.get('comment')
    })


def create_app():
    """Application factory"""
    app = Flask(__name__)
    app.secret_key = 'your-secret-key'
    
    # Register blueprint
    app.register_blueprint(bp)
    
    # Create templates directory if needed
    os.makedirs('templates', exist_ok=True)
    
    return app


if __name__ == '__main__':
    app = create_app()
    app.run(host="0.0.0.0", port=8086, debug=True)
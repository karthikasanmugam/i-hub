import os
import glob
import open3d as o3d
import shutil

meshes_dir = '/home/karthika/Desktop/ihub/daksha_urdf/src/meshes'
backup_dir = '/home/karthika/Desktop/ihub/daksha_urdf/src/meshes_backup'

stl_files = glob.glob(os.path.join(meshes_dir, '*.stl'))
print(f"Found {len(stl_files)} STL files to process.")
print(f"Restoring from backup first...\n")

total_original = 0
total_new = 0

for stl_path in stl_files:
    filename = os.path.basename(stl_path)
    backup_path = os.path.join(backup_dir, filename)

    if os.path.exists(backup_path):
        shutil.copy2(backup_path, stl_path)
    else:
        print(f"  WARNING: No backup for {filename}, skipping.")
        continue

    print(f"Processing {filename}...")
    mesh = o3d.io.read_triangle_mesh(stl_path)
    original_count = len(mesh.triangles)
    total_original += original_count

    # High-quality decimation strategy targeting ~95-100 MB total on disk.
    # The 84MB left_link_8 (1.75M triangles) OOM-killed RViz2 at full res.
    # Only the truly massive meshes get a hard cap; everything else is near-full quality.
    if original_count > 500000:
        # Extremely large (left_link_8: 1.75M, base_link: 677K) → cap at 300K
        target_count = 300000
    elif original_count > 100000:
        # Large (100K-500K) → keep 80%
        target_count = int(original_count * 0.80)
    elif original_count > 10000:
        # Medium (10K-100K) → keep 88%
        target_count = int(original_count * 0.88)
    else:
        # Small (<10K) → keep 95%
        target_count = max(500, int(original_count * 0.95))

    if original_count > target_count * 1.05:
        print(f"  Decimating: {original_count:,} → {target_count:,} triangles ({target_count*100//original_count}%)")
        mesh_smp = mesh.simplify_quadric_decimation(target_number_of_triangles=target_count)
        mesh_smp.compute_vertex_normals()
        o3d.io.write_triangle_mesh(stl_path, mesh_smp)
        actual = len(mesh_smp.triangles)
        total_new += actual
        print(f"  ✓ Done ({actual:,} triangles)")
    else:
        print(f"  ✓ Keeping as-is ({original_count:,} triangles)")
        total_new += original_count

print(f"\n{'='*55}")
print(f"Total triangles: {total_original:,} → {total_new:,}")
print(f"Retention: {total_new*100//total_original}% of original")
print(f"\nDone! Run colcon build to apply.")

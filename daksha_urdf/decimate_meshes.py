import os
import glob
import open3d as o3d
import shutil

meshes_dir = '/home/karthika/Desktop/ihub/daksha_urdf/src/meshes'
backup_dir = '/home/karthika/Desktop/ihub/daksha_urdf/src/meshes_backup'

if not os.path.exists(backup_dir):
    os.makedirs(backup_dir)

stl_files = glob.glob(os.path.join(meshes_dir, '*.stl'))
print(f"Found {len(stl_files)} STL files to process.")

for stl_path in stl_files:
    filename = os.path.basename(stl_path)
    backup_path = os.path.join(backup_dir, filename)
    
    # Backup original
    if not os.path.exists(backup_path):
        shutil.copy2(stl_path, backup_path)
        
    print(f"Processing {filename}...")
    mesh = o3d.io.read_triangle_mesh(stl_path)
    original_count = len(mesh.triangles)
    
    target_count = min(10000, max(100, int(original_count * 0.05)))
    
    if original_count > target_count * 1.5:  # Only decimate if significantly larger
        print(f"  Decimating {filename} from {original_count} to {target_count} triangles...")
        mesh_smp = mesh.simplify_quadric_decimation(target_number_of_triangles=target_count)
        
        # Open3d sometimes loses vertex normals during decimation
        mesh_smp.compute_vertex_normals()
        
        o3d.io.write_triangle_mesh(stl_path, mesh_smp)
        print(f"  Saved simplified {filename}")
    else:
        print(f"  Skipping {filename} (already small enough: {original_count} triangles)")

print("Done! You can now rebuild your workspace.")

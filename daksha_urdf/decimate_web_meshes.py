import os
import glob
import open3d as o3d
import shutil

src_dir = '/home/karthika/Desktop/ihub/daksha_urdf/src/meshes_backup'
web_dir = '/home/karthika/Desktop/ihub/daksha_urdf/src/meshes_web'

if not os.path.exists(web_dir):
    os.makedirs(web_dir)

stl_files = glob.glob(os.path.join(src_dir, '*.stl'))
print(f"Found {len(stl_files)} STL files to process for WEB UI.")

for stl_path in stl_files:
    filename = os.path.basename(stl_path)
    out_path = os.path.join(web_dir, filename)

    print(f"Processing {filename}...")
    mesh = o3d.io.read_triangle_mesh(stl_path)
    original_count = len(mesh.triangles)

    # Aggressive decimation for 60fps web rendering (target: extremely low poly, < 50k triangles total)
    if original_count > 100000:
        target_count = 5000
    elif original_count > 10000:
        target_count = 1000
    else:
        target_count = max(200, int(original_count * 0.1))

    if original_count > target_count * 1.2:
        mesh_smp = mesh.simplify_quadric_decimation(target_number_of_triangles=target_count)
        mesh_smp.compute_vertex_normals()
        o3d.io.write_triangle_mesh(out_path, mesh_smp)
    else:
        shutil.copy2(stl_path, out_path)

print("Web meshes generated successfully!")

import sys
if sys.prefix == '/usr':
    sys.real_prefix = sys.prefix
    sys.prefix = sys.exec_prefix = '/home/karthika/Desktop/ihub/daksha_urdf/install/daksha_description'

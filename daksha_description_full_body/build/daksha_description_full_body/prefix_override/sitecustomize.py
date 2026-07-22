import sys
if sys.prefix == '/usr':
    sys.real_prefix = sys.prefix
    sys.prefix = sys.exec_prefix = '/home/karthika/Desktop/ihub/daksha_description_full_body/install/daksha_description_full_body'
